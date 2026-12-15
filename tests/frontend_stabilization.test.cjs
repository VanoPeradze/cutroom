const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('web/stabilization-studio.js', 'utf8').replace('export class StabilizationStudio', 'class StabilizationStudio');
const context = vm.createContext({console, JSON, encodeURIComponent});
vm.runInContext(source + '\nthis.StabilizationStudio = StabilizationStudio;', context);

function fixture() {
  const project = {id:'project_fixture', revision:7, sources:{A:{name:'Original.mp4', preparation:'ready'}}, assets:{}, manual:{keeps:[1,2]}};
  let current = project;
  const calls = [];
  const studio = Object.create(context.StabilizationStudio.prototype);
  Object.assign(studio, {
    uploading:false, starting:false, capability:{available:true}, source:{value:'A'}, status:{textContent:''},
    download:{hidden:true}, render(){}, options:{
      project:()=>current, busy:()=>false, pause(){}, flush:async()=>true, flushSettings:async()=>{}, busyChanged(){},
      api:async(url, request)=>{calls.push([url, JSON.parse(request.body)]); return {asset_id:'asset_copy', job:{id:'job_copy'}};},
      acceptUpload:async()=>{current.assets.asset_copy={status:'ready', name:'Original-stabilized.mp4', download_url:'/api/projects/project_fixture/assets/asset_copy/download'};},
    },
  });
  return {studio, project, calls, switchProject:p=>{current=p;}};
}

test('stabilization makes one explicit copy request and offers the full download without changing sources or edits', async()=>{
  const {studio,project,calls}=fixture();
  const originals=JSON.stringify({sources:project.sources,manual:project.manual});
  await studio.createCopy();
  assert.deepEqual(calls,[['/api/projects/project_fixture/stabilize',{slot:'A',expected_revision:7}]]);
  assert.equal(JSON.stringify({sources:project.sources,manual:project.manual}),originals);
  assert.equal(studio.download.hidden,false);
  assert.equal(studio.download.href,project.assets.asset_copy.download_url);
  assert.equal(studio.downloadProjectId,project.id);
  assert.equal(studio.uploading,false);
  assert.equal(studio.starting,false);
  assert.match(studio.status.textContent,/original edit is unchanged/);
});

test('failed or cancelled processing never exposes an unfinished copy and clears the busy state', async()=>{
  for(const message of ['Job cancelled','This source changed; create a new copy.']){
    const {studio}=fixture();
    studio.options.acceptUpload=async()=>{throw new Error(message);};
    await studio.createCopy();
    assert.equal(studio.download.hidden,true);
    assert.equal(studio.status.textContent,message);
    assert.equal(studio.starting,false);
    assert.equal(studio.uploading,false);
  }
});

test('missing capability or project processing prevents a new copy request', async()=>{
  const {studio,calls}=fixture();
  studio.capability={available:false};
  await studio.createCopy();
  studio.capability={available:true};
  studio.options.busy=()=>true;
  await studio.createCopy();
  assert.equal(calls.length,0);
});

test('a double click while pending settings are flushed starts only one job',async()=>{
  const {studio,calls}=fixture();
  let release;
  studio.options.flush=()=>new Promise(resolve=>{release=resolve;});
  const first=studio.createCopy();
  await studio.createCopy();
  release(true);
  await first;
  assert.equal(calls.length,1);
});

test('switching project during processing does not show the old copy in the new project',async()=>{
  const {studio,switchProject}=fixture();
  studio.options.acceptUpload=async()=>{switchProject({id:'project_other',revision:1,sources:{},assets:{}});};
  await studio.createCopy();
  assert.equal(studio.download.hidden,true);
  assert.equal(studio.downloadProjectId,undefined);
  assert.equal(studio.uploading,false);
});

function clipFixture() {
  const state=fixture(), {studio,project}=state;
  project.sources.B={name:'Phone.mp4',generation:'gen',duration:30,fps:30,preparation:'ready'};
  project.editor_sequence={source_tracks:{A:[],B:[
    {id:'b1',start:0,end:1.333333333,source_start:8},
    {id:'b2',start:1.333333333,end:2,source_start:18,video_source_start:29,video_speed:2},
    {id:'b3',start:3,end:4,source_start:0}
  ]}};
  studio.source.value='B';
  studio.scope={value:'clip'};
  studio.options.time=()=>4/3;
  return state;
}

test('half-open clip at playhead uses the picture span of a retimed B shot and sends only its ID',async()=>{
  const {studio,calls}=clipFixture();
  assert.equal(studio.selection(1.30).id,'b1');
  const shot=studio.selection();
  assert.equal(shot.id,'b2');
  assert.equal(shot.start,29);
  assert.equal(shot.end,30);
  await studio.createCopy();
  assert.deepEqual(calls,[['/api/projects/project_fixture/stabilize',{slot:'B',clip_id:'b2',expected_revision:7}]]);
});

test('gaps, holds, missing tracks and Full source never silently process a full recording',async()=>{
  const {studio,calls,project}=clipFixture();
  for (const at of [2,2.99,4]) {
    studio.options.time=()=>at;
    assert.match(studio.selection().issue,/Move the playhead/);
    await studio.createCopy();
  }
  studio.options.time=()=>1.5;
  studio.source.value='A'; await studio.createCopy();
  studio.source.value='B';
  studio.options.sourceMode=()=>true; await studio.createCopy();
  studio.options.sourceMode=()=>false;
  project.editor_sequence.source_tracks.B[1].video_source_start=30;
  await studio.createCopy();
  assert.equal(calls.length,0);
});

test('a changed clip range or source while flushing aborts the request',async()=>{
  for(const change of [
    x=>x.studio.options.time=()=>3,
    x=>x.project.sources.B.generation='new',
    x=>x.project.editor_sequence.source_tracks.B[1].video_source_start=20,
  ]){
    const x=clipFixture();
    x.studio.options.flushSettings=async()=>change(x);
    await x.studio.createCopy();
    assert.equal(x.calls.length,0);
    assert.match(x.studio.status.textContent,/changed/);
    assert.equal(x.studio.uploading,false);
  }
});

test('controls track clip boundaries and hide a stale download after trimming a shot',async()=>{
  const {studio,project}=clipFixture();
  Object.assign(studio,{node:{open:true},create:{},retry:{},span:{},sourceKey:JSON.stringify([['A','Original.mp4'],['B','Phone.mp4']])});
  studio.download.removeAttribute=k=>delete studio.download[k];
  delete studio.render;
  studio.render();
  assert.match(studio.span.textContent,/B2.*29\.000.*30\.000/);
  await studio.createCopy();
  assert.equal(studio.download.hidden,false);
  studio.updateCursor(2);
  assert.equal(studio.create.disabled,true);
  assert.equal(studio.download.hidden,true);
  assert.equal(studio.download.href,undefined);
  studio.updateCursor(1.5);
  assert.equal(studio.download.hidden,false);
  project.editor_sequence.source_tracks.B[1].video_source_start=20;
  studio.render();
  assert.equal(studio.download.hidden,true);
});

test('a copy refresh returns to its shot on completion or cancellation but never into another view',async()=>{
  for(const mode of ['ready','cancel','reopened']){
    const {studio}=clipFixture();
    let at=1.5, view=1;
    const accept=studio.options.acceptUpload;
    studio.options.time=()=>at;
    studio.options.viewToken=()=>view;
    studio.options.restoreCursor=time=>{at=time;};
    studio.options.acceptUpload=async()=>{
      at=0;
      if(mode==='cancel')throw new Error('Cancelled');
      if(mode==='reopened')view++;
      await accept();
    };
    await studio.createCopy();
    assert.equal(at,mode==='reopened'?0:1.5);
    assert.equal(studio.download.hidden,mode!=='ready');
  }
});
