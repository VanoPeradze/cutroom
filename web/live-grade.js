// Live LUT in the viewer: the export applies the project's 3D LUT first
// (FFmpeg lut3d), then the look and sliders. The viewer now does the same: a
// WebGL2 canvas draws each frame through the LUT, and the existing CSS grade on
// the pane follows it. Presentation only; the saved grade and export are unchanged.

/** Parse the canonical .cube the engine stores (also accepts common .cube files). */
export function parseCube(text) {
  let size = 0, min = [0, 0, 0], max = [1, 1, 1];
  const values = [];
  for (const raw of String(text || "").split(/\r?\n/)) {
    const line = raw.split("#")[0].trim();
    if (!line) continue;
    const parts = line.split(/\s+/), key = parts[0].toUpperCase();
    if (key === "LUT_3D_SIZE") { size = Number.parseInt(parts[1], 10); continue; }
    if (key === "DOMAIN_MIN") { min = parts.slice(1, 4).map(Number); continue; }
    if (key === "DOMAIN_MAX") { max = parts.slice(1, 4).map(Number); continue; }
    if (/^[A-Z_]+$/.test(key)) continue;
    const row = parts.map(Number);
    if (row.length !== 3 || row.some(value => !Number.isFinite(value))) throw new Error("The LUT contains an unknown line.");
    values.push(...row);
  }
  if (!(size >= 2 && size <= 65) || values.length !== size ** 3 * 3) throw new Error("The LUT size does not match its entries.");
  if ([...min, ...max].some(value => !Number.isFinite(value)) || max.some((value, i) => value <= min[i])) throw new Error("The LUT domain is invalid.");
  return { size, min, max, data: new Float32Array(values) };
}

/** Texture coordinate of a domain value: texel centers, like lut3d's grid. */
export function lutCoordinate(value, min, max, size) {
  const unit = Math.min(1, Math.max(0, (value - min) / (max - min)));
  return (unit * (size - 1) + 0.5) / size;
}

const VERTEX = `#version 300 es
in vec2 p; out vec2 uv;
void main(){ uv = vec2((p.x + 1.0) * 0.5, (1.0 - p.y) * 0.5); gl_Position = vec4(p, 0.0, 1.0); }`;
const FRAGMENT = `#version 300 es
precision highp float; precision highp sampler3D;
uniform sampler2D frame; uniform sampler3D lut; uniform vec3 dmin; uniform vec3 dmax; uniform float size;
in vec2 uv; out vec4 color;
void main(){
  vec3 rgb = texture(frame, uv).rgb;
  vec3 unit = clamp((rgb - dmin) / (dmax - dmin), 0.0, 1.0);
  vec3 coord = (unit * (size - 1.0) + 0.5) / size;
  color = vec4(clamp(texture(lut, coord).rgb, 0.0, 1.0), 1.0);
}`;

function program(gl) {
  const shader = (type, source) => {
    const node = gl.createShader(type); gl.shaderSource(node, source); gl.compileShader(node);
    if (!gl.getShaderParameter(node, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(node) || "shader");
    return node;
  };
  const prog = gl.createProgram();
  gl.attachShader(prog, shader(gl.VERTEX_SHADER, VERTEX));
  gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FRAGMENT));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog) || "link");
  return prog;
}

/** One WebGL2 canvas laid over a video, mirroring its fit, position and zoom. */
function createLayer(doc, video) {
  const canvas = doc.createElement("canvas");
  canvas.className = "live-grade-layer";
  canvas.setAttribute("aria-hidden", "true");
  const gl = canvas.getContext("webgl2", { premultipliedAlpha: false, preserveDrawingBuffer: true, antialias: false });
  if (!gl || !gl.texImage3D) return null;
  let prog;
  try { prog = program(gl); } catch { return null; }
  gl.useProgram(prog);
  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(prog, "p");
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  const frame = gl.createTexture(), lut = gl.createTexture();
  gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, frame);
  for (const [key, value] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, key, value);
  gl.uniform1i(gl.getUniformLocation(prog, "frame"), 0);
  gl.uniform1i(gl.getUniformLocation(prog, "lut"), 1);
  const linear = Boolean(gl.getExtension("OES_texture_float_linear"));
  let ready = false;
  return {
    canvas, video,
    setLut(cube) {
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_3D, lut);
      // 16-bit floats filter linearly everywhere WebGL2 runs.
      const filter = gl.LINEAR;
      gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MIN_FILTER, filter);
      gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MAG_FILTER, filter);
      for (const wrap of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T, gl.TEXTURE_WRAP_R]) gl.texParameteri(gl.TEXTURE_3D, wrap, gl.CLAMP_TO_EDGE);
      // .cube rows run red fastest, then green, then blue: x=r, y=g, z=b.
      if (linear) gl.texImage3D(gl.TEXTURE_3D, 0, gl.RGB32F, cube.size, cube.size, cube.size, 0, gl.RGB, gl.FLOAT, cube.data);
      else gl.texImage3D(gl.TEXTURE_3D, 0, gl.RGB16F, cube.size, cube.size, cube.size, 0, gl.RGB, gl.FLOAT, cube.data);
      gl.uniform3fv(gl.getUniformLocation(prog, "dmin"), cube.min);
      gl.uniform3fv(gl.getUniformLocation(prog, "dmax"), cube.max);
      gl.uniform1f(gl.getUniformLocation(prog, "size"), cube.size);
      ready = true;
    },
    draw() {
      if (!ready || video.readyState < 2 || !video.videoWidth) return false;
      if (canvas.width !== video.videoWidth || canvas.height !== video.videoHeight) {
        canvas.width = video.videoWidth; canvas.height = video.videoHeight;
      }
      // Same box rules as the video (layout fit, framing position and zoom).
      const style = video.ownerDocument.defaultView.getComputedStyle(video);
      for (const key of ["objectFit", "objectPosition", "transform", "transformOrigin", "filter", "clipPath", "width", "height", "top", "left"]) if (canvas.style[key] !== style[key]) canvas.style[key] = style[key];
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, frame);
      try { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, video); } catch { return false; }
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      return true;
    },
    destroy() { canvas.remove(); gl.getExtension("WEBGL_lose_context")?.loseContext(); },
  };
}

const fetchText = win => async url => {
  const response = await win.fetch(url, { credentials: "same-origin" });
  if (!response.ok) throw new Error("The LUT could not be loaded for the viewer.");
  return response.text();
};

export function initLiveGrade({ document: doc = document, window: win = window, getProject, videos = [], load = fetchText(win), onStatus = () => {} } = {}) {
  const panes = videos.filter(Boolean);
  if (!panes.length) return null;
  let lutKey = "", cube = null, layers = [], disposed = false, loading = 0, frame = null;
  const status = { live: false, issue: "" };

  const clear = () => {
    layers.forEach(layer => layer.destroy()); layers = [];
    panes.forEach(video => video.classList.remove("live-grade-source"));
    status.live = false;
    if (frame !== null) { win.cancelAnimationFrame(frame); frame = null; }
  };

  const paint = () => { for (const layer of layers) if (!layer.video.hidden) layer.draw(); };
  const loop = () => {
    frame = null;
    if (disposed || !layers.length) return;
    paint();
    if (panes.some(video => !video.paused && !video.ended)) frame = win.requestAnimationFrame(loop);
  };
  // A frame decoded after loadeddata/seeked may not be uploadable yet: draw
  // again shortly, and on every presented frame where the browser reports it.
  const kick = () => {
    if (!layers.length) return;
    if (frame === null) frame = win.requestAnimationFrame(loop);
    win.setTimeout(() => { if (!disposed) paint(); }, 120);
  };
  const watchFrames = layer => {
    const video = layer.video;
    if (typeof video.requestVideoFrameCallback !== "function") return;
    const tick = () => { if (!layers.includes(layer)) return; layer.draw(); video.requestVideoFrameCallback(tick); };
    video.requestVideoFrameCallback(tick);
  };
  for (const video of panes) for (const type of ["play", "playing", "seeked", "loadeddata", "timeupdate", "resize"]) video.addEventListener(type, kick);

  const build = () => {
    clear();
    if (!cube) return;
    for (const video of panes) {
      const layer = createLayer(doc, video);
      if (!layer) { status.issue = "This browser cannot show the LUT live; it is still applied on export."; clear(); return; }
      layer.setLut(cube);
      video.after(layer.canvas);
      video.classList.add("live-grade-source");
      layers.push(layer);
      watchFrames(layer);
    }
    status.live = true; status.issue = "";
    kick();
    onStatus({ ...status });
  };

  /** Follow the grade being shown, saved or still pending. */
  async function sync(projectId = getProject?.()?.id, color = getProject?.()?.manual?.color) {
    if (disposed) return;
    const id = projectId && typeof color?.lut_id === "string" && /^[0-9a-f]{16}$/.test(color.lut_id) ? color.lut_id : "";
    const key = id ? `${projectId}:${id}` : "";
    if (key === lutKey) { kick(); return; }
    lutKey = key; cube = null;
    if (!key) { const was = status.live; clear(); if (was) onStatus({ ...status }); return; }
    const ticket = ++loading;
    try {
      const text = await load(`/api/projects/${encodeURIComponent(projectId)}/luts/${id}`);
      if (ticket !== loading || disposed) return;
      cube = parseCube(text);
      build();
    } catch (error) {
      if (ticket !== loading) return;
      clear();
      status.issue = error?.message || "The LUT could not be shown live.";
      onStatus({ ...status });
    }
  }

  return {
    sync,
    /** The grade canvas laid over a video, when the LUT is live. */
    layerFor: video => layers.find(layer => layer.video === video)?.canvas || null,
    status: () => ({ ...status }),
    repaint: kick,
    dispose() { disposed = true; clear(); for (const video of panes) for (const type of ["play", "playing", "seeked", "loadeddata", "timeupdate", "resize"]) video.removeEventListener(type, kick); },
  };
}
