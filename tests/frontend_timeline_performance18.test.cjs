const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const source = fs.readFileSync("web/timeline.js", "utf8").replace(/^export /gm, "");

function setup() {
  const ops = [], saves = [], events = [];
  const noOp = () => {};
  let next;
  const scope = vm.createContext({
    window: {devicePixelRatio: 1.5}, ResizeObserver: class {observe() {}},
    requestAnimationFrame(cb) { next = cb; return 1; },
  });
  const Timeline = vm.runInContext(source + "\nTimelineView", scope);
  const ctx = new Proxy({
    drawImage(){ ops.push("restore"); }, measureText: s => ({width:s.length*6}),
    clearRect(){ ops.push("clear"); },
  }, {get: (v,k) => v[k] ?? noOp});
  const canvas = {
    style:{}, title:"", getContext:()=>ctx, addEventListener:noOp, setAttribute:noOp,
    getBoundingClientRect:()=>({left:0,top:0,width:1200})
  };
  const scroll = {clientWidth:1200,scrollLeft:0,scrollTop:0,closest:()=>null,addEventListener:noOp};
  const t = new Timeline(canvas,scroll,time=>{events.push(time);t.setPlayhead(time)},null,null,
    {getTrackClips:(p,s)=>p.manual.source_tracks[s]});
  canvas.ownerDocument = {createElement:()=>{
    const buffer={getContext:()=>({canvas:buffer,drawImage(src,x,y,w,h){
      assert.equal(src,canvas);
      assert.ok(x>=0 && y>=0 && w+x<=canvas.width && h+y<=canvas.height);
      saves.push(w*h); ops.push("save");
    }})};
    return buffer;
  }};
  const clips = () => Array.from({length:300},(_,i)=>({start:i*2,end:i*2+2,source_start:i*2}));
  t.project={id:"test",revision:1,sources:{A:{duration:600},B:{duration:600}},
    manual:{sequence:{duration:600},source_tracks:{A:clips(),B:clips()}},
    draft:{keep_ranges:[{start:0,end:600}]}};
  t.syncTrackHeaders=()=>false;
  t.draw();
  const flush = () => {ops.length=0; saves.length=0; const cb=next; next=null; cb(); return ops.slice();};
  const at = (x,y=10) => ({pointerId:7,clientX:x,clientY:y,button:0,preventDefault(){}});
  return {t,at,events,saves,flush};
}

test("600 clips, moving hover and overlapping scrub cursors reuse only small background patches",()=>{
  const {t,at,flush,saves}=setup();
  for (const scrub of [false,true]) {
    if(scrub){ t.pointerDown(at(0));flush(); }
    let clears=0;
    for (let i=0;i<80;i++){
      t.pointerMove(at(i===79?1200:(i*97.25)%1200,scrub?10:52));
      const ops=flush();
      clears+=ops.includes("clear");
      assert.deepEqual(ops.slice(-3),["save","save","save"]);
      if(i)assert.deepEqual(ops.slice(0,3),["restore","restore","restore"]);
      assert.ok(saves.reduce((a,b)=>a+b,0)<t.canvas.width*t.canvas.height*.03);
    }
    assert.equal(clears,1);
  }
});

test("pointer paints yield to edits, scrolling, changed data, theme, lost buffers and full draws",()=>{
  const {t,at,flush}=setup();
  const move=()=>{t.pointerMove(at(100,50));return flush()};
  for(const change of [
    ()=>{t.scheduleDraw()}, ()=>{t.scroll.scrollLeft++}, ()=>{t.scroll.scrollTop++},
    ()=>{t.project.revision++}, ()=>{t.project={...t.project}}, ()=>{t.themeDirty=true},
    ()=>{t.stampContext.isContextLost=()=>true}, ()=>{t.cutAnchor=5}, ()=>{t.libraryDragActive=true},
    ()=>{t.setSelection({start:5,end:9})}, ()=>{t.setZoom(4)},
  ]){
    move();
    assert.ok(move().includes("restore"));
    change();
    assert.ok(move().includes("clear"));
    if(t.stampContext)t.stampContext.isContextLost=()=>false;
    t.cutAnchor=null;t.libraryDragActive=false;
  }
  t.pointerMove(at(100));t.scheduleDraw();t.setPlayhead(8,true);
  assert.ok(flush().includes("clear"));
  t.setPlayhead(9,true);t.pointerMove(at(110));flush();
  t.pointerMove(at(120));t.setPlayhead(11,true);
  assert.ok(flush().includes("restore"));
});

test("ruler release delivers the last coalesced seek and cancellation never commits it",()=>{
  const {t,at,events}=setup();
  t.onScrubEnd=()=>events.push(["end",t.gesture.lastSeek]);
  t.onScrubCancel=()=>events.push(["cancel",t.gesture.lastSeek]);
  t.pointerDown(at(100));t.pointerMove(at(200));t.pointerUp(at(300));
  assert.deepEqual(events.slice(-2),[152,["end",152]]);
  t.pointerDown(at(300));t.pointerCancel(at(400));t.pointerUp(at(400));
  assert.deepEqual(events.slice(-2),[152,["cancel",152]]);
  t.pointerDown(at(50,56));t.pointerUp(at(50,56));
  assert.equal(events.filter(Array.isArray).length,2);
});

test("Together boundaries reflect in-place split, gap and duration previews",()=>{
  const {t}=setup(),first=t.targetClips();
  assert.equal(first.length,300);
  assert.equal(t.targetClips(),first);
  t.project.manual.source_tracks.A[0].end=1;
  assert.equal(t.clipAt(.9).end,1);
  t.project.manual.source_tracks.B[0].end=1;
  assert.equal(t.clipAt(1.5),null);
  t.project.manual.source_tracks.B.unshift({start:1,end:1.5});
  assert.equal(t.clipAt(1.25).end,1.5);
  t.project.manual.sequence.duration=3;
  assert.equal(t.targetClips().at(-1).end,3);
});

test("layout overlaps keep original paint order and ignore excluded footage",()=>{
  const {t}=setup();
  t.project.draft={keep_ranges:[{start:7,end:10},{start:0,end:3},{start:2,end:4}],
    edit_points:[2,8,1,9,7,2],camera_plan:[{camera:"B",start:8,end:9},{camera:"A",start:1,end:8},{camera:"B",start:5,end:6}]};
  assert.deepEqual(Array.from(t.layoutSegments(),r=>[r.camera,r.start,r.end]),[["B",8,9],["A",1,4],["A",7,8]]);
});

test("legacy layer packing keeps the first compatible lane even for unordered media",()=>{
  const {t}=setup();
  t.project.manual.text_clips=[[8,10],[2,4],[4,8],[3,4],[10,11]].map(([start,end],i)=>({id:"text_"+i,kind:"title",start,end}));
  assert.deepEqual(Array.from(t.mediaRows(),r=>Array.from(r.clips,c=>c.start)),[[8,2,4,10],[3]]);
});

test("persistent tracks bucket each layer once, retaining empty and unassigned lanes",()=>{
  const {t}=setup(), manual=t.project.manual;
  const tracks=Array.from({length:200},(_,i)=>({id:"track_"+i.toString(16).padStart(32,"0"),kind:"text",name:"Titles "+i}));
  manual.layer_tracks={version:1,tracks};
  let reads=0;
  manual.text_clips=Array.from({length:1000},(_,i)=>({
    id:"text_"+i, kind:"title",start:i,end:i+1,
    get track_id(){reads++;return i===999?"missing":tracks[i%199].id},
  }));
  const rows=t.mediaRows();
  assert.equal(rows.length,201);
  assert.equal(rows[0].clips.length,0);
  assert.equal(rows.at(-1).label,"Unassigned track");
  assert.deepEqual(Array.from(rows[199].clips,c=>c.start),[0,199,398,597,796,995]);
  assert.equal(reads,1000);
  t.mediaRowAtEvent({clientY:4});
  assert.equal(reads,1000,"a ruler hover does not touch imported tracks");
});

test("caption row height reuses the placement when only the playhead changes",()=>{
  const {t}=setup();
  t.project.editor_captions=[{start:0,end:3},{start:2,end:4},{start:4,end:6}];
  const two=t.mediaLayout().caption.height, prior=t.captionPlacementCache;
  assert.equal(t.mediaLayout().caption.height,two);
  assert.equal(t.captionPlacementCache,prior);
  t.project.editor_captions=[{start:0,end:3}];
  assert.ok(t.mediaLayout().caption.height<two);
});
