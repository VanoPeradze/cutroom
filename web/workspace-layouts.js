// Workspace layouts: preset and saved panel arrangements, like pro editors.
// Presentation only. The workbench and workspace controllers stay the owners of
// each panel; nothing here touches the project, playback or media.

export const LAYOUTS_KEY = "cutroom-workspace-layouts-v1";
export const DUAL_KEY = "cutroom-dual-viewer-v1";
export const MAX_SAVED = 6;

export const PRESETS = Object.freeze([
  Object.freeze({ id: "edit", name: "Edit", hint: "Shift+0", title: "Media pool, viewer, inspector and timeline at their default sizes.", layout: { pool: true, inspector: true, inspectorWidth: null, timelineHeight: null, dual: false } }),
  Object.freeze({ id: "viewer", name: "Viewer", title: "Hide side panels and keep the timeline short for a big picture.", layout: { pool: false, inspector: false, inspectorWidth: null, timelineHeight: 1, dual: false } }),
  Object.freeze({ id: "timeline", name: "Timeline", title: "A tall timeline with the media pool for cutting.", layout: { pool: true, inspector: false, inspectorWidth: null, timelineHeight: 100000, dual: false } }),
  Object.freeze({ id: "dual", name: "Source + Program", title: "Open a source and it plays beside the edited Program, like a dual viewer.", layout: { pool: true, inspector: true, inspectorWidth: null, timelineHeight: null, dual: true } }),
]);

const number = value => { const parsed = Number.parseFloat(value); return Number.isFinite(parsed) && parsed > 0 ? Math.round(parsed) : null; };

/** Keep only well-formed layouts from storage. */
export function cleanLayout(value) {
  if (!value || typeof value !== "object") return null;
  return {
    pool: value.pool !== false,
    inspector: value.inspector !== false,
    inspectorWidth: number(value.inspectorWidth),
    timelineHeight: number(value.timelineHeight),
    dual: value.dual === true,
  };
}

export function readSaved(storage) {
  try {
    const rows = JSON.parse(storage?.getItem(LAYOUTS_KEY) || "[]");
    if (!Array.isArray(rows)) return [];
    return rows.map(row => {
      const name = typeof row?.name === "string" ? row.name.trim().slice(0, 40) : "";
      const layout = cleanLayout(row?.layout);
      return name && layout ? { name, layout } : null;
    }).filter(Boolean).slice(0, MAX_SAVED);
  } catch { return []; }
}

/** Save under a name; the same name (any case) replaces the older layout. */
export function withSaved(rows, name, layout) {
  const clean = String(name || "").trim().slice(0, 40);
  if (!clean) return rows;
  const rest = rows.filter(row => row.name.toLowerCase() !== clean.toLowerCase());
  return [{ name: clean, layout: cleanLayout(layout) }, ...rest].slice(0, MAX_SAVED);
}

const SHORTCUTS = { Digit0: "edit", Digit1: "pool", Digit2: "inspector", Digit3: "timeline", Digit4: "dual" };

/** Shift+0…4 outside text fields and dialogs; other modifiers stay native. */
export function layoutShortcut(event) {
  if (!event || event.defaultPrevented || event.repeat || !event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return null;
  const action = SHORTCUTS[event.code];
  if (!action) return null;
  const target = event.target;
  if (target?.isContentEditable || target?.closest?.("input,textarea,select,[contenteditable],dialog,[data-editor-shortcuts=off] input")) return null;
  return action;
}

export function initWorkspaceLayouts({ document: doc = document, window: win = window } = {}) {
  const panel = doc.getElementById("advancedPanel");
  if (!panel?.workbenchController || !panel.workspaceController) return null;
  if (panel.layoutController) return panel.layoutController;
  const storage = win.localStorage;
  const workbench = panel.workbenchController, workspace = panel.workspaceController;
  let saved = readSaved(storage);
  let dual = false;
  try { dual = storage?.getItem(DUAL_KEY) === "on"; } catch {}
  const make = (tag, className = "", text = "") => { const node = doc.createElement(tag); if (className) node.className = className; if (text) node.textContent = text; return node; };

  const current = () => ({
    pool: !panel.classList.contains("media-pool-collapsed"),
    inspector: !panel.classList.contains("inspector-collapsed"),
    inspectorWidth: number(panel.style.getPropertyValue("--workspace-inspector-width")),
    timelineHeight: number(panel.style.getPropertyValue("--workspace-timeline-height")),
    dual,
  });

  const setDual = (value, persist = true) => {
    dual = Boolean(value);
    panel.classList.toggle("dual-viewer", dual);
    if (persist) try { storage?.setItem(DUAL_KEY, dual ? "on" : "off"); } catch {}
    render();
    win.dispatchEvent(new win.Event("resize"));
  };

  const apply = layout => {
    const next = cleanLayout(layout);
    if (!next) return false;
    workspace.setTimelineExpanded?.(false);
    workbench.setMediaPoolVisible(next.pool);
    workspace.setInspectorCollapsed(!next.inspector);
    workspace.setInspectorWidth(next.inspectorWidth ?? Number.NaN);
    workspace.setTimelineHeight(next.timelineHeight ?? Number.NaN);
    setDual(next.dual);
    return true;
  };

  const run = action => {
    if (action === "edit") return apply(PRESETS[0].layout);
    if (action === "pool") { workbench.setMediaPoolVisible(panel.classList.contains("media-pool-collapsed")); render(); return true; }
    if (action === "inspector") { workspace.setInspectorCollapsed(!panel.classList.contains("inspector-collapsed")); render(); return true; }
    if (action === "timeline") { const ok = workspace.setTimelineExpanded?.(!panel.classList.contains("timeline-expanded")); render(); return ok !== false; }
    if (action === "dual") { setDual(!dual); return true; }
    return false;
  };

  // Menu section, mounted in the Workspace menu when it exists.
  const section = make("section", "layout-menu");
  section.setAttribute("aria-label", "Layouts and panels");
  const presetTitle = make("h4", "layout-menu-title", "Layout");
  const presetList = make("div", "layout-menu-presets");
  for (const preset of PRESETS) {
    const button = make("button", "layout-menu-item"); button.type = "button";
    button.dataset.layoutPreset = preset.id; button.title = preset.title;
    button.append(make("span", "", preset.name));
    if (preset.hint) button.append(make("kbd", "", preset.hint));
    button.addEventListener("click", () => apply(preset.layout));
    presetList.append(button);
  }
  const savedList = make("div", "layout-menu-saved");
  const form = make("form", "layout-menu-save");
  const nameInput = make("input"); nameInput.type = "text"; nameInput.maxLength = 40;
  nameInput.placeholder = "Name this layout"; nameInput.setAttribute("aria-label", "Layout name");
  const saveButton = make("button", "layout-menu-save-button", "Save"); saveButton.type = "submit";
  saveButton.title = "Save the current panel sizes and visibility on this computer.";
  form.append(nameInput, saveButton);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const name = nameInput.value.trim() || `Layout ${saved.length + 1}`;
    saved = withSaved(saved, name, current());
    try { storage?.setItem(LAYOUTS_KEY, JSON.stringify(saved)); } catch {}
    nameInput.value = "";
    render();
  });
  const panelTitle = make("h4", "layout-menu-title", "Panels");
  const toggles = make("div", "layout-menu-toggles");
  const toggleRows = [
    ["pool", "Media pool", "Shift+1"],
    ["inspector", "Inspector", "Shift+2"],
    ["timeline", "Tall timeline", "Shift+3"],
    ["dual", "Source beside Program", "Shift+4"],
  ].map(([action, label, hint]) => {
    const button = make("button", "layout-menu-item layout-menu-toggle"); button.type = "button";
    button.dataset.layoutToggle = action;
    button.append(make("span", "", label), make("kbd", "", hint));
    button.addEventListener("click", () => run(action));
    toggles.append(button);
    return button;
  });
  section.append(presetTitle, presetList, savedList, form, panelTitle, toggles);

  function render() {
    const state = { pool: !panel.classList.contains("media-pool-collapsed"), inspector: !panel.classList.contains("inspector-collapsed"), timeline: panel.classList.contains("timeline-expanded"), dual };
    for (const button of toggleRows) button.setAttribute("aria-pressed", String(Boolean(state[button.dataset.layoutToggle])));
    savedList.replaceChildren();
    savedList.hidden = !saved.length;
    for (const row of saved) {
      const item = make("div", "layout-menu-saved-row");
      const open = make("button", "layout-menu-item", row.name); open.type = "button";
      open.dataset.layoutSaved = row.name; open.title = `Use the saved layout “${row.name}”.`;
      open.addEventListener("click", () => apply(row.layout));
      const remove = make("button", "layout-menu-remove", "×"); remove.type = "button";
      remove.setAttribute("aria-label", `Delete layout ${row.name}`); remove.title = "Delete this saved layout.";
      remove.addEventListener("click", event => {
        event.stopPropagation();
        saved = saved.filter(entry => entry !== row);
        try { storage?.setItem(LAYOUTS_KEY, JSON.stringify(saved)); } catch {}
        render();
      });
      item.append(open, remove);
      savedList.append(item);
    }
  }

  let mountObserver = null;
  const mount = () => {
    const target = doc.querySelector("#consoleMenu .console-menu-panel");
    if (!target) return false;
    if (section.parentNode !== target) target.prepend(section);
    render();
    return true;
  };
  if (!mount() && win.MutationObserver) {
    mountObserver = new win.MutationObserver(() => { if (mount()) { mountObserver.disconnect(); mountObserver = null; } });
    mountObserver.observe(doc.body, { childList: true, subtree: true });
  }

  const onKey = event => {
    if (panel.hidden || !doc.body.classList.contains("studio-open") || doc.querySelector("dialog[open]")) return;
    const action = layoutShortcut(event);
    if (!action) return;
    event.preventDefault();
    run(action);
  };
  doc.addEventListener("keydown", onKey);
  const classObserver = win.MutationObserver ? new win.MutationObserver(render) : null;
  classObserver?.observe(panel, { attributes: true, attributeFilter: ["class"] });
  setDual(dual, false);

  const controller = {
    element: section,
    apply, run, current, setDual,
    saved: () => saved.map(row => ({ ...row, layout: { ...row.layout } })),
    destroy() {
      doc.removeEventListener("keydown", onKey);
      mountObserver?.disconnect(); classObserver?.disconnect();
      section.remove(); panel.classList.remove("dual-viewer");
      delete panel.layoutController;
    },
  };
  panel.layoutController = controller;
  return controller;
}
