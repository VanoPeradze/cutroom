const test = require('node:test'), assert = require('node:assert/strict'), path = require('node:path'), fs = require('node:fs');
let mod, studio;
test.before(async () => {
  mod = await import(path.join(__dirname, '../web/local-browser.js'));
});

test('a chosen file becomes a File-like import that carries its path', () => {
  const file = mod.localFile({ name: 'cam.mp4', path: 'C:\\Videos\\cam.mp4', size: 2048, kind: 'video', modified: 10 });
  assert.deepEqual(file, { name: 'cam.mp4', size: 2048, type: 'video/*', lastModified: 10000, localPath: 'C:\\Videos\\cam.mp4' });
});

test('sizes read like a file manager', () => {
  assert.equal(mod.formatSize(500), '1 KB');
  assert.equal(mod.formatSize(5 * 1024 ** 2), '5 MB');
  assert.equal(mod.formatSize(3.25 * 1024 ** 3), '3.3 GB');
});

test('local imports skip the chunk upload and ask the engine to link the file', () => {
  const app = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
  assert.match(app, /if \(file\.localPath\) \{[\s\S]*?\/local`, \{ method: "POST", body: JSON\.stringify\(\{ path: file\.localPath \}\) \}\)/);
  assert.match(app, /for \(let offset = file\.localPath \? file\.size : 0; offset < file\.size;\)/);
});

test('media pool technical line', async () => {
  const source = fs.readFileSync(path.join(__dirname, '../web/media-studio.js'), 'utf8');
  const body = source.slice(source.indexOf('export function libraryTechnical'), source.indexOf('function libraryClock'));
  const libraryTechnical = new Function(`${body.replace('export ', '')}; return libraryTechnical;`)();
  assert.equal(libraryTechnical({ width: 1920, height: 1080, fps: 29.97, video_codec: 'h264' }), '1920×1080 · 29.97 fps · H264');
  assert.equal(libraryTechnical({ width: 3840, height: 2160, fps: 60.0 }), '3840×2160 · 60 fps');
  assert.equal(libraryTechnical({ width: 0, height: 0 }), '');
});
