const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const app = fs.readFileSync(path.join(__dirname, "../web/app.js"), "utf8")
  .replace(/^import .*;\r?\n/gm, "")
  .replace(/\nboot\(\)\.catch\(\(error\) => \{[\s\S]*?\n\}\);/, "");

function fixture() {
  let frame = 0;
  const queue = new Map(), calls = [];
  const ctx = vm.createContext({
    console, calls, window:{}, document:{querySelectorAll:()=>[]}, dictionaries:{en:{}},
    requestAnimationFrame(fn) { queue.set(++frame, fn); return frame; },
    cancelAnimationFrame(id) { queue.delete(id); },
  });
  const run = code => vm.runInContext(code, ctx);
  run(app);
  run(`
    state.project = {id:"p",revision:1,sources:{A:{duration:200}},draft:{},
      editor_sequence:{duration:90,sequence:{duration:90},source_tracks:{A:[
        {start:0,end:45,source_start:15},{start:45,end:90,source_start:120}]}}};
    state.preview.mode="edit";
    const ruler={pointerId:1}, slider={id:2};
    state.timeline={gesture:ruler};
    elements.previewA={currentTime:0};
    trackClips=project=>project.manual.source_tracks.A;
    timelineDuration=project=>project.manual?.sequence?.duration ?? project.sources.A.duration;
    previewUsesIndependentTracks=()=>false;
    setPreviewPlaying=playing=>{state.preview.playing=playing;calls.push('transport')};
    state.mediaStudio={pause:()=>calls.push('pause')};
    updatePreviewUI=()=>{};
    syncSecondaryPreview=t=>{if (!state.preview.seeking) throw Error('not exact'); calls.push(t);};
    publishPreviewPlayhead=(t,edited)=>{state.timeline.playhead=edited??t;};
  `);
  return {run, calls, queue, tick(){ for (const fn of [...queue.values()]) fn(); }};
}

test("rapid ruler scrub samples only one position per frame and flushes the release synchronously", () => {
  const {run, calls, queue, tick} = fixture();
  run("scrubPreview(1, ruler, true);for(let i=2;i<40;i++)scrubPreview(i, ruler, true)");
  assert.deepEqual(calls, ["pause",1]);
  assert.equal(queue.size,1);
  tick();
  assert.deepEqual(calls, ["pause",1,39]);
  run("scrubPreview(40, ruler, true);scrubPreview(41.125, ruler, true);finishPreviewScrub(ruler)");
  assert.equal(queue.size,0);
  assert.equal(run("state.timeline.playhead"),41.125);
  assert.equal(run("elements.previewA.currentTime"),41.125);
  assert.deepEqual(calls, ["pause",1,39,41.125]);
});

test("full source maps ruler time through edits but the slider stays on the original clock", () => {
  const {run,calls} = fixture();
  run("state.preview.mode='source';scrubPreview(1,ruler,true);scrubPreview(45,ruler,true);finishPreviewScrub(ruler)");
  assert.equal(run("state.timeline.playhead"),45);
  assert.deepEqual(calls,["pause",16,120]);
  run("scrubPreview(1,slider,false);scrubPreview(45,slider,false);finishPreviewScrub(slider)");
  assert.deepEqual(calls.slice(-3),["pause",1,45]);
  assert.equal(run("state.preview.mode"),"source");
});

test("non-pointer input stays immediate and stops an active transport", () => {
  const {run,calls,queue} = fixture();
  run("state.preview.playing=true;scrubPreview(5,null,false);scrubPreview(5.02,null,false)");
  assert.deepEqual(calls,["pause","transport",5,"pause",5.02]);
  assert.equal(run("state.preview.playing"),false);
  assert.equal(queue.size,0);
});

for (const reason of ["state.timeline.gesture=null", "cancelPreviewScrub(ruler)", "pauseAllMedia()",
    "state.project.revision++", "state.project={...state.project}", "state.projectViewToken=5",
    "state.preview.mode='source'", "state.preview.playing=true", "seekPreview(7)"]) {
  test("a queued seek cannot replay after " + reason, () => {
    const {run,queue,calls} = fixture();
    run("scrubPreview(1,ruler,true);scrubPreview(6,ruler,true)");
    const stale = [...queue.values()][0];
    run(reason);
    stale();
    assert.equal(calls.includes(6),false);
    assert.equal(run("state.preview.scrub"),null);
    assert.equal(queue.size,0);
  });
}

test("releasing an old pointer cannot finish a new drag", () => {
  const {run,calls,tick} = fixture();
  run("scrubPreview(1,ruler,true);scrubPreview(2,ruler,true);scrubPreview(4,slider,false);scrubPreview(5,slider,false);finishPreviewScrub(ruler)");
  assert.deepEqual(calls,["pause",1,"pause",4]);
  tick();
  assert.equal(calls.at(-1),5);
});

test("a late native timeupdate cannot overwrite a pending slider seek", () => {
  const {run,calls} = fixture();
  run(`scrubPreview(10,slider,false);scrubPreview(11,slider,false);
    elements.previewA.paused=true;onPreviewTimeUpdate();finishPreviewScrub(slider);`);
  assert.deepEqual(calls,["pause",10,11]);
  assert.equal(run("state.timeline.playhead"),11);
});

test("the seek guard recovers after a decoder error", () => {
  const {run} = fixture();
  assert.throws(() => run("syncSecondaryPreview=()=>{throw Error('decoder')};seekPreview(10)"),/decoder/);
  assert.equal(run("state.preview.seeking"),false);
});

test("text preview follows exact seeks without replacing the timeline's project", () => {
  const {run,calls} = fixture();
  run(`
    state.mediaStudio=null;
    state.timeline.project=state.project;
    state.textStudio={sync:t=>calls.push(t),clips:()=>{throw Error("timeline rebuild")}};
    updateChromaPlayback=()=>{};
    syncSecondaryPreview=t=>updateMediaPreview(t);
    sourceToOutputTime=t=>t;
    seekPreview(2);
  `);
  assert.deepEqual(calls,[2]);
  assert.equal(run("state.timeline.project===state.project"),true);
});
