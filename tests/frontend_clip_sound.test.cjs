const test = require('node:test');
const assert = require('node:assert/strict');
const load = () => import('../web/clip-sound.js');

test('mix changes target a single occurrence without forcing Auto on or off', async () => {
  const {clipSoundRows,clipMixChange,soundLimits} = await load();
  const p = setup();
  Object.assign(p.editor_sequence.source_tracks.A[0], {audio_gain:0,fade_in:1,fade_out:2.5});
  const [a,b,m] = clipSoundRows(p,2,'A',[{id:'m',asset_id:'music',start:0,end:4,volume_db:-8,fade_out:2.5}]);
  assert.equal(a.level,0);
  assert.equal(a.on,true);
  assert.equal(b.level,100);
  assert.deepEqual(clipMixChange(a,'level',75),{slot:'A',clip_id:'a1',audio_gain:.75});
  assert.deepEqual(clipMixChange(b,'fade_in',.2),{slot:'B',clip_id:'b1',fade_in:.2});
  assert.deepEqual(clipMixChange(m,'level',-4),{volume_db:-4});
  assert.deepEqual(soundLimits(m,'fade_in'),[0,1.5]);
  assert.deepEqual(soundLimits(a,'fade_in'),[0,4]);
  assert.equal(clipMixChange(a,'fade_in',1),null);
  assert.equal(clipMixChange(m,'fade_in',1.51),null);
  for (const n of [-1,201,NaN,Infinity,'6']) assert.equal(clipMixChange(a,'level',n),null);
  for (const patch of [{on:false},{issue:'Track locked'}]) assert.equal(clipMixChange({...a,...patch},'level',150),null);
  assert.equal(clipMixChange(a,'start',1),null);
  assert.equal(clipSoundRows(p,5,'A')[0].level,100);
});

function setup() {
  const source = {name:'source.mp4', kind:'video', has_audio:true};
  return {
    sources:{A:source, B:source}, manual:{},
    editor_sequence:{duration:8, source_tracks:{
      A:[{id:'a1', start:0, end:4}, {id:'a2', start:4, end:8, audio_enabled:false}],
      B:[{id:'b1', start:0, end:5, audio_enabled:true}, {id:'b2', start:6, end:8}],
    }},
    assets:{v:source, silent:{kind:'video'}, music:{kind:'audio'}, still:{kind:'image'}},
  };
}

test('sound belongs to one occurrence, including simultaneous copies and uneven clip boundaries', async () => {
  const {clipSoundRows:rows, clipSoundChange:change} = await load();
  const p = setup();
  const [a,b] = rows(p, 3.999, 'A');
  assert.deepEqual([a.on,b.on],[true,true]);
  assert.equal(change(a,true),null);
  assert.deepEqual(change(b),{slot:'B',clip_id:'b1',audio_enabled:false});
  assert.deepEqual(change(b,true),{slot:'B',clip_id:'b1',audio_enabled:null});
  assert.deepEqual(rows(p,4,'A').map(c=>[c.id,c.on]),[['a2',false],['b1',true]]);
  assert.deepEqual(rows(p,5,'B').map(c=>c.id),['a2']);
  assert.deepEqual(rows(p,8,'B').map(c=>c.on),[false,true]);
  assert.deepEqual(rows(p,4,'A',[],{},{},'B').map(c=>c.id),['b1']);
});

test('added media can be mixed independently and clips with no stream stay silent', async () => {
  const {clipSoundRows:rows, clipSoundChange:change} = await load();
  const media = ['v','music','silent','still','v'].map((asset_id,i)=>({
    asset_id,id:'layer'+i,start:1,end:6,track_id:'L',audio_enabled:i===4,muted:i===0,
  }));
  const p = setup();
  const [, ,video,music,silent,second] = rows(p,2,'A',media);
  assert.deepEqual(change(video),{muted:false,audio_enabled:true});
  assert.deepEqual(change(music),{muted:true});
  assert.deepEqual(change(second),{muted:true});
  assert.equal(second.id,'layer4');
  assert.equal(change(silent),null);
  assert.equal(rows(p,6,'A',media).length,2);
});

test('explain mixer mutes, block locked tracks and reject invalid timelines', async () => {
  const {clipSoundRows:rows, clipSoundChange:change} = await load();
  const p = setup(), media = [{asset_id:'music',id:'m',track_id:'L',start:0,end:8}];
  p.manual.track_locks = {B:true};
  const [a,b,m] = rows(p,1,'A',media,{source_muted:true},{L:{muted:true}});
  assert.equal(a.note,'Original muted');
  assert.equal(b.issue,'Track locked');
  assert.equal(change(b,true),null);
  assert.equal(m.note,'Track muted');
  p.manual.layer_tracks = {tracks:[{id:'L',locked:true}]};
  assert.equal(change(rows(p,1,'A',media)[2]),null);
  assert.equal(rows(p,0,'A',[],{master_muted:true})[0].note,'Master muted');
  assert.deepEqual(rows(p,NaN,'B'),[]);
  p.editor_sequence.error = 'Unable to load';
  assert.deepEqual(rows(p,1,'A'),[]);
});
