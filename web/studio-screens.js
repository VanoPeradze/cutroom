// Studio screens: presents existing editor controls in the approved concept
// layout. Every generated control proxies an original control (same handler,
// same saved setting), so the editor keeps one source of truth. Display only.
(() => {
  "use strict";
  const doc = document;
  const $ = (selector, root = doc) => root.querySelector(selector);
  const $$ = (selector, root = doc) => [...root.querySelectorAll(selector)];
  const make = (tag, className = "", text = "") => {
    const element = doc.createElement(tag);
    if (className) element.className = className;
    if (text) element.textContent = text;
    return element;
  };
  const fire = (element, type) => element.dispatchEvent(new Event(type, { bubbles: true }));
  const syncers = new Set();
  setInterval(() => { if (!doc.hidden) syncers.forEach((sync) => sync()); }, 600);
  const observe = (target, callback, options = { attributes: true, childList: true, subtree: true, characterData: true }) => {
    if (!target) return;
    let queued = false;
    new MutationObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; callback(); });
    }).observe(target, options);
  };

  function radioKeydown(event, buttons) {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step && !["Home", "End"].includes(event.key)) return;
    const enabled = buttons.filter((button) => !button.disabled);
    const index = enabled.indexOf(event.target.closest('[role="radio"]'));
    if (index < 0 || !enabled.length) return;
    event.preventDefault();
    const rtl = doc.documentElement.dir === "rtl" && ["ArrowLeft", "ArrowRight"].includes(event.key) ? -1 : 1;
    const nextIndex = event.key === "Home" ? 0 : event.key === "End" ? enabled.length - 1
      : (index + step * rtl + enabled.length) % enabled.length;
    enabled[nextIndex].click();
    enabled[nextIndex].focus();
  }

  // A select shown as a row of buttons. The select stays in the DOM (hidden)
  // and remains the control that saves the setting.
  function segmented(select, labels = {}) {
    if (!select || select.dataset.segmented) return null;
    select.dataset.segmented = "true";
    const group = make("div", "studio-segmented");
    group.setAttribute("role", "radiogroup");
    const label = select.closest("label")?.querySelector("span")?.textContent || select.getAttribute("aria-label") || "";
    if (label) group.setAttribute("aria-label", label);
    const buttons = [...select.options].map((option) => {
      const button = make("button", "", labels[option.value] || option.textContent.replace(/\s+·.*$/, "").trim());
      button.type = "button";
      button.setAttribute("role", "radio");
      button.dataset.value = option.value;
      button.addEventListener("click", () => {
        if (select.disabled || select.value === option.value) return;
        select.value = option.value;
        fire(select, "input");
        fire(select, "change");
        sync();
      });
      group.append(button);
      return button;
    });
    const sync = () => {
      for (const button of buttons) {
        const checked = button.dataset.value === select.value;
        button.setAttribute("aria-checked", String(checked));
        button.tabIndex = checked ? 0 : -1;
        button.disabled = select.disabled;
      }
    };
    group.addEventListener("keydown", (event) => radioKeydown(event, buttons));
    select.classList.add("studio-segmented-source");
    select.after(group);
    select.addEventListener("change", sync);
    observe(select, sync, { attributes: true, childList: true });
    syncers.add(sync);
    sync();
    return group;
  }

  // A range input with a live value readout.
  function rangeValue(input, format) {
    if (!input || input.dataset.rangeValue) return;
    input.dataset.rangeValue = "true";
    const out = make("output", "studio-range-value");
    out.setAttribute("aria-hidden", "true");
    const update = () => { out.textContent = format(Number(input.value), input); };
    input.after(out);
    input.addEventListener("input", update);
    input.addEventListener("change", update);
    observe(input, update, { attributes: true });
    setInterval(update, 1000);
    update();
  }

  // ---------- Output ----------
  function initOutput() {
    const shelf = $("#studioShelfOutput"), aspect = $("#aspectSelect"), panel = $("#studioPanelSettings");
    if (!shelf || !aspect || !panel || shelf.dataset.studioScreens) return;
    shelf.dataset.studioScreens = "true";
    $("h3", shelf).textContent = "Output presets";
    const presets = make("div", "output-presets");
    presets.setAttribute("role", "radiogroup");
    presets.setAttribute("aria-label", "Video shape");
    const names = { "16:9": ["Landscape", "16:9"], "9:16": ["Vertical", "9:16"], "1:1": ["Square", "1:1"], "4:5": ["Portrait", "4:5"], source: ["Source", "Same as project"] };
    const order = ["16:9", "9:16", "1:1", "4:5", "source"];
    const options = [...aspect.options].sort((a, b) => order.indexOf(a.value) - order.indexOf(b.value));
    const tiles = options.map((option) => {
      const value = option.value || option.textContent;
      const [title, detail] = names[value] || [option.textContent, ""];
      const tile = make("button", "output-preset");
      tile.type = "button";
      tile.setAttribute("role", "radio");
      tile.dataset.aspect = value;
      tile.append(make("span", "output-preset-shape"), make("b", "", title), make("small", "", detail));
      tile.addEventListener("click", () => {
        if (aspect.disabled || aspect.value === value) return;
        aspect.value = value; fire(aspect, "input"); fire(aspect, "change"); sync();
      });
      presets.append(tile);
      return tile;
    });
    const sync = () => tiles.forEach((tile) => {
      const checked = tile.dataset.aspect === aspect.value;
      tile.setAttribute("aria-checked", String(checked));
      tile.tabIndex = checked ? 0 : -1;
      tile.disabled = aspect.disabled;
    });
    presets.addEventListener("keydown", (event) => radioKeydown(event, tiles));
    aspect.addEventListener("change", sync);
    observe(aspect, sync, { attributes: true });
    syncers.add(sync);
    sync();
    $(".shelf-help", shelf)?.remove();
    shelf.append(presets);

    segmented($("#resolutionSelect"), { 1440: "1440p", 2160: "2160p" });
    // The "Frame rate" label names the unit; equal labels keep all five readable.
    segmented($("#fpsSelect"), { 24: "24", 25: "25", 30: "30", 50: "50", 60: "60" });
    segmented($("#qualitySelect"), { quality: "High" });

    // Summary and the main Export action at the end of the tools.
    const summary = make("div", "output-review-summary");
    summary.setAttribute("aria-label", "Current output");
    const size = make("div"), length = make("div");
    size.append(make("small", "", "Output pixels / frame rate"), make("b"));
    length.append(make("small", "", "Timeline duration"), make("b"));
    summary.append(size, length);
    const exportButton = make("button", "button render export-video", "Export video");
    exportButton.type = "button";
    const render = $("#renderButton");
    exportButton.addEventListener("click", () => render?.click());
    const note = make("p", "export-local-note", "Rendered locally on this computer");
    const anchor = $(".output-format-section", panel);
    anchor?.before(summary);
    const tail = make("div", "export-tail");
    tail.append(exportButton, note);
    panel.append(tail);
    const updateSummary = () => {
      const output = $("#advancedPanel")?.outputReviewSnapshot?.();
      $("b", size).textContent = output ? `${output.size} · ${output.fps} FPS` : "Output unavailable";
      $("b", length).textContent = output?.length || "No editable timeline";
      exportButton.disabled = Boolean(render?.disabled);
    };
    ["#resolutionSelect", "#fpsSelect", "#aspectSelect"].forEach((id) => $(id)?.addEventListener("change", updateSummary));
    observe(render, updateSummary, { attributes: true });
    syncers.add(updateSummary);
    updateSummary();
  }

  // ---------- Media library ----------
  function initMedia() {
    const shelf = $("#studioShelfMedia");
    if (!shelf || shelf.dataset.studioScreens) return;
    shelf.dataset.studioScreens = "true";
    const heading = $(".shelf-heading", shelf);
    if (heading) {
      $("h3", heading).textContent = "Media pool";
      const add = make("button", "shelf-add", "Import");
      add.type = "button";
      add.setAttribute("aria-label", "Import media");
      add.addEventListener("click", () => ($(".media-import", shelf) || $(".media-import"))?.click());
      heading.append(add);
    }
    const tools = make("div", "library-tools");
    const search = make("input", "library-search");
    search.type = "search";
    search.placeholder = "Search media...";
    search.setAttribute("aria-label", "Search media");
    const tabs = make("div", "library-filter");
    tabs.setAttribute("role", "group");
    tabs.setAttribute("aria-label", "Filter media by type");
    let kind = "all";
    const filters = [["all", "All"], ["video", "Video"], ["audio", "Audio"], ["image", "Images"]].map(([value, text]) => {
      const tab = make("button", "", text);
      tab.type = "button";
      tab.addEventListener("click", () => { kind = value; apply(); });
      tab.dataset.value = value;
      tabs.append(tab);
      return tab;
    });
    const usageLabel = make("label", "library-usage-label", "Imported usage");
    const usage = make("select", "library-usage-filter");
    usage.dataset.libraryUsage = ""; usage.setAttribute("aria-label", "Filter imported media by timeline usage");
    for (const [value, text] of [["all", "All imported"], ["used", "With timeline clips"], ["unused", "No timeline clips"]]) {
      const option = make("option", "", text); option.value = value; usage.append(option);
    }
    usage.value = "all"; usageLabel.append(usage);
    const views = make("div", "library-view");
    views.setAttribute("role", "group");
    views.setAttribute("aria-label", "Media library view");
    let view = "list";
    try { if (localStorage.getItem("cutroom-library-view-v1") === "grid") view = "grid"; } catch {}
    const viewButtons = ["list", "grid"].map(value => {
      const button = make("button", "", value === "list" ? "List" : "Grid");
      button.type = "button";
      button.dataset.view = value;
      button.addEventListener("click", () => {
        view = value; applyView();
        try { localStorage.setItem("cutroom-library-view-v1", view); } catch {}
      });
      views.append(button);
      return button;
    });
    const applyView = () => {
      shelf.dataset.libraryView = view;
      viewButtons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.view === view)));
    };
    applyView();
    const count = make("p", "library-result-count");
    count.setAttribute("role", "status");
    count.setAttribute("aria-live", "polite");
    count.setAttribute("aria-atomic", "true");
    const empty = make("div", "library-no-results");
    empty.hidden = true;
    const emptyCopy = make("p", "", "No matching media. Try another search or show all files.");
    const reset = make("button", "", "Show all media");
    reset.type = "button";
    reset.addEventListener("click", () => {
      search.value = "";
      kind = "all"; usage.value = "all";
      apply();
      search.focus();
    });
    empty.append(emptyCopy, reset);
    tools.append(search, tabs, usageLabel, views, count, empty);
    heading?.after(tools);
    // Keep source recordings distinct from optional overlays, music and images.
    // Group labels are display-only; the original lists and handlers remain.
    const groups = [[".source-library", "Source footage", ".source-library-card"],
      [".media-library", "Imported assets", ".media-asset"]].map(([selector, label, itemSelector]) => {
      const list = $(selector, shelf);
      if (!list) return null;
      const title = make("h4", "library-group-heading");
      title.append(make("span", "", label));
      const total = make("b");
      total.setAttribute("aria-label", "Visible files");
      title.append(total);
      list.before(title);
      return {list, title, total, itemSelector};
    }).filter(Boolean);
    const apply = () => {
      const query = search.value.trim().toLowerCase();
      filters.forEach((tab) => tab.setAttribute("aria-pressed", String(tab.dataset.value === kind)));
      const items = $$(".source-library-card, .media-asset", shelf);
      let shown = 0;
      for (const item of items) {
        const matchesKind = kind === "all" || item.dataset.kind === kind;
        const imported = item.classList.contains("media-asset");
        const searchable = imported ? item.dataset.librarySearch || "" : item.textContent;
        const matchesText = !query || searchable.toLowerCase().includes(query);
        const rawCount = item.dataset.mediaUsageCount;
        const validUsage = item.dataset.mediaUsageValid === "true" && /^(0|[1-9][0-9]*)$/.test(rawCount || "") && Number.isSafeInteger(Number(rawCount));
        const matchesUsage = !imported || usage.value === "all" || validUsage && (usage.value === "used" ? Number(rawCount) > 0 : Number(rawCount) === 0);
        item.hidden = !(matchesKind && matchesText && matchesUsage);
        if (!item.hidden) shown += 1;
      }
      const imported = items.filter(item => item.classList.contains("media-asset"));
      const sources = items.length - imported.length;
      const unknown = imported.filter(item => item.dataset.mediaUsageValid !== "true" || !/^(0|[1-9][0-9]*)$/.test(item.dataset.mediaUsageCount || "") || !Number.isSafeInteger(Number(item.dataset.mediaUsageCount))).length;
      let message = !imported.length ? `No imported assets${sources ? ` · ${sources} source recording${sources === 1 ? "" : "s"}` : ""}`
        : query || kind !== "all" || usage.value !== "all" ? `${shown} of ${items.length} items` : `${items.length} ${items.length === 1 ? "item" : "items"}`;
      if (usage.value !== "all") message += ". Usage filters imported assets only; source footage is unchanged.";
      if (unknown) message += ` ${unknown} imported asset${unknown === 1 ? " has" : "s have"} unavailable usage; shown only in All imported.`;
      const emptyMessage = items.length ? "No matching media. Try another search or show all files." : "No media imported. Import files to start your media pool.";
      if (emptyCopy.textContent !== emptyMessage) emptyCopy.textContent = emptyMessage;
      // The shelf observer sees child-list mutations. Do not rewrite identical
      // text, or the status itself would schedule another endless refresh.
      if (count.textContent !== message) count.textContent = message;
      empty.hidden = shown > 0 || items.length === 0;
      for (const group of groups) {
        const visible = $$(group.itemSelector, group.list).filter(item => !item.hidden).length;
        const value = String(visible);
        if (group.total.textContent !== value) group.total.textContent = value;
        group.title.hidden = visible === 0;
      }
    };
    search.addEventListener("input", apply);
    usage.addEventListener("change", apply);
    shelf.mediaPoolNavigation = {
      revealAsset(assetId) {
        if (typeof assetId !== "string" || !assetId) return false;
        const cards = $$(".media-asset", shelf).filter(card => card.dataset.libraryAsset === assetId);
        if (cards.length !== 1) return false;
        const card = cards[0];
        const query = search.value.trim().toLowerCase();
        if (query && !(card.dataset.librarySearch || "").toLowerCase().includes(query)) search.value = "";
        if (kind !== "all" && kind !== card.dataset.kind) kind = "all";
        const rawCount = card.dataset.mediaUsageCount;
        const validUsage = card.dataset.mediaUsageValid === "true" && /^(0|[1-9][0-9]*)$/.test(rawCount || "") && Number.isSafeInteger(Number(rawCount));
        if (usage.value !== "all" && (!validUsage || (usage.value === "used" ? Number(rawCount) === 0 : Number(rawCount) !== 0))) usage.value = "all";
        apply();
        card.tabIndex = -1; card.scrollIntoView({block:"nearest", inline:"nearest"}); card.focus({preventScroll:true});
        return true;
      }
    };
    // One list for everything: keep the imported-files section open.
    const keepOpen = () => { const files = $(".media-library-section", shelf); if (files && !files.open) files.open = true; };
    syncers.add(keepOpen); keepOpen();
    observe(shelf, () => apply(), { childList: true, subtree: true, attributes:true, attributeFilter:["data-library-asset","data-library-search","data-media-usage-count","data-media-usage-valid","data-kind"] });
    apply();
  }

  // ---------- Layout ----------
  function initLayout() {
    const framing = $("#studioPanelFraming .framing-layout");
    if (!framing || framing.dataset.studioScreens) return;
    framing.dataset.studioScreens = "true";
    // Keep one set of layout choices in the inspector, alongside source
    // timing and range scope. The left shelf remains the media library.
    const keepFramingOpen = () => { if (framing && !framing.open) framing.open = true; };
    syncers.add(keepFramingOpen); keepFramingOpen();
    // Framing sliders read as label · slider · value rows.
    rangeValue($("#cropX"), (value) => `${Math.round(value)}%`);
    rangeValue($("#cropY"), (value) => `${Math.round(value)}%`);
    rangeValue($("#cropZoom"), (value, input) => `${Math.round(Number(input.max) > 10 ? value : value * 100)}%`);
  }

  // ---------- Captions ----------
  function initCaptions() {
    const shelf = $("#studioShelfCaptions"), transcript = $("#transcriptSection");
    if (!shelf || shelf.dataset.studioScreens) return;
    shelf.dataset.studioScreens = "true";
    const heading = $(".shelf-heading", shelf);
    if (heading) $("h3", heading).textContent = "Captions";
    const tabs = make("div", "library-filter caption-tabs");
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", "Captions view");
    const segments = make("button", "", "My captions"), words = make("button", "", "Transcript");
    [segments, words].forEach((tab) => { tab.type = "button"; tab.setAttribute("role", "tab"); tabs.append(tab); });
    const select = (showTranscript) => {
      segments.setAttribute("aria-selected", String(!showTranscript));
      words.setAttribute("aria-selected", String(showTranscript));
      if (showTranscript && transcript) {
        transcript.open = true;
        transcript.scrollIntoView({ block: "start", behavior: "smooth" });
      }
    };
    segments.addEventListener("click", () => {
      select(false);
      $("#manualCaptionInput", shelf)?.focus();
    });
    shelf.addEventListener("focusin", e => { if (e.target.id === "manualCaptionInput") select(false); });
    words.addEventListener("click", () => select(true));
    heading?.after(tabs);
    select(false);
  }

  // ---------- Edit ----------
  function initEdit() {
    const panel = $("#studioPanelTimeline");
    if (!panel || panel.dataset.studioScreens) return;
    panel.dataset.studioScreens = "true";
    const title = make("h3", "panel-title", "Edit");
    panel.prepend(title);
  }

  // ---------- Audio ----------
  function initAudio() {
    const panel = $("#studioPanelAudio");
    if (!panel || panel.dataset.studioScreens) return;
    const mixer = $(".audio-mixer", panel);
    if (!mixer) return;
    panel.dataset.studioScreens = "true";
    const title = make("h3", "panel-title", "Audio");
    panel.prepend(title);
  }

  // ---------- Captions inspector ----------
  function initCaptionStyle() {
    const panel = $("#studioPanelTranscript");
    if (!panel || panel.dataset.studioScreens) return;
    panel.dataset.studioScreens = "true";
    const style = $(".caption-settings-disclosure", panel);
    if (style) style.open = true;
    segmented($("#captionStyleSelect"));
    segmented($("#captionPositionSelect"), { auto: "Auto" });
    const importer = $("#studioShelfCaptions details");
    if (importer) importer.classList.add("caption-import");
  }

  // ---------- Director progress ----------
  function initDirector() {
    const panel = $("#analysisPanel"), detail = $("#analysisPanel .analysis-detail"), message = $("#jobMessage"), track = $("#analysisPanel .progress-track");
    if (!panel || !detail || !message || !track || panel.dataset.studioScreens) return;
    panel.dataset.studioScreens = "true";
    const subtitle = make("p", "director-subtitle", "Building an editable first draft from your recording.");
    message.after(subtitle);
    const head = make("div", "director-progress-head");
    const stage = make("b"), percent = make("strong"), eta = make("small", "director-eta");
    eta.setAttribute("aria-live", "polite");
    head.append(stage, percent);
    detail.prepend(head);
    head.after(eta);
    // Remaining-time estimate from the observed progress rate; shown only once
    // the rate is meaningful, and cleared whenever progress restarts.
    let first = null, lastText = "";
    const sync = () => {
      stage.textContent = message.textContent.trim();
      const value = Number(track.getAttribute("aria-valuenow"));
      percent.textContent = Number.isFinite(value) ? `${Math.round(value)}%` : "";
      const now = performance.now();
      if (panel.hidden || !Number.isFinite(value) || value <= 0 || (first && value < first.value)) first = null;
      if (!first && Number.isFinite(value) && value > 0 && !panel.hidden) first = { time: now, value };
      let text = "";
      if (first && value < 99 && value - first.value >= 3 && now - first.time > 8000) {
        const rate = (value - first.value) / (now - first.time);
        const seconds = (100 - value) / rate / 1000;
        text = seconds < 60 ? "Less than a minute left" : `About ${Math.round(seconds / 60)} min left`;
      }
      if (text !== lastText) { eta.textContent = text; lastText = text; }
    };
    observe(message, sync, { childList: true, characterData: true, subtree: true });
    observe(track, sync, { attributes: true });
    syncers.add(sync);
    sync();
  }

  // ---------- Shared inspector headers ----------
  function initHeaders() {
    const titles = { studioPanelTimeline: "Edit", studioPanelFraming: "Clip framing", studioPanelTranscript: "Caption style", studioPanelSettings: "Export settings" };
    for (const [id, title] of Object.entries(titles)) {
      const heading = $(`#${id} .studio-tool-intro h3`);
      if (heading) heading.textContent = title;
    }
    const mixer = $("#studioPanelAudio .audio-mixer h3, #studioPanelAudio h3");
    if (mixer && !mixer.dataset.studioScreens) { mixer.dataset.studioScreens = "true"; mixer.textContent = "Audio"; }
  }

  function init() {
    if (!$("#advancedPanel") && !$("#analysisPanel")) return;
    initHeaders();
    initOutput();
    initMedia();
    initLayout();
    initCaptions();
    initEdit();
    initAudio();
    initCaptionStyle();
    initDirector();
  }
  // The editor builds parts of its panels after start-up; initialise when they exist.
  const start = () => { init(); observe($("#advancedPanel"), init, { attributes: true, attributeFilter: ["hidden"] }); };
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", start); else start();
  window.addEventListener("load", init);
})();
