// Video scopes for the viewer: Waveform, RGB Parade, Vectorscope and Histogram.
// They read the graded picture (live LUT layer when shown, then the same CSS
// grade the viewer uses), so what they show follows what you export.
// Presentation only: nothing here changes the project or playback.

export const SCOPE_KEY = "cutroom-scope-mode-v1";
export const MODES = Object.freeze([
  Object.freeze({ id: "waveform", label: "Waveform" }),
  Object.freeze({ id: "parade", label: "Parade" }),
  Object.freeze({ id: "vector", label: "Vectorscope" }),
  Object.freeze({ id: "histogram", label: "Histogram" }),
]);
const SAMPLE_W = 192, SAMPLE_H = 108;

/** Rec. 709 luma of 8-bit RGB, 0…255. */
export function luma(r, g, b) { return 0.2126 * r + 0.7152 * g + 0.0722 * b; }

/** Rec. 709 Cb/Cr in −0.5…0.5. */
export function chroma(r, g, b) {
  const y = luma(r, g, b) / 255;
  return { cb: (b / 255 - y) / 1.8556, cr: (r / 255 - y) / 1.5748 };
}

/** Column × level counts: one plane for luma, or three (R,G,B) for a parade. */
export function waveform(pixels, width, height, { parade = false, levels = 128 } = {}) {
  const planes = parade ? 3 : 1;
  const bins = new Uint32Array(planes * width * levels);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const i = (y * width + x) * 4, r = pixels[i], g = pixels[i + 1], b = pixels[i + 2];
      if (parade) {
        for (const [plane, value] of [[0, r], [1, g], [2, b]]) bins[(plane * width + x) * levels + Math.min(levels - 1, Math.floor(value * levels / 256))] += 1;
      } else {
        bins[x * levels + Math.min(levels - 1, Math.floor(luma(r, g, b) * levels / 256))] += 1;
      }
    }
  }
  return { bins, planes, width, levels };
}

/** 256-bucket counts per channel and luma. */
export function histogram(pixels) {
  const r = new Uint32Array(256), g = new Uint32Array(256), b = new Uint32Array(256), y = new Uint32Array(256);
  for (let i = 0; i < pixels.length; i += 4) {
    r[pixels[i]] += 1; g[pixels[i + 1]] += 1; b[pixels[i + 2]] += 1;
    y[Math.min(255, Math.round(luma(pixels[i], pixels[i + 1], pixels[i + 2])))] += 1;
  }
  return { r, g, b, y };
}

/** Share of samples at white or black (luma), for a clipping hint. */
export function clipping(pixels) {
  let low = 0, high = 0;
  const total = pixels.length / 4 || 1;
  for (let i = 0; i < pixels.length; i += 4) {
    const y = luma(pixels[i], pixels[i + 1], pixels[i + 2]);
    if (y >= 250) high += 1;
    else if (y <= 4) low += 1;
  }
  return { low: low / total, high: high / total };
}

export function initScopes({ document: doc = document, window: win = window, mount, stage, sources = () => [], gradeFilter = () => "none" } = {}) {
  if (!mount || !stage) return null;
  const make = (tag, className = "", text = "") => { const node = doc.createElement(tag); if (className) node.className = className; if (text) node.textContent = text; return node; };
  let mode = "waveform", open = false, frame = null, timer = null;
  try { const saved = win.localStorage.getItem(SCOPE_KEY); if (MODES.some(m => m.id === saved)) mode = saved; } catch {}

  const toggle = make("button", "scopes-toggle", "Scopes"); toggle.type = "button";
  toggle.setAttribute("aria-expanded", "false"); toggle.setAttribute("aria-controls", "viewerScopes");
  toggle.title = "Show video scopes for the graded picture: waveform, RGB parade, vectorscope and histogram.";
  mount.insertBefore(toggle, mount.firstChild);

  const panel = make("section", "viewer-scopes"); panel.id = "viewerScopes"; panel.hidden = true;
  panel.setAttribute("aria-label", "Video scopes");
  const tabs = make("div", "viewer-scopes-tabs"); tabs.setAttribute("role", "group"); tabs.setAttribute("aria-label", "Scope");
  const tabButtons = MODES.map(row => {
    const button = make("button", "", row.label); button.type = "button"; button.dataset.scope = row.id;
    button.addEventListener("click", () => setMode(row.id));
    tabs.append(button); return button;
  });
  const close = make("button", "viewer-scopes-close", "×"); close.type = "button"; close.setAttribute("aria-label", "Close scopes");
  close.addEventListener("click", () => setOpen(false));
  const header = make("header", "viewer-scopes-header"); header.append(tabs, close);
  const canvas = make("canvas", "viewer-scopes-canvas"); canvas.width = 384; canvas.height = 216;
  canvas.setAttribute("role", "img");
  const note = make("p", "viewer-scopes-note"); note.setAttribute("aria-live", "polite");
  panel.append(header, canvas, note);
  stage.after(panel);

  const sample = make("canvas"); sample.width = SAMPLE_W; sample.height = SAMPLE_H;
  const sampleContext = sample.getContext("2d", { willReadFrequently: true });
  const context = canvas.getContext("2d");

  function pixels() {
    if (!sampleContext) return null;
    const visible = sources().filter(node => node && !node.hidden && (node.tagName !== "VIDEO" || node.readyState >= 2));
    if (!visible.length) return null;
    sampleContext.clearRect(0, 0, SAMPLE_W, SAMPLE_H);
    const grade = gradeFilter() || "none";
    const box = stage.getBoundingClientRect();
    for (const node of visible) {
      // Place each picture where it sits in the frame (A/B layouts).
      const rect = (node.parentElement || node).getBoundingClientRect();
      const x = box.width ? (rect.left - box.left) / box.width * SAMPLE_W : 0, y = box.height ? (rect.top - box.top) / box.height * SAMPLE_H : 0;
      const w = box.width ? rect.width / box.width * SAMPLE_W : SAMPLE_W, h = box.height ? rect.height / box.height * SAMPLE_H : SAMPLE_H;
      sampleContext.filter = [node.style?.filter,grade].filter(v => v && v !== "none").join(" ") || "none";
      try { sampleContext.drawImage(node, x, y, w, h); } catch { return null; }
    }
    sampleContext.filter = "none";
    try { return sampleContext.getImageData(0, 0, SAMPLE_W, SAMPLE_H).data; } catch { return null; }
  }

  const css = name => win.getComputedStyle(panel).getPropertyValue(name).trim();
  function graticule(lines) {
    context.strokeStyle = css("--scope-grid") || "rgba(255,255,255,.14)"; context.lineWidth = 1;
    context.fillStyle = css("--scope-label") || "rgba(255,255,255,.45)"; context.font = "9px sans-serif";
    for (const [value, label] of lines) {
      const y = Math.round(canvas.height - 8 - value * (canvas.height - 16)) + .5;
      context.beginPath(); context.moveTo(0, y); context.lineTo(canvas.width, y); context.stroke();
      if (label) context.fillText(label, 3, y - 2);
    }
  }

  function drawWaveform(data, parade) {
    const { bins, planes, width, levels } = waveform(data, SAMPLE_W, SAMPLE_H, { parade, levels: 128 });
    const image = context.createImageData(canvas.width, canvas.height);
    const colW = canvas.width / (planes * width), rowH = (canvas.height - 16) / levels;
    const colors = parade ? [[255, 80, 80], [80, 230, 120], [90, 150, 255]] : [[160, 255, 200]];
    const scale = 255 / Math.max(2, SAMPLE_H / 6);
    for (let p = 0; p < planes; p += 1) for (let x = 0; x < width; x += 1) for (let l = 0; l < levels; l += 1) {
      const count = bins[(p * width + x) * levels + l];
      if (!count) continue;
      const alpha = Math.min(255, 40 + count * scale), [r, g, b] = colors[p];
      const px0 = Math.floor((p * width + x) * colW), py0 = Math.floor(canvas.height - 8 - (l + 1) * rowH);
      for (let py = py0; py < py0 + Math.ceil(rowH); py += 1) for (let px = px0; px < px0 + Math.ceil(colW); px += 1) {
        if (px < 0 || py < 0 || px >= canvas.width || py >= canvas.height) continue;
        const i = (py * canvas.width + px) * 4;
        image.data[i] = Math.max(image.data[i], r); image.data[i + 1] = Math.max(image.data[i + 1], g); image.data[i + 2] = Math.max(image.data[i + 2], b);
        image.data[i + 3] = Math.max(image.data[i + 3], alpha);
      }
    }
    context.putImageData(image, 0, 0);
    graticule([[0, "0"], [.25, ""], [.5, "50"], [.75, ""], [1, "100"]]);
  }

  function drawVector(data) {
    const size = canvas.height - 12, cx = canvas.width / 2, cy = canvas.height / 2, radius = size / 2;
    context.strokeStyle = css("--scope-grid") || "rgba(255,255,255,.14)";
    context.beginPath(); context.arc(cx, cy, radius, 0, Math.PI * 2); context.stroke();
    context.beginPath(); context.moveTo(cx - radius, cy); context.lineTo(cx + radius, cy); context.moveTo(cx, cy - radius); context.lineTo(cx, cy + radius); context.stroke();
    // Skin tone line (about 123° in the Cb/Cr plane).
    context.strokeStyle = "rgba(255,190,120,.35)";
    context.beginPath(); context.moveTo(cx, cy); context.lineTo(cx + Math.cos(-2.15) * radius, cy + Math.sin(-2.15) * radius); context.stroke();
    // 75% color targets.
    context.fillStyle = css("--scope-label") || "rgba(255,255,255,.45)"; context.font = "9px sans-serif";
    for (const [label, r, g, b] of [["R", 191, 0, 0], ["Y", 191, 191, 0], ["G", 0, 191, 0], ["C", 0, 191, 191], ["B", 0, 0, 191], ["M", 191, 0, 191]]) {
      const { cb, cr } = chroma(r, g, b);
      context.fillText(label, cx + cb * 2 * radius - 3, cy - cr * 2 * radius + 3);
    }
    context.fillStyle = "rgba(170,255,210,.55)";
    for (let i = 0; i < data.length; i += 8) {
      const { cb, cr } = chroma(data[i], data[i + 1], data[i + 2]);
      context.fillRect(cx + cb * 2 * radius, cy - cr * 2 * radius, 1.2, 1.2);
    }
  }

  function drawHistogram(data) {
    const { r, g, b, y } = histogram(data);
    const peak = Math.max(1, ...[r, g, b].flatMap(row => Array.from(row.subarray(2, 254))));
    const h = canvas.height - 16, w = canvas.width / 256;
    context.globalCompositeOperation = "lighter";
    for (const [row, color] of [[r, "rgba(255,70,70,.55)"], [g, "rgba(70,220,110,.55)"], [b, "rgba(80,140,255,.6)"]]) {
      context.fillStyle = color;
      for (let i = 0; i < 256; i += 1) { const v = Math.min(1, row[i] / peak) * h; context.fillRect(i * w, canvas.height - 8 - v, Math.ceil(w), v); }
    }
    context.globalCompositeOperation = "source-over";
    context.strokeStyle = "rgba(255,255,255,.7)"; context.beginPath();
    for (let i = 0; i < 256; i += 1) { const v = Math.min(1, y[i] / peak) * h; if (i) context.lineTo(i * w, canvas.height - 8 - v); else context.moveTo(0, canvas.height - 8 - v); }
    context.stroke();
  }

  function draw() {
    frame = null;
    if (!open) return;
    context.clearRect(0, 0, canvas.width, canvas.height);
    const data = pixels();
    if (!data) { note.textContent = "Play or seek the viewer to see scopes."; return; }
    if (mode === "waveform" || mode === "parade") drawWaveform(data, mode === "parade");
    else if (mode === "vector") drawVector(data);
    else drawHistogram(data);
    const clip = clipping(data);
    const warnings = [clip.high > 0.02 ? `${Math.round(clip.high * 100)}% clipped highlights` : "", clip.low > 0.05 ? `${Math.round(clip.low * 100)}% crushed blacks` : ""].filter(Boolean);
    note.textContent = warnings.join(" · ");
    canvas.setAttribute("aria-label", `${MODES.find(m => m.id === mode).label} of the graded picture${warnings.length ? `: ${warnings.join(", ")}` : ""}`);
  }
  const request = () => { if (open && frame === null) frame = win.requestAnimationFrame(draw); };

  function setMode(next) {
    mode = MODES.some(m => m.id === next) ? next : "waveform";
    try { win.localStorage.setItem(SCOPE_KEY, mode); } catch {}
    for (const button of tabButtons) button.setAttribute("aria-pressed", String(button.dataset.scope === mode));
    request();
  }
  function setOpen(value) {
    open = Boolean(value);
    panel.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-pressed", String(open));
    if (timer) { win.clearInterval(timer); timer = null; }
    // About 8 updates a second while open is plenty for scopes.
    if (open) { timer = win.setInterval(request, 125); request(); }
  }
  toggle.addEventListener("click", () => setOpen(!open));
  setMode(mode);

  return { element: panel, toggle, setOpen, setMode, mode: () => mode, open: () => open, refresh: request,
    destroy() { setOpen(false); toggle.remove(); panel.remove(); } };
}
