// Navigation is local to the viewport. It must never create an edit, switch
// tracks, or move the selection just to inspect a different part of the cut.
const clamp = (value, max = 1) => Math.max(0, Math.min(max, value));
const valid = row => Number.isFinite(row?.start) && Number.isFinite(row?.end) && row.end > row.start;

export function focusRange(t) {
  const ids = new Set(t.selectedMediaIds());
  if (ids.size) {
    const manual = t.project.manual;
    let start = Infinity, end = -Infinity;
    for (const rows of [manual?.media_clips, manual?.text_clips]) {
      for (const row of rows || []) {
        if (!ids.delete(row.id)) continue;
        if (!valid(row)) return null;
        start = Math.min(start, row.start);
        end = Math.max(end, row.end);
      }
    }
    return ids.size ? null : {start, end};
  }
  if (t.captionSelection != null) {
    const row = t.captionItems()?.find(item => item.id === t.captionSelection);
    return valid(row) ? row : null;
  }
  if (valid(t.selection)) return t.selection;
  const time = t.playhead;
  const clips = t.targetClips();
  const clip = clips.find(row => row.start <= time && time < row.end)
    || clips.find(row => row.end === time);
  return valid(clip) ? clip : { start: time - 1, end: time + 1 };
}

export function initTimelineOverview(t, doc, pause) {
  const focus = doc.getElementById("timelineFocus");
  const label = doc.getElementById("timelineZoomLabel");
  const field = doc.getElementById("timelineTimecode");
  let saved = null, pending = null, bar, rail, thumb, needle, drag;
  const clear = () => {
    saved = pending = drag = null;
    if (focus && focus.getAttribute("aria-pressed") !== "false") {
      focus.setAttribute("aria-pressed", "false");
      focus.textContent = "Focus";
    }
  };
  const toggle = () => {
    if (!t.canNavigate() || drag || t.scrubbing || t.libraryDragActive) return false;
    const {duration, width} = t.geometry();
    if (saved) {
      t.zoom = saved.zoom;
      const left = saved.left;
      clear();
      pending = {left};
    } else {
      const range = focusRange(t);
      if (!valid(range)) return false;
      saved = {zoom: t.zoom, left: t.scroll.scrollLeft / width};
      t.zoom = Math.max(1, Math.min(16, duration / (1.2 * (range.end - range.start))));
      const center = (range.start + range.end) / (2 * duration);
      pending = {left: center - .5 / t.zoom};
      if (focus) {
        focus.setAttribute("aria-pressed", "true");
        focus.textContent = "Back";
      }
    }
    pause();
    t.zoomFocusPending = false;
    t.afterDraw = null;
    t.scheduleDraw();
    return true;
  };
  focus?.addEventListener("click", toggle);
  field?.addEventListener("focus", pause);
  const goToTime = () => {
    if (!t.canNavigate() || !field || field.disabled || drag || !field.getClientRects().length) return false;
    field.focus({preventScroll: true});
    field.select();
    return true;
  };

  function pan(fraction) {
    const {width, viewport} = t.geometry();
    t.scroll.scrollLeft = clamp(fraction * width, width - viewport);
    t.scheduleDraw();
  }
  function mount(body) {
    bar = doc.createElement("div");
    bar.className = "timeline-overview";
    const center = doc.createElement("button");
    center.type = "button";
    center.id = "timelineRecenter";
    center.textContent = "Center";
    center.title = "Center the view on the playhead";
    center.addEventListener("click", () => {
      const {duration} = t.geometry();
      pan(t.playhead / duration - .5 / t.zoom);
    });
    rail = doc.createElement("div");
    rail.id = "timelineOverviewRail";
    rail.tabIndex = 0;
    rail.setAttribute("role", "slider");
    rail.setAttribute("aria-label", "Visible timeline window");
    rail.setAttribute("aria-valuemin", "0");
    rail.setAttribute("aria-valuemax", "100");
    rail.title = "Drag the window or click to pan. The yellow line marks the playhead.";
    thumb = doc.createElement("span");
    needle = doc.createElement("i");
    rail.append(thumb, needle);
    bar.append(center, rail);
    body.append(bar);
    rail.addEventListener("keydown", event => {
      if (event.altKey || event.ctrlKey || event.metaKey || !t.canNavigate()) return;
      const {width} = t.geometry();
      const here = t.scroll.scrollLeft / width, step = (event.shiftKey ? 1 : .1) / t.zoom;
      const target = {Home: 0, End: 1, ArrowLeft: here - step, ArrowRight: here + step}[event.key];
      if (!Number.isFinite(target)) return;
      event.preventDefault();
      event.stopPropagation();
      pause();
      pan(target);
    });
    const move = event => {
      if (drag && drag.id === event.pointerId) pan((event.clientX - drag.x) / drag.width - drag.offset);
    };
    rail.addEventListener("pointerdown", event => {
      if (event.button !== 0 || !event.isPrimary || !t.canNavigate()) return;
      const rect = rail.getBoundingClientRect();
      if (!rect.width) return;
      const at = (event.clientX - rect.left) / rect.width;
      const offset = at - t.scroll.scrollLeft / t.geometry().width;
      drag = {id: event.pointerId, x: rect.left, width: rect.width,
        offset: offset >= 0 && offset <= 1 / t.zoom ? offset : .5 / t.zoom};
      rail.setPointerCapture(event.pointerId);
      pause();
      move(event);
    });
    rail.addEventListener("pointermove", move);
    rail.addEventListener("pointerup", move);
    rail.addEventListener("lostpointercapture", () => { drag = null; });
  }

  let previousZoom, previousLeft, previousTime, previousValue;
  function sync(duration, viewport) {
    const width = viewport * t.zoom;
    // The canvas is already sized but has not been painted yet. Apply zoom
    // and pan in one frame, even if a resize arrived while the frame waited.
    if (pending) {
      t.scroll.scrollLeft = clamp(pending.left * width, width - viewport);
      pending = null;
    }
    if (label && previousZoom !== t.zoom) label.textContent = Math.round(t.zoom * 100) + "%";
    const visible = t.zoom > 1 && !!t.project;
    if (!visible) {
      if (bar && !bar.hidden) bar.hidden = true;
      previousZoom = t.zoom;
      return;
    }
    if (!bar) {
      const body = t.scroll.closest(".timeline-body");
      if (!body) return;
      mount(body);
    }
    if (bar.hidden) bar.hidden = false;
    const left = clamp(t.scroll.scrollLeft / width, 1 - 1 / t.zoom);
    const time = clamp(t.playhead / duration);
    const value = Math.round(100 * left / (1 - 1 / t.zoom));
    if (previousZoom !== t.zoom) thumb.style.width = 100 / t.zoom + "%";
    if (previousLeft !== left) thumb.style.left = 100 * left + "%";
    if (previousTime !== time) needle.style.transform = "translateX(" + (time * 100) + "%)";
    if (previousValue !== value) rail.setAttribute("aria-valuenow", String(value));
    previousZoom = t.zoom; previousLeft = left; previousTime = time; previousValue = value;
  }
  return {toggle, goToTime, clear, sync,
    get applying() { return pending != null; },
    // Only sampled at project open/save. A visible overview occupies part
    // of the dock, but the enclosing dock must stay the same size.
    get railHeight() { return bar && !bar.hidden ? bar.offsetHeight : 0; },
  };
}
