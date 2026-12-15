const test = require("node:test");
const assert = require("node:assert/strict");
let picture;
test.before(async () => { picture = await import("../web/clip-picture.js"); });
const sequence = {
  settings:{fps:30}, editor_sequence:{duration:10,source_tracks:{
    A:[{id:"left",start:0,end:2},{id:"right",start:2,end:10}],
    B:[{id:"cam",start:1,end:3},{id:"tail",start:6,end:9}]
  }}
};

test("the clip at a cut belongs to its incoming side, including exact frame tolerances", () => {
  assert.equal(picture.shotAt(sequence,"A",2-1/30).clip.id, "left");
  assert.equal(picture.shotAt(sequence,"A",2-1e-11).clip.id, "right");
  assert.equal(picture.shotAt(sequence,"A",2).number, 2);
  assert.equal(picture.shotAt(sequence,"A",10).clip.id, "right");
  assert.equal(picture.shotAt(sequence,"B",2).clip.id, "cam");
});
test("gaps, invalid cursors and unavailable sequences cannot target a neighbor", () => {
  for (const t of [0,3,5,9,10,NaN]) assert.equal(picture.shotAt(sequence,"B",t),null);
  assert.equal(picture.shotAt(null,"A",0),null);
  assert.equal(picture.shotAt({editor_sequence:{...sequence.editor_sequence,error:"offline"}},"A",2),null);
});
test("copying picture controls excludes phase, file references, LUT and sound", () => {
  const values=picture.pictureControls({from:.5,to:1,look:"mono",audio_enabled:true,id:"A1",lut_id:"abc"});
  assert.deepEqual(values,{look:"mono",temperature:0,contrast:0,exposure:0,saturation:0,motion:"still",amount:.12});
});
for (const motion of ["push_in","pull_out","pan_left","pan_right"]) {
  test(motion + " preserves the full movement after splitting and moving the second half", () => {
    const full={motion,amount:.35}, clip={start:1,end:5};
    for(let i=0; i<120; i++){
      const half = i<60 ? {start:1,end:3} : {start:9,end:11};
      const adjusted = i<60 ? {...full,from:0,to:.5} : {...full,from:.5,to:1};
      const actual=picture.shotMotion(adjusted,half,half.start+(i%60)/30);
      const expected=picture.shotMotion(full,clip,clip.start+i/30);
      for(const k of ["zoom","x"]) assert.ok(Math.abs(actual[k]-expected[k])<1e-8);
    }
  });
}
test("extended shots hold their original endpoints and a still image never moves", () => {
  const clip={start:0,end:3};
  const push={motion:"push_in",amount:.3,from:-1,to:2};
  assert.deepEqual(picture.shotMotion(push,clip,.5),{zoom:1,x:.5});
  assert.deepEqual(picture.shotMotion(push,clip,2.5),{zoom:1.3,x:.5});
  assert.deepEqual(picture.shotMotion({motion:"pan_left"},clip,0),{zoom:1.12,x:1});
  assert.deepEqual(picture.shotMotion({motion:"pan_right"},clip,0),{zoom:1.12,x:0});
  assert.equal(picture.shotMotion({motion:"still"},clip,1),null);
});
test("motion is framed in full source space and preserves the panel's fit or crop", () => {
  const frame = {x:.25,y:.5,zoom:1};
  assert.deepEqual(picture.shotBox(160,160,16/9,true,frame), {width:160,height:90,left:0,top:35});
  assert.deepEqual(picture.shotBox(90,90,16/9,false,frame), {width:160,height:90,left:-17.5,top:0});
  assert.deepEqual(picture.shotBox(90,90,16/9,false,{...frame,zoom:2}), {width:320,height:180,left:-57.5,top:-45});
});

test("a held slider cannot silently retarget an adjacent shot", async () => {
  const element = (dataset={}) => ({
    dataset, value:"A", listeners:{}, addEventListener(ev,cb){this.listeners[ev]=cb;},
    querySelector(){return {};}, querySelectorAll(){return [];}, setAttribute(){}, removeAttribute(){},
  });
  const inputs=[element({picture:"exposure"})], nodes=new Map();
  inputs[0].type="range";
  const root={closest:()=>null,querySelectorAll:()=>inputs,querySelector:s=>{
    if(!nodes.has(s)) nodes.set(s,element());
    return nodes.get(s);
  }};
  let time=1, pauses=0;
  const writes=[];
  const panel=picture.initClipPicture(root,{
    stage:element(), format:String, repaint(){}, pause(){pauses++;},
    snapshot:()=>({project:{...sequence,id:"project",revision:5},view:1,time}),
    save:(row,values)=>writes.push([row.clip.id,values])
  });
  panel.sync();
  const input=inputs[0], events=input.listeners;
  events.pointerdown();input.value=50;events.input();
  time=2.5;panel.updateCursor(time);
  input.value=30;events.input();events.change();
  assert.equal(pauses,1);
  assert.deepEqual(writes,[]);
  events.pointerdown();input.value=24;events.input();events.change();
  assert.deepEqual(writes,[["right",{exposure:.24}]]);
});
