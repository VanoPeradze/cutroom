const test = require('node:test'), assert = require('node:assert/strict'), path = require('node:path'), fs = require('node:fs');
let pro, timeline;
test.before(async () => {
  pro = await import(path.join(__dirname, '../web/timeline-pro.js'));
  timeline = await import(path.join(__dirname, '../web/timeline.js'));
});

test('track heights are Small, Medium (default) and Large', () => {
  assert.deepEqual(pro.TRACK_HEIGHTS.map(r => [r.id, r.scale]), [['small', 0.7], ['medium', 1], ['large', 1.5]]);
  assert.equal(pro.trackHeight('nope').id, 'medium');
  assert.equal(pro.trackHeight('large').scale, 1.5);
});

test('track height scales added media rows only, with safe fallbacks', () => {
  const height = (scale, type) => timeline.TimelineView.prototype.trackRowHeight.call({ trackScale: scale }, type);
  assert.deepEqual(['visual', 'audio', 'text'].map(t => height(undefined, t)), [60, 56, 44]);
  assert.deepEqual(['visual', 'audio', 'text'].map(t => height(1.5, t)), [90, 84, 66]);
  assert.deepEqual(['visual', 'audio', 'text'].map(t => height(0.7, t)), [42, 39, 31]);
  assert.equal(height(9, 'visual'), 60);
  const view = { trackScale: 1, draws: 0, scheduleDraw() { this.draws += 1; } };
  assert.equal(timeline.TimelineView.prototype.setTrackScale.call(view, 1.5), true);
  assert.equal(view.trackScale, 1.5);
  assert.equal(view.draws, 1);
  assert.equal(timeline.TimelineView.prototype.setTrackScale.call(view, 1.5), false);
});

test('headers get pro track codes: V1/V2 for sources, A1 for their sound, then saved tracks', () => {
  const project = { sources: { A: {}, B: {} } };
  const state = { enabled: true, tracks: [{ id: 'v1', kind: 'visual' }, { id: 'a1', kind: 'audio' }, { id: 'v2', kind: 'visual' }, { id: 't1', kind: 'text' }] };
  const layout = { rows: [{ trackId: 't1', type: 'text' }, { trackId: 'v2', type: 'visual' }, { trackId: 'v1', type: 'visual' }, { trackId: 'a1', type: 'audio' }] };
  const lanes = ['video-A', 'video-B', 'layout', 'audio', 'layer-t1', 'layer-v2', 'layer-v1', 'layer-a1', 'captions'].map(key => ({ key }));
  const codes = timeline.withTrackCodes(lanes, layout, state, project).map(l => l.code || '');
  assert.deepEqual(codes, ['V1', 'V2', '', 'A1', 'T1', 'V4', 'V3', 'A2', 'ST1']);
  const legacy = timeline.withTrackCodes([{ key: 'audio' }, { key: 'row-0-visual' }, { key: 'row-1-music' }],
    { rows: [{ group: 'visual', type: 'visual' }, { group: 'music', type: 'audio' }] }, { enabled: false }, { sources: { A: {} } });
  assert.deepEqual(legacy.map(l => l.code), ['A1', 'V2', 'A2']);
});

test('Roll and Slide titles explain why they are unavailable', () => {
  const command = { label: 'Roll', title: 'Roll: ready' };
  assert.equal(pro.commandTitle(command, null, null), 'Roll is not available in this editor.');
  assert.equal(pro.commandTitle(command, { disabled: false }, null), 'Roll: ready');
  assert.equal(pro.commandTitle(command, { disabled: true }, { textContent: ' No touching neighbor. ' }), 'No touching neighbor.');
  assert.match(pro.commandTitle(command, { disabled: true }, { textContent: '' }), /^Roll: select an imported clip/);
});

test('the app mounts the pro timeline after the timeline exists and the page loads its styles', () => {
  const app = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
  const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
  assert.ok(app.indexOf('state.timeline = new TimelineView') < app.indexOf('initTimelinePro({'));
  assert.match(app, /typeof initTimelinePro === "function"/);
  assert.match(html, /timeline-pro\.css\?v=/);
  const source = fs.readFileSync(path.join(__dirname, '../web/timeline-pro.js'), 'utf8');
  assert.match(source, /\[data-roll-cut\] \[data-roll=playhead\]/);
  assert.match(source, /\[data-slide-cut\] \[data-slide=playhead\]/);
});
