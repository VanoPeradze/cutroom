const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const load = name => fs.readFileSync("web/" + name + ".js", "utf8").replace(/^export /gm, "");
const {timelineDestination: jump, parseTimelineTimecode, focusRange, initTimelineOverview} =
  vm.runInNewContext(load("timeline") + "\n" + load("timeline-overview") +
    "\n({timelineDestination, parseTimelineTimecode, focusRange, initTimelineOverview})");

test("time entry separates offsets from absolute time and snaps frame jumps to the output grid", () => {
  for (const fps of [24,25,30,50,60]) {
    assert.equal(jump(" +12f ", fps, 10 + .3/fps), (fps*10 + 12)/fps);
    assert.equal(jump("-1F", fps, 10 + .6/fps), 10);
    assert.equal(jump("00:00:01:02", fps, 6), 1 + 2/fps);
    assert.equal(jump("00:00:00:" + fps, fps, 7), null);
  }
  assert.equal(jump("-2.5s", 30, 7), 4.5);
  assert.equal(jump("+5", 30, 7), 12);
  assert.equal(jump("5", 30, 7), 5);
  assert.equal(jump("-2s", 30, 1), -1); // field reports before-start, no silent clamp
  assert.equal(parseTimelineTimecode("+1", 30), null);
  for (const value of ["++3", "--2s","-","1f","-4.5f","+1:03","+2e3","+3fs","+9007199254740992f"])
    assert.equal(jump(value, 30, 1), null);
});

function setup() {
  const project = {manual:{media_clips:[{id:"music", start:5,end:60}],text_clips:[{id:"name",start:1,end:2}]}};
  const t = {project, zoom:2, playhead:50, scroll:{scrollLeft:270, closest:()=>null},
    selectedMediaIds:()=>[], captionItems:()=>[{id:"a",start:12,end:16}],
    targetClips:()=>[{start:0,end:50},{start:50,end:60}],
    geometry(){return {duration:120,viewport:this.viewport,width:this.zoom*this.viewport};},
    viewport:900, canNavigate:()=>true, scheduleDraw(){this.draws=(this.draws||0)+1;}};
  const attrs = {};
  const button={addEventListener(){},getAttribute:key=>attrs[key],setAttribute:(key,value)=>attrs[key]=value};
  const doc={getElementById:id=>id==="timelineFocus"?button:null};
  const view=initTimelineOverview(t,doc,()=>{t.paused=true;});
  return {t,button,view,draw:()=>view.sync(120,t.viewport)};
}

test("selected layers frame their union, no stale selection silently switches targets", () => {
  const {t} = setup();
  t.selection = {start:6,end:7};
  assert.equal(focusRange(t),t.selection);
  t.captionSelection = "a";
  assert.equal(focusRange(t).start,12);
  t.selectedMediaIds = ()=>["music","name"];
  assert.equal(focusRange(t).start,1);
  assert.equal(focusRange(t).end,60);
  t.selectedMediaIds = ()=>["missing","name"];
  assert.equal(focusRange(t),null);
});

test("focus targets the following clip at a cut, Back restores the same window across resize", () => {
  const {t,button,view,draw} = setup();
  const original=JSON.stringify(t.project);
  assert.equal(view.toggle(),true);
  draw();
  assert.equal(t.zoom,10);
  assert.equal(t.scroll.scrollLeft,3675);
  assert.equal(button.textContent,"Back");
  assert.equal(t.playhead,50);
  t.viewport=1200;
  t.scroll.scrollLeft=6024;
  assert.equal(view.toggle(),true);
  draw();
  assert.equal(t.zoom,2);
  assert.equal(t.scroll.scrollLeft,360);
  assert.equal(button.textContent,"Focus");
  assert.equal(t.playhead,50);
  assert.equal(JSON.stringify(t.project),original);
});

test("pending focus cannot pan a replacement project and gestures block navigation", () => {
  const {t,view,draw} = setup();
  t.playhead=119;
  view.toggle();
  assert.equal(t.zoom,16);
  view.clear();
  draw();
  assert.equal(t.scroll.scrollLeft,270);
  t.canNavigate=()=>false;
  assert.equal(view.toggle(),false);
  assert.equal(view.goToTime(),false);
  assert.equal(t.draws,1);
});

test("focus clamps to both edges, even when toggled twice before a paint", () => {
  const {t,view,draw}=setup();
  t.selection={start:0,end:1};
  view.toggle();
  view.toggle();
  draw();
  assert.equal(t.scroll.scrollLeft,270);
  view.toggle();draw();
  assert.equal(t.scroll.scrollLeft,0);
  view.toggle();draw();
  t.selection={start:119,end:120};
  view.toggle();draw();
  assert.equal(t.scroll.scrollLeft,15*t.viewport);
});
