const test=require('node:test');
const assert=require('node:assert/strict');
const load=async()=> (await import('../web/range-export.js')).deliveryIssues;
function fixture() {
  const src={duration:4,has_audio:true};
  return {
    editor_sequence:{duration:4,source_tracks:{
      A:[{start:0,end:1},{start:2,end:4}],
      B:[{start:1,end:2,audio_enabled:true}]
    }},
    sources:{A:src,B:src},manual:{},assets:{song:{kind:'audio'},cover:{kind:'image'}}
  };
}
test('delivery review checks only output frames and respects a deliberate mix across both lanes',async()=>{
  const check=await load(),p=fixture();
  assert.deepEqual(check(p,'A',30),[]);
  p.editor_sequence.source_tracks.B=[];
  assert.deepEqual(check(p,'A',60).map(i=>[i.kind,i.frame,i.end]),[['picture',60,120],['sound',60,120]]);
  assert.deepEqual(check(p,'A',60,{fps:60,start_frame:0,end_frame:60}),[]);
  assert.deepEqual(check(p,'A',60,{fps:60,start_frame:60,end_frame:61}).map(i=>i.frame),[60,60]);
  p.editor_sequence.source_tracks.A[0].end=2-1/30;
  assert.deepEqual(check(p,'A',30).map(i=>i.label),['No video or image for 1 frame']);
});
test('delivery review includes a cover and music, skips hidden layers, solo gaps and silenced track output',async()=>{
  const check=await load(),p=fixture();
  p.editor_sequence.source_tracks.B=[];
  const cover={asset_id:'cover',start:1,end:2},song={asset_id:'song',track_id:'music',start:1,end:2};
  p.manual.media_clips=[cover,song];
  assert.deepEqual(check(p,'A',30),[]);
  cover.opacity_percent=0;
  p.manual.layer_tracks={tracks:[{id:'music',audio:{muted:true}}]};
  assert.deepEqual(check(p,'A',30).map(i=>i.kind),['picture','sound']);
  delete cover.opacity_percent; delete p.manual.layer_tracks;
  p.manual.audio_mixer={music_muted:true};
  assert.deepEqual(check(p,'A',30).map(i=>i.kind),['sound']);
  p.manual.audio_mixer={};song.enabled=false;
  assert.equal(check(p,'A',30)[0].frame,30);
  p.editor_sequence.source_tracks.A[0].audio_gain=0;
  assert.equal(check(p,'A',30)[0].frame,0);
});
test('a rounded frame boundary belongs to the same incoming clip for playback and mixer rows',async()=>{
  const {trackAt}=await import('../web/source-tracks.js');
  const {clipSoundRows}=await import('../web/clip-sound.js');
  const p=fixture(),edge=.066666667;
  p.manual.source_tracks=p.editor_sequence.source_tracks;
  p.manual.source_tracks.A=[{id:'out',start:0,end:edge,source_start:1},{id:'in',start:edge,end:4,source_start:0}];
  const point=trackAt(p,'A',2/30);
  assert.equal(point.sourceTime,0);
  assert.equal(point.clip.id,'in');
  assert.equal(clipSoundRows(p,2/30,'A')[0].id,'in');
  assert.equal(trackAt(p,'A',edge-.000001).clip.id,'out');
});

test('a detached soundtrack can cover a sound gap but never a picture gap',async()=>{
  const check=await load(),p=fixture();
  p.editor_sequence.source_tracks.B=[];
  p.assets.take={kind:'video',has_audio:true};
  p.manual.media_clips=[{asset_id:'take',start:1,end:2,audio_only:true}];
  assert.deepEqual(check(p,'A',30).map(i=>i.kind),['picture']);
});
