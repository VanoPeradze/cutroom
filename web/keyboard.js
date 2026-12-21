// Small, explicit editing keymaps, not a full emulation of another NLE.
// The caller owns workspace/busy-state checks and calls preventDefault only
// after it accepts an action. Nothing here changes media or document state.
export const KEYBOARD_PROFILES = Object.freeze([
  Object.freeze({ id: "cutroom", label: "CUTROOM", description: "Fast editing keys. D selects Cut out; click twice to remove the section." }),
  Object.freeze({ id: "resolve", label: "DaVinci Resolve", description: "Core editing keys: A selects, B blades, Ctrl/Cmd+B splits, N toggles snapping.", limitations: "An editing subset, not full Resolve emulation. J/K/L shuttles at 1×, 2× and 4×; reverse is silent. Alt/Option, browser shortcuts and function keys stay native." }),
  Object.freeze({ id: "premiere", label: "Adobe Premiere Pro", description: "Core editing keys: V selects, C razors, Q/W ripple-trim, S toggles snapping, apostrophe extracts a range.", limitations: "An editing subset, not full Premiere emulation. No clipboard editing. J/K/L shuttles at 1×, 2× and 4×; reverse is silent. Alt/Option, browser shortcuts and function keys stay native." }),
  Object.freeze({ id: "protools", label: "Pro Tools", description: "Commands Keyboard Focus: B separates, A/S trim, R/T zoom, L / ' navigate edits. F7/F8 select timeline tools.", limitations: "F7/F8 work only on the focused timeline canvas. Tab changes focus; no Tab to Transients, source A/B Slip/Shuffle modes, sample-accurate nudge or clipboard editing. Trims use CUTROOM's edit scope. Imported-media Slip is a separate toolbar tool." }),
  Object.freeze({ id: "finalcut", label: "Final Cut Pro", description: "Core timeline keys: A selects, B blades, R selects a range, N toggles snapping. Command shortcuts also accept Ctrl on Windows.", limitations: "An editing subset, not full Final Cut emulation. No skimming. J/K/L shuttles at 1×, 2× and 4×; reverse is silent. Alt/Option, browser shortcuts and function keys stay native." }),
]);

const ACTION_LABELS = {
  toggle_play: "Play / pause", stop: "Stop playback", review_cut: "Play around nearest cut", review_marker: "Open review markers at playhead", mark_in: "Mark selection in",
  mark_out: "Mark selection out", select_clip: "Mark clip at playhead", mark_selected_layers: "Mark selected layers as one timeline range",
  clear_selection: "Clear selection", split: "Split at playhead",
  delete_selection: "Remove selection from edit", restore_selection: "Review / restore original footage",
  undo: "Undo edit", redo: "Redo edit", frame_back: "Previous frame",
  frame_forward: "Next frame", previous_edit: "Previous edit point",
  write_caption: "Write a caption at the playhead",
  focus_view: "Focus selection or clip / return", go_time: "Go to timeline time",
  next_edit: "Next edit point", zoom_in: "Zoom timeline in",
  zoom_out: "Zoom timeline out", fit: "Fit timeline",
  tool_select: "Select tool", tool_range: "Range tool", tool_blade: "Blade tool",
  tool_remove_between: "Cut out tool (two clicks)", play_forward: "Play forward (again: 2×, 4×)", play_reverse: "Play backwards (again: 2×, 4×)",
  trim_start: "Trim clip start to playhead", trim_end: "Trim clip end to playhead",
  jump_start: "Go to timeline start", jump_end: "Go to timeline end", toggle_snapping: "Toggle timeline snapping",
};

const key = (action, code, keys, options = {}) => ({ action, code, keys, mod: false, shift: false, custom: false, ...options });
const REMOVE_SCOPE_NOTE = "Closes time in Together (A+B); source-only removal can leave a gap on that track.";
const TRIM_SCOPE_NOTE = "Selected media/text: trim or extend only that occurrence, without changing edit duration. With no layer selected, Together closes time; source-only trim leaves other tracks still. No source Slip/Shuffle modes.";
// Share only semantics that really agree. In Pro Tools Commands Keyboard Focus,
// K snaps a clip, I/O manage timeline selection and X cuts to the clipboard.
// Importing an NLE's common keys there would silently perform the wrong edits.
const COMMON = [
  key("toggle_play", "Space", "Space"),
  key("write_caption", "KeyC", "Shift+C", { shift:true, custom:true, note:"Enter inserts. Shift+Enter adds a line. Ctrl/Cmd+Enter inserts and advances." }),
  key("focus_view", "KeyF", "Shift+F", { shift: true, custom: true, note: "Zoom to a selection or the clip at the playhead. Press again to return." }),
  key("go_time", "KeyG", "G", { custom: true, note: "Enter a time or move by frames (+12f) or seconds (-2s)." }),
  key("review_cut", "KeyP", "Shift+P", { shift: true, custom: true, note: "Play up to one second either side, then return to the cut." }),
  key("clear_selection", "Escape", "Esc", { custom: true }),
  key("undo", "KeyZ", "Ctrl/Cmd+Z", { mod: true }),
  key("redo", "KeyZ", "Ctrl/Cmd+Shift+Z", { mod: true, shift: true }),
];
const NLE_NAVIGATION = [
  key("review_marker", "KeyM", "M", { custom: true, note: "Open timeline review markers; save the note deliberately." }),
  key("play_reverse", "KeyJ", "J", { custom: true, note: "Plays backwards (silent); press again for 2× and 4×." }),
  key("stop", "KeyK", "K"), key("play_forward", "KeyL", "L", { custom: true, note: "Plays forward; press again for 2× and 4×. K stops and returns to 1×." }),
  key("mark_in", "KeyI", "I"), key("mark_out", "KeyO", "O"),
  key("select_clip", "KeyX", "X"),
  key("frame_back", "ArrowLeft", "Left"), key("frame_forward", "ArrowRight", "Right"),
  key("previous_edit", "ArrowUp", "Up"), key("next_edit", "ArrowDown", "Down"),
  key("jump_start", "Home", "Home"), key("jump_end", "End", "End"),
];
const PLAIN_ZOOM = [
  key("zoom_in", "Equal", "= / +"), key("zoom_in", "Equal", "= / +", { shift: true }),
  key("zoom_out", "Minus", "−"),
];
const PROFILE_KEYS = {
  cutroom: [
    ...NLE_NAVIGATION, ...PLAIN_ZOOM,
    key("mark_selected_layers", "KeyX", "Shift+X", { shift:true, custom:true, note:"Selected imported media or saved text only. Keeps the playhead; gaps are included." }),
    key("split", "KeyS", "S"), key("delete_selection", "Delete", "Delete / Backspace"),
    key("delete_selection", "Backspace", "Delete / Backspace"), key("fit", "KeyF", "F"),
    key("redo", "KeyY", "Ctrl/Cmd+Y", { mod: true }),
    key("restore_selection", "KeyR", "Shift+R", { shift: true }),
    key("tool_select", "KeyV", "V"), key("tool_range", "KeyR", "R"),
    key("tool_blade", "KeyB", "B"), key("tool_remove_between", "KeyD", "D"),
    key("trim_start", "KeyQ", "Q", { note: TRIM_SCOPE_NOTE }), key("trim_end", "KeyW", "W", { note: TRIM_SCOPE_NOTE }),
    key("toggle_snapping", "KeyN", "N"),
  ],
  resolve: [
    ...NLE_NAVIGATION, ...PLAIN_ZOOM.map((binding) => ({ ...binding, custom: true, note: "Unmodified CUTROOM zoom keys; browser Ctrl/Cmd zoom stays native." })),
    key("tool_select", "KeyA", "A"), key("tool_blade", "KeyB", "B"),
    key("split", "KeyB", "Ctrl/Cmd+B", { mod: true }),
    key("delete_selection", "Delete", "Delete", { custom: true, note: REMOVE_SCOPE_NOTE }),
    key("delete_selection", "Delete", "Shift+Delete", { shift: true }),
    key("delete_selection", "Backspace", "Shift+Backspace", { shift: true }),
    key("fit", "KeyZ", "Shift+Z", { shift: true }),
    key("toggle_snapping", "KeyN", "N"),
  ],
  premiere: [
    ...NLE_NAVIGATION, ...PLAIN_ZOOM,
    key("tool_select", "KeyV", "V"), key("tool_blade", "KeyC", "C"),
    key("split", "KeyK", "Ctrl/Cmd+K", { mod: true }),
    key("delete_selection", "Delete", "Shift+Delete", { shift: true, note: REMOVE_SCOPE_NOTE }),
    key("delete_selection", "Quote", "'", { note: `Extract the selected range. ${REMOVE_SCOPE_NOTE}` }),
    key("clear_selection", "KeyX", "Ctrl+Shift+X", { mod: true, modifier: "ctrl", shift: true }),
    key("fit", "Backslash", "\\"),
    key("trim_start", "KeyQ", "Q", { note: TRIM_SCOPE_NOTE }), key("trim_end", "KeyW", "W", { note: TRIM_SCOPE_NOTE }),
    key("toggle_snapping", "KeyS", "S"),
  ],
  protools: [
    key("split", "KeyB", "B"),
    key("trim_start", "KeyA", "A", { custom: true, note: TRIM_SCOPE_NOTE }), key("trim_end", "KeyS", "S", { custom: true, note: TRIM_SCOPE_NOTE }),
    key("tool_range", "F7", "F7", { custom: true, canvasOnly: true, note: "Focused timeline only: Selector maps to CUTROOM's Range tool." }),
    key("tool_select", "F8", "F8", { custom: true, canvasOnly: true, note: "Focused timeline only: Grabber maps to CUTROOM's Select / Move tool." }),
    key("zoom_out", "KeyR", "R"), key("zoom_in", "KeyT", "T"),
    key("previous_edit", "KeyL", "L"), key("next_edit", "Quote", "'"),
    key("undo", "KeyZ", "Z"), key("redo", "KeyZ", "Shift+Z", { shift: true }),
    key("frame_back", "Comma", ",", { custom: true, note: "Moves one video frame, not an audio sample or Pro Tools nudge interval." }), key("frame_forward", "Period", ".", { custom: true, note: "Moves one video frame, not an audio sample or Pro Tools nudge interval." }),
    key("jump_start", "Enter", "Enter / Return"),
    key("jump_end", "Enter", "Ctrl+Enter", { mod: true, modifier: "ctrl" }),
    key("delete_selection", "Delete", "Delete / Backspace", { custom: true, note: REMOVE_SCOPE_NOTE }),
    key("delete_selection", "Backspace", "Delete / Backspace", { custom: true, note: REMOVE_SCOPE_NOTE }),
  ],
  finalcut: [
    ...NLE_NAVIGATION,
    key("tool_select", "KeyA", "A"), key("tool_blade", "KeyB", "B"), key("tool_range", "KeyR", "R"),
    key("split", "KeyB", "Ctrl/Cmd+B", { mod: true }),
    key("delete_selection", "Backspace", "Delete (Mac) / Backspace"),
    key("delete_selection", "Delete", "Forward Delete", { custom: true, note: `Additional CUTROOM removal key. ${REMOVE_SCOPE_NOTE}` }),
    key("previous_edit", "Semicolon", ";"), key("next_edit", "Quote", "'"),
    key("fit", "KeyZ", "Shift+Z", { shift: true }),
    key("toggle_snapping", "KeyN", "N"),
  ],
};
const REPEATABLE = new Set(["frame_back", "frame_forward", "previous_edit", "next_edit", "zoom_in", "zoom_out"]);
const KEY_CODES = {
  " ": "Space", Spacebar: "Space", Escape: "Escape", Esc: "Escape", Delete: "Delete", Del: "Delete",
  Backspace: "Backspace", ArrowLeft: "ArrowLeft", Left: "ArrowLeft", ArrowRight: "ArrowRight", Right: "ArrowRight",
  ArrowUp: "ArrowUp", Up: "ArrowUp", ArrowDown: "ArrowDown", Down: "ArrowDown",
  Home: "Home", End: "End", Enter: "Enter", Return: "Enter", F7: "F7", F8: "F8",
  "'": "Quote", "\"": "Quote", ";": "Semicolon", ":": "Semicolon", ",": "Comma", "<": "Comma", ".": "Period", ">": "Period",
  "=": "Equal", "+": "Equal", "-": "Minus", "_": "Minus", "\\": "Backslash", "|": "Backslash",
};
const PROTECTED_SELECTOR = [
  "input", "textarea", "select", "button", "a[href]", "summary", "dialog", "[role='dialog']",
  "[aria-modal='true']", "[role='textbox']", "[role='combobox']", "[role='listbox']", "[role='option']",
  "[role='slider']:not(canvas[data-editor-shortcuts='on'])", "[role='spinbutton']", "[role='button']", "[role='tab']", "[role='menuitem']",
  "[role='checkbox']", "[role='radio']", "[role='switch']", "[role='menu']", "[role='tree']", "[role='treeitem']",
  "video[controls]", "audio[controls]",
  "[contenteditable]:not([contenteditable='false'])", "[data-editor-shortcuts='off']",
].join(",");
const TRANSPORT_BUTTON_SELECTOR = "button,[role='button'],[role='tab'],[role='checkbox'],[role='radio'],[role='switch']";
const TRANSPORT_SCOPE_SELECTOR = ".studio-timeline-dock,.studio-header,.advanced-tabs,.preview-controls,.preview-stage,[data-editor-transport='on']";
const TRANSPORT_PROTECTED_SELECTOR = [
  "input", "textarea", "select", "a[href]", "summary", "dialog", "[role='dialog']", "[aria-modal='true']",
  "[role='textbox']", "[role='combobox']", "[role='listbox']", "[role='option']", "[role='menu']", "[role='menuitem']",
  "[role='slider']:not(canvas[data-editor-shortcuts='on'])", "[role='spinbutton']", "[role='tree']", "[role='treeitem']",
  "[popover]", "video[controls]", "audio[controls]", "[contenteditable]:not([contenteditable='false'])", "[data-editor-shortcuts='off']",
].join(",");

function profileId(profile) {
  return KEYBOARD_PROFILES.some((item) => item.id === profile) ? profile : "cutroom";
}

function bindings(profile) {
  const id = profileId(profile);
  return [...COMMON, ...PROFILE_KEYS[id]];
}

function protectsKeyboard(node) {
  const element = node?.nodeType === 3 ? node.parentElement : node;
  return !!(element?.isContentEditable || element?.closest?.(PROTECTED_SELECTOR));
}

function eventCode(event) {
  const value = event.key || "";
  // Honor a user's Latin layout (e.g. AZERTY); use the physical key when the
  // active layout emits Hebrew/other non-Latin text. IME events are excluded.
  if (/^[a-z]$/i.test(value)) return `Key${value.toUpperCase()}`;
  if (Object.hasOwn(KEY_CODES, value)) return KEY_CODES[value];
  return event.code || "";
}

/** Space is transport in editor chrome, not a second click on its last button.
 * Other keys retain native button behavior; text controls and popups opt out.
 * The caller handles hold/release so repeated Space never activates a button.
 */
export function isEditorTransportSpace(event, { keyup = false } = {}) {
  if (!event || eventCode(event) !== "Space" || event.isComposing || event.keyCode === 229) return false;
  if (!keyup && (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.getModifierState?.("AltGraph"))) return false;
  const path = typeof event.composedPath === "function" ? event.composedPath() : [];
  for (const raw of [event.target, event.target?.ownerDocument?.activeElement, ...path]) {
    const node = raw?.nodeType === 3 ? raw.parentElement : raw;
    if (node?.isContentEditable || node?.closest?.(TRANSPORT_PROTECTED_SELECTOR)) return false;
    if (protectsKeyboard(node)) {
      const button = node?.closest?.(TRANSPORT_BUTTON_SELECTOR);
      if (!button?.closest?.(TRANSPORT_SCOPE_SELECTOR)) return false;
    }
  }
  return true;
}

/** Resolve a keydown without intercepting form controls, dialogs or browser keys. */
export function resolveEditorShortcut(event, profile = "cutroom") {
  if (!event || event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.altKey) return null;
  if (["Dead", "Process", "Unidentified"].includes(event.key)) return null;
  if (event.ctrlKey && event.metaKey) return null;
  if (event.getModifierState?.("AltGraph")) return null;
  if (isEditorTransportSpace(event)) return event.repeat ? null : "toggle_play";
  const path = typeof event.composedPath === "function" ? event.composedPath() : [];
  if ([event.target, event.target?.ownerDocument?.activeElement, ...path].some(protectsKeyboard)) return null;
  const code = eventCode(event);
  const mod = !!(event.ctrlKey || event.metaKey);
  const shift = !!event.shiftKey;
  const binding = bindings(profile).find((item) => item.code === code && item.mod === mod && item.shift === shift
    && (!item.modifier || (item.modifier === "ctrl" ? !!event.ctrlKey : !!event.metaKey)));
  if (!binding || (event.repeat && !REPEATABLE.has(binding.action))) return null;
  if (binding.canvasOnly && !(event.target?.tagName === "CANVAS" && event.target?.dataset?.editorShortcuts === "on")) return null;
  return binding.action;
}

/** Readable rows; each binding identifies its own CUTROOM adaptation and scope. */
export function shortcutRows(profile = "cutroom") {
  const id = profileId(profile);
  return Object.keys(ACTION_LABELS).map((action) => {
    const matches = bindings(id).filter((item) => item.action === action);
    const entries = [...new Map(matches.map((item) => [item.keys, {
      keys: item.keys, custom: id !== "cutroom" && item.custom, note: item.note || "",
    }])).values()];
    return { action, label: ACTION_LABELS[action], keys: entries.map((item) => item.keys).join(" or ") || "Not assigned",
      custom: entries.some((item) => item.custom), bound: matches.length > 0, bindings: entries };
  });
}
