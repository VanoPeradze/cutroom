const assert = require('node:assert/strict');
const test = require('node:test');
const tick = () => new Promise(resolve => setImmediate(resolve));

async function editor() {
  const {initProjectVersions} = await import('../web/project-versions.js');
  class Element {
    constructor(tag) {
      this.tag = tag;
      this.children = [];
      this.events = {};
      this.classList = {add() {}, remove() {}};
    }
    addEventListener(name, fn) { this.events[name] = fn; }
    setAttribute(name, value) { this[name] = value; }
    showModal() { this.open = true; }
    close() { this.open = false; this.events.close?.(); }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    focus() {}
    nodes() { return [this, ...this.children.flatMap(child => child.nodes())]; }
    querySelector(tag) { return this.nodes().find(child => child.tag === tag); }
    querySelectorAll() { return this.nodes().filter(e => e.tag === 'button' && !e.disabled || e.tag === 'input'); }
    async click() { this.events.click(); await tick(); }
  }
  const trigger = new Element('button'), library = new Element('dialog'), body = new Element('body');
  library.showModal();
  const view = {project:{id:'project1', name:'QA', draft:{}, revision:4}, saved:true, view:1};
  const log = [];
  const project = {project_id:view.project.id, revision:view.project.revision, named_limit:12, automatic_limit:8,
    versions:[{id:'v1', name:'First', revision:1, created_at:'2026-12-14T13:15:00Z', duration:5}]};
  initProjectVersions({
    document:{createElement:tag => new Element(tag), body, getElementById:id => id === 'projectVersions' ? trigger : library},
    snapshot:() => view, pause:()=>{}, flush:async () => true, refresh:async () => {}, notice:()=>{},
    reopen:async id => { log.push({reopen:id}); return {id, revision:5}; },
    api:async (path, options) => {
      log.push({path, method:options?.method, body:options ? JSON.parse(options.body) : null});
      return path.endsWith('/restore') ? {project_id:view.project.id, revision:5} : project;
    },
  });
  const find = text => body.nodes().find(el => el.textContent === text);
  return {trigger, library, view, log, find};
}

test('History shows only the saved revision and requires explicit confirmation for restore', async () => {
  const {trigger, library, log, find} = await editor();
  await trigger.click();
  await find('Restore').click();
  await find('Cancel').click();
  assert.equal(log.length, 1);
  await find('Restore').click();
  assert.equal(log.length, 1);
  await find('Restore version').click();
  assert.deepEqual(log[1], {path:'/api/projects/project1/versions/v1/restore', method:'POST',
    body:{expected_revision:4, confirm:true}});
  assert.deepEqual(log[2], {reopen:'project1'});
  assert.equal(library.open, false);
});

test('Busy jobs and unsaved work block history writes, including changes after confirmation opens', async () => {
  for (const change of [v => v.busy=true, v=>v.saved=false, v=>v.project.revision++, v=>v.view++]) {
    const {trigger, library, log, find, view} = await editor();
    await trigger.click();
    await find('Delete').click();
    change(view);
    await find('Delete version').click();
    assert.equal(log.length, 1);
    assert.equal(library.open,true);
  }
});
