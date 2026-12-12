// Editing proxies: optional light playback copies, like Proxy mode in pro editors.
// Presentation and playback only. The server owns the proxy files; export always
// reads the original media, and nothing here changes the saved project.

export const PLAYBACK_KEY = "cutroom-playback-media-v1";
export const AUTO_KEY = "cutroom-auto-edit-proxy-v1";
const SLOTS = ["A", "B"];

export function readPreference(storage, key, fallback) {
  try { const value = storage?.getItem(key); return value == null ? fallback : value; } catch { return fallback; }
}

export function writePreference(storage, key, value) {
  try { storage?.setItem(key, value); } catch { /* Private windows may block storage; the choice still applies now. */ }
}

/** Add the proxy request to a source URL when the proxy is ready and chosen. */
export function playbackUrl(baseUrl, status, mode) {
  if (!baseUrl) return "";
  if (mode !== "proxy" || status?.status !== "ready" || !status.token) return baseUrl;
  const separator = baseUrl.includes("?") ? "&" : "?";
  return `${baseUrl}${separator}playback=proxy&pv=${encodeURIComponent(status.token)}`;
}

/** The same media apart from the proxy choice: swapping keeps the playhead. */
export function sameMedia(left, right) {
  const strip = value => String(value || "").replace(/[?&](playback|pv)=[^&]*/g, "").replace(/\?&/, "?").replace(/[?&]$/, "");
  return Boolean(left) && Boolean(right) && strip(left) === strip(right);
}

function sourceKey(project) {
  if (!project?.id) return "";
  return [project.id, ...SLOTS.map(slot => {
    const source = project.sources?.[slot];
    return source ? `${slot}:${source.generation || ""}:${source.preparation || "ready"}` : `${slot}:-`;
  })].join("|");
}

/** One-line label for the viewer chip. */
export function describe(statuses, mode) {
  const rows = SLOTS.map(slot => statuses?.[slot]).filter(row => row && row.status !== "none");
  if (!rows.length) return { text: "", state: "none" };
  const building = rows.filter(row => row.status === "building");
  if (building.length) {
    const progress = Math.round(100 * Math.min(...building.map(row => Number(row.progress) || 0)));
    return { text: `Proxy ${progress}%`, state: "building", title: "Creating a light editing copy in the background. You can keep editing; playback switches over by itself." };
  }
  if (rows.some(row => row.status === "failed")) {
    return { text: "Proxy failed", state: "failed", title: rows.find(row => row.status === "failed").message || "The editing proxy could not be created." };
  }
  const ready = rows.filter(row => row.status === "ready");
  if (mode === "original") return { text: "Original", state: "original", title: "Playing the original files. Export always uses the originals." };
  if (ready.length) return { text: "Proxy", state: "proxy", title: "Playing light editing copies for smoother seeking. Export always uses the originals." };
  return { text: "Original", state: "original", title: "These sources are light enough to play directly." };
}

export function initEditProxies({ document: doc = document, window: win = window, api, getProject, onChange = () => {}, mount } = {}) {
  const storage = win.localStorage;
  let mode = readPreference(storage, PLAYBACK_KEY, "proxy") === "original" ? "original" : "proxy";
  let auto = readPreference(storage, AUTO_KEY, "on") !== "off";
  let statuses = {};
  let key = "";
  let projectId = "";
  let timer = null;
  let disposed = false;
  let requested = new Set();
  let inFlight = null;

  const group = doc.createElement("div");
  group.className = "playback-media";
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", "Playback media");
  group.hidden = true;
  const proxyButton = doc.createElement("button");
  proxyButton.type = "button"; proxyButton.dataset.playbackMedia = "proxy"; proxyButton.textContent = "Proxy";
  proxyButton.title = "Play light editing copies for smoother seeking and playback. Export always uses the originals.";
  const originalButton = doc.createElement("button");
  originalButton.type = "button"; originalButton.dataset.playbackMedia = "original"; originalButton.textContent = "Original";
  originalButton.title = "Play the original full-quality files.";
  const chip = doc.createElement("span");
  chip.className = "playback-media-status"; chip.id = "playbackMediaStatus";
  chip.setAttribute("role", "status"); chip.setAttribute("aria-live", "polite");
  const action = doc.createElement("button");
  action.type = "button"; action.className = "playback-media-action"; action.hidden = true;
  group.append(proxyButton, originalButton, chip, action);
  if (mount) mount.insertBefore(group, mount.firstChild);

  const render = () => {
    const hasSources = SLOTS.some(slot => statuses[slot] && statuses[slot].status !== "none");
    const usable = SLOTS.some(slot => ["ready", "building", "available", "failed"].includes(statuses[slot]?.status));
    group.hidden = !hasSources || !usable;
    proxyButton.setAttribute("aria-pressed", String(mode === "proxy"));
    originalButton.setAttribute("aria-pressed", String(mode === "original"));
    const label = describe(statuses, mode);
    chip.textContent = label.state === "building" || label.state === "failed" ? label.text : "";
    chip.dataset.state = label.state;
    group.dataset.state = label.state;
    group.title = label.title || "";
    const buildable = SLOTS.find(slot => statuses[slot]?.status === "available" || statuses[slot]?.status === "failed");
    action.hidden = !buildable;
    action.textContent = statuses[buildable]?.status === "failed" ? "Retry proxy" : "Make proxy";
    action.title = "Create a light 720p editing copy with a keyframe every half second. Runs in the background; export still uses the original.";
  };

  const schedule = delay => {
    if (timer) win.clearTimeout(timer);
    timer = win.setTimeout(() => { timer = null; refresh(); }, delay);
  };

  const apply = (id, next) => {
    if (disposed || id !== projectId) return;
    const before = JSON.stringify(SLOTS.map(slot => [statuses[slot]?.status, statuses[slot]?.token]));
    statuses = next || {};
    const after = JSON.stringify(SLOTS.map(slot => [statuses[slot]?.status, statuses[slot]?.token]));
    render();
    if (before !== after) onChange();
    if (SLOTS.some(slot => statuses[slot]?.status === "building")) schedule(2000);
    else maybeAutoStart();
  };

  async function refresh() {
    const id = projectId;
    if (!id || disposed) return;
    try {
      const payload = await api(`/api/projects/${encodeURIComponent(id)}/edit-proxies`);
      apply(id, payload?.sources);
    } catch {
      if (id === projectId) schedule(10000);
    }
  }

  async function start(slot, { manual = false } = {}) {
    const id = projectId;
    const project = getProject();
    const source = project?.id === id ? project.sources?.[slot] : null;
    if (!id || !source || inFlight) return;
    const marker = `${id}:${slot}:${source.generation || ""}`;
    if (!manual && requested.has(marker)) return;
    requested.add(marker);
    inFlight = marker;
    try {
      const payload = await api(`/api/projects/${encodeURIComponent(id)}/edit-proxies/${slot}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ generation: source.generation || null }),
      });
      apply(id, payload?.sources);
    } catch {
      requested.delete(marker);
      if (id === projectId) schedule(15000);
    } finally {
      inFlight = null;
    }
  }

  function maybeAutoStart() {
    if (!auto || inFlight) return;
    const slot = SLOTS.find(item => statuses[item]?.status === "available" && statuses[item]?.recommended);
    if (slot) start(slot);
  }

  proxyButton.addEventListener("click", () => setMode("proxy"));
  originalButton.addEventListener("click", () => setMode("original"));
  action.addEventListener("click", () => {
    const slot = SLOTS.find(item => statuses[item]?.status === "available" || statuses[item]?.status === "failed");
    if (slot) start(slot, { manual: true });
  });

  function setMode(next) {
    const value = next === "original" ? "original" : "proxy";
    if (value === mode) return;
    mode = value;
    writePreference(storage, PLAYBACK_KEY, mode);
    render();
    onChange();
  }

  return {
    element: group,
    /** Call whenever the project may have changed; cheap when nothing did. */
    sync(project) {
      const next = sourceKey(project);
      if (next === key) return;
      key = next;
      const changedProject = project?.id !== projectId;
      projectId = project?.id || "";
      if (changedProject) { statuses = {}; requested = new Set(); }
      render();
      if (projectId) refresh();
      else if (timer) { win.clearTimeout(timer); timer = null; }
    },
    url(slot, source, baseUrl) {
      const project = getProject();
      if (!project || project.id !== projectId || project.sources?.[slot] !== source) return baseUrl;
      return playbackUrl(baseUrl, statuses[slot], mode);
    },
    mode: () => mode,
    sameMedia,
    setMode,
    setAuto(value) { auto = Boolean(value); writePreference(storage, AUTO_KEY, auto ? "on" : "off"); if (auto) maybeAutoStart(); },
    statuses: () => ({ ...statuses }),
    refresh,
    dispose() { disposed = true; if (timer) win.clearTimeout(timer); group.remove(); },
  };
}
