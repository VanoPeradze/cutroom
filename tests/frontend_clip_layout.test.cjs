const test = require('node:test');
const assert = require('node:assert/strict');

const mixer = { screenSlot: 'A', cameraSlot: 'B', firstSlot: 'B', primaryRole: 'screen', stackFit: 'cover', screenFit: 'auto' };

test('stacked cards put the camera panel on top, the screen below, as render.py does', async () => {
  const { layoutPanels } = await import('../web/clip-board.js');
  const panels = layoutPanels('stacked', mixer, 270, 480);
  assert.deepEqual(panels.map((p) => p.slot), ['B', 'A']);
  assert.equal(panels[0].rect.h, Math.round(480 * 0.3));
  assert.equal(panels[1].rect.y, panels[0].rect.h);
  assert.equal(panels[0].rect.h + panels[1].rect.h, 480);
  assert.ok(panels.every((p) => p.fit === 'cover'));
  const cameraFirst = layoutPanels('stacked', { ...mixer, primaryRole: 'camera', firstSlot: 'A' }, 270, 480);
  assert.deepEqual(cameraFirst.map((p) => [p.slot, p.rect.h]), [['A', 480 - 336], ['B', 336]]);
});

test('side by side, picture in picture and single-source frames', async () => {
  const { layoutPanels } = await import('../web/clip-board.js');
  const split = layoutPanels('side_by_side', { ...mixer, firstSlot: 'A' }, 385, 216);
  assert.deepEqual(split.map((p) => [p.slot, p.rect.x, p.rect.w, p.fit]), [['A', 0, 192, 'contain'], ['B', 192, 193, 'contain']]);
  const pip = layoutPanels('pip', { ...mixer, pip: { x: .6, y: .7, w: .3, h: .2 } }, 100, 200);
  assert.deepEqual(pip.map((p) => p.slot), ['A', 'B']);
  assert.deepEqual(pip[1].rect, { x: 60, y: 140, w: 30, h: 40 });
  assert.deepEqual(layoutPanels('B', mixer, 10, 20), [{ slot: 'B', rect: { x: 0, y: 0, w: 10, h: 20 }, fit: 'cover' }]);
  assert.equal(layoutPanels('A', { ...mixer, screenFit: 'contain' }, 10, 20)[0].fit, 'contain');
  assert.deepEqual(layoutPanels('black', mixer, 10, 20), []);
});

test('containRect letterboxes a wide source in a tall panel', async () => {
  const { containRect } = await import('../web/clip-board.js');
  assert.deepEqual(containRect(1920, 1080, { x: 0, y: 0, w: 270, h: 480 }), { x: 0, y: (480 - 151.875) / 2, w: 270, h: 151.875 });
});

test('saved Manual ranges use the shared edited-layout clock and routed audio', async () => {
  const { ClipBoard } = await import('../web/clip-board.js');
  const calls = [];
  const board = Object.create(ClipBoard.prototype);
  const scene = { mixer: { ...mixer, audioSlot: 'B' }, at: t => ({ camera: 'stacked', A: 2+t, B: 8+t }) };
  board.options = { composition(clip, range) { calls.push([clip, range]); return scene; } };
  board.stopPreview = () => {};
  board.playComposed = active => { assert.equal(active.composition, scene); assert.equal(active.manual, true); };
  const card = { row: { id:'mclip_000000000001', start_frame:60, end_frame:150, fps:30 },
    media:{hidden:true}, node:{classList:{add(){}}} };
  board.toggleManual(card);
  assert.deepEqual(calls, [[{clock:'edit',start:2,end:5},{start:2,end:5}]]);
  assert.equal(card.media.hidden,false);
  assert.deepEqual(board.playing.composition.at(.5), {camera:'stacked', A:2.5, B:8.5});
});

test('composed playback updates both original mutes at each cut without pausing visible pictures', async t => {
  const {ClipBoard}=await import('../web/clip-board.js');
  const prior=global.requestAnimationFrame;
  t.after(()=>{ if (prior) global.requestAnimationFrame=prior; else delete global.requestAnimationFrame; });
  let draw, frame;
  global.requestAnimationFrame=callback=>{draw=callback;return 1;};
  const video=()=>({paused:true,currentTime:0,readyState:2,getAttribute:()=>'/source',
    play(){this.paused=false;return Promise.resolve();},pause(){this.paused=true;}});
  const board=Object.create(ClipBoard.prototype), a=video(), b=video();
  const card={clip:{start:0,end:10},composition:{mixer:{audioSlot:'A'},at:()=>frame},
    canvas:{getContext:()=>null},progress:{style:{setProperty(){}}}};
  Object.assign(board,{playing:card,previewVideo:a,previewVideoB:b,syncPlayButton(){}});
  board.playComposed(card);
  for(const audio of [{A:0,B:2},{A:null,B:2},{A:0,B:null},{A:null,B:null}]) {
    frame={camera:'stacked',A:0,B:2,audio};draw();
    assert.deepEqual([a.muted,b.muted],[audio.A==null,audio.B==null]);
    assert.equal(a.paused || b.paused,false);
  }
  frame={camera:'A',A:4,B:null,audio:{A:null,B:12}};draw();
  assert.equal(b.currentTime,12); assert.equal(b.paused || b.muted,false);
  frame={camera:'A',A:5,B:null,audio:{A:5,B:null}};draw();
  assert.equal(b.paused && b.muted,true);
});
