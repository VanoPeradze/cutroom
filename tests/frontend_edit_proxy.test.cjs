const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path');

let mod;
test.before(async () => { mod = await import(path.join(__dirname, '../web/edit-proxy.js')); });

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; this.attrs = {}; this.events = {}; this.hidden = false; this.textContent = ''; }
  append(...nodes) { this.children.push(...nodes); }
  insertBefore(node) { this.children.unshift(node); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener(k, fn) { (this.events[k] ||= []).push(fn); }
  click() { for (const fn of this.events.click || []) fn({}); }
  remove() { this.removed = true; }
}
const flush = () => new Promise(resolve => setImmediate(resolve));

function harness({ statuses, storage = {} } = {}) {
  const store = new Map(Object.entries(storage)), calls = [], changes = [];
  let response = statuses;
  const win = { localStorage: { getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, v) }, setTimeout: () => 1, clearTimeout() {} };
  const doc = { createElement: tag => new Node(tag) };
  const project = { id: 'p1', sources: { A: { generation: 'g1', url: '/api/projects/p1/media/A' }, B: null } };
  const controller = mod.initEditProxies({
    document: doc, window: win, mount: new Node('div'), getProject: () => project,
    api: async (url, options = {}) => { calls.push([options.method || 'GET', url, options.body]); return { sources: typeof response === 'function' ? response(url, options) : response }; },
    onChange: () => changes.push(controller.mode()),
  });
  const button = mode => controller.element.children.find(node => node.dataset.playbackMedia === mode);
  return { controller, project, calls, changes, store, button, setResponse: value => { response = value; } };
}

test('playback URL asks for the proxy only when it is ready and chosen', () => {
  const ready = { status: 'ready', token: 'ab12' };
  assert.equal(mod.playbackUrl('/m/A?generation=g', ready, 'proxy'), '/m/A?generation=g&playback=proxy&pv=ab12');
  assert.equal(mod.playbackUrl('/m/A', ready, 'proxy'), '/m/A?playback=proxy&pv=ab12');
  assert.equal(mod.playbackUrl('/m/A', ready, 'original'), '/m/A');
  assert.equal(mod.playbackUrl('/m/A', { status: 'building' }, 'proxy'), '/m/A');
  assert.equal(mod.playbackUrl('', ready, 'proxy'), '');
});

test('proxy and original of one source count as the same media', () => {
  assert.equal(mod.sameMedia('/m/A?generation=g', '/m/A?generation=g&playback=proxy&pv=1'), true);
  assert.equal(mod.sameMedia('/m/A?playback=proxy&pv=1', '/m/A'), true);
  assert.equal(mod.sameMedia('/m/A?generation=g', '/m/A?generation=h'), false);
  assert.equal(mod.sameMedia('', '/m/A'), false);
});

test('status label', () => {
  assert.equal(mod.describe({ A: { status: 'building', progress: 0.42 } }, 'proxy').text, 'Proxy 42%');
  assert.equal(mod.describe({ A: { status: 'ready', token: 'x' } }, 'proxy').state, 'proxy');
  assert.equal(mod.describe({ A: { status: 'ready', token: 'x' } }, 'original').state, 'original');
  assert.equal(mod.describe({ A: { status: 'failed', message: 'boom' } }, 'proxy').title, 'boom');
  assert.equal(mod.describe({ A: { status: 'none' } }, 'proxy').state, 'none');
});

test('recommended sources start a proxy automatically, once', async () => {
  const h = harness({ statuses: (url, options) => options.method === 'POST' ? { A: { status: 'building', progress: 0 } } : { A: { status: 'available', recommended: true }, B: { status: 'none' } } });
  h.controller.sync(h.project); await flush(); await flush();
  const posts = h.calls.filter(call => call[0] === 'POST');
  assert.equal(posts.length, 1);
  assert.equal(posts[0][1], '/api/projects/p1/edit-proxies/A');
  assert.deepEqual(JSON.parse(posts[0][2]), { generation: 'g1' });
  h.controller.sync(h.project); await flush();
  assert.equal(h.calls.filter(call => call[0] === 'POST').length, 1);
});

test('auto proxies can be turned off; light sources are never auto-built', async () => {
  const off = harness({ statuses: { A: { status: 'available', recommended: true } }, storage: { [mod.AUTO_KEY]: 'off' } });
  off.controller.sync(off.project); await flush();
  assert.equal(off.calls.filter(call => call[0] === 'POST').length, 0);
  const light = harness({ statuses: { A: { status: 'available', recommended: false } } });
  light.controller.sync(light.project); await flush();
  assert.equal(light.calls.filter(call => call[0] === 'POST').length, 0);
});

test('switching to Original is remembered and changes the viewer URL', async () => {
  const h = harness({ statuses: { A: { status: 'ready', token: 't1' }, B: { status: 'none' } } });
  h.controller.sync(h.project); await flush();
  const base = '/api/projects/p1/media/A';
  assert.equal(h.controller.url('A', h.project.sources.A, base), `${base}?playback=proxy&pv=t1`);
  h.button('original').click();
  assert.equal(h.store.get(mod.PLAYBACK_KEY), 'original');
  assert.equal(h.controller.url('A', h.project.sources.A, base), base);
  assert.equal(h.button('original').getAttribute('aria-pressed'), 'true');
  assert.ok(h.changes.includes('original'));
  // A stale source object (replaced source) never gets the old proxy.
  h.button('proxy').click();
  assert.equal(h.controller.url('A', { generation: 'old' }, base), base);
});

test('the module never writes project data', () => {
  const source = fs.readFileSync(path.join(__dirname, '../web/edit-proxy.js'), 'utf8');
  assert.doesNotMatch(source, /manual\/edit|PATCH|DELETE/);
});
