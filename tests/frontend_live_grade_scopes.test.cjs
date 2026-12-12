const test = require('node:test'), assert = require('node:assert/strict'), path = require('node:path'), fs = require('node:fs');
let grade, scopes;
test.before(async () => {
  grade = await import(path.join(__dirname, '../web/live-grade.js'));
  scopes = await import(path.join(__dirname, '../web/scopes.js'));
});

test('the stored .cube parses into a texture-ready grid with its domain', () => {
  const cube = grade.parseCube('LUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n1 1 1\n0 1 1\n1 0 1\n0 0 1\n1 1 0\n0 1 0\n1 0 0\n0 0 0\n');
  assert.equal(cube.size, 2);
  assert.deepEqual([...cube.data.slice(0, 6)], [1, 1, 1, 0, 1, 1]);
  assert.deepEqual(cube.max, [1, 1, 1]);
  assert.throws(() => grade.parseCube('LUT_3D_SIZE 3\n0 0 0\n'), /size/);
  assert.throws(() => grade.parseCube('LUT_3D_SIZE 2\n1 2\n'), /unknown/);
  assert.throws(() => grade.parseCube('LUT_3D_SIZE 2\nDOMAIN_MIN 1 1 1\nDOMAIN_MAX 0 0 0\n' + '0 0 0\n'.repeat(8)), /domain/);
});

test('LUT lookups use texel centers, like lut3d sampling its grid', () => {
  assert.equal(grade.lutCoordinate(0, 0, 1, 33), 0.5 / 33);
  assert.equal(grade.lutCoordinate(1, 0, 1, 33), 32.5 / 33);
  assert.equal(grade.lutCoordinate(2, 0, 1, 2), 1.5 / 2);
  assert.equal(grade.lutCoordinate(0.5, 0, 2, 3), (0.25 * 2 + 0.5) / 3);
});

test('the engine serves the stored LUT and the viewer loads it for live preview', () => {
  const server = fs.readFileSync(path.join(__dirname, '../server.py'), 'utf8');
  assert.match(server, /@app\.get\("\/api\/projects\/<project_id>\/luts\/<lut_id>"\)/);
  const app = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
  assert.match(app, /initLiveGrade\(\{/);
  assert.match(app, /onGrade: \(color\) => \{ void state\.liveGrade\?\.sync\(state\.project\?\.id, color\); \}/);
  const color = fs.readFileSync(path.join(__dirname, '../web/color-motion.js'), 'utf8');
  assert.match(color, /options\.onGrade\?\.\(color\)/);
  assert.match(color, /The LUT is shown live in the viewer, as on export\./);
});

test('scopes measure Rec. 709 luma and chroma', () => {
  assert.equal(Math.round(scopes.luma(255, 255, 255)), 255);
  assert.equal(scopes.luma(0, 0, 0), 0);
  assert.ok(Math.abs(scopes.luma(255, 0, 0) - 54.2) < 0.1);
  const white = scopes.chroma(255, 255, 255);
  assert.ok(Math.abs(white.cb) < 1e-9 && Math.abs(white.cr) < 1e-9);
  assert.ok(scopes.chroma(255, 0, 0).cr > 0.49 && scopes.chroma(0, 0, 255).cb > 0.49);
});

test('waveform, parade, histogram and clipping count the right pixels', () => {
  // 2×1 image: one white, one black pixel.
  const pixels = new Uint8ClampedArray([255, 255, 255, 255, 0, 0, 0, 255]);
  const luma = scopes.waveform(pixels, 2, 1, { levels: 4 });
  assert.deepEqual([...luma.bins], [0, 0, 0, 1, 1, 0, 0, 0]);
  const parade = scopes.waveform(pixels, 2, 1, { parade: true, levels: 2 });
  assert.equal(parade.planes, 3);
  assert.equal(parade.bins.length, 3 * 2 * 2);
  const hist = scopes.histogram(pixels);
  assert.equal(hist.r[255], 1); assert.equal(hist.y[0], 1);
  assert.deepEqual(scopes.clipping(pixels), { low: 0.5, high: 0.5 });
  assert.deepEqual(scopes.MODES.map(m => m.id), ['waveform', 'parade', 'vector', 'histogram']);
});

test('scopes read the graded picture: live LUT layer first, then the viewer grade', () => {
  const app = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
  assert.match(app, /state\.liveGrade\?\.layerFor\?\.\(video\) \|\| video/);
  assert.match(app, /gradeFilter: \(\) => \(typeof colorCssFilter === "function" \? colorCssFilter\(state\.project\?\.manual\?\.color\) : "none"\)/);
  const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
  assert.match(html, /scopes\.css\?v=/);
});
