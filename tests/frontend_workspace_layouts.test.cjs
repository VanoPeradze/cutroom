const test = require('node:test'), assert = require('node:assert/strict'), path = require('node:path'), fs = require('node:fs');
let mod;
test.before(async () => { mod = await import(path.join(__dirname, '../web/workspace-layouts.js')); });

const store = (initial = {}) => { const data = { ...initial }; return { getItem: k => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); }, data }; };
const key = (code, extra = {}) => ({ code, shiftKey: true, ctrlKey: false, metaKey: false, altKey: false, repeat: false, defaultPrevented: false, target: { closest: () => null }, ...extra });

test('presets cover the pro editor arrangements, starting from Edit', () => {
  assert.deepEqual(mod.PRESETS.map(p => p.id), ['edit', 'viewer', 'timeline', 'dual']);
  assert.deepEqual(mod.PRESETS[0].layout, { pool: true, inspector: true, inspectorWidth: null, timelineHeight: null, dual: false });
  assert.equal(mod.PRESETS.find(p => p.id === 'viewer').layout.pool, false);
  assert.equal(mod.PRESETS.find(p => p.id === 'dual').layout.dual, true);
});

test('saved layouts survive bad storage and keep at most six names', () => {
  assert.deepEqual(mod.readSaved(store({ [mod.LAYOUTS_KEY]: '{oops' })), []);
  assert.deepEqual(mod.readSaved(store({ [mod.LAYOUTS_KEY]: '[{"name":" ","layout":{}},{"name":"Cut","layout":{"pool":false,"inspectorWidth":"300.4","timelineHeight":-4}}]' })),
    [{ name: 'Cut', layout: { pool: false, inspector: true, inspectorWidth: 300, timelineHeight: null, dual: false } }]);
  let rows = [];
  for (let i = 0; i < 8; i += 1) rows = mod.withSaved(rows, `L${i}`, { pool: true });
  assert.equal(rows.length, mod.MAX_SAVED);
  assert.equal(rows[0].name, 'L7');
  rows = mod.withSaved(rows, 'l7', { pool: false });
  assert.equal(rows.filter(r => r.name.toLowerCase() === 'l7').length, 1);
  assert.equal(rows[0].layout.pool, false);
});

test('Shift+0…4 switch layouts and panels, never inside fields or with other modifiers', () => {
  assert.equal(mod.layoutShortcut(key('Digit0')), 'edit');
  assert.equal(mod.layoutShortcut(key('Digit1')), 'pool');
  assert.equal(mod.layoutShortcut(key('Digit2')), 'inspector');
  assert.equal(mod.layoutShortcut(key('Digit3')), 'timeline');
  assert.equal(mod.layoutShortcut(key('Digit4')), 'dual');
  assert.equal(mod.layoutShortcut(key('Digit5')), null);
  assert.equal(mod.layoutShortcut(key('Digit1', { shiftKey: false })), null);
  assert.equal(mod.layoutShortcut(key('Digit1', { ctrlKey: true })), null);
  assert.equal(mod.layoutShortcut(key('Digit1', { altKey: true })), null);
  assert.equal(mod.layoutShortcut(key('Digit1', { repeat: true })), null);
  assert.equal(mod.layoutShortcut(key('Digit1', { target: { closest: () => ({}) } })), null);
  assert.equal(mod.layoutShortcut(key('Digit1', { target: { isContentEditable: true, closest: () => null } })), null);
});

test('layout keys are not taken by any editor keyboard profile', async () => {
  const keyboard = await import(path.join(__dirname, '../web/keyboard.js'));
  for (const profile of keyboard.KEYBOARD_PROFILES || []) {
    for (const code of ['Digit0', 'Digit1', 'Digit2', 'Digit3', 'Digit4']) {
      const event = { code, key: code.slice(-1), shiftKey: true, target: null, composedPath: () => [] };
      assert.equal(keyboard.resolveEditorShortcut(event, profile.id), null, `${profile.id} ${code}`);
    }
  }
});

test('the app mounts layouts and the page loads their styles', () => {
  const app = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
  const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
  assert.match(app, /import \{ initWorkspaceLayouts \} from "\.\/workspace-layouts\.js\?v=/);
  assert.match(app, /typeof initWorkspaceLayouts === "function"/);
  assert.match(html, /workspace-layouts\.css\?v=/);
  const css = fs.readFileSync(path.join(__dirname, '../web/workspace-layouts.css'), 'utf8');
  assert.match(css, /dual-viewer[^{]*:has\(#studioPanelMedia:not\(\[hidden\]\) > :is\(\.library-source-monitor,\.source-review-monitor\)\)/);
});

test('night mode is the default theme', () => {
  const shell = fs.readFileSync(path.join(__dirname, '../web/ui-shell.js'), 'utf8');
  assert.match(shell, /if \(!valid\(theme\)\) theme = "dark";/);
});
