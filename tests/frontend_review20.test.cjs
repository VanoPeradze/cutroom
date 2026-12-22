const test=require('node:test'), assert=require('node:assert/strict');
const fs=require('node:fs'), path=require('node:path'), vm=require('node:vm');
const load=(file,name)=>vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../web',file+'.js'),'utf8').replace(/^export /gm,'')+'\n'+name);
const review=load('text-studio','captionReview'), exportText=load('manual-srt','manualCaptionSrt');
const cue=(id,start,end,text='ok')=>({kind:'caption',id,start,end,text});

test('review catches nested overlaps and leaves adjacent, disabled and title cues alone',()=>{
  const rows=[cue(1,3,4),cue(2,0,5),cue(3,1,2),cue(4,5,6),{...cue(5,4,8),enabled:false},{...cue(6,5,9),kind:'title'}];
  const notes=review(rows);
  assert.equal(notes.size,3);
  for(const id of [1,2,3])assert.deepEqual([...notes.get(id)],['Overlap']);
  assert.equal(rows[0].id,1);
});
test('review uses code points and inclusive thresholds',()=>{
  assert.equal(review([cue(1,1,1.8,'😀'.repeat(16))]).size,0);
  assert.deepEqual([...review([cue(1,0,.5,'x'.repeat(15))]).get(1)],['Short','Fast']);
});
test('WebVTT uses web timestamps and literal text while SRT stays unchanged',()=>{
  const rows=[cue(1,1.008,3,'שלום < 2 -->')];
  assert.match(exportText(rows,true),/^WEBVTT\r\n\r\n1\r\n00:00:01.008 --> 00:00:03.000\r\nשלום &lt; 2 --&gt;/);
  assert.match(exportText(rows),/00:00:01,008/);
  assert.equal(exportText([],true),'');
});
