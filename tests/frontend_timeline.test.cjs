const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const test = require("node:test");

const source = fs.readFileSync(path.join(__dirname, "../web/timeline.js"), "utf8").replace(/^export /gm, "");
const plain = (value) => JSON.parse(JSON.stringify(value));

test('waveform levels follow edit time, including reused bins and overlapping fades',async()=>{
  const {sourceClipLevel, TimelineView} = await import('../web/timeline.js');
  const clip = {start:4,end:6,source_start:25,video_speed:2,audio_gain:2,fade_in:2,fade_out:2};
  assert.equal(sourceClipLevel(clip,4),0);
  assert.equal(sourceClipLevel(clip,5),.5);
  assert.equal(sourceClipLevel(clip,6),0);
  assert.equal(sourceClipLevel(null,4),1);
  const bins = [{start:24,end:31,rms_dbfs:-20,peak_dbfs:-9}];
  const view = Object.create(TimelineView.prototype);
  view.project={manual:{source_tracks:{A:[clip]}}};
  view.getTrackClips=()=>[clip];
  const map=()=>view.sourceTimelineRanges(bins,'A',0,[clip])[0];
  assert.ok(Math.abs(map().rms_dbfs+26.0206)<.0001);
  assert.equal(view.sourceTimelineRanges(bins,'A')[0].rms_dbfs,-20);
  clip.audio_gain=0;
  assert.equal(map().peak_dbfs,-72);
  clip.audio_gain=1;clip.fade_in=0;clip.fade_out=0;
  assert.equal(map().peak_dbfs,-9);
  assert.equal(bins[0].rms_dbfs,-20);
});

for (const field of ['media_clips','text_clips']) {
  test(`whole-edit gaps exclude time occupied by independent ${field}`,()=>{
    const h=sequenceFixture(),p={sources:{A:{}},manual:{sequence:{duration:9.25},
      source_tracks:{A:[{start:0,end:3},{start:4.25,end:9.25}],B:[]},
      [field]:[{start:3,end:4.25}]}};
    const tracks=(project,slot)=>project.manual.source_tracks[slot];
    assert.deepEqual(plain(h.scope.sequenceGaps(p,tracks)),[]);
    assert.deepEqual(plain(h.scope.sequenceGaps(p,tracks,'A')),[{start:3,end:4.25}]);
    assert.equal(h.scope.sequenceGapClosureIssue(p,[]),'');
  });
}

test('gap cleanup permits downstream layers, but never removes occupied layer time',()=>{
  const h=sequenceFixture(),p={manual:{media_clips:[{start:5,end:6.25}]}};
  assert.equal(h.scope.sequenceGapClosureIssue(p,[{start:1,end:2}]),'');
  assert.match(h.scope.sequenceGapClosureIssue(p,[{start:5.5,end:6}]),/empty on every layer/);
  assert.equal(h.scope.sequenceGapClosureIssue(p,[{start:16.25,end:17.25}]),'');
  assert.equal(h.scope.sequenceGapClosureIssue(p,[{start:1,end:2}],'A'),'');
});

test('gap cleanup preserves reviewed and independently timed transcript captions',()=>{
  const h=sequenceFixture(),gaps=[{start:1,end:2}],p={manual:{}};
  p.caption_alternative_status={active_id:'saved-alternative'};
  assert.match(h.scope.sequenceGapClosureIssue(p,gaps),/alternative caption/);
  assert.equal(h.scope.sequenceGapClosureIssue(p,[]),'');
  assert.equal(h.scope.sequenceGapClosureIssue(p,gaps,'A'),'');
  p.caption_alternative_status={active_id:'original'};
  p.manual.caption_overrides={caption:{text:'Retain this',start_delta:2,end_delta:2}};
  assert.match(h.scope.sequenceGapClosureIssue(p,gaps),/custom timing/);
  p.manual.caption_overrides.caption={text:'Retain this'};
  assert.equal(h.scope.sequenceGapClosureIssue(p,gaps),'');
});

test('caption blocks show whole words or an ellipsis, never unreadable fragments', () => {
  const scope = vm.createContext({ window: { devicePixelRatio: 1 }, ResizeObserver: class { observe() {} }, requestAnimationFrame: () => 1, cancelAnimationFrame() {} });
  vm.runInContext(source + "\nglobalThis.fitCanvasLabel = fitCanvasLabel;", scope);
  const ctx = { measureText: (text) => ({ width: text.length * 6 }) };
  assert.equal(scope.fitCanvasLabel(ctx, 'Speech', 60), 'Speech');
  assert.equal(scope.fitCanvasLabel(ctx, 'Tzuyshens, these people', 60), 'Tzuyshens…');
  assert.equal(scope.fitCanvasLabel(ctx, 'Speech', 13), '', 'too narrow for any readable text');
  assert.equal(scope.fitCanvasLabel(ctx, '   ', 200), '');
});

test('custom titles and captions occupy visible edit-clock lanes without media assets', () => {
  const h=sequenceFixture();h.project.manual.text_clips=[
    {id:'text_one',kind:'title',start:1,end:4,text:'Title'},
    {id:'text_two',kind:'caption',start:2,end:5,text:'שלום'},
  ];h.timeline.draw();
  assert.equal(h.timeline.mediaRows().length,2);
  assert.ok(h.draws.some(row=>row.text==='Text · Title'));
  assert.ok(h.draws.some(row=>row.text==='Caption · שלום'));
  h.timeline.sourceReview=true;assert.equal(h.timeline.mediaRows().length,0);
});

test('custom text trims do not introduce source offsets and are bounded by the edit', () => {
  for(const edge of ['start','end']){
    const h=sequenceFixture();h.project.manual.text_clips=[{id:'text_one',kind:'title',start:2,end:5,text:'Title'}];
    let result;h.timeline.onMediaEdit=(id,patch)=>{result=patch;};
    const top=h.timeline.mediaRows()[0].top+20;
    h.timeline.pointerDown(h.point(edge==='start'?2.01:4.99,top));
    h.timeline.pointerUp(h.point(edge==='start'?0:11,top));
    assert.ok(result);assert.equal(Object.hasOwn(result,'source_start'),false);
    assert.ok((result.start??2)>=0);assert.ok((result.end??5)<=12);
  }
});

test('custom text gestures and delete address the layer even with locked A/B', () => {
  const h=sequenceFixture();h.project.manual.track_locks={A:true,B:true};
  h.project.manual.text_clips=[{id:'text_one',kind:'title',start:2,end:5,text:'Title'}];
  const actions=[];h.timeline.onMediaAction=(action,detail)=>actions.push({action,detail});
  let moved;h.timeline.onMediaEdit=(id,patch)=>{moved=patch;};const top=h.timeline.mediaRows()[0].top+20;
  h.timeline.pointerDown(h.point(3,top));h.timeline.pointerUp(h.point(4,top));assert.ok(moved);
  h.timeline.keyDown({key:'Delete',preventDefault(){},stopPropagation(){}});
  assert.equal(actions[0].detail.clip_id,'text_one');assert.equal(h.edits.length,0);
});

test('custom caption edges are snap targets but the moving caption excludes itself', () => {
  const h=sequenceFixture();h.project.manual.text_clips=[{id:'text_one',kind:'caption',start:1.7,end:2.7,text:'Hello'}];
  assert.ok(h.timeline.snapPoints().some(p=>p.time===1.7&&p.label==='Caption edge'));
  h.timeline.gesture={kind:'media',media:h.project.manual.text_clips[0],snapPlayhead:0};
  assert.equal(h.timeline.snapPoints().some(p=>p.label==='Caption edge'),false);
});

test('selecting a text layer reveals its lane without shifting the time axis', () => {
  const h=sequenceFixture();h.project.manual.text_clips=[{id:'text_one',kind:'caption',start:1,end:3,text:'Hello'}];
  const scroll=h.timeline.scroll;scroll.clientHeight=180;scroll.scrollTop=0;scroll.scrollLeft=33;
  const bottom=h.timeline.mediaRows()[0].bottom;h.timeline.revealMedia('text_one');
  assert.equal(scroll.scrollTop,bottom-180+8);assert.equal(scroll.scrollLeft,33);
  scroll.scrollTop=300;h.timeline.revealMedia('text_one');assert.equal(scroll.scrollTop,h.timeline.mediaRows()[0].top);
  h.timeline.revealMedia('missing');assert.equal(scroll.scrollTop,h.timeline.mediaRows()[0].top);
});

function fixture({ compact = true, width = 600, duration = 12, tracks = false } = {}) {
  const listeners = {}, draws = [], notifications = [], seeks = [], edits = [], layouts = [], captures = new Set();
  const context = new Proxy({
    fillText(text, x, y) { draws.push({ text, x, y }); },
    fillRect(x, y, width, height) { draws.push({ fill: this.fillStyle, x, y, width, height }); },
    strokeRect(x, y, width, height) { draws.push({ outline: true, x, y, width, height }); },
    measureText(text) { return { width: text.length * 6 }; },
    createLinearGradient() { return { addColorStop() {} }; },
  }, { get(target, key) { return key in target ? target[key] : () => {}; } });
  const canvas = {
    style: {}, attrs: {}, getContext: () => context,
    setAttribute(name, value) { this.attrs[name] = value; },
    getBoundingClientRect: () => ({ left: 10, top: 20, width }),
    addEventListener(name, callback) { listeners[name] = callback; },
    setPointerCapture(id) { captures.add(id); },
    hasPointerCapture(id) { return captures.has(id); },
    releasePointerCapture(id) { captures.delete(id); },
    focus() {},
  };
  const scroll = {
    clientWidth: width, scrollLeft: 0, closest: () => compact ? {} : null,
    addEventListener() {}, getBoundingClientRect: () => ({ left: 10, top: 20, width }),
  };
  const scope = vm.createContext({
    window: { devicePixelRatio: 1 },
    ResizeObserver: class { observe() {} },
    requestAnimationFrame: () => 1, cancelAnimationFrame() {},
  });
  vm.runInContext(source + "\nglobalThis.TimelineView = TimelineView; globalThis.editableClips = editableClips;", scope);
  const timeline = new scope.TimelineView(canvas, scroll,
    (time) => seeks.push(time), (selection) => notifications.push(plain(selection)), (edit) => edits.push(plain(edit)),
    { onLayoutSelect: (scene) => layouts.push(plain(scene)),
      ...(tracks ? { getTrackClips: (project, slot) => project.manual?.source_tracks?.[slot] || [] } : {}) });
  const project = {
    id: "fixture", sources: { A: { duration } },
    draft: { keep_ranges: [{ start: 0, end: 5 }, { start: 7, end: duration }], edit_points: [2], cuts: [{ start: 5, end: 7 }] },
  };
  if (tracks) {
    project.sources.B = { duration };
    project.manual = { source_tracks: {
      A: [{ id: "a", start: 0, end: duration, source_start: 0 }],
      B: [{ id: "b1", start: 0, end: 3, source_start: 4 }, { id: "b2", start: 8, end: 12, source_start: 0 }],
    } };
  }
  timeline.setProject(project);
  const event = (time, extra = {}) => ({
    button: 0, pointerId: 1, clientX: 10 + time / duration * width,
    clientY: 20 + (compact ? 85 : 140),
    preventDefault() { this.defaultPrevented = true; },
    stopPropagation() { this.propagationStopped = true; },
    ...extra,
  });
  return { timeline, project, canvas, scroll, listeners, scope, notifications, seeks, edits, layouts, draws, captures, event };
}

function sequenceFixture({ twoSources = true, compact = true, fps = 60 } = {}) {
  const h = fixture({ tracks: true, duration: 30, compact });
  h.project.settings = { fps };
  h.project.manual.sequence = { version: 1, duration: 12 };
  h.project.manual.source_tracks = {
    A: [{ id: "a1", start: 0, end: 3, source_start: 10 }, { id: "a2", start: 3, end: 6, source_start: 15 }, { id: "a3", start: 8, end: 12, source_start: 0 }],
    B: [{ id: "b1", start: 0, end: 4, source_start: 5 }, { id: "b2", start: 5, end: 12, source_start: 15 }],
  };
  if (!twoSources) delete h.project.sources.B;
  h.project.draft = { keep_ranges: [{ start: 0, end: 12 }], cuts: [], camera_plan: [{ start: 0, end: 12, camera: twoSources ? "stacked" : "A" }] };
  h.timeline.setProject(h.project);
  h.point = (time, y = 80, extra = {}) => h.event(time, { clientX: 10 + time * h.timeline.geometry().px, clientY: 20 + y, ...extra });
  return h;
}

function mediaFixture(options = {}) {
  const h = sequenceFixture(options);
  h.project.assets = {
    video: { kind: 'video', name: 'B-roll', duration: 20 },
    image: { kind: 'image', name: 'Diagram', duration: 0 },
    sound: { kind: 'audio', name: 'Sound', duration: 20, waveform: [.1, .5, 1] },
  };
  h.project.manual.media_clips = [{ id: 'visual', asset_id: 'video', start: 2, end: 6, source_start: 3, video_source_start: 5, speed: 2, role: 'effects' }];
  h.mediaEdits = []; h.mediaPreviews = []; h.mediaSelections = []; h.mediaActions = [];
  h.timeline.onMediaEdit = (id, patch) => h.mediaEdits.push({ id, patch: plain(patch) });
  h.timeline.onMediaPreview = (id, patch) => h.mediaPreviews.push({ id, patch: plain(patch) });
  h.timeline.onMediaSelect = id => h.mediaSelections.push(id);
  h.timeline.onMediaAction = (action, payload) => h.mediaActions.push({ action, ...plain(payload) });
  h.mediaPoint = (time, row = 0, extra = {}) => h.point(time, h.timeline.mediaRows()[row].top + 20, extra);
  return h;
}

function mixedMediaFixture() {
  const h = mediaFixture();
  h.project.manual.media_clips.push(
    {id:'image',asset_id:'image',start:6,end:8},
    ...['music','voice','effects'].map(role => ({id:role,asset_id:'sound',role,start:1,end:10,source_start:0})),
  );
  h.project.manual.text_clips = [
    {id:'text_title',kind:'title',start:2,end:9,text:'Title'},
    {id:'text_caption',kind:'caption',start:2,end:9,text:'Caption'},
  ];
  h.project.analysis = {audio_source:'A',transcript:{segments:[{start:10.5,end:11,text:'Speech'}]}};
  return h;
}

test('mixed media rows share display, hit, reveal and caption geometry after zoom and vertical scrolling', () => {
  const h = mixedMediaFixture(), before = JSON.stringify(h.project);
  h.timeline.zoom = 4; h.scroll.scrollLeft = 150; h.scroll.scrollTop = 200; h.scroll.clientHeight = 180;
  const geometry = plain(h.timeline.geometry());
  h.canvas.getBoundingClientRect = () => ({left:10-h.scroll.scrollLeft,top:20-h.scroll.scrollTop,width:h.timeline.geometry().width});
  const rows = h.timeline.mediaRows();
  assert.deepEqual(plain(rows.map(row => [row.label,row.height])), [
    ['VIDEO / IMAGE',60],['MUSIC',56],['VOICEOVER',56],['EFFECTS',56],['TEXT',44],['CAPTIONS',44],
  ]);
  assert.equal(rows[0].top,230);
  for (let index=1;index<rows.length;index++) assert.equal(rows[index].top,rows[index-1].bottom);
  const point = y => ({clientX:h.canvas.getBoundingClientRect().left+4*geometry.px,clientY:h.canvas.getBoundingClientRect().top+y});
  for (const row of rows) assert.equal(h.timeline.mediaAtEvent(point((row.top+row.bottom)/2)).row.group,row.group);
  assert.equal(h.timeline.mediaAtEvent(point(rows[0].bottom)).clip.id,'music','shared vertical endpoint belongs to the following row');
  assert.equal(h.timeline.mediaAtEvent(point(rows.at(-1).bottom)),null,'automatic captions remain outside selectable media rows');
  h.timeline.draw();
  assert.equal(h.canvas.style.height,'576px');
  assert.equal(h.timeline.mediaLayout().caption.top,546);
  const caption = h.draws.find(draw => draw.fill === '#141d24');
  assert.equal(caption.y,546); assert.equal(caption.height,28);
  h.timeline.revealMedia('text_caption'); assert.equal(h.scroll.scrollTop,546-180+8);
  assert.equal(h.scroll.scrollLeft,150); assert.deepEqual(plain(h.timeline.geometry()),geometry);
  assert.equal(JSON.stringify(h.project),before,'display operations leave A/B provenance and edit state unchanged');
  h.project.manual.media_clips=[];h.project.manual.text_clips=[];
  assert.equal(h.timeline.mediaLayout().caption.top,230,'caption-only projects use the base source-row boundary');
});

test('larger visual rows preserve thumbnail aspect ratio and keep clip outlines and handles inside the row', () => {
  const h = mediaFixture(), ctx = h.canvas.getContext('2d'), images = [];
  h.project.assets.video.thumbnail_url='/thumbnail';
  h.timeline.mediaImages=new Map([['/thumbnail',{width:160,height:90}]]);
  h.timeline.mediaSelection='visual';
  ctx.drawImage=(image,x,y,width,height)=>images.push({x,y,width,height});
  h.timeline.draw();
  const row=h.timeline.mediaRows()[0];
  assert.ok(images.length); assert.ok(images.every(image => Math.abs(image.width/image.height-16/9)<1e-8));
  assert.ok(images.every(image => image.y>=row.top && image.y+image.height<=row.bottom));
  const outline=h.draws.find(draw=>draw.outline && draw.y===row.top+1.5);
  assert.ok(outline && outline.y+outline.height<row.bottom);
  const handles=h.draws.filter(draw=>draw.fill==='#fff' && draw.width===3);
  assert.equal(handles.length,2);assert.ok(handles.every(handle=>handle.y>=row.top+18 && handle.y+handle.height<row.bottom));
});

test('all row labels stay pinned over selection and offscreen clips while hover and playhead remain above them', () => {
  const h=mixedMediaFixture(), before=JSON.stringify(h.project), ctx=h.canvas.getContext('2d');
  h.timeline.zoom=4;h.scroll.scrollLeft=1500;h.project.manual.track_locks={A:true};
  h.timeline.selection={start:0,end:12};h.timeline.hoverTime=1501/h.timeline.geometry().px;
  h.timeline.playhead=h.timeline.hoverTime;
  const original=h.timeline.drawPlayhead;
  h.timeline.drawPlayhead=function(...args){h.draws.push({event:'playhead'});return original.apply(this,args);};
  h.timeline.draw();
  const selectionIndex=h.draws.findIndex(draw=>draw.fill==='rgba(68,185,198,.14)');
  const hoverIndex=h.draws.findIndex(draw=>draw.fill==='#f4f7f7');
  const playheadIndex=h.draws.findIndex(draw=>draw.event==='playhead');
  const expected=['VIDEO A · LOCKED','VIDEO B','LAYOUT','AUDIO','VIDEO / IMAGE','MUSIC','VOICEOVER','EFFECTS','TEXT','CAPTIONS'];
  for(const text of expected) {
    const labels=h.draws.map((draw,index)=>({...draw,index})).filter(draw=>draw.text===text);
    assert.ok(labels.length,`${text} remains identifiable even without a visible clip`);
    assert.ok(labels.every(label=>label.index>selectionIndex && label.index<hoverIndex && label.index<playheadIndex));
    assert.ok(labels.every(label=>label.x>=1509 && label.x<=1510));
  }
  assert.equal(ctx.strokeStyle,'#1bd9ce','playhead has the final functional marker paint');
  delete h.project.manual.track_locks;
  assert.equal(JSON.stringify(h.project),before);
});

test('hover operation labels stay inside both scrolled edges and clip long text in a narrow viewport', () => {
  const h=sequenceFixture(),ctx=h.canvas.getContext('2d');h.timeline.zoom=4;h.scroll.scrollLeft=900;
  const clips=[];ctx.rect=(x,y,width,height)=>clips.push({x,y,width,height});
  for(const width of [600,45]) {
    h.scroll.clientWidth=width;
    const {px}=h.timeline.geometry();
    for(const x of [901,900+width-1]) {
      h.draws.length=0;clips.length=0;
      h.timeline.gesture={kind:'move',target:'edit',moveStart:x/px};
      h.timeline.drawHover(ctx,x/px,px,230);
      const box=h.draws.find(draw=>draw.fill==='#f4f7f7');
      assert.ok(box.x>=902 && box.x+box.width<=900+width-2);
      assert.ok(clips.some(clip=>clip.x===box.x && clip.width===box.width),'operation text is clipped to its visible box');
      if(width===45) assert.equal(box.width,41);
    }
  }
});

test('snap includes other source and added-media edges without changing the edit target', () => {
  const h = mediaFixture(); h.timeline.setEditTarget('A'); h.timeline.setSnapping(true);
  assert.equal(h.timeline.snappedTime(4.06, {}), 4);
  assert.equal(h.timeline.snapGuide.label, 'B edit');
  assert.equal(h.timeline.snappedTime(2.06, {}), 2);
  assert.equal(h.timeline.snapGuide.label, 'Media edge');
  h.project.assets.video.kind = 'audio';
  h.timeline.snappedTime(2.06, {}); assert.equal(h.timeline.snapGuide.label, 'Audio edge');
  assert.equal(h.timeline.editTarget, 'A');
});

for (const tool of ['select','move','blade','remove_between']) test(`locked A rejects ${tool} gestures but keeps seeking and selection`, () => {
  const h=sequenceFixture(); h.project.manual.track_locks={A:true}; h.timeline.setEditTarget('A'); h.timeline.setTool(tool);
  h.timeline.selectRange(0,3);
  const original=JSON.stringify(h.project);
  h.timeline.pointerDown(h.point(1,60)); h.timeline.pointerUp(h.point(5,60));
  assert.deepEqual(h.edits,[]); assert.ok(h.seeks.length); assert.ok(h.timeline.selection);
  assert.equal(h.timeline.canSplitAt(1),false); assert.equal(h.timeline.cutOutAt(1),false);
  assert.equal(JSON.stringify(h.project),original);
  h.timeline.draw(); assert.ok(h.draws.some(d=>d.text==='VIDEO A · LOCKED'));
});

test('Together never silently skips a locked track, while an unlocked B can split', () => {
  const h=sequenceFixture(); h.project.manual.track_locks={A:true};
  assert.equal(h.timeline.canSplitAt(1),false);
  h.timeline.setEditTarget('B'); assert.equal(h.timeline.canSplitAt(1),true);
  h.timeline.setTool('blade'); h.timeline.pointerDown(h.point(1,110)); h.timeline.pointerUp(h.point(1,110));
  assert.equal(h.edits[0].target,'B');
});

test('source locks do not block dragging added media or ruler seeking', () => {
  const h=mediaFixture(); h.project.manual.track_locks={A:true,B:true};
  h.timeline.pointerDown(h.point(4,15)); h.timeline.pointerUp(h.point(5,15));
  assert.equal(h.seeks.at(-1),5);
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5));
  assert.equal(h.mediaEdits[0].patch.start,3);
});

test('display padding is not a snap destination, and Alt keeps free selection', () => {
  const h = sequenceFixture(); h.timeline.setSnapping(true);
  const tail = h.timeline.geometry().duration - .03;
  assert.equal(h.timeline.snappedTime(tail, {}), tail);
  assert.equal(h.timeline.snapGuide, null);
  h.timeline.playhead = 6.5;
  assert.equal(h.timeline.snappedTime(6.56, {}), 6.5);
  assert.equal(h.timeline.snapGuide.label, 'Playhead');
  assert.equal(h.timeline.snappedTime(6.56, {altKey:true}), 6.56);
  assert.equal(h.timeline.snapGuide, null);
});

test('trim snaps to the pre-drag playhead and commits only on release', () => {
  const h = sequenceFixture(); h.timeline.setEditTarget('A'); h.timeline.setSnapping(true);
  h.timeline.playhead = 7; h.timeline.onSeek = time => h.timeline.setPlayhead(time);
  h.timeline.selectRange(3, 6); const saved = JSON.stringify(h.project);
  h.timeline.pointerDown(h.point(6, 60));
  assert.equal(h.timeline.playhead, 6, 'preview seek still works');
  h.timeline.pointerMove(h.point(7.08, 60));
  assert.equal(h.timeline.gesture.trimTime, 7);
  assert.equal(h.timeline.snapGuide.label, 'Playhead');
  h.timeline.draw();
  assert.ok(h.draws.some(d => d.text === 'Snap · Playhead'));
  assert.ok(h.draws.some(d => d.text === 'Trim end · 00:00:07:00'));
  assert.deepEqual(h.edits, []); assert.equal(JSON.stringify(h.project), saved);
  h.timeline.pointerUp(h.point(7.08, 60));
  assert.equal(h.edits[0].time, 7); assert.equal(h.edits[0].slot, 'A');
  assert.equal(h.timeline.snapGuide, null);
});

test('source/neighbor limits override snap and trim feedback shows the allowed edge', () => {
  const h = sequenceFixture(); h.timeline.setEditTarget('A'); h.timeline.setSnapping(true);
  h.timeline.playhead = 9; h.timeline.selectRange(3, 6);
  h.timeline.pointerDown(h.point(6, 60)); h.timeline.pointerMove(h.point(9.04, 60));
  assert.equal(h.timeline.gesture.trimTime, 8);
  assert.equal(h.timeline.snapGuide, null);
  h.timeline.draw(); assert.ok(h.draws.some(d => d.text === 'Trim end · 00:00:08:00'));
  h.timeline.keyDown({key:'Escape',preventDefault(){},stopPropagation(){}});
  assert.deepEqual(plain(h.timeline.selection), {start:3,end:6}); assert.deepEqual(h.edits, []);
});

test('source handles cannot be extended by snapping beyond the original recording', () => {
  const h = sequenceFixture(); h.timeline.setEditTarget('A'); h.timeline.setSnapping(true);
  h.project.manual.source_tracks.A[1].source_start = 27;
  h.timeline.playhead = 7; h.timeline.selectRange(3, 6);
  h.timeline.pointerDown(h.point(6, 60)); h.timeline.pointerUp(h.point(7.04, 60));
  assert.deepEqual(h.edits, []); assert.equal(h.timeline.snapGuide, null);
});

test('range handle minimum length cannot advertise a snap to its fixed opposite edge', () => {
  const h = sequenceFixture(); h.timeline.setSnapping(true); h.timeline.setTool('range');
  h.timeline.playhead = 7; h.timeline.selectRange(2, 7);
  h.timeline.pointerDown(h.point(2, 60)); h.timeline.pointerMove(h.point(7, 60));
  assert.equal(h.timeline.selection.start, 7-1/60);
  assert.equal(h.timeline.snapGuide, null); assert.deepEqual(h.edits, []);
});

test('snap distance is screen-pixel based at multiple zooms and prefers the nearest target', () => {
  const h = sequenceFixture(); h.timeline.setSnapping(true); h.timeline.playhead = 6.5;
  for (const zoom of [1,4,16]) {
    h.timeline.zoom = zoom; const px = h.timeline.geometry().px;
    assert.equal(h.timeline.snappedTime(6.5+7/px, {}), 6.5);
    assert.equal(h.timeline.snappedTime(6.5+9/px, {}), 6.5+9/px);
  }
  h.timeline.zoom = 1; h.timeline.playhead = 4;
  h.timeline.snappedTime(4.02, {}); assert.equal(h.timeline.snapGuide.label, 'Playhead', 'playhead wins an identical-position tie');
  h.timeline.setSnapping(false); assert.equal(h.timeline.snapGuide, null);
});

test('ripple reorder snap anchors use the remaining track clock, not removed footage', () => {
  const h = sequenceFixture(); h.timeline.setEditTarget('A'); h.timeline.setSnapping(true);
  h.timeline.pointerDown(h.point(1, 60));
  const points = plain(h.timeline.snapPoints());
  assert.ok(points.some(p => p.label === 'A edit' && p.time === 5), 'old A start 8 becomes 5 after removing 0..3');
  assert.ok(points.some(p => p.label === 'B edit' && p.time === 4), 'B remains fixed in A-only mode');
  h.timeline.pointerUp(h.point(6.08, 60));
  assert.equal(h.edits[0].start, 5); assert.equal(h.edits[0].slot, 'A');
});

test('Together reorder does not remap independent added-media snap targets', () => {
  const h = mediaFixture(); h.timeline.setSnapping(true);
  h.timeline.pointerDown(h.point(1, 60));
  const mediaPoints = plain(h.timeline.snapPoints()).filter(p => p.label === 'Media edge').map(p => p.time);
  assert.deepEqual(mediaPoints, [2, 6]);
});

for (const edge of ['start', 'end', 'body']) {
  test(`added media ${edge} snaps without changing source footage and clears on cancel`, () => {
    const h = mediaFixture(); h.timeline.setSnapping(true); h.timeline.playhead = 7;
    const saved = JSON.stringify(h.project);
    const from = edge === 'start' ? 2 : edge === 'end' ? 5.99 : 4;
    const to = edge === 'start' ? 3.06 : edge === 'end' ? 7.05 : 5.06;
    h.timeline.pointerDown(h.mediaPoint(from)); h.timeline.pointerMove(h.mediaPoint(to));
    assert.equal(h.timeline.gesture.patch[edge === 'start' ? 'start' : 'end'], edge === 'start' ? 3 : 7);
    assert.ok(h.timeline.snapGuide);
    assert.equal(JSON.stringify(h.project), saved); assert.deepEqual(h.mediaEdits, []);
    h.timeline.pointerCancel({pointerId:1});
    assert.equal(h.timeline.snapGuide, null); assert.deepEqual(h.mediaEdits, []);
    assert.equal(h.mediaPreviews.at(-1).patch, null);
  });
}

test('media body snap excludes its own edges and can align its trailing edge', () => {
  const h = mediaFixture(); h.timeline.setSnapping(true); h.timeline.playhead = 7;
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5.06));
  assert.equal(h.mediaEdits[0].patch.start, 3); assert.equal(h.mediaEdits[0].patch.end, 7);
  assert.equal(h.timeline.snapGuide, null);
});

for (const offset of [0, .025]) for (const position of [3.06, 5, 7.05]) {
  test(`Snap-on media selection at ${position} with ${offset} jitter is not an edit`, () => {
    const h = mediaFixture(); h.timeline.setSnapping(true);
    Object.assign(h.project.manual.media_clips[0], {start:3.06,end:7.06});
    h.timeline.pointerDown(h.mediaPoint(position)); h.timeline.pointerUp(h.mediaPoint(position+offset));
    assert.deepEqual(h.mediaEdits, []);
    assert.equal(h.timeline.mediaSelection, 'visual'); assert.equal(h.timeline.snapGuide, null);
  });
}

test('frame readout distinguishes neighboring frames at every supported output rate', () => {
  const h = sequenceFixture();
  for (const fps of [24,25,30,50,60]) {
    const value = vm.runInContext(`formatFrameTime(${1/fps}, ${fps})`, h.scope);
    assert.equal(value, '00:00:00:01');
    assert.equal(vm.runInContext(`formatFrameTime(${60-1/fps}, ${fps})`, h.scope), `00:00:59:${fps-1}`);
  }
  assert.equal(vm.runInContext('formatFrameTime(3600, 60)', h.scope), '01:00:00:00');
  assert.equal(vm.runInContext('formatFrameTime(NaN)', h.scope), '00:00:00:00');
  h.timeline.setPlayhead(1/60);
  assert.equal(h.canvas.attrs['aria-valuetext'], '00:00:00:01 at 60 FPS');
  assert.equal(Number(h.canvas.attrs['aria-valuenow']), 1/60);
});

test('media rows pack nonoverlapping visuals and keep overlapping clips and audio groups distinct', () => {
  const h = mediaFixture();
  h.project.manual.media_clips = [
    { id: 'v1', asset_id: 'video', start: 1, end: 4, speed: 1 },
    { id: 'image', asset_id: 'image', start: 4, end: 6, speed: 1 },
    { id: 'v2', asset_id: 'video', start: 3, end: 5, speed: 1 },
    { id: 'music', asset_id: 'sound', start: 0, end: 6, role: 'music', speed: 1 },
    { id: 'voice', asset_id: 'sound', start: 2, end: 3, role: 'voice', speed: 1 },
    { id: 'missing', asset_id: 'unknown', start: 0, end: 12 },
  ];
  const before = JSON.stringify(h.project), rows = plain(h.timeline.mediaRows());
  assert.deepEqual(rows.map(row => [row.group, row.clips.map(clip => clip.id)]), [
    ['visual', ['v1', 'image']], ['visual', ['v2']], ['music', ['music']], ['voice', ['voice']],
  ]);
  assert.deepEqual(rows.map(row => [row.top, row.bottom]), [[230,290],[290,350],[350,406],[406,462]]);
  assert.equal(h.timeline.mediaAtEvent(h.mediaPoint(4, 0)).clip.id, 'image', 'shared endpoint belongs to following clip');
  assert.equal(h.timeline.mediaAtEvent(h.mediaPoint(3.5, 1)).clip.id, 'v2');
  assert.equal(h.timeline.mediaAtEvent(h.mediaPoint(6, 0)), null);
  assert.equal(h.timeline.mediaAtEvent(h.point(3, 229)), null, 'base track never hits added media');
  assert.equal(JSON.stringify(h.project), before);
  h.timeline.sourceReview = true;
  assert.deepEqual(plain(h.timeline.mediaRows()), []);
});

for (const twoSources of [false, true]) {
  test(`media rows and captions expand the canvas below ${twoSources ? 'both sources' : 'source A'}`, () => {
    const h = mediaFixture({ twoSources });
    h.project.settings.captions = true;
    h.project.analysis = { audio_source: 'A', transcript: { segments: [{ start: 10.5, end: 14, text: 'Speech' }] } };
    h.timeline.draw();
    const base = twoSources ? 230 : 174;
    assert.equal(h.canvas.style.height, `${base + 60 + 30}px`);
    assert.equal(h.canvas.height, base + 60 + 30);
    const caption = h.draws.find(draw => draw.text === 'Speech');
    assert.ok(caption);
    assert.equal(caption.y, base + 60 + 17);
    const captionBlock = h.draws.find(draw => draw.fill === '#6b5722');
    assert.ok(Math.abs(captionBlock.x - (.5 * h.timeline.geometry().px + 1)) < 1e-8, 'captions follow original speech mapping');
    assert.ok(caption.x >= 70, 'caption text leaves room for its pinned row label');
    assert.equal(h.timeline.mediaAtEvent(h.point(.75, base + 60 + 12)), null, 'caption lane is not a media clip');
    h.project.settings.captions = false;
    h.timeline.draw();
    assert.equal(h.canvas.height, base + 60 + 30, 'burned captions remain visible without SRT export');
    h.project.settings.burn_captions = false;
    h.timeline.draw();
    assert.equal(h.canvas.height, base + 60);
  });
}

test('media drag previews and commits only the added clip while preserving source lanes', () => {
  const h = mediaFixture(), before = JSON.stringify(h.project);
  h.timeline.pointerDown(h.mediaPoint(4));
  assert.deepEqual(h.mediaSelections, ['visual']);
  assert.equal(h.timeline.gesture.kind, 'media');
  h.timeline.pointerMove(h.mediaPoint(7));
  assert.equal(h.mediaPreviews.at(-1).id, 'visual');
  assert.ok(Math.abs(h.mediaPreviews.at(-1).patch.start - 5) < 1e-8);
  assert.equal(h.mediaPreviews.at(-1).patch.end, 9);
  h.timeline.pointerUp(h.mediaPoint(7));
  assert.equal(h.mediaEdits.length, 1);
  assert.equal(h.mediaEdits[0].id, 'visual');
  assert.ok(Math.abs(h.mediaEdits[0].patch.start - 5) < 1e-8);
  assert.equal(h.mediaEdits[0].patch.end, 9);
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
  assert.deepEqual(h.edits, []);
  assert.equal(h.captures.size, 0);
  assert.equal(JSON.stringify(h.project), before);
});

test('media edge trim keeps independent picture and audio in-points', () => {
  const h = mediaFixture(), before = JSON.stringify(h.project);
  h.timeline.pointerDown(h.mediaPoint(2.01));
  assert.equal(h.timeline.gesture.edge, 'start');
  h.timeline.pointerMove(h.mediaPoint(3.01));
  assert.ok(Math.abs(h.mediaPreviews.at(-1).patch.video_source_start - 7) < 1e-8);
  h.timeline.pointerUp(h.mediaPoint(3.01));
  const patch = h.mediaEdits[0].patch;
  assert.ok(Math.abs(patch.start - 3) < 1e-8);
  assert.ok(Math.abs(patch.source_start - 4) < 1e-8);
  assert.equal('video_source_start' in patch, false, 'the server derives picture time; public update must not send the private field');
  assert.equal(JSON.stringify(h.project), before);
  const tail = mediaFixture();
  tail.timeline.pointerDown(tail.mediaPoint(5.99));
  assert.equal(tail.timeline.gesture.edge, 'end');
  tail.timeline.pointerMove(tail.mediaPoint(7.99));
  tail.timeline.pointerUp(tail.mediaPoint(7.99));
  assert.ok(Math.abs(tail.mediaEdits[0].patch.end - 8) < 1e-8);
});

test('media release uses its final position even when the browser coalesces pointer moves', () => {
  const h = mediaFixture();
  h.timeline.pointerDown(h.mediaPoint(4));
  h.timeline.pointerUp(h.mediaPoint(7));
  assert.equal(h.mediaEdits.length, 1);
  assert.equal(h.mediaEdits[0].id, 'visual');
  assert.ok(Math.abs(h.mediaEdits[0].patch.start - 5) < 1e-8);
  assert.equal(h.mediaEdits[0].patch.end, 9);
});

test('foreign pointers cannot preview or commit a media gesture', () => {
  const h = mediaFixture();
  h.timeline.pointerDown(h.mediaPoint(4));
  h.timeline.pointerMove(h.mediaPoint(7, 0, { pointerId: 2 }));
  h.timeline.pointerUp(h.mediaPoint(7, 0, { pointerId: 2 }));
  assert.ok(h.timeline.gesture);
  assert.deepEqual(h.mediaPreviews, []);
  assert.deepEqual(h.mediaEdits, []);
  h.timeline.pointerCancel(h.mediaPoint(4));
  assert.equal(h.captures.size, 0);
});

test('cancelled media drag clears the preview and preserves the existing edit selection', () => {
  const h = mediaFixture();
  h.timeline.setSelection({ start: 1, end: 2 }, false, true);
  h.timeline.pointerDown(h.mediaPoint(4));
  h.timeline.pointerMove(h.mediaPoint(7));
  h.timeline.pointerCancel(h.mediaPoint(7));
  assert.deepEqual(plain(h.timeline.selection), { start: 1, end: 2 });
  assert.equal(h.timeline.selectionIsRange, true);
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
  assert.deepEqual(h.mediaEdits, []);
  assert.equal(h.timeline.gesture, null);
});

test('media split and delete target only the selected added clip and honor the busy guard', () => {
  const h = mediaFixture();
  h.timeline.setTool('blade');
  h.timeline.pointerDown(h.mediaPoint(4));
  h.timeline.pointerUp(h.mediaPoint(4));
  assert.deepEqual(h.mediaActions, [{ action: 'media_split', clip_id: 'visual', time: 4 }]);
  h.timeline.keyDown(h.event(0, { key: 'Delete' }));
  assert.deepEqual(h.mediaActions.at(-1), { action: 'media_remove', clip_id: 'visual' });
  h.timeline.canEdit = () => false;
  h.timeline.pointerDown(h.mediaPoint(4));
  h.timeline.keyDown(h.event(0, { key: 'Delete' }));
  assert.equal(h.mediaActions.length, 2);
  assert.deepEqual(h.edits, []);
});

test('media trims obey the backend minimum and cannot extend beyond original sound samples', () => {
  const tail = mediaFixture();
  tail.project.assets.video.duration = 7; // Source in 3 + existing span 4 already reaches EOF.
  tail.timeline.pointerDown(tail.mediaPoint(5.99));
  tail.timeline.pointerUp(tail.mediaPoint(10));
  assert.deepEqual(tail.mediaEdits, [], 'a clamped unchanged edge needs no save');
  const shortest = mediaFixture();
  shortest.timeline.pointerDown(shortest.mediaPoint(5.99));
  shortest.timeline.pointerUp(shortest.mediaPoint(0));
  assert.ok(Math.abs(shortest.mediaEdits[0].patch.end - 2.08) < 1e-8);
  const head = mediaFixture();
  head.timeline.pointerDown(head.mediaPoint(2.01));
  head.timeline.pointerUp(head.mediaPoint(10));
  assert.ok(Math.abs(head.mediaEdits[0].patch.start - 5.92) < 1e-8);
  assert.ok(Math.abs(head.mediaEdits[0].patch.source_start - 6.92) < 1e-8);
});

test('image trims can reveal earlier timeline time and shortening clips keeps fades inside the span', () => {
  const image = mediaFixture();
  image.project.manual.media_clips[0] = { id: 'visual', asset_id: 'image', start: 2, end: 6, source_start: 0, speed: 1 };
  image.timeline.pointerDown(image.mediaPoint(2.01));
  image.timeline.pointerUp(image.mediaPoint(0));
  assert.deepEqual(image.mediaEdits, [{ id: 'visual', patch: { start: 0 } }]);
  const sound = mediaFixture();
  Object.assign(sound.project.manual.media_clips[0], { fade_in: 1, fade_out: 1 });
  sound.timeline.pointerDown(sound.mediaPoint(5.99));
  sound.timeline.pointerUp(sound.mediaPoint(2.99));
  const patch = sound.mediaEdits[0].patch;
  assert.ok(Math.abs(patch.end - 3) < 1e-8);
  assert.ok(Math.abs(patch.fade_in - .5) < 1e-8);
  assert.ok(Math.abs(patch.fade_out - .5) < 1e-8);
});

test('a plain media click does not save and protected keyboard events cannot remove the clip', () => {
  const h = mediaFixture();
  h.timeline.pointerDown(h.mediaPoint(4));
  h.timeline.pointerUp(h.mediaPoint(4));
  assert.deepEqual(h.mediaEdits, []);
  for (const extra of [{ defaultPrevented: true }, { isComposing: true }, { repeat: true }, { ctrlKey: true }, { metaKey: true }, { altKey: true }]) {
    h.timeline.keyDown(h.event(0, { key: 'Delete', ...extra }));
  }
  h.timeline.editPending = true;
  h.timeline.keyDown(h.event(0, { key: 'Delete' }));
  assert.deepEqual(h.mediaActions, []);
});

test('media blade rejects fragments shorter than .08 seconds and releases pointer capture', () => {
  const h = mediaFixture();
  h.timeline.setTool('blade');
  for (const time of [2.02, 5.98]) {
    h.timeline.pointerDown(h.mediaPoint(time));
    h.timeline.pointerUp(h.mediaPoint(time));
  }
  assert.deepEqual(h.mediaActions, []);
  assert.equal(h.captures.size, 0);
});

test('media Blade previews and commits the same output frame only on release, independently of A/B locks', () => {
  const h = mediaFixture({ fps: 30 }), before = JSON.stringify(h.project), checked = [];
  h.project.manual.track_locks = { A: true, B: true };
  h.timeline.mediaSplitIssue = (id, time) => { checked.push([id, time]); return ''; };
  h.timeline.setTool('blade');
  h.timeline.pointerMove(h.mediaPoint(4.019));
  assert.equal(h.canvas.style.cursor, 'crosshair');
  assert.match(h.canvas.title, /Split only this media at 00:00:04:01.*duration stays unchanged/);
  h.timeline.pointerDown(h.mediaPoint(4.019));
  assert.equal(h.timeline.gesture.kind, 'media_blade');
  assert.equal(h.mediaActions.length, 0, 'pressing the mouse is not yet an edit');
  h.timeline.pointerUp(h.mediaPoint(4.019));
  assert.deepEqual(h.mediaActions, [{ action: 'media_split', clip_id: 'visual', time: 121 / 30 }]);
  assert.ok(checked.length >= 3 && checked.every(([id, time]) => id === 'visual' && time === 121 / 30));
  assert.equal(h.captures.size, 0); assert.equal(h.edits.length, 0);
  delete h.project.manual.track_locks;
  assert.equal(JSON.stringify(h.project), before, 'Blade delegates one action, never mutates the saved edit');
});

test('TimelineView accepts the host media Split readiness callback', () => {
  const h = mediaFixture(), callback = () => 'Guarded by the host';
  const timeline = new h.scope.TimelineView(h.canvas, h.scroll, null, null, null, { mediaSplitIssue: callback });
  assert.equal(timeline.mediaSplitIssue, callback);
});

test('media Blade uses the original source clock outside sequence mode', () => {
  const h = mediaFixture(); delete h.project.manual.sequence;
  h.timeline.setTool('blade'); h.timeline.pointerDown(h.mediaPoint(4.019)); h.timeline.pointerUp(h.mediaPoint(4.019));
  assert.ok(Math.abs(h.mediaActions[0].time - 4.019) < 1e-9);
});

test('media Blade minimum pieces are checked after frame rounding', () => {
  for (const [time, accepted] of [[2.07, false], [2.084, true], [5.93, false]]) {
    const h = mediaFixture(); h.timeline.setTool('blade');
    h.timeline.pointerDown(h.mediaPoint(time)); h.timeline.pointerUp(h.mediaPoint(time));
    assert.equal(h.mediaActions.length, accepted ? 1 : 0);
  }
});

test('media Blade explains host safeguards and keeps feedback visible after vertical and horizontal scrolling', () => {
  const h = mediaFixture(), issue = 'The split is inside an audio fade. Choose a point after the fade has finished.';
  h.timeline.mediaSplitIssue = () => issue; h.timeline.setTool('blade');
  h.timeline.pointerMove(h.mediaPoint(4));
  assert.equal(h.canvas.style.cursor, 'not-allowed'); assert.equal(h.canvas.title, issue);
  h.scroll.scrollLeft = 190; h.scroll.scrollTop = 170; h.scroll.clientWidth = 180;
  h.draws.length = 0; h.timeline.drawHover(h.canvas.getContext('2d'), 4, h.timeline.geometry().px, 400);
  const label = h.draws.find(draw => String(draw.text).includes('Split blocked:'));
  const box = h.draws.find(draw => draw.fill === '#f4f7f7');
  assert.ok(label.text.includes(issue)); assert.equal(box.y, 174);
  assert.ok(box.x >= 192 && box.x + box.width <= 368);
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(4));
  assert.deepEqual(h.mediaActions, []);
});

test('media Blade identifies audio, titles and custom captions without redirecting to footage', () => {
  for (const [kind, expected] of [['audio', 'audio'], ['title', 'title'], ['caption', 'text caption']]) {
    const h = mediaFixture();
    if (kind === 'audio') h.project.manual.media_clips[0].asset_id = 'sound';
    else { h.project.manual.media_clips = []; h.project.manual.text_clips = [{ id: 'text_one', kind, start: 2, end: 6, text: 'Read me' }]; }
    h.timeline.mediaSplitIssue = () => ''; h.timeline.setTool('blade');
    h.timeline.pointerMove(h.mediaPoint(4));
    assert.match(h.canvas.title, new RegExp(`Split only this ${expected}`));
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(4));
    assert.equal(h.mediaActions[0].clip_id, kind === 'audio' ? 'visual' : 'text_one');
    assert.equal(h.edits.length, 0);
  }
});

test('media Blade cancels Escape, pointer cancellation, tool changes and project refresh without altering the range', () => {
  for (const cancel of [h => h.timeline.keyDown(h.event(0, { key: 'Escape' })),
    h => h.timeline.pointerCancel(h.mediaPoint(4)), h => h.listeners.lostpointercapture(h.mediaPoint(4)),
    h => h.timeline.setTool('select'), h => h.timeline.setProject({ ...h.project, revision: 2 })]) {
    const h = mediaFixture(); h.timeline.setSelection({ start: 1, end: 2 }, false, true); h.timeline.setTool('blade');
    h.timeline.pointerDown(h.mediaPoint(4)); cancel(h); h.timeline.pointerUp(h.mediaPoint(4));
    assert.equal(h.mediaActions.length, 0); assert.equal(h.timeline.gesture, null); assert.equal(h.captures.size, 0);
  }
  const h = mediaFixture(); h.timeline.setSelection({ start: 1, end: 2 }, false, true); h.timeline.setTool('blade');
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.keyDown(h.event(0, { key: 'Escape' }));
  assert.deepEqual(plain(h.timeline.selection), { start: 1, end: 2 }); assert.equal(h.timeline.selectionIsRange, true);
});

test('media Blade does not split on a drag or a release outside its original occurrence', () => {
  for (const release of [h => h.mediaPoint(5), h => h.point(4, 40)]) {
    const h = mediaFixture(); h.timeline.setTool('blade'); h.timeline.pointerDown(h.mediaPoint(4));
    h.timeline.pointerMove(release(h)); assert.equal(h.canvas.style.cursor, 'not-allowed');
    assert.match(h.canvas.title, /Split cancelled/); h.timeline.pointerUp(release(h));
    assert.equal(h.mediaActions.length, 0); assert.equal(h.mediaEdits.length, 0); assert.equal(h.captures.size, 0);
  }
});

test('foreign pointers cannot commit or cancel media Blade', () => {
  const h = mediaFixture(); h.timeline.setTool('blade'); h.timeline.pointerDown(h.mediaPoint(4));
  h.timeline.pointerMove(h.mediaPoint(5, 0, { pointerId: 2 })); h.timeline.pointerUp(h.mediaPoint(4, 0, { pointerId: 2 }));
  h.timeline.pointerCancel(h.mediaPoint(4, 0, { pointerId: 2 })); assert.ok(h.timeline.gesture);
  h.timeline.pointerUp(h.mediaPoint(4)); assert.equal(h.mediaActions.length, 1);
});

test('media Blade revalidates host readiness, current occurrence and busy state at release', () => {
  for (const change of [h => { h.timeline.mediaSplitIssue = () => 'Motion must not restart.'; },
    h => { h.timeline.canEdit = () => false; }, h => { h.timeline.editPending = true; },
    h => { h.project.manual.media_clips = []; }]) {
    const h = mediaFixture(); h.timeline.mediaSplitIssue = () => ''; h.timeline.setTool('blade');
    const point = h.mediaPoint(4);
    h.timeline.pointerDown(point); change(h); h.timeline.pointerUp(point);
    assert.equal(h.mediaActions.length, 0); assert.equal(h.captures.size, 0);
  }
});

test('unknown or failed host Split readiness fails closed instead of offering a false safe cut', () => {
  for (const callback of [() => undefined, () => false, () => { throw new Error('stale'); }]) {
    const h = mediaFixture(); h.timeline.mediaSplitIssue = callback; h.timeline.setTool('blade');
    h.timeline.pointerMove(h.mediaPoint(4)); assert.equal(h.canvas.style.cursor, 'not-allowed');
    assert.match(h.canvas.title, /readiness could not be confirmed/);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(4)); assert.equal(h.mediaActions.length, 0);
  }
});

test('media Blade awaits save success or failure and suppresses repeated dispatch while pending', async () => {
  for (const reject of [false, true]) {
    const h = mediaFixture(); let settle, count = 0;
    h.timeline.onMediaAction = () => { count++; return new Promise((resolve, failure) => { settle = reject ? failure : resolve; }); };
    h.timeline.setTool('blade'); h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(4));
    assert.equal(h.timeline.editPending, true);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(4));
    h.timeline.keyDown(h.event(0, { key: 'Delete' })); assert.equal(count, 1);
    settle(); await new Promise(setImmediate); assert.equal(h.timeline.editPending, false);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(4)); assert.equal(count, 2); settle();
  }
});

test('media Blade releases the pending guard if a synchronous host fails', () => {
  const h = mediaFixture(); h.timeline.onMediaAction = () => { throw new Error('host failure'); }; h.timeline.setTool('blade');
  h.timeline.pointerDown(h.mediaPoint(4)); assert.throws(() => h.timeline.pointerUp(h.mediaPoint(4)), /host failure/);
  assert.equal(h.timeline.editPending, false); assert.equal(h.timeline.gesture, null); assert.equal(h.captures.size, 0);
});

test('media Blade feedback clears on leaving, changing tools, refreshing or hovering source footage', () => {
  for (const clear of [h => h.listeners.pointerleave(), h => h.timeline.setTool('select'),
    h => h.timeline.setProject(h.project), h => h.timeline.pointerMove(h.point(2, 60))]) {
    const h = mediaFixture(); h.timeline.setTool('blade'); h.timeline.pointerMove(h.mediaPoint(4));
    assert.ok(h.timeline.bladeHover); clear(h); assert.equal(h.timeline.bladeHover, null); assert.equal(h.canvas.title, '');
  }
});

test('automatic speech captions advertise unsplittable Blade and never send a layer action', () => {
  const h = captionFixture(); h.timeline.setTool('blade'); h.timeline.pointerMove(h.point(2, h.captionY()));
  assert.equal(h.canvas.style.cursor, 'not-allowed'); assert.match(h.canvas.title, /Automatic speech captions cannot be split/);
  h.timeline.pointerDown(h.point(2, h.captionY())); h.timeline.pointerUp(h.point(2, h.captionY()));
  assert.deepEqual(h.captionEvents, [['select', 's0:w0']]); assert.equal(h.edits.length, 0);
});

function nativeSlipFixture(options = {}) {
  const h = mediaFixture(options); h.slipChecks = [];
  h.timeline.mediaSlipPreview = (id, sourceStart) => {
    h.slipChecks.push({ id, sourceStart });
    const clip = h.project.manual.media_clips.find(c => c.id === id), delta = sourceStart - clip.source_start;
    return { issue: '', patch: { source_start: sourceStart, ...(h.project.assets[clip.asset_id].kind === 'video'
      ? { video_source_start: clip.video_source_start + delta * clip.speed } : {}) } };
  };
  h.timeline.setTool('slip'); return h;
}

test('TimelineView accepts explicit Slip with a canonical absolute Source in callback', () => {
  const h = mediaFixture(), callback = () => ({ issue: '', patch: {} });
  const timeline = new h.scope.TimelineView(h.canvas, h.scroll, null, null, null, { mediaSlipPreview: callback });
  assert.equal(timeline.mediaSlipPreview, callback); assert.equal(timeline.setTool('slip'), true);
  assert.equal(timeline.tool, 'slip'); assert.equal(timeline.setTool('shuffle'), false);
});

test('Slip rounds only the signed delta and keeps fractional Source in and both endpoints exact', () => {
  const h = nativeSlipFixture({ fps: 30 }), clip = h.project.manual.media_clips[0];
  Object.assign(clip, { start: 2.007, end: 6.019, source_start: 3.007, video_source_start: 5.013 });
  const before = JSON.stringify(h.project);
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(4.139));
  const expected = 3.007 + 4 / 30, preview = h.mediaPreviews.at(-1).patch;
  assert.ok(Math.abs(preview.source_start - expected) < 1e-9);
  assert.ok(Math.abs(preview.video_source_start - (5.013 + 8 / 30)) < 1e-9);
  assert.deepEqual(Object.keys(preview).sort(), ['source_start', 'video_source_start']);
  assert.deepEqual(h.mediaActions, []); h.timeline.pointerUp(h.mediaPoint(4.139));
  assert.deepEqual(h.mediaActions, [{ action: 'media_slip', clip_id: 'visual', source_start: expected }]);
  assert.deepEqual(h.mediaEdits, []); assert.deepEqual(h.edits, []); assert.equal(JSON.stringify(h.project), before);
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
});

test('Slip checks actual earlier/later source proposals and never clamps them to edit or source bounds', () => {
  for (const destination of [-12, 50]) {
    const h = nativeSlipFixture();
    h.timeline.mediaSlipPreview = (id, sourceStart) => { h.slipChecks.push({ id, sourceStart }); return sourceStart === 3
      ? { issue: '', patch: {} } : { issue: 'Source window exceeds available content.', patch: null }; };
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(destination));
    assert.ok(h.slipChecks.some(c => destination < 0 ? c.sourceStart < 0 : c.sourceStart > 20));
    assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaEdits, []);
    assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
  }
});

test('blocked Slip restores a preceding valid source preview and explains the real reason', () => {
  const h = nativeSlipFixture(), original = h.timeline.mediaSlipPreview;
  h.timeline.mediaSlipPreview = (id, sourceStart) => sourceStart > 4 ? { issue: 'No later picture frames.', patch: null } : original(id, sourceStart);
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(4.5));
  assert.equal(h.mediaPreviews.at(-1).patch.source_start, 3.5);
  h.timeline.pointerMove(h.mediaPoint(7)); assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
  assert.deepEqual(plain(h.timeline.gesture.patch), {}); assert.equal(h.canvas.style.cursor, 'not-allowed');
  assert.match(h.canvas.title, /No later picture frames/); h.timeline.pointerUp(h.mediaPoint(7));
  assert.deepEqual(h.mediaActions, []);
});

test('Slip preserves timeline-based motion, fades and framing rather than applying Trim guards', () => {
  const h = nativeSlipFixture(), clip = h.project.manual.media_clips[0];
  Object.assign(clip, { fade_in: 1.2, fade_out: 1.3, motion: 'pan', fit: 'contain', x: .2, w: .7 });
  const before = JSON.stringify(h.project); h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5));
  assert.deepEqual(h.mediaActions, [{ action: 'media_slip', clip_id: 'visual', source_start: 4 }]);
  assert.equal(JSON.stringify(h.project), before); assert.deepEqual(h.mediaEdits, []);
});

test('Slip on an edge changes content, never trims or moves that occurrence', () => {
  const h = nativeSlipFixture(); h.timeline.mediaTrimPreview = () => { throw Error('Trim must not run'); };
  h.timeline.pointerDown(h.mediaPoint(2.01)); h.timeline.pointerUp(h.mediaPoint(3.01));
  assert.equal(h.mediaActions[0].action, 'media_slip'); assert.equal(h.mediaActions[0].source_start, 4);
  assert.deepEqual(h.mediaEdits, []); assert.deepEqual(h.edits, []);
});

test('Slip does not dispatch on press, click, pointer jitter or return to the original source', () => {
  for (const end of [4, 4.01]) {
    const h = nativeSlipFixture(); h.timeline.pointerDown(h.mediaPoint(4)); assert.deepEqual(h.mediaActions, []);
    h.timeline.pointerUp(h.mediaPoint(end)); assert.deepEqual(h.mediaActions, []);
  }
  const h = nativeSlipFixture(); h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5));
  h.timeline.pointerUp(h.mediaPoint(4)); assert.deepEqual(h.mediaActions, []);
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
});

test('coalesced Slip release commits exactly once on the same output-frame delta in both directions', () => {
  for (const [fps, direction] of [[24, 1], [24, -1], [30, 1], [60, -1]]) {
    const h = nativeSlipFixture({ fps }); h.timeline.pointerDown(h.mediaPoint(4));
    h.timeline.pointerUp(h.mediaPoint(4 + direction * .213));
    const delta = Math.round(direction * .213 * fps) / fps;
    assert.ok(Math.abs(h.mediaActions[0].source_start - (3 + delta)) < 1e-8);
    assert.equal(h.mediaActions.length, 1);
  }
});

test('Slip ignores timeline magnets and does not steal Alt snapping behavior from other tools', () => {
  for (const altKey of [false, true]) {
    const h = nativeSlipFixture({ fps: 30 }); h.timeline.setSnapping(true);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5.051, 0, { altKey }));
    assert.ok(Math.abs(h.mediaActions[0].source_start - (3 + 32 / 30)) < 1e-8);
    assert.equal(h.timeline.snapGuide, null); assert.equal(h.timeline.snapping, true);
  }
});

test('Slip supports audio only content changes and remains independent of locked A/B', () => {
  const h = nativeSlipFixture(); h.project.manual.media_clips[0].asset_id = 'sound'; h.project.manual.track_locks = { A: true, B: true };
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5));
  assert.deepEqual(h.mediaPreviews.at(-1).patch, { source_start: 4 });
  h.timeline.pointerUp(h.mediaPoint(5)); assert.equal(h.mediaActions[0].action, 'media_slip'); assert.deepEqual(h.edits, []);
});

test('Slip refuses image and text occurrences without falling through to move or resize', () => {
  for (const kind of ['image', 'text']) {
    const h = nativeSlipFixture();
    if (kind === 'image') h.project.manual.media_clips[0].asset_id = 'image';
    else { h.project.manual.media_clips = []; h.project.manual.text_clips = [{ id: 'text_title', kind: 'title', start: 2, end: 6, text: 'Title' }]; }
    h.timeline.pointerDown(h.mediaPoint(2.01)); h.timeline.pointerMove(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(4));
    assert.match(h.canvas.title, /Images and text/); assert.equal(h.canvas.style.cursor, 'not-allowed');
    assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaEdits, []); assert.deepEqual(h.edits, []);
    assert.equal(h.captures.size, 0); assert.equal(h.timeline.gesture, null);
  }
});

test('Slip refuses source A/B, empty time and automatic captions but retains ruler seeking', () => {
  for (const point of [[2, 80], [11, 200]]) {
    const h = nativeSlipFixture(); h.timeline.pointerDown(h.point(...point)); h.timeline.pointerUp(h.point(5, point[1]));
    assert.deepEqual(h.edits, []); assert.deepEqual(h.mediaEdits, []); assert.deepEqual(h.mediaActions, []);
    assert.equal(h.captures.size, 0); assert.equal(h.timeline.gesture, null);
  }
  const caption = captionFixture(); caption.timeline.setTool('slip');
  caption.timeline.pointerDown(caption.point(2, caption.captionY())); caption.timeline.pointerUp(caption.point(3, caption.captionY()));
  assert.match(caption.canvas.title, /Automatic speech captions/); assert.deepEqual(caption.captionEvents, [['select', 's0:w0']]);
  const ruler = nativeSlipFixture(); ruler.timeline.pointerDown(ruler.point(2, 10)); ruler.timeline.pointerUp(ruler.point(3, 10));
  assert.ok(ruler.seeks.length > 0); assert.deepEqual(ruler.mediaActions, []); assert.deepEqual(ruler.edits, []);
});

test('Escape, cancel, lost capture, tool and project changes restore Slip without writes', () => {
  const cancels = [h => h.timeline.keyDown({ key: 'Escape', preventDefault() {}, stopPropagation() {} }),
    h => h.timeline.pointerCancel(h.mediaPoint(5)), h => h.listeners.lostpointercapture(h.mediaPoint(5)),
    h => h.timeline.setTool('select'), h => h.timeline.setProject({ ...h.project, id: 'next' })];
  for (const cancel of cancels) {
    const h = nativeSlipFixture(), before = JSON.stringify(h.project);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5)); cancel(h); h.timeline.pointerUp(h.mediaPoint(5));
    assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaEdits, []); assert.equal(h.captures.size, 0);
    assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null }); assert.equal(h.timeline.mediaSlipHover, null);
    assert.equal(JSON.stringify(h.project), before);
  }
});

test('foreign pointers cannot alter or finish a Slip gesture', () => {
  const h = nativeSlipFixture(); h.timeline.pointerDown(h.mediaPoint(4)); const checked = h.slipChecks.length;
  h.timeline.pointerMove(h.mediaPoint(5, 0, { pointerId: 9 })); h.timeline.pointerUp(h.mediaPoint(5, 0, { pointerId: 9 }));
  h.timeline.pointerCancel(h.mediaPoint(5, 0, { pointerId: 9 })); assert.equal(h.slipChecks.length, checked); assert.ok(h.timeline.gesture);
  h.timeline.pointerUp(h.mediaPoint(5)); assert.equal(h.mediaActions.length, 1);
});

test('Slip waits for its native save and releases duplicate-dispatch guards after success or failure', async () => {
  for (const reject of [false, true]) {
    const h = nativeSlipFixture(); let settle, calls = 0;
    h.timeline.onMediaAction = () => { calls++; return new Promise((resolve, failure) => { settle = reject ? failure : resolve; }); };
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5)); assert.equal(h.timeline.editPending, true);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5));
    h.timeline.keyDown({ key: 'Delete', preventDefault() {}, stopPropagation() {} }); assert.equal(calls, 1);
    settle(); await new Promise(setImmediate); assert.equal(h.timeline.editPending, false);
  }
});

test('Slip rechecks native readiness after restoring its live preview', () => {
  const h = nativeSlipFixture(), original = h.timeline.mediaSlipPreview; let restored = false;
  h.timeline.mediaSlipPreview = (id, start) => restored ? { issue: 'Saved source changed.', patch: null } : original(id, start);
  h.timeline.onMediaPreview = (id, patch) => { if (patch === null) restored = true; };
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5));
  assert.equal(restored, true); assert.deepEqual(h.mediaActions, []); assert.equal(h.timeline.editPending, false);
});

test('Slip fails closed for absent, malformed, throwing or geometry-changing host previews', () => {
  for (const callback of [undefined, () => null, () => { throw Error('stale'); }, () => ({ issue: '', patch: null }),
    () => ({ issue: '', patch: [] }), () => ({ issue: '', patch: { source_start: NaN } }),
    () => ({ issue: '', patch: { start: 1, end: 5 } })]) {
    const h = nativeSlipFixture(); h.timeline.mediaSlipPreview = callback;
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5));
    assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaEdits, []); assert.equal(h.captures.size, 0);
    assert.match(h.canvas.title, /readiness could not be confirmed/);
  }
  const busy = nativeSlipFixture(); busy.timeline.canEdit = () => false;
  assert.match(busy.timeline.mediaSlipPlan('visual', 3).issue, /Wait/);
});

test('Slip cancels when pointer scale changes and double-click does not unexpectedly fit the timeline', () => {
  const h = nativeSlipFixture(); h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5));
  h.timeline.setZoom(2); h.timeline.pointerUp(h.mediaPoint(5)); assert.equal(h.timeline.gesture, null);
  assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
  h.listeners.dblclick(h.mediaPoint(4)); assert.equal(h.timeline.zoom, 2);
});

test('Slip feedback shows signed content offsets, not new placement, and stays visible in scrolled lanes', () => {
  const h = nativeSlipFixture(); h.scroll.scrollTop = 180; h.scroll.clientHeight = 180;
  h.timeline.pointerMove(h.mediaPoint(4)); assert.match(h.canvas.title, /right = later, left = earlier/);
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5));
  assert.match(h.canvas.title, /Slip \+1\.000 s.*Source in 4\.000 s.*Picture in 7\.000 s.*Timing fixed/);
  h.draws.length = 0; h.timeline.drawHover(h.canvas.getContext('2d'), 5, h.timeline.geometry().px, 600);
  const label = h.draws.find(row => /Slip \+1\.000/.test(row.text || ''));
  assert.equal(label.y, 198); assert.equal(label.text, h.timeline.mediaSlipHover.label);
  h.timeline.pointerCancel(h.mediaPoint(5)); h.listeners.pointerleave(); assert.equal(h.timeline.mediaSlipHover, null);
});

test('leaving Slip restores original Select move/trim and never changes shortcut or snap preferences', () => {
  const h = nativeSlipFixture(); h.timeline.setSnapping(true); h.timeline.setTool('select');
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5));
  assert.equal(h.mediaEdits.length, 1); assert.deepEqual(h.mediaActions, []); assert.equal(h.timeline.snapping, true);
  assert.equal(h.timeline.mediaSlipHover, null);
});

function nativeMoveFixture(options = {}) {
  const h = mediaFixture(options); h.moveChecks = [];
  h.timeline.mediaMovePreview = (id, start) => {
    h.moveChecks.push({ id, start });
    const clip = [...h.project.manual.media_clips, ...(h.project.manual.text_clips || [])].find(c => c.id === id);
    return { issue: '', patch: Math.abs(start - clip.start) <= 1e-9 ? {} : { start, end: start + clip.end - clip.start } };
  };
  return h;
}

test('TimelineView accepts canonical fixed-duration Move without a new tool or shortcut', () => {
  const h = mediaFixture(), callback = () => ({ issue: '', patch: {} });
  const timeline = new h.scope.TimelineView(h.canvas, h.scroll, null, null, null, { mediaMovePreview: callback });
  assert.equal(timeline.mediaMovePreview, callback); assert.equal(timeline.nativeMediaMove(), true);
  assert.equal(timeline.tool, 'select'); assert.equal(timeline.setTool('nudge'), false);
});

test('native body Move previews placement only, preserves full content and commits once independently of source locks', () => {
  const h = nativeMoveFixture(), clip = h.project.manual.media_clips[0];
  Object.assign(clip, { fade_in: .3, fade_out: .4, motion: 'pan', scale: 110 });
  h.project.manual.track_locks = { A: true, B: true }; const before = JSON.stringify(h.project);
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5));
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: { start: 3, end: 7 } });
  assert.deepEqual(h.mediaActions, []); assert.equal(JSON.stringify(h.project), before);
  h.timeline.pointerUp(h.mediaPoint(5));
  assert.deepEqual(h.mediaActions, [{ action: 'media_move', clip_id: 'visual', start: 3 }]);
  assert.deepEqual(h.mediaEdits, []); assert.equal(JSON.stringify(h.project), before);
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
  assert.equal(h.timeline.mediaSelection, 'visual'); assert.equal(h.captures.size, 0);
});

test('Move uses canonical precision and retains fractional original duration without rounding the opposite endpoint', () => {
  const h = nativeMoveFixture({ fps: 30 }), clip = h.project.manual.media_clips[0];
  clip.start = 2.007; clip.end = 6.019; const length = clip.end - clip.start;
  h.timeline.mediaMovePreview = (id, start) => {
    const canonical = Number(start.toFixed(6)); return { issue: '', patch: { start: canonical, end: canonical + length } };
  };
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5.012345678));
  const patch = h.mediaPreviews.at(-1).patch;
  assert.equal(patch.start, 3.019346); assert.ok(Math.abs(patch.end - patch.start - length) < 1e-12);
  h.timeline.pointerUp(h.mediaPoint(5.012345678)); assert.equal(h.mediaActions[0].start, patch.start);
  assert.equal(Object.keys(h.mediaActions[0]).length, 3, 'only action, identity and destination are submitted');
});

test('native Move retains full-occurrence start/end clamps and does not shorten or extend the edit', () => {
  for (const [destination, expected] of [[0, 0], [20, 8]]) {
    const h = nativeMoveFixture(); h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(destination));
    assert.equal(h.mediaActions[0].start, expected);
    assert.equal(h.project.manual.sequence.duration, 12); assert.equal(h.project.manual.media_clips[0].end, 6);
  }
});

test('native Move keeps exact head/tail magnets and Alt bypass without adding frame reanchoring', () => {
  for (const altKey of [false, true]) {
    const h = nativeMoveFixture({ fps: 30 }), clip = h.project.manual.media_clips[0]; clip.end = 6.019;
    h.timeline.snapPoints = () => [{ time: 8, label: 'Other layer' }]; h.timeline.setSnapping(true);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(6.02, 0, { altKey }));
    const expected = altKey ? 4.02 : 8 - (clip.end - clip.start);
    assert.ok(Math.abs(h.mediaPreviews.at(-1).patch.start - expected) < 1e-9);
    assert.equal(Boolean(h.timeline.snapGuide), !altKey);
    h.timeline.pointerUp(h.mediaPoint(6.02, 0, { altKey })); assert.ok(Math.abs(h.mediaActions[0].start - expected) < 1e-9);
  }
});

test('blocked native Move restores prior preview and presents the real placement issue without a generic update', () => {
  const h = nativeMoveFixture(), callback = h.timeline.mediaMovePreview;
  h.timeline.mediaMovePreview = (id, start) => start > 4 ? { issue: 'At most 16 custom texts can overlap.', patch: null } : callback(id, start);
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5));
  assert.deepEqual(h.mediaPreviews.at(-1).patch, { start: 3, end: 7 });
  h.timeline.pointerMove(h.mediaPoint(7));
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null }); assert.deepEqual(plain(h.timeline.gesture.patch), {});
  assert.match(h.canvas.title, /16 custom texts/); assert.equal(h.canvas.style.cursor, 'not-allowed'); assert.equal(h.timeline.snapGuide, null);
  h.timeline.pointerUp(h.mediaPoint(7)); assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaEdits, []);
});

test('a canonical no-op Move never writes even after a real pointer drag', () => {
  const h = nativeMoveFixture(); h.timeline.mediaMovePreview = () => ({ issue: '', patch: {} });
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5)); h.timeline.pointerUp(h.mediaPoint(5));
  assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaEdits, []); assert.equal(h.timeline.editPending, false);
});

test('native Move rechecks readiness after restoring the live preview before committing', () => {
  const h = nativeMoveFixture(), callback = h.timeline.mediaMovePreview; let restored = false;
  h.timeline.mediaMovePreview = (id, start) => restored ? { issue: 'Saved layer changed.', patch: null } : callback(id, start);
  h.timeline.onMediaPreview = (id, patch) => { if (patch === null) restored = true; };
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5)); h.timeline.pointerUp(h.mediaPoint(5));
  assert.equal(restored, true); assert.deepEqual(h.mediaActions, []); assert.equal(h.timeline.editPending, false);
});

test('native Move supports audio, images and custom title/caption bodies with the same fixed-duration action', () => {
  for (const kind of ['audio', 'image', 'title', 'caption']) {
    const h = nativeMoveFixture(); let id = 'visual';
    if (['title', 'caption'].includes(kind)) {
      id = 'text_' + kind; h.project.manual.media_clips = []; h.project.manual.text_clips = [{ id, kind, start: 2, end: 6, text: 'Keep this', style: 'boxed' }];
    } else h.project.assets.video.kind = kind;
    const before = JSON.stringify(h.project);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5));
    assert.deepEqual(h.mediaActions, [{ action: 'media_move', clip_id: id, start: 3 }]);
    assert.equal(JSON.stringify(h.project), before); assert.deepEqual(h.mediaEdits, []);
  }
});

test('Move press, click, jitter and return to original placement never save; coalesced release saves once', () => {
  for (const end of [4, 4.02]) {
    const h = nativeMoveFixture(); h.timeline.pointerDown(h.mediaPoint(4)); assert.deepEqual(h.mediaActions, []);
    h.timeline.pointerUp(h.mediaPoint(end)); assert.deepEqual(h.mediaActions, []);
  }
  const h = nativeMoveFixture(); h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5)); h.timeline.pointerUp(h.mediaPoint(4));
  assert.deepEqual(h.mediaActions, []);
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5)); h.timeline.pointerUp(h.mediaPoint(5));
  assert.equal(h.mediaActions.length, 1);
});

test('Escape, cancellation, lost capture, tool/project changes restore native Move preview with no write', () => {
  for (const cancel of [h => h.timeline.keyDown(h.event(0, { key: 'Escape' })), h => h.timeline.pointerCancel(h.mediaPoint(5)),
    h => h.listeners.lostpointercapture(h.mediaPoint(5)), h => h.timeline.setTool('blade'), h => h.timeline.setProject({ ...h.project, revision: 2 })]) {
    const h = nativeMoveFixture(), before = JSON.stringify(h.project); h.timeline.setSelection({ start: 1, end: 2 }, false, true);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5)); cancel(h); h.timeline.pointerUp(h.mediaPoint(5));
    assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaEdits, []); assert.equal(h.captures.size, 0);
    assert.equal(h.timeline.mediaMoveHover, null); assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
    assert.equal(JSON.stringify(h.project), before);
  }
});

test('foreign pointer events cannot alter or finish native Move', () => {
  const h = nativeMoveFixture(); h.timeline.pointerDown(h.mediaPoint(4));
  h.timeline.pointerMove(h.mediaPoint(5, 0, { pointerId: 9 })); h.timeline.pointerUp(h.mediaPoint(5, 0, { pointerId: 9 }));
  h.timeline.pointerCancel(h.mediaPoint(5, 0, { pointerId: 9 })); assert.equal(h.moveChecks.length, 0); assert.ok(h.timeline.gesture);
  h.timeline.pointerUp(h.mediaPoint(5)); assert.equal(h.mediaActions.length, 1);
});

test('native Move keeps duplicate-dispatch protection until asynchronous success or failure settles', async () => {
  for (const reject of [false, true]) {
    const h = nativeMoveFixture(); let settle, calls = 0;
    h.timeline.onMediaAction = () => { calls++; return new Promise((resolve, fail) => { settle = reject ? fail : resolve; }); };
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5)); assert.equal(h.timeline.editPending, true);
    h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerUp(h.mediaPoint(5)); h.timeline.keyDown(h.event(0, { key: 'Delete' })); assert.equal(calls, 1);
    settle(); await new Promise(setImmediate); assert.equal(h.timeline.editPending, false);
  }
});

test('native Move releases capture and pending state when the host fails synchronously', () => {
  const h = nativeMoveFixture(); h.timeline.onMediaAction = () => { throw Error('host failed'); };
  h.timeline.pointerDown(h.mediaPoint(4)); assert.throws(() => h.timeline.pointerUp(h.mediaPoint(5)), /host failed/);
  assert.equal(h.timeline.editPending, false); assert.equal(h.timeline.gesture, null); assert.equal(h.captures.size, 0);
});

test('unknown, malformed, resizing or content-changing Move plans fail closed rather than use legacy media_update', () => {
  for (const callback of [undefined, () => undefined, () => { throw Error('stale'); }, () => ({ issue: '' }),
    () => ({ issue: '', patch: [] }), () => ({ issue: '', patch: { start: 3 } }),
    () => ({ issue: '', patch: { start: 3, end: 6 } }), () => ({ issue: '', patch: { start: 10, end: 14 } }),
    () => ({ issue: '', patch: { start: -1, end: 3 } }), () => ({ issue: '', patch: { start: NaN, end: 7 } }),
    () => ({ issue: '', patch: { start: 3, end: 7, source_start: 4 } })]) {
    const h = nativeMoveFixture(); h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.mediaMovePreview = callback;
    h.timeline.pointerUp(h.mediaPoint(5)); assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaEdits, []);
    assert.equal(h.captures.size, 0);
  }
});

test('native Move handles a newly busy or stale layer without falling through to another occurrence', () => {
  for (const change of [h => { h.timeline.canEdit = () => false; }, h => { h.project.manual.media_clips = []; }]) {
    const h = nativeMoveFixture(), release = h.mediaPoint(5); h.timeline.pointerDown(h.mediaPoint(4)); change(h); h.timeline.pointerUp(release);
    assert.deepEqual(h.mediaActions, []); assert.deepEqual(h.mediaEdits, []); assert.deepEqual(h.edits, []);
  }
  const h = nativeMoveFixture(); h.timeline.sourceReview = true;
  assert.match(h.timeline.mediaMovePlan('visual', 3).issue, /no longer/);
});

test('native Move cancels a changed pointer scale including a coalesced release, with no accidental placement', () => {
  const h = nativeMoveFixture(); h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5));
  h.timeline.zoom = 2; h.timeline.pointerUp(h.mediaPoint(5));
  assert.equal(h.timeline.gesture, null); assert.equal(h.captures.size, 0); assert.deepEqual(h.mediaActions, []);
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null }); assert.equal(h.timeline.mediaMoveHover, null);
});

test('Move feedback is scoped to placement, stays visible in scrolled lanes, and clears on leaving', () => {
  const h = nativeMoveFixture(); h.timeline.pointerMove(h.mediaPoint(4));
  assert.equal(h.canvas.style.cursor, 'grab'); assert.match(h.canvas.title, /whole layer.*no ripple/);
  h.timeline.pointerDown(h.mediaPoint(4)); h.timeline.pointerMove(h.mediaPoint(5));
  assert.equal(h.canvas.style.cursor, 'grabbing'); assert.match(h.canvas.title, /Content, duration and other layers stay unchanged/);
  h.scroll.scrollTop = 180; h.draws.length = 0; h.timeline.drawHover(h.canvas.getContext('2d'), 3, h.timeline.geometry().px, 500);
  assert.ok(h.draws.some(d => /Move layer.*No ripple/.test(d.text || ''))); assert.ok(h.draws.some(d => d.fill === '#f4f7f7' && d.y === 184));
  h.timeline.pointerCancel(h.mediaPoint(5)); h.listeners.pointerleave(); assert.equal(h.timeline.mediaMoveHover, null); assert.equal(h.canvas.title, '');
});

test('canonical Move leaves existing edge Trim, Slip and callback-absent body editing separate', () => {
  const trim = nativeMoveFixture(); trim.timeline.mediaTrimPreview = (id, edge, time) => ({ issue: '', patch: { [edge]: time } });
  trim.timeline.pointerDown(trim.mediaPoint(2.01)); trim.timeline.pointerUp(trim.mediaPoint(3.01));
  assert.equal(trim.mediaActions[0].action, 'media_trim'); assert.equal(trim.moveChecks.length, 0);
  const slip = nativeSlipFixture(); slip.timeline.mediaMovePreview = () => { throw Error('Move must not run'); };
  slip.timeline.pointerDown(slip.mediaPoint(4)); slip.timeline.pointerUp(slip.mediaPoint(5)); assert.equal(slip.mediaActions[0].action, 'media_slip');
  const legacy = mediaFixture(); legacy.timeline.pointerDown(legacy.mediaPoint(4)); legacy.timeline.pointerUp(legacy.mediaPoint(5));
  assert.deepEqual(legacy.mediaEdits, [{ id: 'visual', patch: { start: 3, end: 7 } }]); assert.deepEqual(legacy.mediaActions, []);
});

function nativeTrimFixture(options = {}) {
  const h = mediaFixture(options); h.trimChecks = [];
  h.timeline.mediaTrimPreview = (id, edge, time) => {
    h.trimChecks.push({ id, edge, time }); return { issue: '', patch: { [edge]: time } };
  };
  return h;
}

test('TimelineView accepts the canonical host media Trim preview callback', () => {
  const h = mediaFixture(), callback = () => ({ issue: '', patch: {} });
  const timeline = new h.scope.TimelineView(h.canvas, h.scroll, null, null, null, { mediaTrimPreview: callback });
  assert.equal(timeline.mediaTrimPreview, callback); assert.equal(timeline.nativeMediaTrim(), true);
});

test('native media edge Trim uses the canonical patch and submits only one frame-aligned edge', () => {
  const h = nativeTrimFixture({ fps: 30 }); h.project.manual.media_clips[0].end = 6.007;
  const before = JSON.stringify(h.project), patch = { start: 3, source_start: 4, video_source_start: 7, fade_in: 0 };
  h.timeline.mediaTrimPreview = (id, edge, time) => { h.trimChecks.push({ id, edge, time }); return { issue: '', patch }; };
  h.timeline.pointerDown(h.mediaPoint(2.01)); h.timeline.pointerMove(h.mediaPoint(3.02));
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch }); assert.deepEqual(h.mediaActions, []);
  h.timeline.pointerUp(h.mediaPoint(3.02));
  assert.deepEqual(h.mediaActions, [{ action: 'media_trim', clip_id: 'visual', edge: 'start', time: 3 }]);
  assert.ok(h.trimChecks.length >= 3 && h.trimChecks.every(c => c.edge === 'start' && c.time === 3));
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null }); assert.deepEqual(h.mediaEdits, []);
  assert.equal(JSON.stringify(h.project), before, 'unchanged legacy opposite edge and source clocks are never mutated locally');
});

test('native media Trim keeps legacy source-clock precision outside sequence mode', () => {
  const h = nativeTrimFixture(); delete h.project.manual.sequence;
  h.timeline.pointerDown(h.mediaPoint(2.01)); h.timeline.pointerUp(h.mediaPoint(3.029));
  assert.ok(Math.abs(h.mediaActions[0].time - 3.019) < 1e-9);
});

test('native edge Trim reports source and picture limits rather than silently clamping them', () => {
  for (const edge of ['start', 'end']) {
    const h = nativeTrimFixture(); Object.assign(h.project.manual.media_clips[0], { video_source_start: .1 });
    h.project.assets.video.duration = 7;
    h.timeline.mediaTrimPreview = (id, e, time) => { h.trimChecks.push({ id, edge: e, time }); return { issue: e === 'start' ? 'Picture source would be negative.' : 'Not enough original sound.', patch: null }; };
    h.timeline.pointerDown(h.mediaPoint(edge === 'start' ? 2.01 : 5.99));
    h.timeline.pointerUp(h.mediaPoint(edge === 'start' ? 1.01 : 7.99));
    assert.equal(h.trimChecks[0].time, edge === 'start' ? 1 : 8);
    assert.equal(h.mediaActions.length, 0); assert.equal(h.mediaEdits.length, 0); assert.equal(h.captures.size, 0);
  }
});

test('blocked native Trim removes a previous valid preview and explains the real reason', () => {
  const h = nativeTrimFixture(), before = JSON.stringify(h.project);
  h.timeline.mediaTrimPreview = (id, edge, time) => time < 3.5 ? { issue: '', patch: { end: time, fade_out: 0 } }
    : { issue: 'The boundary is inside an existing fade.', patch: null };
  h.timeline.pointerDown(h.mediaPoint(5.99)); h.timeline.pointerMove(h.mediaPoint(2.99));
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: { end: 3, fade_out: 0 } });
  h.timeline.pointerMove(h.mediaPoint(3.99));
  assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
  assert.deepEqual(plain(h.timeline.gesture.patch), {}); assert.equal(h.canvas.style.cursor, 'not-allowed');
  assert.match(h.canvas.title, /inside an existing fade/);
  h.scroll.scrollTop = 180; h.draws.length = 0; h.timeline.drawHover(h.canvas.getContext('2d'), 4, h.timeline.geometry().px, 500);
  assert.ok(h.draws.some(d => String(d.text).includes('Trim blocked:'))); assert.ok(h.draws.some(d => d.fill === '#f4f7f7' && d.y === 184));
  h.timeline.pointerUp(h.mediaPoint(3.99)); assert.equal(h.mediaActions.length, 0); assert.equal(JSON.stringify(h.project), before);
});

test('native Trim never rescales fades or invents a picture clock absent from the canonical patch', () => {
  const h = nativeTrimFixture(); Object.assign(h.project.manual.media_clips[0], { fade_in: 1, fade_out: 1 });
  h.timeline.mediaTrimPreview = () => ({ issue: '', patch: { end: 3, fade_out: 0 } });
  h.timeline.pointerDown(h.mediaPoint(5.99)); h.timeline.pointerMove(h.mediaPoint(2.99));
  assert.deepEqual(h.mediaPreviews.at(-1).patch, { end: 3, fade_out: 0 });
  h.timeline.pointerUp(h.mediaPoint(2.99)); assert.deepEqual(h.mediaActions[0], { action: 'media_trim', clip_id: 'visual', edge: 'end', time: 3 });
});

test('native Trim rechecks canonical readiness after preview restoration before committing', () => {
  const h = nativeTrimFixture(); let checks = 0;
  h.timeline.mediaTrimPreview = () => ++checks <= 2 ? { issue: '', patch: { start: 3 } } : { issue: 'The source changed while saving.', patch: null };
  h.timeline.pointerDown(h.mediaPoint(2.01)); h.timeline.pointerMove(h.mediaPoint(3.01)); h.timeline.pointerUp(h.mediaPoint(3.01));
  assert.equal(checks, 3); assert.equal(h.mediaActions.length, 0); assert.equal(h.timeline.editPending, false);
});

test('native Trim handles coalesced pointer-up and suppresses press, jitter and return-to-original writes', () => {
  const h = nativeTrimFixture(); h.timeline.pointerDown(h.mediaPoint(2.01)); assert.equal(h.mediaActions.length, 0);
  h.timeline.pointerUp(h.mediaPoint(3.01)); assert.equal(h.mediaActions.length, 1);
  const jitter = nativeTrimFixture(); jitter.timeline.pointerDown(jitter.mediaPoint(2.01)); jitter.timeline.pointerUp(jitter.mediaPoint(2.02));
  assert.equal(jitter.mediaActions.length, 0);
  const restored = nativeTrimFixture(); restored.timeline.pointerDown(restored.mediaPoint(2.01)); restored.timeline.pointerMove(restored.mediaPoint(3.01)); restored.timeline.pointerUp(restored.mediaPoint(2.01));
  assert.equal(restored.mediaActions.length, 0);
});

test('cancelled native Trim clears preview and preserves the original saved edit and range', () => {
  for (const cancel of [h => h.timeline.keyDown(h.event(0, { key: 'Escape' })), h => h.timeline.pointerCancel(h.mediaPoint(3)),
    h => h.listeners.lostpointercapture(h.mediaPoint(3)), h => h.timeline.setTool('blade'), h => h.timeline.setProject({ ...h.project, revision: 2 })]) {
    const h = nativeTrimFixture(), before = JSON.stringify(h.project); h.timeline.setSelection({ start: 1, end: 2 }, false, true);
    h.timeline.pointerDown(h.mediaPoint(2.01)); h.timeline.pointerMove(h.mediaPoint(3.01)); cancel(h); h.timeline.pointerUp(h.mediaPoint(3.01));
    assert.equal(h.mediaActions.length, 0); assert.equal(h.mediaEdits.length, 0); assert.equal(h.captures.size, 0);
    assert.equal(h.timeline.mediaTrimHover, null); assert.deepEqual(h.mediaPreviews.at(-1), { id: 'visual', patch: null });
    assert.equal(JSON.stringify(h.project), before);
  }
});

test('foreign pointers cannot preview, cancel or commit native Trim', () => {
  const h = nativeTrimFixture(); h.timeline.pointerDown(h.mediaPoint(2.01));
  h.timeline.pointerMove(h.mediaPoint(3.01, 0, { pointerId: 9 })); h.timeline.pointerUp(h.mediaPoint(3.01, 0, { pointerId: 9 }));
  h.timeline.pointerCancel(h.mediaPoint(3.01, 0, { pointerId: 9 })); assert.equal(h.trimChecks.length, 0); assert.ok(h.timeline.gesture);
  h.timeline.pointerUp(h.mediaPoint(3.01)); assert.equal(h.mediaActions.length, 1);
});

test('native Trim awaits saves and rejects repeated edits until success or failure settles', async () => {
  for (const reject of [false, true]) {
    const h = nativeTrimFixture(); let settle, calls = 0;
    h.timeline.onMediaAction = () => { calls++; return new Promise((resolve, failure) => { settle = reject ? failure : resolve; }); };
    h.timeline.pointerDown(h.mediaPoint(2.01)); h.timeline.pointerUp(h.mediaPoint(3.01)); assert.equal(h.timeline.editPending, true);
    h.timeline.pointerDown(h.mediaPoint(2.01)); h.timeline.pointerUp(h.mediaPoint(3.01)); h.timeline.keyDown(h.event(0, { key: 'Delete' })); assert.equal(calls, 1);
    settle(); await new Promise(setImmediate); assert.equal(h.timeline.editPending, false);
  }
});

test('unknown canonical Trim previews and busy changes fail closed without approximating the edit', () => {
  for (const change of [h => { h.timeline.mediaTrimPreview = () => undefined; }, h => { h.timeline.mediaTrimPreview = () => ({ issue: '', patch: null }); },
    h => { h.timeline.mediaTrimPreview = () => { throw Error('stale'); }; }, h => { h.timeline.canEdit = () => false; }]) {
    const h = nativeTrimFixture(); h.timeline.pointerDown(h.mediaPoint(2.01)); change(h); h.timeline.pointerUp(h.mediaPoint(3.01));
    assert.equal(h.mediaActions.length, 0); assert.equal(h.mediaEdits.length, 0); assert.equal(h.captures.size, 0);
  }
});

test('native Trim respects magnets and Alt bypass while retaining whole output frames', () => {
  for (const altKey of [false, true]) {
    const h = nativeTrimFixture(); h.timeline.setSnapping(true); h.timeline.pointerDown(h.mediaPoint(5.99));
    h.timeline.pointerUp(h.mediaPoint(4.05, 0, { altKey }));
    assert.ok(Math.abs(h.mediaActions[0].time - (altKey ? 244 / 60 : 4)) < 1e-9);
  }
});

test('native Trim supports custom text and static images while body moves retain their existing action', () => {
  for (const text of [false, true]) {
    const h = nativeTrimFixture();
    if (text) { h.project.manual.media_clips = []; h.project.manual.text_clips = [{ id: 'text_title', kind: 'title', start: 2, end: 6, text: 'Title' }]; }
    else h.project.manual.media_clips[0].asset_id = 'image';
    h.timeline.pointerDown(h.mediaPoint(2.01)); h.timeline.pointerUp(h.mediaPoint(1.01));
    assert.deepEqual(h.mediaActions[0], { action: 'media_trim', clip_id: text ? 'text_title' : 'visual', edge: 'start', time: 1 });
    assert.equal(Object.hasOwn(h.mediaPreviews[0].patch, 'source_start'), false);
  }
  const move = nativeTrimFixture(); move.timeline.pointerDown(move.mediaPoint(4)); move.timeline.pointerUp(move.mediaPoint(7));
  assert.equal(move.trimChecks.length, 0); assert.equal(move.mediaActions.length, 0); assert.equal(move.mediaEdits.length, 1);
});

test('media edge/body cursors remain truthful independently of locked A/B source tracks', () => {
  const h = nativeTrimFixture(); h.project.manual.track_locks = { A: true, B: true };
  h.timeline.pointerMove(h.mediaPoint(2.01)); assert.equal(h.canvas.style.cursor, 'ew-resize'); assert.match(h.canvas.title, /Other layers and timeline duration stay unchanged/);
  h.timeline.pointerMove(h.mediaPoint(4)); assert.equal(h.canvas.style.cursor, 'grab'); assert.equal(h.canvas.title, '');
});

test('zoom in and out center the yellow playhead, including when it was scrolled offscreen',()=>{
  const h=sequenceFixture();h.timeline.setPlayhead(7);h.timeline.selectRange(1,2);
  const original=JSON.stringify(h.project);
  for (const zoom of [4,8,2,16,3]) {
    h.scroll.scrollLeft=0;h.timeline.setZoom(zoom);h.timeline.draw();
    const g=h.timeline.geometry();
    assert.ok(Math.abs(7*g.px-h.scroll.scrollLeft-g.viewport/2)<1e-6);
    assert.equal(h.timeline.playhead,7);assert.deepEqual(plain(h.timeline.selection),{start:1,end:2});
  }
  assert.equal(JSON.stringify(h.project),original);assert.deepEqual(h.edits,[]);assert.deepEqual(h.seeks,[]);
});

test('wheel zoom follows the playhead regardless of mouse position',()=>{
  for (const x of [10,200,610]) {
    const h=fixture();h.timeline.setPlayhead(8);h.timeline.setZoom(4);h.timeline.draw();
    for (const delta of [-10,10]) {
      h.timeline.handleWheel({ctrlKey:true,deltaY:delta,clientX:x,preventDefault(){}});h.timeline.draw();
      const g=h.timeline.geometry();assert.ok(Math.abs(8*g.px-h.scroll.scrollLeft-300)<1e-6);
    }
  }
});

test('rapid zoom and playback redraws cannot cancel playhead focus',()=>{
  const h=sequenceFixture();h.timeline.setPlayhead(5);
  h.timeline.setZoom(2);h.timeline.setZoom(4);h.timeline.setZoom(8);
  h.timeline.setPlayhead(7);h.timeline.scheduleDraw();h.timeline.draw();
  assert.ok(Math.abs(7*h.timeline.geometry().px-h.scroll.scrollLeft-300)<1e-6);
  assert.equal(h.timeline.zoomFocusPending,false);
  h.scroll.scrollLeft=0;h.timeline.draw();assert.equal(h.scroll.scrollLeft,0,'ordinary redraws must still allow manual scrolling');
});

test('zoom near either end clamps safely and Fit still shows the whole recording',()=>{
  const h=fixture();
  for (const time of [0,12]) {
    h.timeline.setPlayhead(time);h.timeline.setZoom(4);h.timeline.draw();
    const g=h.timeline.geometry();assert.equal(h.scroll.scrollLeft,time===0 ? 0 : g.width-g.viewport);
    h.timeline.fit();h.timeline.draw();assert.equal(h.scroll.scrollLeft,0);
  }
  h.timeline.setZoom(8);h.timeline.fit();h.timeline.draw();
  assert.equal(h.timeline.zoomFocusPending,false);assert.equal(h.timeline.zoom,1);
});

test('explicit zoom-to-selection overrides pending playhead focus',()=>{
  const h=sequenceFixture();h.timeline.setPlayhead(9);h.timeline.setZoom(8);h.timeline.selectRange(1,2);
  assert.equal(h.timeline.zoomToSelection(),true);assert.equal(h.timeline.zoomFocusPending,false);
});

test('original review keeps full duration, selects removed footage and quantizes custom ranges',()=>{
  const h=fixture({compact:false});
  h.timeline.sourceReview=true;h.project.__sourceReview=true;h.project.settings={fps:60};h.timeline.draw();
  assert.equal(h.canvas.style.height,'180px');
  assert.deepEqual(plain(h.timeline.editLane()),{top:72,bottom:100});
  assert.equal(h.timeline.geometry().duration,12);
  h.timeline.pointerDown(h.event(6,{clientY:105}));h.timeline.pointerUp(h.event(6,{clientY:105}));
  assert.deepEqual(plain(h.timeline.selection),{start:5,end:7});
  assert.ok(Math.abs(h.timeline.snappedTime(1.109,{})-1.1166666666666667)<1e-9);
  assert.deepEqual(plain(h.timeline.selectRange(5,5+1/60)),{start:5,end:5+1/60});
  assert.ok(h.draws.some(d=>d.text==='REMOVED'));
});

test('original Fit filmstrip samples the end as well as the beginning of long footage',()=>{
  const h=fixture();h.timeline.sourceReview=true;
  h.timeline.images=Array.from({length:36},(_,id)=>({id,width:160,height:90}));
  const samples=[];h.timeline.context.drawImage=image=>samples.push(image.id);
  h.timeline.drawFilmstrip(h.timeline.context,600);
  assert.ok(samples.length<=7);assert.ok(samples[0]<5);assert.ok(samples.at(-1)>30);
});

test("sequence starts Together and its blocks respect both source cuts but not layout changes", () => {
  const h = sequenceFixture();
  h.project.draft.camera_plan = [{ start: 0, end: 1, camera: "A" }, { start: 1, end: 12, camera: "stacked" }];
  assert.equal(h.timeline.editTarget, "edit");
  assert.deepEqual(plain(h.timeline.targetClips()), [
    { start: 0, end: 3, index: 0 }, { start: 3, end: 4, index: 1 },
    { start: 4, end: 5, index: 2 }, { start: 5, end: 6, index: 3 },
    { start: 6, end: 8, index: 4 }, { start: 8, end: 12, index: 5 },
  ]);
  for (const y of [60, 110]) {
    h.timeline.pointerDown(h.point(3.5, y)); h.timeline.pointerUp(h.point(3.5, y));
    assert.equal(h.timeline.editTarget, "edit", "touching a track must not unlink Together");
    assert.deepEqual(plain(h.timeline.selection), { start: 3, end: 4 });
  }
  assert.deepEqual(h.edits, []);
});

test("Together drag moves one atomic time block with a linked insertion preview", () => {
  for (const y of [60, 110]) {
    const h = sequenceFixture(), original = JSON.stringify(h.project);
    h.timeline.pointerDown(h.point(3.5, y));
    assert.equal(h.timeline.gesture.kind, "move");
    h.timeline.pointerMove(h.point(6.5, y)); h.timeline.draw();
    const ghosts = h.draws.filter((draw) => draw.fill === "rgba(185,244,213,.6)");
    assert.deepEqual(ghosts.map((draw) => draw.y), [36, 92]);
    assert.ok(h.draws.some((draw) => draw.text === "Move together · 00:00:06:00"));
    h.timeline.pointerUp(h.point(6.5, y));
    assert.deepEqual(h.edits, [{ action: "sequence_move_range", start: 3, end: 4, to: 6 }]);
    assert.deepEqual(h.notifications, [{ start: 3, end: 4 }]);
    assert.equal(JSON.stringify(h.project), original, "the API performs the atomic synchronized reorder");
  }
});

test("Together supports backward moves and clamps end drops without mutating either source lane", () => {
  for (const [origin, release, expected] of [[9, 2, 1], [1, 14, 9]]) {
    const h = sequenceFixture();
    h.timeline.pointerDown(h.point(origin, 110)); h.timeline.pointerUp(h.point(release, 110));
    const block = origin === 9 ? { start: 8, end: 12 } : { start: 0, end: 3 };
    assert.deepEqual(h.edits, [{ action: "sequence_move_range", ...block, to: expected }]);
  }
});

test("pixel-based sequence dragging lands on output frames without sub-frame leftovers", () => {
  for (const fps of [30, 60]) {
    for (const target of ["edit", "A"]) {
      const h = sequenceFixture({ fps });
      h.timeline.setEditTarget(target);
      h.timeline.pointerDown(h.point(.5038, 60));
      h.timeline.pointerUp(h.point(6.50295, 60));
      const edit = h.edits[0];
      assert.equal(target === "edit" ? edit.to : edit.start, 6);
    }
  }
});

test("moving a cut near the end cannot create a black tail", () => {
  for (const release of [11, 12]) {
    const h = sequenceFixture();
    h.timeline.pointerDown(h.point(1, 110)); h.timeline.pointerUp(h.point(release, 110));
    assert.deepEqual(h.edits, [{ action: "sequence_move_range", start: 0, end: 3, to: 9 }]);
  }
  const h = sequenceFixture();
  h.timeline.pointerDown(h.point(1, 110)); h.timeline.pointerUp(h.point(13, 110));
  assert.deepEqual(h.edits, [{ action: "sequence_move_range", start: 0, end: 3, to: 9 }], "a normal drop appends without adding empty time");
});

test("Cut tool can drag an individual cut without silently swallowing the gesture", () => {
  for (const target of ["edit", "A", "B"]) {
    const h = sequenceFixture();
    h.timeline.setEditTarget(target); h.timeline.setTool("blade");
    h.timeline.pointerDown(h.point(1, target === "B" ? 110 : 60));
    h.timeline.pointerUp(h.point(6, target === "B" ? 110 : 60));
    assert.equal(h.edits.length, 1);
    assert.equal(h.edits[0].action, target === "edit" ? "sequence_move_range" : "track_move");
    assert.equal(target === "edit" ? h.edits[0].to : h.edits[0].start, 5);
    assert.ok(h.timeline.selection.end <= 4, "only the clicked cut, not the full recording");
  }
});

test("Together selection survives explicit scope changes and other lane clicks never switch the scope", () => {
  const h = sequenceFixture();
  h.timeline.selectRange(1, 2);
  for (const target of ["A", "B", "edit"]) {
    h.timeline.setEditTarget(target);
    assert.deepEqual(plain(h.timeline.selection), { start: 1, end: 2 });
  }
  h.timeline.setEditTarget("A");
  h.timeline.pointerDown(h.point(3.5, 110)); h.timeline.pointerUp(h.point(3.5, 110));
  assert.equal(h.timeline.editTarget, "A");
  assert.deepEqual(h.edits, []);
  h.timeline.setEditTarget("B");
  h.timeline.pointerDown(h.point(3.5, 60)); h.timeline.pointerUp(h.point(3.5, 60));
  assert.equal(h.timeline.editTarget, "B");
});

test("Together Range crosses both tracks and complete gaps, without moving source clips", () => {
  const h = sequenceFixture();
  h.project.manual.source_tracks.B = [{ id: "b", start: 0, end: 3, source_start: 0 }];
  h.timeline.setTool("range");
  h.timeline.pointerDown(h.point(5.5, 110)); h.timeline.pointerUp(h.point(8.5, 110));
  assert.ok(Math.abs(h.notifications[0].start - 5.5) < 1e-9);
  assert.ok(Math.abs(h.notifications[0].end - 8.5) < 1e-9);
  assert.equal(h.timeline.editTarget, "edit");
  h.timeline.draw();
  const tint = h.draws.find((draw) => draw.fill === "rgba(68,185,198,.14)");
  assert.ok(tint.y <= 36 && tint.y + tint.height >= 140, "range highlight spans A and B");
  assert.deepEqual(h.edits, []);
  h.timeline.setSelection(null, false); h.timeline.setTool("select");
  h.timeline.pointerDown(h.point(7, 60)); h.timeline.pointerUp(h.point(7, 60));
  assert.deepEqual(plain(h.timeline.selection), { start: 6, end: 8 }, "an empty gap can be removed with the same range tools");
  assert.deepEqual(h.edits, [], "gaps are not phantom draggable footage");
});

test("Together Cut out can close a fully empty gap while independent Cut out cannot remove missing media", () => {
  const h = sequenceFixture();
  h.project.manual.source_tracks.B = [];
  h.timeline.setTool("remove_between"); h.timeline.cutOutAt(6); h.timeline.cutOutAt(8);
  assert.deepEqual(h.edits, [{ action: "delete_range", start: 6, end: 8 }]);
  h.timeline.setEditTarget("A"); h.timeline.cutOutAt(6);
  assert.equal(h.timeline.cutOutAt(8), false);
  assert.equal(h.edits.length, 1);
});

test("Together Blade splits all sources even at a boundary that only A already has", () => {
  const h = sequenceFixture(); h.timeline.setTool("blade");
  h.timeline.pointerDown(h.point(3, 60)); h.timeline.pointerUp(h.point(3, 60));
  assert.deepEqual(h.edits, [{ action: "split", time: 3, target: "edit" }]);
  h.timeline.pointerDown(h.point(1, 110)); h.timeline.pointerUp(h.point(1, 110));
  assert.deepEqual(h.edits.at(-1), { action: "split", time: 1, target: "edit" });
  h.timeline.pointerDown(h.point(0, 110)); h.timeline.pointerUp(h.point(0, 110));
  assert.equal(h.edits.length, 2, "edges cannot create empty clips");
});

test("Together Blade refuses a valid A split when it would create a sub-frame fragment on B", () => {
  for (const partial of [{ start: 0, end: 2.001 }, { start: 1.999, end: 4 }]) {
    const h = sequenceFixture();
    h.project.manual.source_tracks.B = [{ id: "b", ...partial, source_start: 0 }];
    h.timeline.setTool("blade");
    assert.equal(h.timeline.canSplitAt(2), false);
    h.timeline.pointerMove(h.point(2, 60));
    assert.equal(h.canvas.style.cursor, "not-allowed");
    h.timeline.pointerDown(h.point(2, 60)); h.timeline.pointerUp(h.point(2, 60));
    assert.deepEqual(h.edits, [], "no partial linked split is submitted");
    h.timeline.setEditTarget("A");
    assert.equal(h.timeline.canSplitAt(2), true, "independent A editing is unaffected");
    h.timeline.pointerDown(h.point(2, 60)); h.timeline.pointerUp(h.point(2, 60));
    assert.deepEqual(h.edits, [{ action: "split", time: 2, target: "A" }]);
  }
});

test("Together Blade permits other-track gaps and exact cuts but does not repeat an aligned cut", () => {
  const h = sequenceFixture();
  h.project.manual.source_tracks.B = [{ id: "b", start: 2, end: 4, source_start: 0 }];
  assert.equal(h.timeline.canSplitAt(1), true, "B gap requires no split");
  assert.equal(h.timeline.canSplitAt(2), true, "B starts exactly here and A can split");
  h.project.manual.source_tracks.A = [{ id: "a1", start: 0, end: 2, source_start: 0 }, { id: "a2", start: 2, end: 3, source_start: 5 }];
  assert.equal(h.timeline.canSplitAt(2), false, "both tracks already have this boundary");
});

test("cancelling a Together reorder restores the prior range and does not submit any edit", () => {
  const h = sequenceFixture(); h.timeline.selectRange(4, 5); h.notifications.length = 0;
  h.timeline.pointerDown(h.point(1, 110)); h.timeline.pointerMove(h.point(6, 110));
  h.timeline.pointerCancel(h.point(6, 110));
  assert.deepEqual(plain(h.timeline.selection), { start: 4, end: 5 });
  assert.deepEqual(h.notifications, [{ start: 4, end: 5 }]);
  assert.deepEqual(h.edits, []);
});

test("an empty sequence stays finite and editable after removing all footage", () => {
  const h = sequenceFixture();
  h.project.manual.sequence.duration = 0;
  h.project.manual.source_tracks = { A: [], B: [] }; h.project.draft.keep_ranges = [];
  h.timeline.setProject(h.project); h.timeline.draw();
  assert.deepEqual(plain(h.timeline.targetClips()), []);
  assert.equal(h.canvas.attrs["aria-valuemax"], "0");
  assert.ok(Number.isFinite(h.timeline.geometry().px) && h.timeline.geometry().px > 0);
  h.timeline.pointerDown(h.point(1)); h.timeline.pointerUp(h.point(1));
  assert.equal(h.timeline.selection, null);
  assert.deepEqual(h.edits, []);
  assert.equal(h.timeline.editTarget, "edit");
});

test("sequence Select grabs and moves a clip into occupied time using insert semantics", () => {
  const h = sequenceFixture();
  h.timeline.setEditTarget("A");
  h.timeline.pointerMove(h.point(1));
  assert.equal(h.canvas.style.cursor, "grab");
  const original = JSON.stringify(h.project);
  h.timeline.pointerDown(h.point(1));
  assert.equal(h.canvas.style.cursor, "grabbing");
  assert.deepEqual(h.notifications, []);
  h.timeline.pointerMove(h.point(5));
  assert.equal(h.timeline.gesture.collision, false, "occupied sequence time must not be rejected as overlap");
  h.timeline.pointerUp(h.point(5));
  assert.deepEqual(h.edits, [{ action: "track_move", slot: "A", clip_id: "a1", start: 4 }]);
  assert.deepEqual(h.notifications, [{ start: 0, end: 3 }]);
  assert.equal(JSON.stringify(h.project), original, "backend owns atomic insertion and shifting");
});

test("sequence exposes a trim tail but normal moves append without empty time", () => {
  const h = sequenceFixture();
  h.timeline.setEditTarget("A");
  assert.equal(h.scope.timelineDuration(h.project), 12, "source A is30s but sequence is12s");
  assert.equal(h.canvas.attrs["aria-valuemax"], "12");
  assert.equal(h.timeline.geometry().duration, 13);
  assert.equal(h.timeline.timeFromEvent(h.point(12.8)), 12.8);
  h.timeline.pointerDown(h.point(1)); h.timeline.pointerUp(h.point(12.8));
  assert.deepEqual(h.edits, [{ action: "track_move", slot: "A", clip_id: "a1", start: 9 }]);
  assert.equal(h.timeline.selectableRangeAt(12.8), null, "blank tail must not become phantom source footage");
  h.timeline.selectRange(10, 12.8);
  assert.deepEqual(plain(h.timeline.selection), { start: 10, end: 12 });
});

test('white edge drag extends source A into a gap without moving the whole cut',()=>{
  const h=sequenceFixture();h.timeline.setEditTarget('A');h.timeline.selectRange(3,6);
  const before=JSON.stringify(h.project);
  h.timeline.pointerDown(h.point(6,60));assert.equal(h.timeline.gesture.kind,'trim');
  h.timeline.pointerMove(h.point(9,60));assert.equal(h.canvas.style.cursor,'ew-resize');
  assert.deepEqual(plain(h.timeline.selection),{start:3,end:8},'next clip stops the extension');
  h.timeline.pointerUp(h.point(9,60));
  assert.deepEqual(h.edits,[{action:'sequence_trim_edge',start:3,end:6,edge:'end',time:8,slot:'A'}]);
  assert.equal(JSON.stringify(h.project),before,'API owns source changes');
});

test('left edge reveals earlier source frames and stops at the previous clip',()=>{
  const h=sequenceFixture();h.project.manual.source_tracks.A[2].source_start=20;
  h.timeline.setEditTarget('A');h.timeline.selectRange(8,12);
  h.timeline.pointerDown(h.point(8,60));h.timeline.pointerUp(h.point(5,60));
  assert.deepEqual(h.edits,[{action:'sequence_trim_edge',start:8,end:12,edge:'start',time:6,slot:'A'}]);
});

test('edge at source-media limit never invents frames; range tool stays selection-only',()=>{
  const h=sequenceFixture();h.timeline.setEditTarget('A');h.timeline.selectRange(8,12);
  h.timeline.pointerDown(h.point(8,60));h.timeline.pointerUp(h.point(6,60));
  assert.deepEqual(h.edits,[],'source starts at zero so no left extension exists');
  h.timeline.setTool('range');h.timeline.selectRange(3,6);
  h.timeline.pointerDown(h.point(6,60));h.timeline.pointerUp(h.point(7,60));
  assert.deepEqual(h.edits,[],'Range edges do not trim media');
});

test('Together edges carry scope and Escape cancels a trim without saving',()=>{
  const h=sequenceFixture();h.timeline.selectRange(0,3);
  h.timeline.pointerDown(h.point(3,60));h.timeline.pointerUp(h.point(2,60));
  assert.deepEqual(h.edits,[{action:'sequence_trim_edge',start:0,end:3,edge:'end',time:2}]);
  h.edits.length=0;h.timeline.selectRange(0,3);
  h.timeline.pointerDown(h.point(3,60));h.timeline.pointerMove(h.point(2,60));
  h.timeline.keyDown({key:'Escape',preventDefault(){},stopPropagation(){}});
  assert.deepEqual(plain(h.timeline.selection),{start:0,end:3});assert.equal(h.timeline.gesture,null);assert.deepEqual(h.edits,[]);
});

test('gap detection retains intervals covered by either source',()=>{
  const h=sequenceFixture();
  assert.deepEqual(plain(h.scope.sequenceGaps(h.project,h.timeline.getTrackClips)),[]);
  assert.deepEqual(plain(h.scope.sequenceGaps(h.project,h.timeline.getTrackClips,'A')),[{start:6,end:8}]);
  h.project.manual.source_tracks.B[1].start=9;
  assert.deepEqual(plain(h.scope.sequenceGaps(h.project,h.timeline.getTrackClips)),[{start:6,end:8}]);
});

test('a one-frame 60 FPS cut cannot be pushed into its neighbor after switching to 30 FPS',()=>{
  const h=sequenceFixture({fps:30});h.timeline.setEditTarget('A');
  h.project.manual.source_tracks.A=[{id:'one',start:0,end:1/60,source_start:0},{id:'next',start:1/60,end:6,source_start:5}];
  assert.equal(h.timeline.trimEdgeTime(h.project.manual.source_tracks.A[0],'end',0),1/60);
});

for (const compact of [true, false]) {
  test(`sequence lane hitboxes match visible tracks and never create a phantom B (${compact ? "compact" : "full"})`, () => {
    const h = sequenceFixture({ compact });
    assert.deepEqual(plain(h.timeline.trackLane("A")), { top: 36, bottom: 84 });
    assert.deepEqual(plain(h.timeline.trackLane("B")), { top: 92, bottom: 140 });
    for (const [y,target] of [[35,null],[36,"A"],[84,"A"],[85,null],[92,"B"],[140,"B"],[141,null],[152,null],[174,null],[198,null]]) {
      assert.equal(h.timeline.targetAtEvent(h.point(1,y)), target, `y=${y}`);
    }
    h.timeline.setEditTarget("B");
    h.timeline.pointerDown(h.point(1,160)); h.timeline.pointerUp(h.point(1,160));
    assert.equal(h.timeline.editTarget,"B", "layout changes keep the active source track");
    assert.deepEqual(h.layouts,[{start:0,end:12,camera:"stacked"}]);
    h.timeline.draw(); assert.equal(h.canvas.height,230);
    delete h.project.sources.B; h.timeline.setProject(h.project);
    assert.equal(h.timeline.editTarget,"edit");
    h.timeline.pointerDown(h.point(1,110)); h.timeline.pointerUp(h.point(1,110));
    assert.equal(h.timeline.editTarget,"edit");
    assert.equal(h.timeline.targetAtEvent(h.point(1,110)),null);
    assert.equal(h.timeline.inLayoutLane(h.point(1,96)),true);
    assert.equal(h.timeline.inLayoutLane(h.point(1,118)),true);
    assert.equal(h.timeline.inLayoutLane(h.point(1,119)),false);
    h.timeline.setEditTarget("B"); assert.equal(h.timeline.editTarget,"edit");
    h.timeline.draw(); assert.equal(h.canvas.height,174);
    assert.equal(h.timeline.inSelectionArea(h.point(1,175)),false);
  });
}

test("sequence Range and Shift select partial footage instead of moving clips", () => {
  for (const shiftKey of [false,true]) {
    const h=sequenceFixture();
    h.timeline.setTool(shiftKey?"select":"range");
    h.timeline.pointerDown(h.point(1,80,{shiftKey}));
    h.timeline.pointerUp(h.point(2,80,{shiftKey}));
    assert.deepEqual(h.notifications,[{start:1,end:2}]);
    assert.deepEqual(h.edits,[]);
  }
});

test("a persisted60fps frame remains selectable and zoomable after switching to30fps", () => {
  const h=sequenceFixture({twoSources:false,fps:30});
  h.project.manual.source_tracks.A=[{id:"one-frame",start:1,end:1+1/60,source_start:2}];
  h.timeline.setProject(h.project);
  h.timeline.pointerDown(h.point(1+1/120)); h.timeline.pointerUp(h.point(1+1/120));
  assert.deepEqual(h.notifications,[{start:1,end:1+1/60}]);
  assert.equal(h.timeline.zoomToSelection(),true);
  assert.deepEqual(h.edits,[]);
  h.timeline.fit();
  h.timeline.setSelection(null,false);
  h.timeline.setTool("range");
  h.timeline.pointerDown(h.point(1)); h.timeline.pointerUp(h.point(1+1/60));
  assert.ok(Math.abs(h.timeline.selection.end-h.timeline.selection.start-1/60)<1e-9);
  assert.equal(h.timeline.canSplitClip(h.project.manual.source_tracks.A[0],1+1/120),false);
});

test("sequence Blade creates individual frames at the configured output fps, never subframe pieces", () => {
  for (const fps of [24,25,30,50,60]) {
    const h=sequenceFixture({fps});
    h.timeline.setEditTarget("B");
    const frame=1/fps;
    h.project.manual.source_tracks.B=[{id:"two-frames",start:0,end:frame*2,source_start:1}];
    h.timeline.setTool("blade");
    h.timeline.pointerDown(h.point(frame,110)); h.timeline.pointerUp(h.point(frame,110));
    assert.equal(h.edits.length,1,`${fps}fps frame boundary is accepted`);
    assert.equal(h.edits[0].action,"split"); assert.equal(h.edits[0].target,"B");
    assert.ok(Math.abs(h.edits[0].time-frame)<1e-9);
    // Mimic the saved split before clicking near the same boundary again.
    h.project.manual.source_tracks.B = [
      {id:"left-frame",start:0,end:frame,source_start:1},
      {id:"right-frame",start:frame,end:frame*2,source_start:1+frame},
    ];
    h.timeline.pointerDown(h.point(frame/2,110)); h.timeline.pointerUp(h.point(frame/2,110));
    assert.equal(h.edits.length,1, "Blade cannot create a subframe clip");
  }
});

test("pixel-based Cut clicks land on complete output frames", () => {
  for (const fps of [24, 25, 30, 50, 60]) {
    const h = sequenceFixture({fps}); h.timeline.setTool("blade");
    h.timeline.pointerDown(h.point(1.004)); h.timeline.pointerUp(h.point(1.004));
    assert.equal(h.edits[0].time, 1);
  }
});

test("Range then Select moves exactly the selected part, never the enclosing recording", () => {
  for (const target of ["edit", "A", "B"]) {
    const h = sequenceFixture(); h.timeline.setEditTarget(target);
    const y = target === "B" ? 110 : 60;
    h.timeline.setTool("range");
    h.timeline.pointerDown(h.point(1, y)); h.timeline.pointerUp(h.point(2, y));
    h.timeline.setTool("select");
    h.timeline.pointerDown(h.point(1.5, y)); h.timeline.pointerUp(h.point(5.5, y));
    assert.deepEqual(h.edits, [{action:"sequence_move_range",start:1,end:2,to:5,...(target === "edit" ? {} : {slot:target})}]);
  }
});

test("sequence Cut out uses one output frame while legacy minimum stays unchanged", () => {
  for (const fps of [30,60]) {
    const h=sequenceFixture({fps});
    h.timeline.setEditTarget("A");
    h.timeline.setTool("remove_between"); h.timeline.cutOutAt(.1);
    assert.equal(h.timeline.cutOutAt(.1+1/fps/2),false);
    assert.equal(h.timeline.cutOutAt(.1+1/fps),true);
    assert.equal(h.edits.length,1); assert.equal(h.edits[0].target,"A");
    assert.ok(h.timeline.selection);
  }
  const h=fixture(); h.timeline.setTool("remove_between"); h.timeline.cutOutAt(.1);
  assert.equal(h.timeline.cutOutAt(.1+1/60),false);
});

test("separate source lanes select their own clips and preserve the global edit", () => {
  const h = fixture({ tracks: true }); const before = JSON.stringify(h.project);
  h.timeline.pointerDown(h.event(1, { clientY: 170 }));
  h.timeline.pointerUp(h.event(1, { clientY: 170 }));
  assert.equal(h.timeline.editTarget, "B");
  assert.deepEqual(h.notifications.at(-1), { start: 0, end: 3 });
  assert.equal(JSON.stringify(h.project), before);
  h.timeline.draw(); assert.equal(h.canvas.style.height, "248px");
});

test("source blade targets B, including material outside global keep ranges", () => {
  const h = fixture({ tracks: true }); h.timeline.setTool("blade");
  h.timeline.pointerDown(h.event(2, { clientY: 170 }));
  h.timeline.pointerUp(h.event(2, { clientY: 170 }));
  assert.deepEqual(h.edits, [{ action: "split", time: 2, target: "B" }]);
  h.timeline.pointerDown(h.event(6, { clientY: 135 }));
  h.timeline.pointerUp(h.event(6, { clientY: 135 }));
  assert.deepEqual(h.edits.at(-1), { action: "split", time: 6, target: "A" });
});

test("move drags B into an empty gap and rejects overlapping moves", () => {
  const h = fixture({ tracks: true }); h.timeline.setTool("move");
  h.timeline.pointerDown(h.event(1, { clientY: 170 }));
  h.timeline.pointerMove(h.event(5, { clientY: 170 }));
  h.timeline.pointerUp(h.event(5, { clientY: 170 }));
  assert.deepEqual(h.edits, [{ action: "track_move", slot: "B", clip_id: "b1", start: 4 }]);
  h.timeline.pointerDown(h.event(1, { clientY: 170 }));
  h.timeline.pointerUp(h.event(8, { clientY: 170 }));
  assert.equal(h.edits.length, 1, "overlapping target must not submit");
});

test("changing track cancels a half-finished cut and layout clicks target the entire edit", () => {
  const h = fixture({ tracks: true });
  h.timeline.setEditTarget("B"); h.timeline.setTool("remove_between"); h.timeline.cutOutAt(1);
  h.timeline.setEditTarget("A"); assert.equal(h.timeline.cutAnchor, null);
  h.timeline.cutOutAt(1); h.timeline.cutOutAt(2);
  assert.deepEqual(h.edits, [{ action: "delete_range", start: 1, end: 2, target: "A" }]);
  h.project.draft.camera_plan = [{ start: 0, end: 4, camera: "stacked" }];
  h.timeline.setTool("select");
  h.timeline.pointerDown(h.event(1, { clientY: 202 })); h.timeline.pointerUp(h.event(1, { clientY: 202 }));
  assert.equal(h.timeline.editTarget, "edit");
  assert.deepEqual(h.layouts, [{ start: 0, end: 4, camera: "stacked" }]);
});

test("A edits remain accessible after B is removed; missing B cannot be selected", () => {
  const h = fixture({ tracks: true }); h.project.sources.B = null; h.timeline.setProject(h.project);
  assert.equal(h.timeline.hasTrackLanes(), true);
  h.timeline.setEditTarget("B"); assert.equal(h.timeline.editTarget, "edit");
  h.timeline.setEditTarget("A"); assert.equal(h.timeline.editTarget, "A");
});

test("waveform follows analyzed source clips and never substitutes a different source", () => {
  const h = fixture({ tracks: true });
  h.project.analysis = { audio_source: "B", audio_timeline_offset: 2 };
  h.project.manual.source_mixer = { audio_slot: "B" };
  const bins = [{ start: 6, end: 7, rms_dbfs: -20 }];
  assert.deepEqual(plain(h.timeline.audioTimelineRanges(bins)), [{ start: 0, end: 1, rms_dbfs: -20 }]);
  assert.equal(h.timeline.audioTimelineRanges(bins), h.timeline.audioTimelineRanges(bins), "repaints reuse mapped bins");
  h.project.manual.source_mixer.audio_slot = "A";
  assert.deepEqual(plain(h.timeline.audioTimelineRanges(bins)), []);
});

function waveformStrokes(h) {
  const segments = [];
  let previous;
  const ctx = h.canvas.getContext("2d");
  ctx.moveTo = (x, y) => { previous = { x, y }; };
  ctx.lineTo = (x, y) => { segments.push({ from: previous, to: { x, y } }); };
  h.timeline.drawWaveform(ctx, 50, 600);
  return segments.filter(line => line.from.x === line.to.x && line.from.y !== line.to.y);
}

test("source waveform draws A above B, filters each occurrence and updates in place", () => {
  const h = sequenceFixture();
  const { A, B } = h.project.manual.source_tracks;
  const bin = start => ({ start, end: start + 1, rms_dbfs: -36 });
  h.project.pre_analysis = { audio: {
    A: { waveform: [bin(10), bin(15), bin(0)] }, B: { waveform: [bin(5), bin(15)] },
  } };
  B[0].audio_enabled = true;
  A[1].audio_enabled = false;
  const at = x => waveformStrokes(h).filter(line => line.from.x === x);
  const overlap = at(25);
  assert.equal(overlap.length, 2);
  assert.ok(overlap[0].to.y < overlap[1].from.y, "both microphones have their own visible row");
  assert.equal(at(175).length, 0, "muting A does not turn on B");
  assert.equal(at(275).length, 0, "B's other occurrence still follows the project");
  assert.equal(at(425).length, 1, "later A audio remains audible");
  B[0].audio_enabled = false;
  assert.equal(at(25).length, 1, "muting a clip invalidates cached bins without a geometry change");
  A[0].audio_enabled = false;
  assert.equal(at(25).length, 0);
  delete B[0].audio_enabled;
  h.project.settings.audio_source = "B";
  assert.equal(at(25).length, 1);
  assert.equal(at(275).length, 1);
  assert.equal(at(425).length, 0);
});

test("muted legacy B analysis hides waveform and clipping while keeping its caption clock", () => {
  const h = sequenceFixture();
  const bins = [{ start: 7, end: 8, rms_dbfs: -12 }];
  h.project.analysis = { audio_source: "B", audio_timeline_offset: 2, audio: { waveform: bins, ranges: { clipping: bins } } };
  h.project.manual.source_mixer = { audio_slot: "B" };
  const clip = h.project.manual.source_tracks.B[0];
  clip.audio_enabled = false;
  assert.equal(waveformStrokes(h).length, 0);
  const countWarnings = () => {
    h.draws.length = 0;
    h.timeline.drawAudioEvidence(h.canvas.getContext("2d"), 50);
    return h.draws.length;
  };
  assert.equal(countWarnings(), 0);
  assert.deepEqual(plain(h.timeline.audioTimelineRanges(bins)), [{ start: 0, end: 1, rms_dbfs: -12 }]);
  clip.audio_enabled = true;
  assert.ok(waveformStrokes(h).some(line => line.from.x === 25));
  assert.equal(countWarnings(), 1);
});

test("silent selected original never substitutes a second mic unless explicitly enabled", () => {
  const h = sequenceFixture();
  h.project.sources.A.has_audio = false;
  h.project.sources.B.has_audio = true;
  h.project.pre_analysis = { audio: { B: { waveform: [{ start: 5, end: 6, rms_dbfs: -12 }] } } };
  assert.equal(waveformStrokes(h).length, 0);
  h.project.manual.source_tracks.B[0].audio_enabled = true;
  assert.ok(waveformStrokes(h).some(line => line.from.x === 25));
  h.project.sources.B.has_audio = false;
  assert.equal(waveformStrokes(h).length, 0);
});

test("wide clip labels show only explicit sound choices without changing the timeline layout", () => {
  const h = sequenceFixture();
  h.timeline.setEditTarget("A");
  const before = plain(h.timeline.mediaLayout());
  h.project.manual.source_tracks.A[0].audio_enabled = false;
  h.project.manual.source_tracks.B[0].audio_enabled = true;
  h.timeline.draw();
  const labels = h.draws.map(row => String(row.text));
  assert.ok(labels.some(text => text.startsWith("A1 · Muted · ")));
  assert.ok(labels.some(text => text.startsWith("B1 · Sound · ")));
  assert.ok(labels.some(text => text.startsWith("A2 · ") && !/Sound|Muted/.test(text)));
  assert.deepEqual(plain(h.timeline.mediaLayout()), before);
});

test("manual source audio draws measured upload bins before any AI analysis", () => {
  const h = fixture({ tracks: true });
  h.project.pre_analysis = { audio: { A: { waveform: [{ start: 1, end: 2, rms_dbfs: -20, peak_dbfs: -12 }] } } };
  assert.ok(waveformStrokes(h).some(line => line.from.x === 75), "audible upload must draw a real waveform");
});

test("switching to B draws its native bins through trimmed clips without applying analysis offset twice", () => {
  const h = fixture({ tracks: true });
  h.project.analysis = { audio_source: "A", audio_timeline_offset: 2, audio: { waveform: [{ start: 1, end: 2, rms_dbfs: -12 }] } };
  h.project.pre_analysis = { audio: { B: { waveform: [{ start: 4, end: 5, rms_dbfs: -20, peak_dbfs: -12 }] } } };
  h.project.manual.source_mixer = { audio_slot: "B" };
  const lines = waveformStrokes(h);
  assert.ok(lines.some(line => line.from.x === 25), "B source 4–5 belongs at edit 0–1");
  assert.ok(!lines.some(line => line.from.x === 75), "A waveform must not leak into B");
});

test("source waveform follows moved copies and refreshes after an in-place trim", () => {
  const h = fixture({ tracks: true });
  h.project.pre_analysis = { audio: { A: { waveform: [{ start: 4, end: 5, rms_dbfs: -20 }] } } };
  h.project.manual.source_tracks.A = [
    { id: "first", start: 2, end: 4, source_start: 4 },
    { id: "copy", start: 8, end: 10, source_start: 4 },
  ];
  let lines = waveformStrokes(h);
  assert.ok(lines.some(line => line.from.x === 125));
  assert.ok(lines.some(line => line.from.x === 425));
  assert.ok(!lines.some(line => line.from.x === 225), "removed original time must stay empty");
  h.project.manual.source_tracks.A[0].start = 3;
  h.project.manual.source_tracks.A[0].source_start = 5;
  lines = waveformStrokes(h);
  assert.ok(!lines.some(line => line.from.x === 125), "trim cannot reuse stale cached bins");
  assert.ok(lines.some(line => line.from.x === 425), "the untouched copy still has measured audio");
});

test("legacy B analysis remains a waveform fallback with its analysis-clock offset", () => {
  const h = fixture({ tracks: true });
  h.project.analysis = { audio_source: "B", audio_timeline_offset: 2, audio: { waveform: [{ start: 6, end: 7, rms_dbfs: -20 }] } };
  h.project.manual.source_mixer = { audio_slot: "B" };
  assert.ok(waveformStrokes(h).some(line => line.from.x === 25));
  h.project.manual.source_mixer.audio_slot = "A";
  assert.equal(waveformStrokes(h).length, 0, "analyzed B audio never decorates selected A");
});

test("measured digital silence and a source without audio never create peaks", () => {
  const h = fixture({ tracks: true });
  h.project.sources.A.has_audio = true;
  h.project.pre_analysis = { audio: { A: { available: true, waveform: [{ start: 0, end: 1, rms_dbfs: -100, peak_dbfs: -100 }] } } };
  assert.equal(waveformStrokes(h).length, 0, "silence is measured zero, not minimum decorative bars");
  h.project.sources.A.has_audio = false;
  h.project.sources.B.has_audio = false;
  h.project.pre_analysis.audio.A.waveform[0].rms_dbfs = -6;
  assert.equal(waveformStrokes(h).length, 0, "no-audio metadata takes precedence over stale data");
});

test("waveform uses the host's pending audio selection without changing stored settings", () => {
  const h = fixture({ tracks: true });
  h.project.pre_analysis = { audio: {
    A: { waveform: [{ start: 1, end: 2, rms_dbfs: -20 }] },
    B: { waveform: [{ start: 4, end: 5, rms_dbfs: -20 }] },
  } };
  h.timeline.getAudioSlot = () => "B";
  assert.ok(waveformStrokes(h).some(line => line.from.x === 25));
  assert.equal(h.project.manual.source_mixer, undefined);
});

test("zoomed and scrolled source waveforms occupy measured spans within the visible viewport", () => {
  const h = fixture({ tracks: true, width: 100 });
  h.project.pre_analysis = { audio: { A: { waveform: [{ start: 1, end: 2, rms_dbfs: -20 }] } } };
  h.scroll.scrollLeft = 150;
  const segments = [], ctx = h.canvas.getContext("2d"); let previous;
  ctx.moveTo = (x, y) => { previous = { x, y }; };
  ctx.lineTo = (x, y) => { segments.push({ from: previous, to: { x, y } }); };
  h.timeline.drawWaveform(ctx, 200, 2400);
  const vertical = segments.filter(line => line.from.x === line.to.x && line.from.y !== line.to.y);
  assert.ok(vertical.length > 10, "zoomed measured bins cover their real duration");
  assert.ok(vertical.every(line => line.from.x >= 200 && line.from.x <= 250));
  h.scroll.clientWidth = 50;segments.length = 0;h.timeline.drawWaveform(ctx, 200, 2400);
  assert.equal(segments.filter(line => line.from.x === line.to.x && line.from.y !== line.to.y).length, 0);
});

test("imported-audio waveform preserves brief measured peaks at low zoom", () => {
  const h = mediaFixture();
  h.project.assets.sound = { kind: "audio", name: "Impulse", duration: 1, waveform: Array(100).fill(0) };
  h.project.assets.sound.waveform[1] = 1;
  h.project.manual.media_clips = [{ id: "music", asset_id: "sound", role: "music", start: 0, end: 1, source_start: 0 }];
  const segments = [], ctx = h.canvas.getContext("2d");let previous;
  ctx.moveTo = (x, y) => { previous = { x, y }; };
  ctx.lineTo = (x, y) => { if (ctx.strokeStyle === "#86dcc0") segments.push({ from: previous, to: { x, y } }); };
  h.timeline.drawMedia(ctx, 20, 600);
  const row = h.timeline.mediaRows()[0];
  assert.ok(segments.some(line => line.to.y - line.from.y === 31), "pixel buckets retain the actual peak instead of skipping it");
  assert.ok(segments.every(line => line.from.y >= row.top + 18 && line.to.y <= row.bottom - 7), "measured waves stay below the name and inside the audio row");
  h.project.assets.sound.waveform[99] = .5;
  h.project.manual.media_clips[0].source_start = 1;
  segments.length = 0;h.timeline.drawMedia(ctx, 20, 600);
  assert.ok(!segments.some(line => line.to.y !== line.from.y), "audio beyond the source cannot repeat its last sample");
});

test("time labels truncate tenths without floating-point underflow or second overflow", () => {
  const { scope } = fixture();
  for (const [seconds, expected] of [
    [1.2, "00:01.2"], [3.5, "00:03.5"], [1.2999, "00:01.2"],
    [59.999, "00:59.9"], [59.99999999999999, "00:59.9"],
    [60, "01:00.0"], [3599.999, "59:59.9"], [3600, "01:00:00.0"],
    [3601.2, "01:00:01.2"], [3663.5, "01:01:03.5"], [43201.2, "12:00:01.2"],
  ]) {
    assert.equal(scope.formatTime(seconds, true), expected, String(seconds));
    assert.equal(scope.formatTime(seconds), expected.slice(0, -2), String(seconds));
  }
});

test("non-finite and negative time labels safely fall back to zero", () => {
  const { scope } = fixture();
  for (const seconds of [NaN, Infinity, -Infinity, -3, undefined, "invalid"]) {
    assert.equal(scope.formatTime(seconds, true), "00:00.0");
    assert.equal(scope.formatTime(seconds), "00:00");
  }
});

test("editable clips respect real keep gaps and explicit split points without mutating the draft", () => {
  const { project, scope } = fixture();
  const original = JSON.stringify(project);
  assert.deepEqual(plain(scope.editableClips(project)), [
    { start: 0, end: 2, index: 0 }, { start: 2, end: 5, index: 1 }, { start: 7, end: 12, index: 2 },
  ]);
  assert.equal(JSON.stringify(project), original);
  assert.deepEqual(plain(scope.editableClips({ sources: { A: { duration: 12 } } })), []);
});

test("invalid, out-of-source and overlapping ranges cannot produce phantom clips", () => {
  const { scope } = fixture();
  const clips = plain(scope.editableClips({ sources: { A: { duration: 12 } }, draft: {
    keep_ranges: [{ start: 2, end: 8 }, { start: -5, end: 4 }, { start: 8, end: 30 }, { start: "bad", end: 10 }],
    edit_points: [-1, 0, 2, 2, 4, 12, 50, "bad"],
  } }));
  assert.deepEqual(clips, [
    { start: 0, end: 2, index: 0 }, { start: 2, end: 4, index: 1 },
    { start: 4, end: 8, index: 2 }, { start: 8, end: 12, index: 3 },
  ]);
});

test("near-duplicate split points never create missing kept time", () => {
  const { scope, project } = fixture();
  project.draft.edit_points = [2, 2.01, 2.01, 4.99];
  assert.deepEqual(plain(scope.editableClips(project)), [
    { start: 0, end: 2, index: 0 }, { start: 2, end: 5, index: 1 }, { start: 7, end: 12, index: 2 },
  ]);
});

for (const compact of [true, false]) {
  test(`EDIT click selects one real clip and seeks without making any edit (${compact ? "compact" : "full"})`, () => {
    const { timeline, event, notifications, seeks, edits } = fixture({ compact });
    timeline.pointerDown(event(3));
    timeline.pointerUp(event(3));
    assert.deepEqual(notifications, [{ start: 2, end: 5 }]);
    assert.deepEqual(seeks, [3]);
    assert.deepEqual(edits, []);
    timeline.pointerDown(event(6));
    timeline.pointerUp(event(6));
    assert.deepEqual(notifications.at(-1), { start: 5, end: 7 });
    assert.equal(seeks.at(-1), 6);
  });
}

test("a click exactly on a split boundary chooses the following clip", () => {
  const { timeline, event, notifications } = fixture();
  timeline.pointerDown(event(2));
  timeline.pointerUp(event(2));
  assert.deepEqual(notifications, [{ start: 2, end: 5 }]);
});

for (const compact of [true, false]) {
  test(`Select dragging selects across kept and removed material without Shift (${compact ? "compact" : "full"})`, () => {
    const { timeline, event, notifications, seeks, edits } = fixture({ compact });
    timeline.pointerDown(event(3));
    timeline.pointerMove(event(6));
    timeline.pointerUp(event(9));
    assert.deepEqual(seeks, [3, 6, 9]);
    assert.deepEqual(notifications, [{ start: 3, end: 9 }]);
    assert.deepEqual(plain(timeline.selection), { start: 3, end: 9 });
    assert.deepEqual(edits, []);
    assert.equal(timeline.scrubbing, false);

    timeline.pointerDown(event(6));
    timeline.pointerUp(event(6.5));
    assert.deepEqual(seeks.slice(-2), [6, 6.5]);
    assert.deepEqual(plain(timeline.selection), { start: 6, end: 6.5 });
  });
}

for (const tool of ["select", "range", "blade", "remove_between"]) {
  test(`ruler scrubs normally with ${tool} tool and does not apply edits`, () => {
    const { timeline, event, notifications, seeks, edits } = fixture();
    timeline.setTool(tool);
    timeline.pointerDown(event(1, { clientY: 30 }));
    timeline.pointerMove(event(3, { clientY: 65 }));
    timeline.pointerUp(event(3, { clientY: 65 }));
    assert.deepEqual(seeks, [1, 3]);
    assert.deepEqual(notifications, []);
    assert.deepEqual(edits, []);
  });
}

test("range tool and Shift drag notify once on release and never mutate media", () => {
  for (const shiftKey of [false, true]) {
    const { timeline, event, notifications, seeks, edits, project } = fixture();
    const original = JSON.stringify(project);
    timeline.setTool(shiftKey ? "select" : "range");
    timeline.pointerDown(event(1, { shiftKey }));
    timeline.pointerMove(event(4, { shiftKey }));
    assert.deepEqual(plain(timeline.selection), { start: 1, end: 4 });
    assert.deepEqual(notifications, []);
    timeline.pointerUp(event(4, { shiftKey }));
    assert.deepEqual(notifications, [{ start: 1, end: 4 }]);
    assert.deepEqual(seeks, [1, 4]);
    assert.deepEqual(edits, []);
    assert.equal(JSON.stringify(project), original);
  }
});

test("range selection snaps to edit boundaries and Alt bypasses snapping", () => {
  for (const altKey of [false, true]) {
    const { timeline, event } = fixture();
    timeline.setSnapping(true);
    timeline.setTool("range");
    timeline.pointerDown(event(2.08, { altKey }));
    timeline.pointerUp(event(4.92, { altKey }));
    const expected = altKey ? { start: 2.08, end: 4.92 } : { start: 2, end: 5 };
    assert.ok(Math.abs(timeline.selection.start - expected.start) < .00001);
    assert.ok(Math.abs(timeline.selection.end - expected.end) < .00001);
  }
});

for (const y of [65, 105, 135, 175]) {
  test(`default selection drags on the filmstrip and all linked lanes, with no implicit snapping (y=${y})`, () => {
    const { timeline, event, notifications, edits } = fixture();
    timeline.pointerDown(event(1.96, {clientY:y}));
    assert.deepEqual(notifications, [], "pointerdown must not open the trim inspector and move the canvas");
    timeline.pointerMove(event(7.06, {clientY:y}));
    timeline.pointerUp(event(7.06, {clientY:y}));
    assert.ok(Math.abs(timeline.selection.start - 1.96) < .00001);
    assert.ok(Math.abs(timeline.selection.end - 7.06) < .00001);
    assert.equal(notifications.length, 1);
    assert.deepEqual(edits, []);
  });
}

test("clicking omitted source footage selects leading, internal and trailing gaps", () => {
  const { timeline, project, event } = fixture();
  project.draft.keep_ranges = [{start:2,end:5},{start:7,end:10}];
  for (const [time, expected] of [[1,{start:0,end:2}], [6,{start:5,end:7}], [11,{start:10,end:12}]]) {
    timeline.clearSelection(); timeline.pointerDown(event(time)); timeline.pointerUp(event(time));
    assert.deepEqual(plain(timeline.selection), expected);
  }
});

test("selection edges can be adjusted from the filmstrip, without forcing kept boundaries", () => {
  const { timeline, event } = fixture();
  timeline.setSelection({ start: 3, end: 6 });
  timeline.pointerDown(event(6, {clientY:65})); timeline.pointerUp(event(7.06, {clientY:65}));
  assert.ok(Math.abs(timeline.selection.end - 7.06) < .00001);
  assert.equal(timeline.selection.start, 3);
});

test("reverse Select drag crosses removed footage; ruler dragging preserves its range", () => {
  const { timeline, event, notifications, seeks } = fixture();
  timeline.pointerDown(event(9)); timeline.pointerUp(event(3));
  assert.deepEqual(plain(timeline.selection), {start:3,end:9});
  timeline.pointerDown(event(4, {clientY:30})); timeline.pointerUp(event(6, {clientY:30}));
  assert.deepEqual(plain(timeline.selection), {start:3,end:9});
  assert.deepEqual(notifications, [{start:3,end:9}]);
  assert.equal(seeks.at(-1), 6);
});

test("cancelling a default Select drag restores the previous selection without committing", () => {
  const { timeline, event, notifications, edits } = fixture();
  timeline.setSelection({start:8,end:11}, false);
  timeline.pointerDown(event(1)); timeline.pointerMove(event(4));
  assert.deepEqual(notifications, []);
  timeline.pointerCancel(event(4)); timeline.pointerUp(event(4));
  assert.deepEqual(plain(timeline.selection), {start:8,end:11});
  assert.deepEqual(notifications, [{start:8,end:11}]);
  assert.deepEqual(edits, []);
});

test("a removed passage can be selected and previewed independently of the kept clips", () => {
  const { timeline, event, notifications, seeks, edits } = fixture();
  timeline.setTool("range");
  timeline.pointerDown(event(5.5));
  timeline.pointerUp(event(6.5));
  assert.deepEqual(notifications, [{ start: 5.5, end: 6.5 }]);
  assert.deepEqual(seeks, [5.5, 6.5]);
  assert.deepEqual(edits, []);
});

test("selection snapping never changes the exact source frame requested for preview", () => {
  const { timeline, event, seeks } = fixture();
  timeline.setSnapping(true);
  timeline.setTool("range");
  timeline.pointerDown(event(5.08));
  timeline.pointerUp(event(6.92));
  assert.deepEqual(plain(timeline.selection), { start: 5, end: 7 });
  assert.ok(Math.abs(seeks[0] - 5.08) < .00001);
  assert.ok(Math.abs(seeks[1] - 6.92) < .00001);
});

test("selection edges adjust a proposed range only and snap unless Alt is pressed", () => {
  const { timeline, event, notifications, seeks, edits, project } = fixture();
  timeline.setSnapping(true);
  timeline.setSelection({ start: 1, end: 4 }, false);
  const original = JSON.stringify(project);
  timeline.pointerDown(event(4));
  timeline.pointerMove(event(4.91));
  timeline.pointerUp(event(4.91));
  assert.deepEqual(notifications, [{ start: 1, end: 5 }]);
  timeline.pointerDown(event(1));
  timeline.pointerUp(event(2.09, { altKey: true }));
  assert.ok(Math.abs(timeline.selection.start - 2.09) < .00001);
  assert.equal(timeline.selection.end, 5);
  assert.deepEqual(seeks, [4, 4.91, 1, 2.09]);
  assert.deepEqual(edits, []);
  assert.equal(JSON.stringify(project), original);
});

test("selection handles do not flip or clear when dragged past the other edge", () => {
  const { timeline, event } = fixture();
  timeline.setSelection({ start: 2, end: 5 }, false);
  timeline.pointerDown(event(2));
  timeline.pointerUp(event(7));
  assert.equal(timeline.selection.end, 5);
  assert.ok(timeline.selection.start > 4.9 && timeline.selection.start < 5);
});

test("blade requests an explicit split callback only on completed kept-clip clicks", () => {
  const { timeline, event, edits, project } = fixture();
  const original = JSON.stringify(project);
  timeline.setTool("blade");
  timeline.pointerDown(event(3));
  assert.deepEqual(edits, []);
  timeline.pointerUp(event(3));
  assert.deepEqual(edits, [{ action: "split", time: 3 }]);
  for (const time of [0, 2, 5, 6, 7, 12]) {
    timeline.pointerDown(event(time)); timeline.pointerUp(event(time));
  }
  timeline.pointerDown(event(3)); timeline.pointerUp(event(4));
  assert.equal(edits.length, 1);
  assert.equal(JSON.stringify(project), original);
});

test("Blade previews removed footage but signals that a removed clip cannot be split", () => {
  const { timeline, canvas, event, seeks, edits } = fixture();
  timeline.setTool("blade");
  timeline.pointerDown(event(6));
  assert.equal(canvas.style.cursor, "not-allowed");
  timeline.pointerUp(event(6));
  assert.deepEqual(seeks, [6]);
  assert.deepEqual(edits, []);
  timeline.pointerMove(event(3));
  assert.equal(canvas.style.cursor, "crosshair");
  timeline.pointerDown(event(3));
  assert.equal(seeks.at(-1), 3);
  assert.deepEqual(edits, []);
  timeline.pointerUp(event(3));
  assert.deepEqual(edits, [{ action: "split", time: 3 }]);
});

test("the scrubber seeks to pointerup even when the device omits its final pointermove", () => {
  const { timeline, event, seeks, edits } = fixture();
  timeline.pointerDown(event(4, { clientY: 30 }));
  timeline.pointerUp(event(6, { clientY: 30 }));
  assert.deepEqual(seeks, [4, 6]);
  assert.deepEqual(edits, []);
});

for (const cancellation of ["pointercancel", "lostpointercapture", "escape"]) {
  test(`${cancellation} restores the selection before a live gesture instead of committing it`, () => {
    const { timeline, event, listeners, notifications, captures, edits } = fixture();
    timeline.setSelection({ start: 7, end: 12 }, false);
    timeline.setTool("range");
    timeline.pointerDown(event(1));
    timeline.pointerMove(event(4));
    if (cancellation === "escape") {
      const key = event(0, { key: "Escape" });
      timeline.keyDown(key);
      assert.equal(key.defaultPrevented, true);
      assert.equal(key.propagationStopped, true);
    } else listeners[cancellation](event(4));
    assert.deepEqual(plain(timeline.selection), { start: 7, end: 12 });
    assert.deepEqual(notifications, [{ start: 7, end: 12 }]);
    assert.equal(captures.size, 0);
    assert.equal(timeline.gesture, null);
    timeline.pointerUp(event(4));
    assert.equal(notifications.length, 1);
    assert.deepEqual(edits, []);
  });
}

test("cancelled blade and foreign pointer events cannot commit a split", () => {
  const { timeline, event, edits } = fixture();
  timeline.setTool("blade");
  timeline.pointerDown(event(3));
  timeline.pointerCancel(event(3, { pointerId: 2 }));
  assert.ok(timeline.gesture);
  timeline.pointerUp(event(3, { pointerId: 2 }));
  assert.ok(timeline.gesture);
  timeline.pointerCancel(event(3));
  timeline.pointerUp(event(3));
  assert.deepEqual(edits, []);
});

test("pointer capture loss/errors are safe and changing tool cancels an unfinished range", () => {
  const { timeline, canvas, event, notifications } = fixture();
  canvas.setPointerCapture = () => { throw Error("NotFoundError"); };
  canvas.hasPointerCapture = () => true;
  canvas.releasePointerCapture = () => { throw Error("NotFoundError"); };
  timeline.setTool("range");
  timeline.pointerDown(event(1));
  timeline.pointerMove(event(4));
  assert.doesNotThrow(() => timeline.setTool("select"));
  assert.equal(timeline.selection, null);
  assert.deepEqual(notifications, [null]);
  assert.equal(timeline.setTool("not-a-tool"), false);
  assert.equal(timeline.tool, "select");
});

test("canvas keys respect already handled shortcuts and prevent duplicate bubbled actions", () => {
  const { timeline, event, seeks } = fixture();
  timeline.keyDown(event(0, { key: "ArrowRight", defaultPrevented: true }));
  assert.deepEqual(seeks, []);
  const right = event(0, { key: "ArrowRight" });
  timeline.keyDown(right);
  assert.deepEqual(seeks, [.25]);
  assert.equal(right.propagationStopped, true);
  timeline.keyDown(event(0, { key: "End" }));
  assert.equal(seeks.at(-1), 12);
});

for (const points of [[1.97, 8], [8, 1.97]]) {
  test(`Cut out uses two exact clicks in either direction (${points}) as one range edit`, () => {
    const { timeline, event, edits, project } = fixture();
    const original = JSON.stringify(project);
    timeline.setTool("remove_between");
    for (const [index, time] of points.entries()) {
      timeline.pointerDown(event(time)); timeline.pointerUp(event(time));
      assert.equal(edits.length, index);
      if (!index) assert.equal(timeline.cutAnchor, time);
    }
    assert.deepEqual(edits, [{ action: "delete_range", start: 1.97, end: 8 }]);
    assert.equal(timeline.cutAnchor, null);
    assert.equal(JSON.stringify(project), original);
    timeline.pointerUp(event(8));
    assert.equal(edits.length, 1);
  });
}

test("invalid, tiny and already removed intervals leave the first cut available", () => {
  const { timeline, edits } = fixture();
  timeline.setTool("remove_between");
  for (const time of [NaN, Infinity, -1, 13]) assert.equal(timeline.cutOutAt(time), false);
  timeline.cutOutAt(5.5);
  for (const time of [5.5, 5.51, 6, NaN]) assert.equal(timeline.cutOutAt(time), false);
  assert.equal(timeline.cutAnchor, 5.5);
  assert.equal(edits.length, 0);
  assert.equal(timeline.cutOutAt(8), true);
  assert.deepEqual(edits, [{ action: "delete_range", start: 5.5, end: 8 }]);
});

test("a dragged, right-clicked or cancelled cut never removes footage even if released back at its origin", () => {
  const { timeline, event, edits } = fixture();
  timeline.setTool("remove_between");
  timeline.cutOutAt(1);
  timeline.pointerDown(event(3)); timeline.pointerMove(event(8)); timeline.pointerUp(event(3));
  timeline.pointerDown(event(3, { button: 2 })); timeline.pointerUp(event(3));
  timeline.pointerDown(event(3)); timeline.pointerCancel(event(3)); timeline.pointerUp(event(3));
  assert.equal(timeline.cutAnchor, 1);
  assert.deepEqual(edits, []);
});

test("Escape, switching tools, and replacing projects cancel a pending first cut", () => {
  const { timeline, event, project, edits } = fixture();
  for (const cancel of [() => timeline.keyDown(event(0, { key: "Escape" })), () => timeline.setTool("select"), () => timeline.setProject({ ...project, id: "next" })]) {
    timeline.setTool("remove_between"); timeline.cutOutAt(1);
    cancel();
    assert.equal(timeline.cutAnchor, null);
  }
  assert.deepEqual(edits, []);
});

test("an asynchronous removal blocks duplicate requests and unlocks after errors", async () => {
  const { timeline, event, edits } = fixture();
  let rejectEdit;
  timeline.onEdit = (edit) => { edits.push(plain(edit)); return new Promise((_resolve, reject) => { rejectEdit = reject; }); };
  timeline.setTool("remove_between"); timeline.cutOutAt(1); timeline.cutOutAt(3);
  assert.equal(timeline.editPending, true);
  assert.equal(timeline.cutOutAt(4), false);
  timeline.pointerDown(event(4)); timeline.pointerUp(event(4));
  assert.equal(edits.length, 1);
  rejectEdit(new Error("save failed"));
  await new Promise(setImmediate); // Allow the VM's cross-realm promise assimilation to settle.
  assert.equal(timeline.editPending, false);
  assert.deepEqual(plain(timeline.selection), { start: 1, end: 3 });
  assert.equal(timeline.cutOutAt(4), true);
});

test("busy host state blocks pointer and keyboard edits; Enter is local, composition-safe and non-repeating", () => {
  const { timeline, canvas, event, edits, seeks } = fixture();
  canvas.dataset = { editorShortcuts: "on" };
  timeline.setTool("remove_between");
  timeline.playhead = 1;
  timeline.canEdit = () => false;
  timeline.keyDown(event(0, { key: "Enter" })); timeline.pointerDown(event(3)); timeline.pointerUp(event(3));
  assert.equal(timeline.cutAnchor, null);
  timeline.canEdit = () => true;
  for (const extra of [{ isComposing: true }, { repeat: true }, { ctrlKey: true }, { shiftKey: true }]) timeline.keyDown(event(0, { key: "Enter", ...extra }));
  assert.equal(timeline.cutAnchor, null);
  timeline.keyDown(event(0, { key: "Enter" }));
  timeline.playhead = 3;
  timeline.keyDown(event(0, { key: "Enter" }));
  assert.deepEqual(edits, [{ action: "delete_range", start: 1, end: 3 }]);
  timeline.keyDown(event(0, { key: "ArrowRight" }));
  timeline.keyDown(event(0, { key: "Home" }));
  assert.deepEqual(seeks, [], "unbound profile navigation must not fall back to generic NLE keys");
});

test("repeated Shift arrows extend the active endpoint, reverse across the anchor, and follow source time", () => {
  const { timeline, event, seeks } = fixture();
  timeline.setPlayhead(3);
  const step = (key) => timeline.keyDown(event(0, { key, shiftKey: true }));
  step("ArrowRight"); step("ArrowRight");
  assert.deepEqual(plain(timeline.selection), {start:3,end:3.5});
  step("ArrowLeft"); step("ArrowLeft"); step("ArrowLeft");
  assert.deepEqual(plain(timeline.selection), {start:2.75,end:3});
  assert.deepEqual(seeks, [3.25,3.5,3.25,3,2.75]);
  timeline.setPlayhead(8); timeline.clearSelection(); step("ArrowLeft");
  assert.deepEqual(plain(timeline.selection), {start:7.75,end:8});
});

test("clip boundaries and labels fit both existing timeline heights without changing time coordinates", () => {
  for (const compact of [true, false]) {
    const { timeline, canvas, draws, event } = fixture({ compact });
    timeline.setSelection({ start: 2, end: 5 }, false);
    timeline.draw();
    assert.equal(canvas.height, compact ? 180 : 310);
    assert.equal(timeline.timeFromEvent(event(6)), 6);
    const outlines = draws.filter((draw) => draw.outline);
    assert.equal(outlines.length, 3);
    for (const label of ["EDIT", "LAYOUT", "AUDIO"]) assert.ok(draws.some((draw) => draw.text === label && draw.y < canvas.height));
    assert.ok(draws.some((draw) => String(draw.text).startsWith("Clip 2")));
  }
});

for (const compact of [true, false]) {
  test(`Layout lane selects exact scene and opens inspector only on release (${compact ? "compact" : "full"})`, () => {
    const { timeline, project, event, notifications, layouts, seeks, edits } = fixture({ compact });
    project.draft.camera_plan = [{ start: 0, end: 4, camera: "stacked" }, { start: 4, end: 12, camera: "pip" }];
    const point = (time) => event(time, { clientY: 20 + (compact ? 118 : 198) });
    timeline.pointerDown(point(3));
    assert.deepEqual(notifications, []);
    assert.deepEqual(layouts, []);
    timeline.pointerUp(point(3));
    assert.deepEqual(notifications, [{ start: 0, end: 4 }]);
    assert.deepEqual(layouts, [{ start: 0, end: 4, camera: "stacked" }]);
    assert.deepEqual(seeks, [3]);
    assert.deepEqual(edits, []);

    timeline.clearSelection(false);
    timeline.pointerDown(point(4)); timeline.pointerUp(point(4));
    assert.deepEqual(layouts.at(-1), { start: 4, end: 12, camera: "pip" });
    assert.deepEqual(notifications.at(-1), { start: 4, end: 12 });
  });

  test(`Layout drag remains arbitrary range selection across excluded footage (${compact ? "compact" : "full"})`, () => {
    const { timeline, project, event, notifications, layouts } = fixture({ compact });
    project.draft.camera_plan = [{ start: 0, end: 12, camera: "stacked" }];
    const point = (time) => event(time, { clientY: 20 + (compact ? 118 : 198) });
    timeline.pointerDown(point(3)); timeline.pointerMove(point(8)); timeline.pointerUp(point(9));
    assert.deepEqual(notifications, [{ start: 3, end: 9 }]);
    assert.deepEqual(layouts, []);
    timeline.clearSelection(false);
    timeline.pointerDown(point(9)); timeline.pointerUp(point(3));
    assert.deepEqual(notifications.at(-1), { start: 3, end: 9 });
    assert.deepEqual(layouts, []);
  });
}

test("layout rendering omits excluded footage, merges edit splits and bounds invalid scenes", () => {
  const { timeline, project, draws, canvas } = fixture();
  const plan = [null, { start: "bad", end: 4 }, { start: 4, end: 4 },
    { start: -5, end: 4, camera: "stacked" }, { start: 4, end: 30, camera: "pip" }];
  project.draft.camera_plan = plan;
  const original = JSON.stringify(project);
  assert.deepEqual(plain(timeline.layoutSegments()), [
    { start: 0, end: 4, camera: "stacked" }, { start: 4, end: 5, camera: "pip" }, { start: 7, end: 12, camera: "pip" },
  ]);
  assert.equal(timeline.layoutAt(6), null, "excluded time has no active scene");
  assert.deepEqual(plain(timeline.layoutAt(12)), { start: 4, end: 12, camera: "pip" });
  assert.equal(JSON.stringify(project), original);
  timeline.draw();
  assert.equal(canvas.height, 180);
  assert.ok(draws.some((draw) => draw.text === "Stacked"));
  assert.ok(draws.some((draw) => draw.text === "PiP"));
  project.draft.camera_plan = {};
  assert.deepEqual(plain(timeline.layoutScenes()), []);
});

test("removed Layout gaps are restorable selections and cancelled clicks never open inspector", () => {
  const { timeline, project, event, notifications, layouts } = fixture();
  project.draft.camera_plan = [{ start: 0, end: 12, camera: "A" }];
  const point = (time) => event(time, { clientY: 138 });
  timeline.pointerDown(point(6)); timeline.pointerUp(point(6));
  assert.deepEqual(notifications, [{ start: 5, end: 7 }]);
  assert.deepEqual(layouts, []);
  timeline.pointerDown(point(3)); timeline.pointerCancel(point(3)); timeline.pointerUp(point(3));
  assert.deepEqual(plain(timeline.selection), { start: 5, end: 7 });
  assert.deepEqual(layouts, []);
});

test("range, blade, cut-out and Shift interactions do not open Layout inspector", () => {
  for (const tool of ["range", "blade", "remove_between", "select"]) {
    const { timeline, project, event, layouts, edits } = fixture();
    project.draft.camera_plan = [{ start: 0, end: 12, camera: "A" }];
    timeline.setTool(tool);
    const point = event(3, { clientY: 138, shiftKey: tool === "select" });
    timeline.pointerDown(point); timeline.pointerUp(point);
    assert.deepEqual(layouts, []);
    assert.deepEqual(edits, []);
  }
});

test("Zoom selection centers a bounded source-time range without changing selection or draft", () => {
  const { timeline, project, scroll } = fixture();
  timeline.scheduleDraw = (after) => after?.();
  assert.equal(timeline.zoomToSelection(), false);
  timeline.setSelection({ start: 7, end: 9 }, false);
  const original = JSON.stringify(project);
  assert.equal(timeline.zoomToSelection(), true);
  assert.equal(timeline.zoom, 5);
  assert.equal(scroll.scrollLeft, 1700);
  assert.deepEqual(plain(timeline.selection), { start: 7, end: 9 });
  assert.equal(JSON.stringify(project), original);
  timeline.setSelection({ start: 0, end: .04 }, false); timeline.zoomToSelection();
  assert.equal(timeline.zoom, 16);
  assert.equal(scroll.scrollLeft, 0);
  timeline.setSelection({ start: 0, end: 12 }, false); timeline.zoomToSelection();
  assert.equal(timeline.zoom, 1);
  assert.equal(scroll.scrollLeft, 0);
});

function captionFixture(items) {
  const h = sequenceFixture();
  h.project.editor_captions = items || [
    { id: 's0:w0', segment_id: 's0', start: 1, end: 3, text: 'Hello there', words: [[1, 1.5, 'Hello'], [2, 3, 'there']], hidden: false, direction: 'ltr' },
    { id: 's1:w0', segment_id: 's1', start: 4, end: 6, text: 'שלום עולם', words: [], hidden: true, direction: 'rtl' },
  ];
  h.timeline.setProject(h.project);
  h.captionEvents = [];
  h.timeline.onCaptionSelect = id => h.captionEvents.push(['select', id]);
  h.timeline.onCaptionEdit = (id, times) => h.captionEvents.push(['edit', id, plain(times)]);
  h.timeline.onCaptionAction = (action, detail) => h.captionEvents.push([action, plain(detail)]);
  h.timeline.onCaptionOpen = id => h.captionEvents.push(['open', id]);
  h.captionY = (row = 0) => h.timeline.mediaLayout().caption.top + 2 + row * 26 + 12;
  h.key = key => ({ key, preventDefault() { this.defaultPrevented = true; }, stopPropagation() {} });
  return h;
}

test('automatic captions are selectable items: click selects without editing or seeking', () => {
  const h = captionFixture();
  const lane = h.timeline.mediaLayout().caption;
  assert.equal(lane.height, 30, 'one row keeps the existing lane height');
  const hit = h.timeline.captionAtEvent(h.point(2, h.captionY()));
  assert.equal(hit.item.id, 's0:w0'); assert.equal(hit.edge, null);
  assert.equal(h.timeline.captionAtEvent(h.point(1.02, h.captionY())).edge, 'start');
  assert.equal(h.timeline.captionAtEvent(h.point(2.98, h.captionY())).edge, 'end');
  const seeks = h.seeks.length;
  h.timeline.pointerDown(h.point(2, h.captionY())); h.timeline.pointerUp(h.point(2, h.captionY()));
  assert.deepEqual(h.captionEvents, [['select', 's0:w0']]);
  assert.equal(h.timeline.captionSelection, 's0:w0');
  assert.equal(h.seeks.length, seeks, 'selecting a caption does not move the playhead');
  assert.equal(h.edits.length, 0);
  h.timeline.pointerDown(h.point(8, 80)); h.timeline.pointerUp(h.point(8, 80));
  assert.equal(h.timeline.captionSelection, null, 'clicking footage deselects the caption');
});

test('dragging a caption moves or trims it as one edit on the edit clock', () => {
  const h = captionFixture();
  h.timeline.pointerDown(h.point(2, h.captionY())); h.timeline.pointerMove(h.point(3, h.captionY())); h.timeline.pointerUp(h.point(3, h.captionY()));
  assert.deepEqual(h.captionEvents.at(-1), ['edit', 's0:w0', { start: 2, end: 4 }]);
  h.timeline.pointerDown(h.point(3, h.captionY())); h.timeline.pointerUp(h.point(3.5, h.captionY()));
  const [, trimmedId, trimmed] = h.captionEvents.at(-1);
  assert.equal(trimmedId, 's0:w0'); assert.equal(trimmed.start, 1); assert.ok(Math.abs(trimmed.end - 3.5) < 1e-9);
  h.timeline.pointerDown(h.point(1.02, h.captionY())); h.timeline.pointerUp(h.point(5, h.captionY()));
  const [, , times] = h.captionEvents.at(-1);
  assert.equal(times.end, 3); assert.ok(Math.abs(times.start - 2.9) < 1e-9, 'a caption stays at least 0.1 s long');
  assert.equal(h.edits.length, 0, 'caption gestures never edit footage');
});

test('caption keys hide, open and deselect only the caption', () => {
  const h = captionFixture();
  h.timeline.selectCaption('s0:w0');
  h.timeline.keyDown(h.key('Delete'));
  assert.deepEqual(h.captionEvents.at(-1), ['caption_visibility', { caption_id: 's0:w0', hidden: true }]);
  h.timeline.keyDown(h.key('Enter'));
  assert.deepEqual(h.captionEvents.at(-1), ['open', 's0:w0']);
  h.timeline.selectCaption('s1:w0');
  const count = h.captionEvents.length;
  h.timeline.keyDown(h.key('Backspace'));
  assert.equal(h.captionEvents.length, count, 'an already hidden caption is left alone');
  h.timeline.keyDown(h.key('Escape'));
  assert.deepEqual(h.captionEvents.at(-1), ['select', null]);
  assert.equal(h.edits.length, 0);
});

test('blade never cuts captions and double-click opens the caption editor', () => {
  const h = captionFixture();
  h.timeline.setTool('blade');
  h.timeline.pointerDown(h.point(2, h.captionY())); h.timeline.pointerUp(h.point(2, h.captionY()));
  assert.deepEqual(h.captionEvents, [['select', 's0:w0']]); assert.equal(h.edits.length, 0);
  h.listeners.dblclick(h.point(2, h.captionY()));
  assert.deepEqual(h.captionEvents.at(-1), ['open', 's0:w0']);
});

test('overlapping captions stack, hidden captions stay visible as hidden, selection survives edits', () => {
  const h = captionFixture([
    { id: 'a:w0', segment_id: 'a', start: 1, end: 4, text: 'Long one', words: [], hidden: false },
    { id: 'b:w0', segment_id: 'b', start: 3, end: 5, text: 'Second', words: [], hidden: true },
  ]);
  assert.equal(h.timeline.mediaLayout().caption.height, 56);
  assert.equal(h.timeline.captionAtEvent(h.point(3.5, h.captionY(1))).item.id, 'b:w0');
  assert.equal(h.timeline.captionAtEvent(h.point(3.5, h.captionY(0))).item.id, 'a:w0');
  h.draws.length = 0; h.timeline.draw();
  assert.ok(h.draws.some(draw => String(draw.text).startsWith('Hidden · ')));
  h.timeline.selectCaption('b:w0');
  h.project.editor_captions = h.project.editor_captions.map(item => ({ ...item }));
  h.timeline.setProject(h.project);
  assert.equal(h.timeline.captionSelection, 'b:w0');
  h.project.editor_captions = h.project.editor_captions.slice(0, 1);
  h.timeline.setProject(h.project);
  assert.equal(h.timeline.captionSelection, null);
  assert.deepEqual(h.captionEvents.at(-1), ['select', null]);
});

test('a caption drag that ends where it started commits nothing', () => {
  const h = captionFixture();
  h.timeline.pointerDown(h.point(2, h.captionY()));
  h.timeline.pointerMove(h.point(2.004, h.captionY() + 10));
  h.timeline.pointerUp(h.point(2.004, h.captionY() + 10));
  assert.deepEqual(h.captionEvents, [['select', 's0:w0']], 'sub-frame jitter is not a timing change');
});
