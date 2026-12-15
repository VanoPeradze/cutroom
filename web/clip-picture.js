// Shot controls are tied to an occurrence on an edited track, never a file.
// The preview has no write access to a project. Only a committed edit can save it.
const defaults = { look:"none", exposure:0, contrast:0, saturation:0, temperature:0, motion:"still", amount:.12 };
export function pictureControls(picture) {
  return Object.fromEntries(Object.entries(defaults).map(([key, value]) => [key, picture?.[key] ?? value]));
}

export function shotAt(project, slot, time) {
  const seq = project?.editor_sequence;
  if (!seq?.source_tracks || seq.error || !Number.isFinite(time)) return null;
  const fps = Number(project.settings?.fps) || 30;
  const frame = Math.round(time * fps) / fps;
  const at = Math.min(Math.abs(frame-time) <= 5.1e-10 ? frame + 5.1e-10 : time, seq.duration - 1e-7);
  const clips = seq.source_tracks[slot] || [];
  let lo = 0, hi = clips.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (clips[mid].start <= at) lo = mid + 1;
    else hi = mid;
  }
  const clip = clips[lo-1];
  return clip?.id && at < clip.end ? {clip, number:lo, slot} : null;
}

// Splits and trims keep their portion of the original motion. Match render's
// source-space zoom, before panel framing and the whole-edit transform.
export function shotMotion(picture, clip, time) {
  if (!picture?.motion || picture.motion === "still" || !(clip.end > clip.start)) return null;
  const {motion, amount=.12, from=0, to=1} = picture;
  const p = Math.max(0, Math.min(1, from + (to-from)*(time-clip.start)/(clip.end-clip.start)));
  const zoom = 1 + amount * (motion === "push_in" ? p : motion === "pull_out" ? 1-p : 1);
  const x = motion === "pan_right" ? p : motion === "pan_left" ? 1-p : .5;
  return {zoom, x};
}

// A transform on a cropped <video> can only move pixels inside that crop.
// Size the full source first so pans can reveal pixels outside the panel.
export function shotBox(width, height, ratio, contain, crop) {
  const fullWidth = (contain ? Math.min : Math.max)(width, height*ratio) * crop.zoom;
  const fullHeight = fullWidth / ratio;
  return {width:fullWidth, height:fullHeight, left:(width-fullWidth)*crop.x, top:(height-fullHeight)*crop.y};
}

export function initClipPicture(root, options) {
  if (!root) return null;
  const get = selector => root.querySelector(selector);
  const slot = get("[data-shot-slot]"), fields = [...root.querySelectorAll("[data-picture]")];
  const controls = get("fieldset"), status = get("[data-shot-status]");
  const compare = get("[data-shot-compare]"), reset = get("[data-shot-reset]");
  const copy = get("[data-shot-copy]"), paste = get("[data-shot-paste]");
  const stage = options.stage;
  const visible = () => !root.closest("[hidden]");
  let current, preview, gesture, before, saving, clipboard, selected, message, lastProject, lastView;
  const filters = new WeakMap(), boxes = new WeakMap();
  const resize = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(entries => {
    for (const {target} of entries) boxes.delete(target);
    if (entries.some(({target}) => target.querySelector("[data-shot-moving]"))) options.repaint();
  });
  for (const pane of stage.querySelectorAll(".preview-pane")) resize?.observe(pane);

  function measure(video, layout) {
    const pane = video.parentElement;
    const last = boxes.get(pane);
    if (last?.layout === layout && last.width && last.height) return last;
    const size = {layout, width:pane.clientWidth, height:pane.clientHeight,
      contain:getComputedStyle(video).objectFit === "contain"};
    boxes.set(pane, size);
    return size;
  }
  function paint(video, clip, time, {slot:lane, project, layout, crop, embedded}) {
    const style = video.style;
    const same = row => row && row.slot === lane && row.clip.id === clip?.id && row.project === project?.id;
    let picture = same(preview) ? preview.picture : clip?.picture;
    if (same(before)) picture = null;
    let filter = "";
    if (picture) {
      if (!filters.has(picture)) filters.set(picture, options.colorFilter(picture));
      filter = filters.get(picture);
    }
    if (style.filter !== filter) style.filter = filter;
    const motion = shotMotion(picture, clip, time);
    if (!motion) {
      if (video.hasAttribute("data-shot-moving")) {
        delete video.dataset.shotMoving;
        style.clipPath = "";
      }
      return;
    }
    const {zoom, x} = motion;
    if (!embedded) {
      const source = project.sources[lane];
      const ratio = source.width / source.height || video.videoWidth / video.videoHeight;
      const {width,height,contain} = measure(video, layout + ":" + style.objectFit);
      if (!width || !height || !Number.isFinite(ratio) || ratio <= 0) return;
      const box = shotBox(width, height, ratio, contain, crop);
      for (const [key,value] of Object.entries(box)) style[key] = value + "px";
      style.objectFit = "fill";
    }
    // Preserve Fit letterboxing while zooming inside the source rectangle.
    const extra = (zoom-1)*100, inset = extra/zoom;
    style.transformOrigin = "0 0";
    style.transform = `translate(${-extra*x}%, ${-extra/2}%) scale(${zoom})`;
    style.clipPath = `inset(${inset/2}% ${inset*(1-x)}% ${inset/2}% ${inset*x}%)`;
    if (!video.hasAttribute("data-shot-moving")) video.dataset.shotMoving = "";
  }

  function clearCompare() {
    if (!before) return;
    before = null;
    stage.removeAttribute("data-shot-before");
    compare.setAttribute("aria-pressed","false");
    compare.textContent = "Show before";
    options.repaint();
  }
  function showValue(input) {
    const output = input.nextElementSibling;
    if (output?.tagName === "OUTPUT") output.value = (Number(input.value)>0 && input.min === "-100" ? "+" : "") + input.value + "%";
  }
  function sync(time) {
    const s = options.snapshot();
    const {project,view} = s;
    if (project?.id !== lastProject || view !== lastView) {
      lastProject = project?.id;
      lastView = view;
      current = selected = clipboard = message = preview = null;
      slot.value = "A";
      clearCompare();
    }
    const seq = project?.editor_sequence;
    const issue = s.sourceMode ? "Switch to Edited video to adjust a clip." :
      !seq?.source_tracks || seq.error ? "Open an editable timeline to adjust individual shots." : "";
    const hasB = Boolean(project?.sources?.B);
    slot.querySelector('[value="B"]').disabled = !hasB;
    if (!hasB) slot.value = "A";
    if (s.selection?.key !== selected) {
      selected = s.selection?.key;
      if (s.selection?.slot && (s.selection.slot === "A" || hasB)) slot.value = s.selection.slot;
    }
    const shot = !issue && shotAt(project, slot.value, time ?? s.time);
    const changed = current?.clip.id !== shot?.clip?.id || current?.slot !== shot?.slot;
    if (changed || !visible() || (before && before.revision !== project?.revision)) {
      message = null;
      clearCompare();
      if (!saving && preview) { preview = null; options.repaint(); }
    }
    current = shot ? {...shot,project:project.id,view,revision:project.revision} : null;
    const locked = project?.manual?.track_locks?.[slot.value];
    slot.disabled = Boolean(issue || saving || !hasB);
    const active = Boolean(shot?.clip?.picture);
    const busy = Boolean(s.busy || saving);
    controls.disabled = Boolean(!shot || locked || busy || before);
    controls.hidden = !shot;
    compare.disabled = !active || busy;
    paste.disabled = !clipboard;
    reset.disabled = !active;
    copy.disabled = !active;
    get("[data-shot-label]").textContent = shot ? shot.slot + shot.number + " · " +
      options.format(shot.clip.start) + " – " + options.format(shot.clip.end) : "No clip";
    const note = issue || (!shot ? "Move the playhead onto a clip on this track." : locked ? "Track locked. Unlock it in Clip tools to make changes." :
      saving ? "Saving…" : before ? "Original shot preview. Your saved effects still export." :
      message || "Only this clip changes. Color is approximate in preview.");
    if (status.textContent !== note) status.textContent = note;
    if (preview || !shot) return;
    const values = pictureControls(shot.clip.picture);
    for (const input of fields) {
      const value = values[input.dataset.picture];
      input.value = typeof value === "number" ? Math.round(value*100) : value;
      showValue(input);
    }
    get("[data-shot-strength]").hidden = values.motion === "still";
  }
  // Never retarget a held slider when playback, a seek or an external edit
  // crosses a boundary. The gesture belongs to the row where it started.
  function startGesture(input) {
    gesture = current && {...current,input};
    options.pause();
  }
  function validGesture(input) {
    return !gesture || (gesture.input === input && current && gesture.clip.id === current.clip.id &&
      current.slot === gesture.slot && current.project === gesture.project &&
      current.view === gesture.view && current.revision === gesture.revision);
  }
  function draft(input) {
    if (!validGesture(input)) return;
    if (!current || before || saving || controls.disabled) return;
    const row = preview || current;
    const key = input.dataset.picture;
    const value = input.type === "range" ? Number(input.value)/100 : input.value;
    const picture = {...row.clip.picture, [key]:value};
    if (key === "motion" && value !== row.clip.picture?.motion) {
      delete picture.from; delete picture.to;
    }
    preview = {...row, picture};
    showValue(input);
    options.repaint();
  }
  async function commit(row, picture) {
    if (!row || saving || before || controls.disabled) return;
    const {project,view,sourceMode,busy} = options.snapshot();
    if (sourceMode || busy || project?.id !== row.project || row.view !== view || project.revision !== row.revision) {
      preview = null;
      message = "The edit changed. Check the current clip and try again.";
      sync(); options.repaint(); return;
    }
    const focus = root.ownerDocument?.activeElement;
    saving = row;
    sync();
    let saved;
    try { saved = await options.save(row,picture); }
    finally {
      if (saving === row) saving = null;
      preview = null;
      if (current?.clip.id === row.clip.id && current.project === row.project && current.view === row.view) {
        message = !saved ? "Could not save this change. Check the clip and try again." :
          Object.keys(picture).length ? "Saved to " + row.slot + row.number + "." : "Clip effects reset.";
      }
      sync(); options.repaint();
      // Disabling the fieldset during the save blurs keyboard-operated sliders.
      if (focus?.dataset?.picture && root.ownerDocument.activeElement === root.ownerDocument.body &&
          visible() && !controls.disabled && current?.clip.id === row.clip.id &&
          current.slot === row.slot && current.project === row.project && current.view === row.view) {
        focus.focus({preventScroll:true});
      }
    }
  }
  for (const input of fields) {
    input.addEventListener("pointerdown", () => startGesture(input));
    input.addEventListener("keydown", e => {
      if (/^(Arrow|Home|End|Page)/.test(e.key)) startGesture(input);
    });
    input.addEventListener("blur", () => { if (!preview) gesture = null; });
    input.addEventListener("input", () => draft(input));
    input.addEventListener("change", () => {
      const valid = validGesture(input);
      gesture = null;
      if (!valid) {
        preview = null;
        message = "Clip changed during adjustment. Try again.";
        sync(); options.repaint(); return;
      }
      if (!preview) draft(input);
      if (!preview) return;
      const key = input.dataset.picture;
      void commit(preview, {[key]:preview.picture[key]});
    });
    input.addEventListener("pointercancel", () => {
      gesture = null;
      if (!saving) { preview = null; sync(); options.repaint(); }
    });
  }
  slot.addEventListener("change", () => sync());
  compare.addEventListener("click", () => {
    options.pause();
    if (before) clearCompare();
    else if (current) {
      before = current;
      stage.setAttribute("data-shot-before", "Before · " + current.slot + current.number);
      compare.setAttribute("aria-pressed","true");
      compare.textContent = "Show edited";
      options.repaint();
    }
    sync();
  });
  copy.addEventListener("click", () => {
    if (!current?.clip.picture) return;
    clipboard = pictureControls(current.clip.picture);
    message = "Copied. Choose another clip and use Paste.";
    sync();
  });
  paste.addEventListener("click", () => { if (clipboard) void commit(current,clipboard); });
  reset.addEventListener("click", () => { void commit(current,{}); });
  function updateCursor(time) {
    if (!visible() && !before && !preview) return;
    if (current && current.clip.start <= time && time < current.clip.end && visible()) return;
    sync(time);
  }
  return {sync, paint, updateCursor, slot:() => visible() ? slot.value : null};
}
