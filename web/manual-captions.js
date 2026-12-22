// A draft belongs to one project and stays out of history, export and SRT
// until the editor accepts the single text_add operation.
export function manualCaptionWindow(time, duration, range = null) {
  if (!Number.isFinite(duration) || duration < .08 || !Number.isFinite(time)) return null;
  if (range) {
    const {start, end} = range;
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end > duration || end - start < .08 - 1e-9) return null;
    return {start, end};
  }
  // At the end of a paused edit, use the last three seconds instead of
  // creating an invisible caption beyond the end of the file.
  const start = Math.max(0, time > duration - .08 ? duration - 3 : time);
  return {start, end:Math.min(duration, start + 3)};
}

export function captionCommand(event) {
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.shiftKey || event.altKey) return null;
  if (event.key === "Escape") return "cancel";
  if (event.key !== "Enter") return null;
  return event.ctrlKey || event.metaKey ? "next" : "insert";
}

export function createManualCaptions(root, host) {
  const find = id => root.querySelector("#manualCaption" + id);
  const input = find("Input"), insert = find("Insert"), srt = find("Srt"), vtt = find("Vtt");
  const position = find("Position"), timing = find("Timing"), message = find("Message");
  const next = find("Next"), cancel = find("Cancel"), range = find("Range");
  const anchor = find("Anchor");
  let owner, cueTime, saving = false, downloading = false, preview = null;
  const dirty = () => owner === host.project()?.id && Boolean(input.value.trim());
  const note = text => { message.textContent = text; message.hidden = !text; };
  const playhead = () => manualCaptionWindow(host.time(), host.duration());
  const selected = () => {
    const selectedRange = host.range();
    return selectedRange && manualCaptionWindow(host.time(), host.duration(), selectedRange);
  };
  function reset() {
    input.value = "";
    cueTime = preview = null;
    note("");
  }
  function render() {
    const project = host.project();
    if (owner !== project?.id) {
      owner = project?.id;
      reset();
      position.value = "bottom";
    }
    const available = Boolean(project?.draft && host.duration() >= .08 && !project?.editor_sequence?.error);
    const pending = dirty();
    const current = selected();
    const blocked = saving || downloading || !available;
    input.disabled = !available;
    input.readOnly = saving;
    position.disabled = blocked;
    insert.disabled = blocked || !pending;
    next.disabled = insert.disabled || !cueTime || cueTime.end > host.duration() - .08;
    cancel.hidden = !input.value;
    cancel.disabled = saving;
    anchor.hidden = !input.value && !cueTime;
    anchor.disabled = blocked;
    range.hidden = !current;
    range.disabled = blocked;
    srt.disabled = blocked || !(project?.manual?.text_clips || []).some(row => row.kind === "caption" && row.enabled !== false);
    if (vtt) vtt.disabled = srt.disabled;
    timing.textContent = !available ? "Open a video in the editor to add captions."
      : cueTime ? host.clock(cueTime.start) + " – " + host.clock(cueTime.end)
      : "At playhead · up to 3 seconds";
    preview = pending && cueTime && cueTime.end <= host.duration()
      ? {id:"manual-caption-preview", kind:"caption", ...cueTime, text:input.value.trim(), position:position.value, style:"clean", scale:100}
      : null;
  }
  function changed() {
    render();
    host.refresh();
  }
  function focus() {
    render();
    if (input.disabled || saving) return false;
    host.pause();
    input.focus({preventScroll:true});
    input.scrollIntoView({block:"nearest", inline:"nearest"});
    return true;
  }
  function discard() {
    if (saving) return;
    reset();
    changed();
    host.returnFocus();
  }
  function useRange() {
    const active = selected();
    if (saving || !active) return;
    cueTime = active;
    host.seek(active.start);
    changed();
    focus();
  }
  async function submit(advance) {
    if (saving || downloading || owner !== host.project()?.id) return;
    const text = input.value.trim();
    if (!text) { note("Write a caption first."); return; }
    if (!cueTime || !manualCaptionWindow(cueTime.start, host.duration(), cueTime)) {
      note("The edit length changed. Choose Use playhead or use a selected range.");
      changed();
      return;
    }
    if (advance && cueTime.end > host.duration() - .08) {
      note("This is the last caption. Press Enter to insert it.");
      return;
    }
    const id = owner, view = host.view();
    const current = () => id === owner && id === host.project()?.id && view === host.view();
    const fromInput = input.ownerDocument?.activeElement === input;
    const cue = {kind:"caption", ...cueTime, text, position:position.value};
    saving = true;
    render();
    note("Adding caption…");
    try {
      const clip = await host.insert(cue, current);
      if (!current()) return;
      if (!clip) { note("Caption not added. Your text is here. Check the current edit and try again."); return; }
      reset();
      host.select(clip);
      // The paused preview needs to reach the first visible centisecond.
      // Keep saved timestamps and the next line's insertion point exact.
      host.seek(advance ? clip.end : Math.max(clip.start, Math.round(clip.start * 100) / 100));
      note(advance ? "Added. Ready for the next line." : "Added to the timeline. Select the caption to adjust it.");
    } catch (error) {
      if (current()) note(error.message || "Could not add the caption. Your text is here.");
    } finally {
      saving = false;
      changed();
      if (current() && !dirty()) {
        if (advance) focus();
        else if (fromInput && input.ownerDocument.activeElement === input) host.returnFocus();
      }
    }
  }
  async function download(format) {
    if (saving || downloading || srt.disabled) return;
    if (dirty()) { note("Insert or clear the line you are writing before saving the " + format + "."); return; }
    const id = owner, view = host.view();
    downloading = true;
    render();
    try {
      const ok = await host.flush();
      const project = host.project();
      if (!project || project.id !== id || view !== host.view()) return;
      if (!ok || dirty()) { note("Finish the current text change before saving the " + format + "."); return; }
      const sent = host.download(project.manual?.text_clips || [], project, format);
      note(sent ? format + " includes enabled manual and imported captions only." : "No enabled captions to download.");
    } catch (error) {
      if (id === owner) note(error.message || "Could not save the captions.");
    } finally {
      downloading = false;
      render();
    }
  }
  input.addEventListener("focus", () => { host.pause(); render(); });
  input.addEventListener("input", () => {
    if (!input.value) cueTime = null;
    else if (!cueTime) { host.pause(); cueTime = playhead(); }
    note("");
    changed();
  });
  input.addEventListener("keydown", event => {
    const command = captionCommand(event);
    if (!command) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.repeat) return;
    if (command === "cancel") discard();
    else void submit(command === "next");
  });
  position.addEventListener("change", changed);
  insert.addEventListener("click", () => void submit(false));
  next.addEventListener("click", () => void submit(true));
  cancel.addEventListener("click", discard);
  anchor.addEventListener("click", () => {
    if (!focus()) return;
    cueTime = playhead();
    note("");
    changed();
  });
  range.addEventListener("click", useRange);
  srt.addEventListener("click", () => download("SRT"));
  vtt?.addEventListener("click", () => download("VTT"));
  render();
  return {focus, render, dirty, get preview() { return owner === host.project()?.id ? preview : null; }};
}
