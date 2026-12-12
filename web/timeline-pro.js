// Pro timeline controls: Roll and Slide in the toolbar, and track height.
// Presentation only. Roll and Slide press the existing inspector commands, so
// their readiness, undo and save rules stay with their owners.

export const TRACK_HEIGHT_KEY = "cutroom-track-height-v1";
export const TRACK_HEIGHTS = Object.freeze([
  Object.freeze({ id: "small", label: "S", name: "Small", scale: 0.7 }),
  Object.freeze({ id: "medium", label: "M", name: "Medium", scale: 1 }),
  Object.freeze({ id: "large", label: "L", name: "Large", scale: 1.5 }),
]);

export function trackHeight(id) {
  return TRACK_HEIGHTS.find(row => row.id === id) || TRACK_HEIGHTS[1];
}

const COMMANDS = [
  { id: "roll", label: "Roll", target: "[data-roll-cut] [data-roll=playhead]", status: "[data-roll-cut] [data-roll-status]",
    title: "Roll: move the cut between the selected clip and its neighbor to the playhead. One clip gets longer, the other shorter; edit length stays the same." },
  { id: "slide", label: "Slide", target: "[data-slide-cut] [data-slide=playhead]", status: "[data-slide-cut] [data-slide-status]",
    title: "Slide: move the selected clip so it starts at the playhead. Its neighbors adjust; the rest of the edit stays put." },
];

/** Disabled reason for a proxied command: the owner's status text, else a hint. */
export function commandTitle(command, target, status) {
  if (!target) return `${command.label} is not available in this editor.`;
  if (!target.disabled) return command.title;
  const text = status?.textContent?.trim();
  return text || `${command.label}: select an imported clip on a saved track with a touching neighbor.`;
}

export function initTimelinePro({ document: doc = document, window: win = window, getTimeline = () => null } = {}) {
  const tools = doc.querySelector("#studioTimelineDock .timeline-tools");
  if (!tools) return null;
  if (tools.querySelector("[data-timeline-command]")) return null;
  const make = (tag, className = "", text = "") => { const node = doc.createElement(tag); if (className) node.className = className; if (text) node.textContent = text; return node; };

  const group = make("div", "timeline-pro-tools");
  group.setAttribute("role", "group"); group.setAttribute("aria-label", "Trim at playhead");
  const buttons = COMMANDS.map(command => {
    const button = make("button", "timeline-pro-command", command.label); button.type = "button";
    button.dataset.timelineCommand = command.id;
    button.addEventListener("click", () => {
      const target = doc.querySelector(command.target);
      if (target && !target.disabled) target.click();
      sync();
    });
    group.append(button);
    return { command, button };
  });

  const heights = make("div", "timeline-track-height");
  heights.setAttribute("role", "group"); heights.setAttribute("aria-label", "Track height");
  heights.title = "Track height for music, overlay and text tracks.";
  let current = "medium";
  try { current = trackHeight(win.localStorage.getItem(TRACK_HEIGHT_KEY)).id; } catch {}
  const heightButtons = TRACK_HEIGHTS.map(row => {
    const button = make("button", "", row.label); button.type = "button";
    button.dataset.trackHeight = row.id; button.setAttribute("aria-label", `${row.name} tracks`); button.title = `${row.name} track height`;
    button.addEventListener("click", () => setHeight(row.id));
    heights.append(button);
    return button;
  });
  // Roll and Slide sit with the other tools; track height in the empty corner
  // above the track headers, once the timeline has built that column.
  tools.append(...group.childNodes);
  const mountHeights = (tries = 0) => {
    const column = doc.querySelector("#studioTimelineDock .timeline-track-headers");
    if (column) { if (heights.parentNode !== column) column.append(heights); return; }
    if (tries < 40) win.setTimeout(() => mountHeights(tries + 1), 250);
  };
  mountHeights();

  function setHeight(id, persist = true) {
    current = trackHeight(id).id;
    for (const button of heightButtons) button.setAttribute("aria-pressed", String(button.dataset.trackHeight === current));
    if (persist) try { win.localStorage.setItem(TRACK_HEIGHT_KEY, current); } catch {}
    getTimeline()?.setTrackScale?.(trackHeight(current).scale);
  }

  function sync() {
    for (const { command, button } of buttons) {
      const target = doc.querySelector(command.target);
      button.disabled = !target || target.disabled;
      button.title = commandTitle(command, target, doc.querySelector(command.status));
    }
  }

  // The inspector commands change readiness on selection, playhead and saves.
  const observer = win.MutationObserver ? new win.MutationObserver(sync) : null;
  const watch = () => {
    for (const command of COMMANDS) {
      const target = doc.querySelector(command.target), status = doc.querySelector(command.status);
      if (target) observer?.observe(target, { attributes: true, attributeFilter: ["disabled"] });
      if (status) observer?.observe(status, { childList: true, characterData: true, subtree: true });
    }
  };
  watch();
  sync();
  setHeight(current, false);

  return {
    element: group,
    setHeight,
    height: () => current,
    /** Call after the timeline or media inspector is rebuilt. */
    refresh() { mountHeights(); watch(); sync(); getTimeline()?.setTrackScale?.(trackHeight(current).scale); },
    destroy() { observer?.disconnect(); buttons.forEach(({ button }) => button.remove()); heights.remove(); },
  };
}
