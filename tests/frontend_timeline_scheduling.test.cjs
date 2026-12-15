const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const sourcePath = process.env.CUTROOM_TIMELINE_SOURCE
  || path.join(__dirname, '../web/timeline.js');
const source = fs.readFileSync(sourcePath, 'utf8').replace(/^export /gm, '');

function fixture({firstFrameId = 1} = {}) {
  let nextFrame = firstFrameId;
  let requested = 0;
  let cancelled = 0;
  const frames = new Map();
  const ctx = new Proxy({}, { get: () => () => {} });
  const canvas = {
    style: {}, getContext: () => ctx, setAttribute() {}, addEventListener() {},
  };
  const scroll = {
    clientWidth: 600, scrollLeft: 0, closest: () => null, addEventListener() {},
  };
  const scope = vm.createContext({
    window: {devicePixelRatio: 1},
    ResizeObserver: class { observe() {} },
    requestAnimationFrame(callback) {
      const id = nextFrame++;
      requested++;
      frames.set(id, callback);
      return id;
    },
    cancelAnimationFrame(id) { cancelled++; frames.delete(id); },
  });
  vm.runInContext(source + '\nglobalThis.TimelineView = TimelineView;', scope);
  const timeline = new scope.TimelineView(canvas, scroll, () => {});
  timeline.project = { id: 'synthetic', sources: {A: {duration: 120}}, manual: {sequence: {duration: 120}} };
  timeline.mediaLayout = () => ({height: 120, rows: [], caption: null});
  timeline.syncTrackHeaders = () => false;
  timeline.hasTrackLanes = () => false;
  for (const name of ['drawRuler','drawFilmstrip','drawLaneBackgrounds','drawRanges',
    'drawTracks','drawGaps','drawAudioEvidence','drawLayouts','drawWaveform',
    'drawMedia','drawSelection','drawPendingCut','drawLabels','drawHover',
    'drawPlayhead','drawSnapGuide']) timeline[name] = () => {};
  const flush = () => {
    const scheduled = [...frames.entries()];
    frames.clear();
    scheduled.forEach(([, callback]) => callback(0));
  };
  return {timeline, scroll, flush, frames, counts: () => ({requested, cancelled})};
}

test('zoom to selection remains centered if playback requests another draw first', () => {
  const {timeline, scroll, flush} = fixture();
  timeline.selection = {start: 50, end: 60};
  assert.equal(timeline.zoomToSelection(), true);
  timeline.setPlayhead(0); // A playback update can arrive before the next frame.
  flush();
  const geometry = timeline.geometry();
  assert.equal(scroll.scrollLeft, 55 * geometry.px - geometry.viewport / 2);
});

test('multiple updates in the same frame share one pending draw', () => {
  const {timeline, frames, counts, flush} = fixture();
  for (let i = 0; i < 100; i++) timeline.scheduleDraw();
  assert.equal(frames.size, 1);
  assert.deepEqual(counts(), {requested: 1, cancelled: 0});
  flush();
  timeline.scheduleDraw();
  assert.equal(counts().requested, 2, 'the next frame remains schedulable');
});

test('a valid animation frame ID of zero is coalesced too', () => {
  const {timeline, frames, counts} = fixture({firstFrameId: 0});
  timeline.scheduleDraw();
  timeline.scheduleDraw();
  assert.equal(frames.size, 1);
  assert.deepEqual(counts(), {requested: 1, cancelled: 0});
});

test('fit overrides a pending selection zoom', () => {
  const {timeline, scroll, flush} = fixture();
  timeline.selection = {start: 50, end: 60};
  timeline.zoomToSelection();
  timeline.fit();
  flush();
  assert.equal(timeline.zoom, 1);
  assert.equal(scroll.scrollLeft, 0);
});

test('a newer zoom request follows the latest playhead instead of an older selection', () => {
  const {timeline, scroll, flush} = fixture();
  timeline.selection = {start: 50, end: 60};
  timeline.zoomToSelection();
  timeline.setZoom(4);
  timeline.setPlayhead(20);
  flush();
  const geometry = timeline.geometry();
  assert.equal(scroll.scrollLeft, Math.max(0, 20 * geometry.px - geometry.viewport / 2));
});

test('switching projects clears pending selection focus', () => {
  const {timeline, scroll, flush} = fixture();
  timeline.selection = {start: 50, end: 60};
  timeline.zoomToSelection();
  scroll.scrollLeft = 123;
  timeline.loadImages = () => {};
  timeline.setProject({id:'other', sources:{A:{duration:60}}, manual:{sequence:{duration:60}}});
  flush();
  assert.equal(scroll.scrollLeft, 123);
});

function rollingFixture() {
  const h = fixture(), t = h.timeline, events = [];
  const buffer = {
    getContext: () => ({
      canvas: buffer,
      drawImage(source, x, y, w, height) {
        assert.equal(source, t.canvas);
        assert.ok(x >= 0 && x + w <= t.canvas.width);
        assert.ok(w <= 17 && height === t.canvas.height);
        events.push('save');
      },
    }),
  };
  t.canvas.ownerDocument = {createElement: () => buffer};
  t.context = {
    setTransform() {}, clearRect() {}, fillRect() {}, save() {}, restore() {}, translate() {},
    drawImage(source) { assert.equal(source, buffer); events.push('restore'); },
  };
  t.drawTracks = () => events.push('tracks');
  t.drawPlayhead = () => events.push('playhead');
  t.syncTrackHeaders = () => { events.push('headers'); return false; };
  t.navigation = {sync: () => events.push('nav')};
  t.draw();
  const tick = time => {
    events.length = 0;
    t.setPlayhead(time, true);
    h.flush();
    return events.slice();
  };
  return {...h, tick, buffer};
}

test('rolling timeline restores only a narrow strip but keeps navigation and track readiness live', () => {
  const h = rollingFixture();
  assert.deepEqual(h.tick(0), ['nav','headers','tracks','save','playhead']);
  for (const time of [0, 0.01, 0.02, 4, 39.3, 41.1]) {
    assert.deepEqual(h.tick(time), ['nav','headers','restore','save','playhead']);
  }
  h.timeline.setPlayhead(30); // Paused seek still paints the whole timeline.
  h.flush();
  assert.ok(h.tick(31).includes('tracks'));
});

test('edits, images and zoom supersede a rolling tick in either scheduling order', () => {
  const h = rollingFixture(), t = h.timeline;
  h.tick(0);
  let focused = false;
  t.scheduleDraw(() => { focused = true; });
  assert.ok(h.tick(10).includes('tracks'));
  assert.ok(focused);
  h.tick(12);
  t.setPlayhead(13, true);
  t.scheduleDraw();
  assert.ok(h.tick(14).includes('tracks'));
  h.tick(15);
  t.setZoom(4);
  assert.ok(h.tick(80).includes('tracks'));
  const {px, viewport} = t.geometry();
  assert.equal(h.scroll.scrollLeft, 80 * px - viewport / 2);
});

test('rolling paint falls back on scroll, geometry, revision, audio and project changes', () => {
  const h = rollingFixture(), t = h.timeline;
  let slot = 'A';
  t.getAudioSlot = () => slot;
  for (const change of [
    () => { h.scroll.scrollTop = 10; },
    () => { h.scroll.clientWidth = 480; },
    () => { t.project.revision = 2; },
    () => { t.project = {...t.project}; },
    () => { slot = 'B'; },
    () => { t.themeDirty = true; },
    () => { t.hoverTime = 40; },
  ]) {
    h.tick(30);
    assert.ok(h.tick(31).includes('restore'));
    change();
    assert.ok(h.tick(32).includes('tracks'));
  }
  t.gesture = {kind:'scrub'};
  assert.ok(h.tick(39).includes('tracks'));
  assert.ok(h.tick(40).includes('tracks'));
  t.gesture = null;
  h.tick(41);
  t.stripContext.isContextLost = () => true;
  assert.ok(h.tick(42).includes('tracks'));
});

test('source waveform mapping skips unrelated measurements for long split tracks', () => {
  const {timeline: t} = fixture();
  const clips = Array.from({length:300}, (_, i) => ({
    start:i, end:i+1, source_start: (299-i)*3,
  }));
  let reads = 0;
  const bins = Array.from({length:900}, (_, i) => ({
    get start() { reads++; return i+2; },
    get end() { reads++; return i+3; },
    rms_dbfs: -i,
  }));
  t.project.manual.source_tracks = {A:clips};
  t.getTrackClips = () => clips;
  const mapped = t.sourceTimelineRanges(bins, 'A', 2);
  assert.equal(mapped.length, clips.length);
  for (const [i,row] of mapped.entries()) {
    assert.equal(row.start, i);
    assert.equal(row.end, i+1);
    assert.equal(row.rms_dbfs, -clips[i].source_start);
  }
  assert.ok(reads < 20000, 'must not rescan the entire waveform per cut');
});

test('nested and unsorted transcript cues retain input order, overlaps and copies', () => {
  const {timeline: t} = fixture();
  const clips = [{start:0,end:1,source_start:4},{start:3,end:4,source_start:4}];
  t.project.manual.source_tracks = {A:clips};
  t.getTrackClips = () => clips;
  const rows = [{start:0,end:5,id:'long'}, {start:1,end:2,id:'past'},
    {start:4.5,end:6,id:'end'}, {start:3,end:4.25,id:'start'}];
  assert.deepEqual(Array.from(t.sourceTimelineRanges(rows,'A'), r => [r.id,r.start,r.end]), [
    ['long',0,1],['end',.5,1],['start',0,.25],['long',3,4],['end',3.5,4],['start',3,3.25],
  ]);
});
