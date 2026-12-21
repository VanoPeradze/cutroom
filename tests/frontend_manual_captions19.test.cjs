const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('web/manual-captions.js', 'utf8').replace(/^export /gm, '');
const {manualCaptionWindow: timing, captionCommand, createManualCaptions} = vm.runInNewContext(
  source + '\n({manualCaptionWindow, captionCommand, createManualCaptions})');
const tick = () => new Promise(resolve => setImmediate(resolve));

test('caption windows start at the playhead and fit short edits and the last frame', () => {
  for (const [at, length, start, end] of [[2,12,2,5],[11,12,11,12],[0,.08,0,.08],
      [12,12,9,12],[11.99,12,9,12],[1,1,0,1],[-.1,1,0,1]]) {
    assert.deepEqual({...timing(at,length)}, {start,end});
  }
  for (const args of [[0,.079],[1,Infinity],[NaN,10],[1,null]]) assert.equal(timing(...args),null);
});

test('a marked range must be usable on the edited clock', () => {
  assert.deepEqual({...timing(2,10,{start:1,end:8})},{start:1,end:8});
  for (const [start,end] of [[1,1.079],[-1,2],[1,11],[2,1],[NaN,10],[0,'1']]) {
    assert.equal(timing(2,10,{start,end}),null);
  }
});

test('caption commands leave line breaks, IME composition and consumed keystrokes alone', () => {
  assert.equal(captionCommand({key:'Enter'}),'insert');
  assert.equal(captionCommand({key:'Enter',metaKey:true}),'next');
  assert.equal(captionCommand({key:'Enter',ctrlKey:true}),'next');
  assert.equal(captionCommand({key:'Escape'}),'cancel');
  for (const extra of [{shiftKey:true},{altKey:true},{keyCode:229},{isComposing:true},{defaultPrevented:true},{key:' '}]) {
    assert.equal(captionCommand({key:'Enter',...extra}),null);
  }
});

function setup() {
  const state = {project:{id:'one',draft:{},manual:{text_clips:[]}}, view:1, time:2, duration:12,
    range:null, focus:null, paused:false, writes:[], downloads:[], selected:[]};
  const elements = {};
  const root = {querySelector(selector) {
    const id = selector.replace('#manualCaption','');
    const events = {};
    return elements[id] ??= {
      ownerDocument:{get activeElement(){return elements[state.focus];}},
      value:'', addEventListener(name,fn){events[name]=fn;},
      fire(name,event){return events[name](event);},
      focus(){state.focus=id;this.fire('focus');}, scrollIntoView(){},
    };
  }};
  const host = {
    project:()=>state.project, view:()=>state.view, time:()=>state.time, duration:()=>state.duration,
    pause(){state.paused=true;}, range:()=>state.range, clock:String, refresh(){},
    returnFocus(){state.focus='timeline';}, seek(t){state.time=t;}, select(row){state.selected.push(row);},
    insert(cue){state.writes.push({...cue});return {...cue,id:'caption'};},
    flush:()=>true, download(rows,project){state.downloads.push({rows,project});return true;},
  };
  const composer = createManualCaptions(root,host);
  function type(text){elements.Input.value=text;elements.Input.fire('input');}
  function key(key,extra={}) {
    const event={key,...extra,preventDefault(){this.defaultPrevented=true;},stopPropagation(){this.stopped=true;}};
    elements.Input.fire('keydown',event);
    return event;
  }
  return {state,host,composer,type,key,...elements};
}

test('a manual edit needs no transcript, typing previews a stable time and Escape clears it', () => {
  const f=setup();
  assert.ok(f.composer.focus());
  assert.ok(f.state.paused);
  f.type('  ');
  assert.equal(f.Insert.disabled,true);
  f.key('Enter');
  f.type('שלום');
  f.state.time=8;
  f.type('שלום\nHello');
  f.Position.value='top';f.Position.fire('change');
  const draft=f.composer.preview;
  assert.equal(draft.text,'שלום\nHello');
  assert.equal(draft.position,'top');
  assert.equal(draft.start,2);
  assert.equal(f.composer.dirty(),true);
  assert.equal(f.key('Enter',{isComposing:true}).defaultPrevented,undefined);
  f.key('Enter',{repeat:true});
  assert.equal(f.key('Escape').stopped,true);
  assert.equal(f.state.focus,'timeline');
  assert.equal(f.composer.dirty(),false);
  assert.equal(f.composer.preview,null);
  assert.deepEqual(f.state.writes,[]);
});

test('using a marked range is explicit and Insert only creates the typed caption', async () => {
  const f=setup();
  f.state.range={start:3,end:9};
  f.type('  Inside  ');
  assert.equal(f.composer.preview.start,2);
  f.Range.fire('click');
  assert.equal(f.state.time,3);
  f.Insert.fire('click');
  await tick();
  assert.deepEqual(f.state.writes,[{kind:'caption',text:'Inside',start:3,end:9,position:'bottom'}]);
  assert.equal(f.Input.value,'');
  assert.equal(f.state.selected.length,1);
});

test('an explicit playhead anchor retimes a draft and Enter returns focus to the timeline', async () => {
  const f=setup();
  f.type('Follow the playhead');
  f.state.time=6;
  assert.equal(f.composer.preview.start,2);
  f.Anchor.fire('click');
  assert.equal(f.composer.preview.start,6);
  assert.equal(f.state.focus,'Input');
  f.key('Enter');await tick();
  assert.equal(f.state.focus,'timeline');
  assert.equal(f.state.writes[0].start,6);
  assert.equal(f.state.writes[0].end,9);
});

test('failed insertion preserves the cue, prevents duplicate writes and allows retry', async () => {
  const f=setup();
  f.type('Please keep this');
  let resolve;
  const insert=f.host.insert;
  f.host.insert=cue=>new Promise(done=>{insert(cue);resolve=done;});
  f.key('Enter');f.key('Enter');f.key('Escape');
  assert.equal(f.state.writes.length,1);
  assert.equal(f.Input.readOnly,true);
  resolve(null);
  await tick();
  assert.equal(f.composer.dirty(),true);
  assert.equal(f.Input.readOnly,false);
  f.host.insert=()=>{throw Error('Locked track');};
  f.key('Enter');await tick();
  assert.match(f.Message.textContent,/Locked track/);
  assert.equal(f.Input.value,'Please keep this');
  f.host.insert=insert;
  f.key('Enter');await tick();
  assert.equal(f.composer.dirty(),false);
  assert.equal(f.state.selected.length,1);
});

test('a late insert cannot select, seek or leak a draft into a different project', async () => {
  const f=setup();
  let finish;
  f.host.insert=(cue,current)=>new Promise(resolve=>{finish=()=>{assert.equal(current(),false);resolve(cue);};});
  f.type('Old draft');f.key('Enter',{ctrlKey:true});
  f.state.project={id:'two',draft:{}};f.state.view++;f.state.time=8;
  assert.equal(f.composer.preview,null);
  f.composer.render();
  finish();await tick();
  assert.equal(f.Input.value,'');
  assert.equal(f.state.time,8);
  assert.equal(f.state.selected.length,0);
  assert.equal(f.state.focus,null);
});

test('Insert and next advances once and never wraps the final cue', async () => {
  const f=setup();
  f.state.time=7;
  f.type('First');f.key('Enter',{ctrlKey:true});await tick();
  assert.equal(f.state.time,10);
  assert.equal(f.state.focus,'Input');
  f.type('Second');
  assert.equal(f.Next.disabled,true);
  f.key('Enter',{metaKey:true});await tick();
  assert.equal(f.state.writes.length,1);
  assert.equal(f.Input.value,'Second');
  f.key('Enter');await tick();
  assert.deepEqual(f.state.writes.map(c=>[c.start,c.end]),[[7,10],[10,12]]);
});

test('standalone SRT waits for saved captions and rejects drafts, failed flush and stale views', async () => {
  const f=setup(), rows=f.state.project.manual.text_clips;
  rows.push({kind:'title'},{kind:'caption',enabled:false});
  f.composer.render();
  assert.equal(f.Srt.disabled,true);
  rows.push({kind:'caption',text:'Saved'});
  f.composer.render();
  assert.equal(f.Srt.disabled,false);
  f.type('Pending');
  await f.Srt.fire('click');
  f.key('Escape');
  f.host.flush=()=>false;
  await f.Srt.fire('click');
  f.host.flush=()=>true;
  const pending=f.Srt.fire('click');
  f.state.view++;
  await pending;
  assert.equal(f.state.downloads.length,0);
  await f.Srt.fire('click');
  assert.equal(f.state.downloads.length,1);
  assert.equal(f.state.downloads[0].rows,rows);
});

test('insert previews the first visible centisecond and keeps the original timestamps', async () => {
  const f=setup();
  f.state.time=1.008;
  f.type('One line');
  f.key('Enter');await tick();
  assert.equal(f.state.writes[0].start,1.008);
  assert.equal(f.state.writes[0].end,4.008);
  assert.equal(f.state.time,1.01);
});
