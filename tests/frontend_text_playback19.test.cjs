const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function element() {
  return {
    dataset: {}, style: {setProperty() {}}, children: [],
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
  };
}

function load(file, names) {
  const source = fs.readFileSync(path.join(__dirname, '../web', file), 'utf8').replace(/^export /gm, '');
  return vm.runInNewContext(source + '\n({' + names + '})', {document: {createElement: element}});
}
const {TextStudio} = load('text-studio.js', 'TextStudio');
const {layerTrackState, layerTrackRanks} = load('layer-tracks.js', 'layerTrackState,layerTrackRanks');
const id = (kind, n) => kind + '_' + String(n).padStart(32, '0');
function project(count = 2) {
  const track = {id: id('track',1), kind: 'text', name: 'Subtitles'};
  const rows = Array.from({length: count}, (_,i) => ({
    id:id('text',i), track_id:track.id, start:i, end:i+1, kind:'caption',
    position:'bottom', text:'Caption ' + i, style:'clean', scale:100,
  }));
  return {
    id:'p', draft:{output_duration:Math.max(4,count)}, settings:{burn_captions:false},
    manual:{text_clips:rows, layer_tracks:{version:1, tracks:[track]}},
  };
}
function setup(count) {
  const current = project(count), studio = Object.create(TextStudio.prototype);
  Object.assign(studio, {
    layer:element(), inspector:{hidden:true}, stage:{clientHeight:360,getBoundingClientRect:()=>({height:360})},
    overrides:new Map(), dragOverrides:new Map(), groupOverrides:new Map(),
    options:{project:()=>current, trackOrder:layerTrackRanks, dimensions:()=>[1280,720]},
  });
  const text = () => studio.layer.children.map(row => row.children[0].textContent);
  return {studio,current,rows:current.manual.text_clips,text};
}

test('custom captions need no transcript or AI burn setting and refresh after in-place changes', () => {
  const {studio,current,rows,text} = setup();
  studio.sync(.5);
  assert.deepEqual(text(),['Caption 0']);
  const unchanged = studio.layer.children[0];
  studio.sync(.6);
  assert.equal(studio.layer.children[0],unchanged);
  rows[0].text = 'שלום CUTROOM';
  studio.sync(.6);
  assert.deepEqual(text(),['שלום CUTROOM']);
  rows[0].end = .4;
  rows[1].start = .4;
  studio.sync(.6);
  assert.deepEqual(text(),['Caption 1']);
  rows[1].enabled = false;
  studio.sync(.6);
  assert.deepEqual(text(),[]);
  rows[1] = {...rows[1],enabled:true,text:'Replaced'};
  studio.sync(.6);
  assert.deepEqual(text(),['Replaced']);
  studio.sync(.6,true);
  assert.deepEqual(text(),[]);
  current.manual.layer_tracks.version=999;
  studio.sync(.6);
  assert.deepEqual(text(),[]);
});

test('clock ticks skip inactive text bodies and the hidden inspector on a long track', () => {
  const {studio,rows,text} = setup(600);
  let opened = 0, rankCalls = 0;
  for (const row of rows) Object.defineProperty(row,'text',{enumerable:true,get(){opened++;return String(row.start);}});
  studio.options.trackOrder = p=>{rankCalls++;return layerTrackRanks(p);};
  studio.updateMoveAvailability = () => assert.fail('hidden inspector does not need placement checks');
  studio.sync(577.1);
  assert.deepEqual(text(),['577']);
  studio.sync(.1);
  assert.deepEqual(text(),['0']);
  studio.sync(1.2,true);
  studio.sync(600);
  assert.equal(rankCalls,2);
  assert.ok(opened<=6, 'only visible bodies participate in painting and signature checks');
  studio.overrides.set(rows[222].id,{text:'Typed'});
  studio.sync(222.5);
  assert.deepEqual(text(),['Typed']);
  assert.ok(opened<=7, 'a pending edit should not copy the other 599 text bodies');
});

test('preview merges pending text, drag and group edits without changing snapshots, including lock changes', () => {
  const {studio,rows,text} = setup();
  const before=JSON.stringify(rows);
  studio.selected=rows[0].id;
  studio.overrides.set(studio.selected,{text:'unsaved'});
  studio.dragOverrides.set(studio.selected,{start:2,end:3});
  studio.groupOverrides.set(studio.selected,{start:3,end:4});
  studio.sync(3.5);
  assert.deepEqual(text(),['unsaved']);
  assert.equal(studio.moveDestination('1'),3+1/30);
  const copy=studio.clips(false);
  assert.equal(copy[0].start,2);
  copy[1].text='Timeline-only edit';
  studio.options.mutationPlanner = () => () => 'Locked';
  studio.sync(3.5);
  assert.deepEqual(text(),[]);
  studio.sync(.5);
  assert.deepEqual(text(),['Caption 0']);
  assert.equal(JSON.stringify(rows),before);
});

test('saved track overlap check handles sub-tolerance clips nested in longer intervals', () => {
  const p=project(3), [a,b,c]=p.manual.text_clips;
  Object.assign(a,{start:0,end:2});
  Object.assign(b,{start:1,end:1+1e-9});
  Object.assign(c,{start:2-1e-9,end:3,enabled:false});
  p.manual.text_clips.reverse();
  const saved=JSON.stringify(p);
  assert.equal(layerTrackState(p).issue,'');
  assert.equal(JSON.stringify(p),saved);
  c.start=1.8;
  assert.match(layerTrackState(p).issue,/overlap/);
  c.start=2;
  assert.equal(layerTrackState(p).issue,'');
});

test('shuffled lanes agree with pairwise overlap checks on touching, short and equal-start clips', () => {
  let seed=91;
  const rand = () => ((seed = Math.imul(seed,1664525)+1013904223 >>> 0) / 2**32);
  for (let n=0; n<100; n++) {
    const p=project(7), rows=p.manual.text_clips;
    for (const row of rows) {
      row.start=Math.floor(rand()*10)/2;
      row.end=row.start+[.5,1,1e-9,1e-8,.50000001][Math.floor(rand()*5)];
    }
    const collision=rows.some((a,i)=>rows.some((b,j)=>i<j&&Math.min(a.end,b.end)-Math.max(a.start,b.start)>1e-8));
    assert.equal(Boolean(layerTrackState(p).issue),collision);
  }
});

test('validating a full 2,000-caption track avoids quadratic timestamp reads', () => {
  const p=project(2000), rows=p.manual.text_clips;
  let reads=0;
  for(const row of rows) {
    const {start,end}=row;
    Object.defineProperties(row,{start:{get(){reads++;return start;}},end:{get(){reads++;return end;}}});
  }
  rows.reverse();
  assert.equal(layerTrackState(p).issue,'');
  assert.ok(reads<rows.length*100, String(reads));
});

test('a caption draft is visible at a fractional playhead before the saved ASS onset', () => {
  const {studio,rows,text} = setup(0);
  const draft = {id:'draft',start:1.008,end:4.008,kind:'caption',text:'שלום',position:'bottom',style:'clean',scale:100};
  studio.composer = {preview:draft};
  studio.sync(1.008);
  assert.deepEqual(text(),['שלום']);
  assert.equal(studio.layer.children[0].style.opacity,'1');
  studio.sync(1.020);
  assert.equal(studio.layer.children[0].style.opacity,'1');
  studio.sync(4.008);
  assert.deepEqual(text(),[]);
  assert.equal(rows.length,0);
  studio.sync(1.008,true);
  assert.deepEqual(text(),[]);
});
