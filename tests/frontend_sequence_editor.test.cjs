const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');
const plain = value => JSON.parse(JSON.stringify(value));
const source = fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8')
  .replace(/^import .*;\r?\n/gm,'').replace(/\nboot\(\)\.catch\(\(error\) => \{[\s\S]*?\n\}\);/,'');

function app() {
  const nodes = new Map();
  const element = (id='') => {
    const nested = new Map();
    return {id,value:'',dataset:{},hidden:false,attrs:{},listeners:{},style:{setProperty(){}},
      classList:{add(){},remove(){},toggle(){}},
      replaceChildren(...children){this.children=children;},
      setAttribute(key,value){this.attrs[key]=value;},removeAttribute(key){delete this.attrs[key];},
      addEventListener(key,fn){this.listeners[key]=fn;},
      querySelector(key){if(!nested.has(key))nested.set(key,element(key));return nested.get(key);},
      querySelectorAll(){return [];},focus(){this.focused=true;},scrollIntoView(){this.scrolled=true;},
    };
  };
  const document = {getElementById(id){if(!nodes.has(id))nodes.set(id,element(id));return nodes.get(id);},
    querySelector(){return null;},querySelectorAll(){return [];},addEventListener(){}};
  const context = vm.createContext({document,console,dictionaries:{en:{}},setTimeout,clearTimeout,
    window:{addEventListener(){}},requestAnimationFrame:fn=>fn(),performance:{now:()=>0}});
  const run = code=>vm.runInContext(code,context);
  for(const file of ['source-tracks.js','timeline.js','keyboard.js']) run(fs.readFileSync(path.join(__dirname,'../web',file),'utf8').replace(/^export /gm,''));
  run(source);
  run(`cacheElements();
    state.project={id:'p',name:'Sequence test',revision:7,settings:{fps:30},
      sources:{A:{duration:20,has_audio:true,fps:30},B:{duration:30,has_audio:true}},
      manual:{source_mixer:{audio_slot:'B'},crop:{A:{x:.5}}},
      analysis:{audio_source:'B',audio_timeline_offset:0,transcript:{segments:[{id:'s',start:6,end:8,text:'Speech'}]}},
      draft:{keep_ranges:[{start:4,end:7},{start:14,end:17}],cuts:[{start:0,end:4},{start:7,end:14},{start:17,end:20}],output_duration:6},
      editor_sequence:{duration:6,active:false,sequence:{duration:6,camera_plan:[{start:0,end:6,camera:'stacked'}]},
        source_tracks:{A:[{id:'a1',start:0,end:3,source_start:4},{id:'a2',start:3,end:6,source_start:14}],
          B:[{id:'b1',start:0,end:6,source_start:6}]}}};
    state.studio.open=true;
    globalThis.requests=[];globalThis.selections=[];globalThis.seeks=[];globalThis.messages=[];
    globalThis.savedRevision=7;globalThis.renderCount=0;globalThis.flushCount=0;
    state.timeline={playhead:1,tool:'select',cancelPendingCut(){},setEditTarget(){},
      selectRange(start,end){state.manualSelection={start,end};selections.push({start,end});},
      clearSelection(){state.manualSelection=null;},setProject(){},draw(){}};
    globalThis.realRenderManualControls=renderManualControls;
    renderManualControls=renderSourceMixer=renderReadiness=hydrateSettings=hydrateSourceMixerLayout=highlightTranscriptSelection=()=>{};
    globalThis.realRenderDraft=renderDraft;
    globalThis.realSeekSourcePreview=seekSourcePreview;
    renderDraft=()=>renderCount++;
    pausePreview=pauseAllMedia=()=>{state.preview.playing=false;};
    previewTimelineTime=()=>state.timeline.playhead;
    seekSourcePreview=time=>seeks.push(time);
    openStudioTab=()=>true;
    toast=message=>messages.push(message);
    flushProjectSaves=async()=>{flushCount++;};
    saveQueueFor=()=>({revision:savedRevision});
    rememberProjectRevision=project=>savedRevision=project.revision;
    api=async(url,options)=>{requests.push({url,...options,body:options?.body?JSON.parse(options.body):null});
      return {project:{...state.project,revision:state.project.revision+1}};};
  `);
  return {run,nodes,context};
}

test('missing B in a requested split is visible beside preview without rewriting the edit',()=>{
  const {run,nodes}=app();
  run(`state.project.manual.source_mixer.default_layout='stacked';
    state.project.editor_sequence.source_tracks.B=[];
    globalThis.beforeCoverage=JSON.stringify(state.project);
    renderSourceBCoverage();`);
  assert.equal(nodes.get('layoutCoverageAlert').hidden,false);
  assert.match(nodes.get('layoutCoverageAlertText').textContent,/0\.00 of 6\.00/);
  assert.match(nodes.get('layoutCoverageAlertText').textContent,/automatically uses mapped A picture/);
  assert.match(nodes.get('layoutCoverageAlertText').textContent,/B\/split layout is absent/);
  assert.equal(run('JSON.stringify(state.project)===beforeCoverage'),true);
  run(`state.project.editor_sequence.source_tracks.B=[{id:'independent-b',start:0,end:6,source_start:0}];renderSourceBCoverage();`);
  assert.equal(nodes.get('layoutCoverageAlert').hidden,true);
});

test('layout warning only counts source B gaps in requested B ranges, respecting source roles',()=>{
  const {run,nodes}=app();
  run(`state.project.editor_sequence.sequence.camera_plan=[{start:0,end:3,camera:'stacked'},{start:3,end:6,camera:'A'}];
    state.project.editor_sequence.source_tracks.B=[{id:'b',start:0,end:3,source_start:0}];renderSourceBCoverage();`);
  assert.equal(nodes.get('layoutCoverageAlert').hidden,true,'an intentional A-only tail needs no B');
  run(`state.project.editor_sequence.sequence.camera_plan[1].camera='stacked';renderSourceBCoverage();`);
  assert.equal(nodes.get('layoutCoverageAlert').hidden,false);
  assert.match(nodes.get('layoutCoverageAlertText').textContent,/3\.00 of 6\.00/);
  run(`state.manualSelection={start:0,end:3};renderSourceBCoverage();`);
  assert.equal(nodes.get('layoutCoverageAlert').hidden,false,'a covered selection cannot hide uncovered export ranges');
  run(`state.manualSelection=null;state.project.manual.source_mixer.camera_slot='A';
    state.project.manual.source_mixer.screen_slot='B';
    state.project.editor_sequence.sequence.camera_plan=[{start:0,end:6,camera:'camera'}];renderSourceBCoverage();`);
  assert.equal(nodes.get('layoutCoverageAlert').hidden,true,'camera-only mapped to A does not require B');
  run(`state.project.editor_sequence.sequence.camera_plan[0].camera='screen';renderSourceBCoverage();`);
  assert.equal(nodes.get('layoutCoverageAlert').hidden,false,'screen-only mapped to B still needs B');
});

test('source timing recovery opens the existing framing workflow and preserves the project',()=>{
  const {run,nodes}=app();
  run(`globalThis.beforeTimingReview=JSON.stringify(state.project);
    elements.exportDialog.open=true;elements.exportDialog.close=()=>{elements.exportDialog.open=false;};
    openStudioTab=name=>{globalThis.reviewedTab=name;return true;};reviewSourceTiming();`);
  assert.equal(run('reviewedTab'),'framing');
  assert.equal(run('elements.exportDialog.open'),false);
  assert.equal(nodes.get('sourceTimingStep').scrolled,true);
  assert.equal(run('JSON.stringify(state.project)===beforeTimingReview'),true);
});

test('baked-in podcast controls only appear for a supported single portrait source without changing edits',()=>{
  const {run,nodes}=app();
  run(`globalThis.beforeFramingUI=JSON.stringify(state.project);renderPodcastFraming();`);
  assert.equal(nodes.get('podcastFraming').hidden,true,'separate feeds use the source layout controls');
  assert.equal(run('JSON.stringify(state.project)===beforeFramingUI'),true);
  run(`delete state.project.sources.B;state.project.sources.A={generation:'portrait-v1',width:720,height:1280,rotation:0};
    globalThis.beforePortraitUI=JSON.stringify(state.project);renderPodcastFraming();`);
  assert.equal(nodes.get('podcastFraming').hidden,false,'single portrait framing remains discoverable');
  assert.match(nodes.get('podcastFramingStatus').textContent,/Select a range/);
  assert.equal(run('JSON.stringify(state.project)===beforePortraitUI'),true);
  for(const source of [{generation:'landscape',width:1920,height:1080},{generation:'rotated',width:720,height:1280,rotation:90},
    {width:720,height:1280},{generation:'unknown',width:0,height:0}]) {
    run(`state.project.sources.A=${JSON.stringify(source)};renderPodcastFraming();`);
    assert.equal(nodes.get('podcastFraming').hidden,true);
  }
});

test('an appended project video keeps transport available after primary clips are removed',()=>{
  const {run}=app();
  run(`state.project.editor_sequence.source_tracks={A:[],B:[]};
    state.mediaStudio={videoAt:()=>null};`);
  assert.equal(run('hasTimelineFootage()'),false);
  run(`state.project.manual.media_clips=[{id:'third-video',asset_id:'third',start:0,end:6}];`);
  assert.equal(run('hasTimelineFootage()'),true);
  run(`state.project.manual.media_clips=[];`);
  assert.equal(run('hasTimelineFootage()'),false);
});

test('visible appended footage is labeled VIDEO while an uncovered edit interval remains GAP',()=>{
  const {run,nodes}=app();
  run(`state.project.editor_sequence.source_tracks={A:[],B:[]};
    state.preview.mode='edit';
    state.mediaStudio={videoAt:time=>time>=3&&time<6?{id:'third-video'}:null};
    refreshEmbeddedCropControls=applyPreviewPipGeometry=applyCompositionCrop=syncIndependentMedia=updateMediaPreview=()=>{};
    renderSourceBCoverage=()=>{};`);
  run('syncSecondaryPreview(4)');
  assert.equal(run('elements.cameraBadge.textContent'),'VIDEO');
  assert.match(run('elements.cameraBadge.title'),/project video/i);
  assert.equal(run('elements.previewA.hidden'),true);
  assert.equal(run('elements.previewB.hidden'),true);
  run('syncSecondaryPreview(2)');
  assert.equal(run('elements.cameraBadge.textContent'),'GAP');
});

test('per-cut focus follows playback time and source instead of global framing', () => {
  const {run}=app();
  run(`state.project.editor_sequence.source_tracks.A[0].crop={x:.1,y:.4,zoom:1};
    state.project.editor_sequence.source_tracks.A[1].crop={x:.9,y:.6,zoom:1.2};`);
  assert.equal(run(`previewCropForLayout('A','A',sourceMixerSettings(),null,1).x`),.1);
  assert.equal(run(`previewCropForLayout('A','A',sourceMixerSettings(),null,4).x`),.9);
  assert.equal(run(`previewCropForLayout('B','A',sourceMixerSettings(),null,4).x`),.5);
  assert.equal(run(`previewCropForLayout('A','side_by_side',sourceMixerSettings(),null,4).x`),.9);
  run(`state.preview.mode='source';`);
  assert.equal(run(`previewCropForLayout('A','A',sourceMixerSettings(),null,4).x`),.5);
});

test('protection toggle preserves playback, selection and preview without reloading the draft',async()=>{
  const {run}=app();
  run(`state.preview.playing=true;state.manualSelection={start:0,end:3};state.timeline.scheduleDraw=()=>{};
    state.timeline.cancelGesture=()=>{};state.trackProtection={render(){},lockedNames(){return [];}};`);
  await run(`applyManualEdit('set_track_lock',{slot:'A',locked:true})`);
  assert.equal(run('state.preview.playing'),true);
  assert.equal(run('renderCount'),0);assert.deepEqual(plain(run('seeks')),[]);
  assert.deepEqual(plain(run('state.manualSelection')),{start:0,end:3});
  assert.deepEqual(plain(run('requests[0].body')),{action:'set_track_lock',slot:'A',locked:true,expected_revision:7});
});

test('timeline commands explain protection before issuing a source edit',async()=>{
  const {run}=app();run(`state.trackProtection={lockedNames:()=>['A']};`);
  await run(`handleTimelineEdit({action:'split',target:'edit',time:1})`);
  assert.deepEqual(plain(run('requests')),[]);assert.match(run('messages.at(-1)'),/Track A is locked/);
});

test('framing saves only the selected range on the chosen source and never patches global crop',async()=>{
  const {run}=app();
  run(`state.manualSelection={start:1,end:2};elements.cropSourceSelect.value='A';
    elements.cropX.value=15;elements.cropY.value=60;elements.cropZoom.value=120;
    loadCropControls=syncSecondaryPreview=()=>{};`);
  const before=run('JSON.stringify(state.project.manual.crop)');
  await run('saveCrop()');
  assert.deepEqual(plain(run('requests[0].body')),{action:'sequence_crop',slot:'A',start:1,end:2,x:.15,y:.6,zoom:1.2,expected_revision:7});
  assert.equal(run('JSON.stringify(state.project.manual.crop)'),before);
});

test('editorProject overlays a compact read-only view without mutating source metadata or raw AI ranges', () => {
  const {run} = app();
  run(`globalThis.before=JSON.stringify(state.project);
    globalThis.freeze=(value)=>{if(value&&typeof value==='object'){Object.freeze(value);Object.values(value).forEach(freeze);}};
    freeze(state.project);globalThis.view=editorProject();`);
  assert.equal(run('JSON.stringify(state.project)'),run('before'));
  assert.deepEqual(plain(run('view.draft.keep_ranges')),[{start:0,end:6}]);
  assert.deepEqual(plain(run('view.draft.cuts')),[]);
  assert.equal(run('view.sources.A.duration'),20);
  assert.equal(run('view.manual.source_tracks.A[1].source_start'),14);
  assert.equal(run('view.analysis===state.project.analysis'),true);
  assert.equal(run('editorProject(view)===view'),true);
  assert.equal(run('state.project.manual.sequence'),undefined);
  run(`state.preview.mode='source';globalThis.original=playbackProject();`);
  assert.equal(run('original.manual.sequence'),undefined);
  assert.equal(run('original.manual.source_tracks'),undefined);
  assert.equal(run('JSON.stringify(state.project)'),run('before'));
});

test('sequence controls default to Together and retain explicit independent B selection', () => {
  const {run} = app();
  assert.equal(run('activeEditTarget()'),'edit');
  assert.equal(run('targetEditableClips()[0].start'),0);
  assert.equal(run('targetEditableClips()[0].end'),3);
  run(`setEditTarget('B');`);
  assert.equal(run('activeEditTarget()'),'B');
  assert.equal(run('targetEditableClips()[0].source_start'),6);
  run(`setEditTarget('edit');`);
  assert.equal(run('activeEditTarget()'),'edit');
  run(`state.editTarget='B';delete state.project.sources.B;`);
  assert.equal(run('activeEditTarget()'),'edit');
});

for(const [action,expected,detail] of [
  ['track_split','sequence_split',{slot:'A',time:1}],
  ['track_move','sequence_move',{slot:'B',clip_id:'b1',start:2}],
  ['track_remove_range','sequence_remove_range',{slot:'B',start:1,end:2}],
  ['track_trim','sequence_trim',{slot:'A',clip_id:'a1',start:0,end:2,source_start:4}],
  ['set_camera_layout','sequence_layout',{start:0,end:2,camera:'B'}],
  ['track_reset','sequence_reset',{slot:'B'}],
]) test(`manual ${action} sends ${expected} with revision after flushing queued saves`,async()=>{
  const {run} = app();
  run('flushProjectSaves=async()=>{flushCount++;savedRevision=9;};');
  const result=await run(`applyManualEdit('${action}',${JSON.stringify(detail)})`);
  assert.ok(result);
  assert.equal(run('flushCount'),1);
  const request=plain(run('requests[0]'));
  assert.equal(request.method,'POST');
  assert.deepEqual(request.body,{action:expected,...(action==='track_reset'?{}:detail),expected_revision:9});
  assert.equal(run('state.manualEditBusy'),false);
  assert.equal(run('seeks.at(-1)'),1);
});

test('sequence revision conflict fetches latest once but never replays an edit at stale coordinates',async()=>{
  const {run} = app();
  run(`state.manualSelection={start:1,end:2};api=async(url,options)=>{
    requests.push({url,method:options?.method||'GET',body:options?.body?JSON.parse(options.body):null});
    if(options?.method==='POST')throw Object.assign(new Error('conflict'),{status:409,code:'revision_conflict'});
    return {project:{...state.project,revision:10}};};`);
  assert.equal(await run(`applyManualEdit('track_move',{slot:'A',clip_id:'a1',start:4})`),null);
  assert.deepEqual(plain(run('requests.map(item=>item.method)')),['POST','GET']);
  assert.equal(run('state.project.revision'),10);
  assert.equal(run('state.manualSelection'),null);
  assert.equal(run('state.manualEditBusy'),false);
  assert.match(run('messages.at(-1)'),/select the clip again and retry/);
});

test('timeline split and range removal target one source and keep edit-clock coordinates',async()=>{
  const {run} = app();
  run(`setEditTarget('B');state.manualSelection={start:1,end:2};`);
  await run(`handleTimelineEdit({action:'split',time:2})`);
  await run(`runManualRangeEdit('delete_range')`);
  assert.deepEqual(plain(run('requests.map(item=>({action:item.body.action,slot:item.body.slot,time:item.body.time,start:item.body.start,end:item.body.end}))')),
    [{action:'sequence_split',slot:'B',time:2},{action:'sequence_remove_range',slot:'B',start:1,end:2}]);
});

test('More duplicate uses the selected clip ID and inserts a copy at its edit end',async()=>{
  const {run,nodes} = app();
  run(`bindEvents();setEditTarget('A');state.manualSelection={start:3,end:6};`);
  await nodes.get('clipDuplicate').listeners.click();
  assert.deepEqual(plain(run('requests[0].body')),{action:'sequence_duplicate',slot:'A',clip_id:'a2',start:6,expected_revision:7});
  assert.deepEqual(plain(run('selections.at(-1)')),{start:6,end:9});
  assert.equal(run('seeks.at(-1)'),6);
  run('state.manualSelection=null;');
  await nodes.get('clipDuplicate').listeners.click();
  assert.equal(run('requests.length'),1,'without a selected clip Duplicate is a no-op');
});

test('Add source footage uses original source bounds and independent edit insertion position',async()=>{
  const {run,nodes} = app();
  run(`setEditTarget('B');state.timeline.playhead=4;`);
  assert.equal(run('openSourceInsert()'),true);
  assert.equal(nodes.get('sourceInsertForm').dataset.target,'B');
  assert.equal(nodes.get('sourceInsertSlot').value,'B');
  assert.equal(nodes.get('sourceInsertSlot').disabled,true);
  assert.equal(nodes.get('sourceInsertAt').value,'00:04.000');
  nodes.get('sourceInsertIn').value='10.250';nodes.get('sourceInsertOut').value='12.750';nodes.get('sourceInsertAt').value='40';
  await run('insertSourceFootage({preventDefault(){}})');
  assert.deepEqual(plain(run('requests[0].body')),{action:'sequence_insert',slot:'B',start:40,source_start:10.25,source_end:12.75,expected_revision:7});
  assert.deepEqual(plain(run('selections.at(-1)')),{start:40,end:42.5});
  assert.equal(nodes.get('sourceInsertForm').hidden,true);
});

test('source insertion rejects invalid, reversed, out-of-media and shorter-than-frame ranges',async()=>{
  const {run,nodes} = app();
  run("setEditTarget('A');openSourceInsert();");
  for(const [start,end,at] of [['1','0','0'],['-1','2','0'],['1','21','0'],['0','.01','0'],['0','1','86400'],['','','0']]) {
    nodes.get('sourceInsertIn').value=start;nodes.get('sourceInsertOut').value=end;nodes.get('sourceInsertAt').value=at;
    await run('insertSourceFootage({preventDefault(){}})');
  }
  assert.equal(run('requests.length'),0);
  assert.equal(nodes.get('sourceInsertForm').hidden,false);
});

test('minimum edit length follows export fps and source insertion admits a single valid frame',async()=>{
  for(const fps of [24,25,30,50,60]) {
    const {run,nodes} = app();
    run(`state.project.settings.fps=${fps};openSourceInsert();`);
    assert.equal(run('minimumEditLength()'),1/fps);
    nodes.get('sourceInsertIn').value='1';nodes.get('sourceInsertOut').value=(1+1/fps).toFixed(9);nodes.get('sourceInsertAt').value='0';
    await run('insertSourceFootage({preventDefault(){}})');
    assert.equal(run('requests.length'),1);
  }
});

test('source review handoff preserves source selection, scope and exact frame precision',()=>{
  const {run,nodes}=app();
  run(`state.manualSelection={start:1,end:3};
    openSourceInsert({projectId:'p',slot:'A',scope:'source',source_start:1,source_end:1+1/30});`);
  assert.equal(run('activeEditTarget()'),'A');
  assert.equal(nodes.get('sourceInsertIn').value,'00:01.000');
  assert.equal(nodes.get('sourceInsertOut').value,'1.033333333');
  assert.equal(run('sourceInsertPlan().length'),1.033333333-1);
  assert.deepEqual(plain(run('state.manualSelection')),{start:1,end:3});
  assert.equal(run(`openSourceInsert({projectId:'other',slot:'B'})`),false);
});

test('three-point overwrite uses captured timeline zone and source In, never changes speed',async()=>{
  const {run,nodes}=app();
  run(`state.manualSelection={start:1,end:3};state.timeline.playhead=5;openSourceInsert({slot:'A',source_start:10,source_end:15});
    elements.sourceInsertMode.value='overwrite';elements.sourceInsertZone.value='selection';renderSourceInsert();`);
  assert.equal(nodes.get('sourceInsertAt').value,'00:01.000');
  assert.equal(nodes.get('sourceInsertOut').value,'00:12.000');
  assert.equal(nodes.get('sourceInsertAt').disabled,true);
  assert.equal(nodes.get('sourceInsertOut').disabled,true);
  assert.match(nodes.get('sourceInsertStatus').textContent,/speed is unchanged/);
  run(`state.manualSelection={start:3,end:6};state.timeline.playhead=0;`);
  await run('insertSourceFootage({preventDefault(){}})');
  assert.deepEqual(plain(run('requests[0].body')),{action:'sequence_overwrite',slot:'A',scope:'edit',start:1,source_start:10,source_end:12,expected_revision:7});
  assert.deepEqual(plain(run('selections.at(-1)')),{start:1,end:3});
});

test('three-point source insertion reuses existing ripple action and restores manual Out on toggle',async()=>{
  const {run,nodes}=app();
  run(`state.manualSelection={start:1,end:3};state.timeline.playhead=4;
    openSourceInsert({slot:'B',source_start:10,source_end:15});
    elements.sourceInsertZone.value='selection';renderSourceInsert();
    elements.sourceInsertZone.value='playhead';renderSourceInsert();`);
  assert.equal(nodes.get('sourceInsertAt').value,'00:04.000');
  assert.equal(nodes.get('sourceInsertOut').value,'00:15.000');
  assert.equal(nodes.get('sourceInsertOut').disabled,false);
  run(`elements.sourceInsertZone.value='selection';renderSourceInsert();`);
  await run('insertSourceFootage({preventDefault(){}})');
  assert.deepEqual(plain(run('requests[0].body')),{action:'sequence_insert_linked',slot:'B',start:1,source_start:10,source_end:12,expected_revision:7});
});

test('source-only overwrite sends its scope and blocks extending beyond timeline end',async()=>{
  const {run,nodes}=app();
  run(`setEditTarget('B');openSourceInsert();elements.sourceInsertMode.value='overwrite';
    elements.sourceInsertIn.value='10';elements.sourceInsertOut.value='12';elements.sourceInsertAt.value='5';renderSourceInsert();`);
  assert.equal(nodes.get('sourceInsertApply').disabled,true);
  assert.match(nodes.get('sourceInsertStatus').textContent,/fit inside the edit/);
  await run('insertSourceFootage({preventDefault(){}})');
  assert.equal(run('requests.length'),0);
  run(`elements.sourceInsertAt.value='4';renderSourceInsert();`);
  await run('insertSourceFootage({preventDefault(){}})');
  assert.deepEqual(plain(run('requests[0].body')),{action:'sequence_overwrite',slot:'B',scope:'source',start:4,source_start:10,source_end:12,expected_revision:7});
});

test('fit-to-zone rejects insufficient source rather than shortening, looping or slowing',async()=>{
  const {run,nodes}=app();
  run(`state.manualSelection={start:1,end:3};openSourceInsert({slot:'A',source_start:19,source_end:20});
    elements.sourceInsertZone.value='selection';renderSourceInsert();`);
  assert.equal(nodes.get('sourceInsertApply').disabled,true);
  assert.match(nodes.get('sourceInsertStatus').textContent,/Not enough source footage/);
  await run('insertSourceFootage({preventDefault(){}})');
  assert.equal(run('requests.length'),0);
  run(`elements.sourceInsertIn.value='18.0001';renderSourceInsert();`);
  assert.equal(nodes.get('sourceInsertApply').disabled,true,'even a small shortage must not change the selected duration');
});

test('missing selection cannot be used as a timeline zone',async()=>{
  const {run,nodes}=app();
  run(`openSourceInsert();elements.sourceInsertZone.value='selection';renderSourceInsert();`);
  assert.equal(nodes.get('sourceInsertApply').disabled,true);
  await run('insertSourceFootage({preventDefault(){}})');
  assert.equal(run('requests.length'),0);
});

test('cancel and reopen discard placement options without changing source or timeline selection',async()=>{
  const {run,nodes}=app();
  run(`bindEvents();state.manualSelection={start:1,end:3};globalThis.beforePlacement=JSON.stringify(state.project);
    openSourceInsert({slot:'A',source_start:10,source_end:12});elements.sourceInsertMode.value='overwrite';
    elements.sourceInsertZone.value='selection';renderSourceInsert();`);
  nodes.get('sourceInsertCancel').listeners.click();
  assert.equal(nodes.get('sourceInsertForm').hidden,true);
  await run('insertSourceFootage({preventDefault(){}})');
  assert.equal(run('requests.length'),0);
  assert.equal(run('JSON.stringify(state.project)===beforePlacement'),true);
  assert.deepEqual(plain(run('state.manualSelection')),{start:1,end:3});
  run('openSourceInsert();');
  assert.equal(nodes.get('sourceInsertMode').value,'insert');
  assert.equal(nodes.get('sourceInsertZone').value,'playhead');
});

test('placement rejects changed source, timeline or locks while the form is open',async()=>{
  for(const mutation of [`state.project.sources.A.generation='new'`, `state.project.editor_sequence.duration=8`, `state.project.manual.track_locks={A:true}`]) {
    const {run,nodes}=app();
    run(`openSourceInsert();${mutation};renderSourceInsert();`);
    assert.equal(nodes.get('sourceInsertApply').disabled,true);
    assert.match(nodes.get('sourceInsertStatus').textContent,/changed/);
    await run('insertSourceFootage({preventDefault(){}})');
    assert.equal(run('requests.length'),0);
  }
});

test('already locked source blocks overwrite, but independent other-source editing remains possible',()=>{
  const {run,nodes}=app();
  run(`state.project.manual.track_locks={A:true};openSourceInsert();elements.sourceInsertMode.value='overwrite';renderSourceInsert();`);
  assert.equal(nodes.get('sourceInsertApply').disabled,true);
  assert.match(nodes.get('sourceInsertStatus').textContent,/locked/);
  run(`setEditTarget('B');openSourceInsert();elements.sourceInsertMode.value='overwrite';renderSourceInsert();`);
  assert.equal(nodes.get('sourceInsertApply').disabled,false);
});

test('placement blocks duplicate submissions and cancel while pending; failure does not claim rollback',async()=>{
  const {run,nodes}=app();
  run(`bindEvents();openSourceInsert();applyManualEdit=()=>new Promise(resolve=>{globalThis.finishPlacement=resolve;globalThis.placementCalls=(globalThis.placementCalls||0)+1;});
    globalThis.pendingPlacement=insertSourceFootage({preventDefault(){}});`);
  assert.equal(nodes.get('sourceInsertApply').disabled,true);
  assert.equal(nodes.get('sourceInsertCancel').disabled,true);
  nodes.get('sourceInsertCancel').listeners.click();
  assert.equal(nodes.get('sourceInsertForm').hidden,false);
  await run('insertSourceFootage({preventDefault(){}})');
  assert.equal(run('placementCalls'),1);
  run('finishPlacement(null);');await run('pendingPlacement');
  assert.match(nodes.get('sourceInsertStatus').textContent,/not confirmed.*Review the timeline/);
  assert.equal(nodes.get('sourceInsertCancel').disabled,false);
});

test('source or timeline changes during pending saves abort before sending placement',async()=>{
  const {run,nodes}=app();
  run(`openSourceInsert();flushProjectSaves=async()=>{state.project.sources.A.generation='replacement';};`);
  await run('insertSourceFootage({preventDefault(){}})');
  assert.equal(run('requests.length'),0);
  assert.match(nodes.get('sourceInsertStatus').textContent,/not confirmed/);
});

test('unsupported or missing sequence fps defaults to 30 without changing legacy minimums',()=>{
  const {run} = app();
  for(const fps of [null,0,29.97,120,'invalid']) {
    run(`state.project.settings.fps=${JSON.stringify(fps)};`);
    assert.equal(run('minimumEditLength()'),1/30);
  }
  run(`state.project.settings.fps='25';`);
  assert.equal(run('minimumEditLength()'),1/25);
  run('delete state.project.editor_sequence;');
  assert.equal(run('minimumEditLength()'),.08);
});

test('Studio status reports the current extended sequence duration, not the original AI draft',()=>{
  const {run,nodes} = app();
  run(`state.project.draft.output_duration=10;state.project.draft.aspect='9:16';`);
  for(const duration of [19,22]) {
    run(`state.project.editor_sequence.duration=${duration};state.project.editor_sequence.sequence.duration=${duration};updateStudioStatus();`);
    assert.equal(nodes.get('studioDraftStatus').textContent,`00:${duration} · 9:16`);
    assert.equal(run('state.project.draft.output_duration'),10);
  }
  run(`state.draftDirtyReasons.add('pace');updateStudioStatus();`);
  assert.equal(nodes.get('studioDraftStatus').textContent,'00:22 · 9:16 · AI preferences pending');
  run('delete state.project.editor_sequence;state.draftDirtyReasons.clear();updateStudioStatus();');
  assert.equal(nodes.get('studioDraftStatus').textContent,'00:10 · 9:16');
});

test('transcript source target uses canonical analyzed audio provenance, not an unrelated field or current mixer guess',()=>{
  const {run} = app();
  run(`state.project.analysis.audio_source='B';state.project.analysis.transcript.source_slot='A';`);
  assert.equal(run('transcriptSourceSlot()'),'B');
  run(`delete state.project.analysis.audio_source;state.project.draft.audio_source='B';state.project.manual.source_mixer.audio_slot='A';`);
  assert.equal(run('transcriptSourceSlot()'),'B');
  run(`state.project.analysis.audio_source='b';`);
  assert.equal(run('transcriptSourceSlot()'),'B');
});

for(const operation of ['duplicate','move','insert','trim']) test(`${operation} completion cannot select, seek or retarget a newly opened project`,async()=>{
  const {run} = app();
  run(`bindEvents();state.manualSelection={start:0,end:3};
    globalThis.originalProject=state.project;
    applyManualEdit=()=>new Promise(resolve=>{globalThis.finish=resolve;});`);
  if(operation==='duplicate')run('globalThis.pending=elements.clipDuplicate.listeners.click();');
  if(operation==='move')run(`globalThis.pending=handleTimelineEdit({action:'track_move',slot:'A',clip_id:'a1',start:4});`);
  if(operation==='trim')run(`globalThis.pending=handleTimelineEdit({action:'sequence_trim_edge',start:0,end:3,edge:'end',time:2});`);
  if(operation==='insert')run(`openSourceInsert();globalThis.pending=insertSourceFootage({preventDefault(){}});`);
  run(`state.project={...originalProject,id:'another-project'};state.editTarget='B';
    state.manualSelection={start:10,end:11};selections=[];seeks=[];finish(originalProject);`);
  await run('pending');
  assert.equal(run('state.project.id'),'another-project');
  assert.equal(run('activeEditTarget()'),'B');
  assert.deepEqual(plain(run('state.manualSelection')),{start:10,end:11});
  assert.deepEqual(plain(run('selections')),[]);
  assert.deepEqual(plain(run('seeks')),[]);
});

for(const outcome of ['success','failure']) test(`trim ${outcome} preserves a different edit target selected while saving`,async()=>{
  const {run}=app();
  run(`state.manualSelection={start:0,end:3};globalThis.originalProject=state.project;
    applyManualEdit=()=>new Promise(resolve=>{globalThis.finish=resolve;});
    globalThis.pending=handleTimelineEdit({action:'sequence_trim_edge',start:0,end:3,edge:'end',time:2});
    state.editTarget='B';state.manualSelection={start:4,end:5};selections=[];seeks=[];
    finish(${outcome==='success'?'originalProject':'null'});`);
  await run('pending');
  assert.deepEqual(plain(run('state.manualSelection')),{start:4,end:5});
  assert.deepEqual(plain(run('selections')),[]);
  assert.deepEqual(plain(run('seeks')),[]);
});

test('failed trim cannot restore its range in a newly opened project',async()=>{
  const {run}=app();
  run(`state.manualSelection={start:0,end:3};
    applyManualEdit=()=>new Promise(resolve=>{globalThis.finish=resolve;});
    globalThis.pending=handleTimelineEdit({action:'sequence_trim_edge',start:0,end:3,edge:'end',time:2});
    state.project={...state.project,id:'another-project'};state.manualSelection={start:4,end:5};selections=[];seeks=[];finish(null);`);
  await run('pending');
  assert.deepEqual(plain(run('state.manualSelection')),{start:4,end:5});
  assert.deepEqual(plain(run('selections')),[]);
  assert.deepEqual(plain(run('seeks')),[]);
});

test('trim revision conflict keeps the refreshed sequence selection cleared',async()=>{
  const {run}=app();
  run(`state.manualSelection={start:0,end:3};api=async(url,options)=>{
    requests.push({url,method:options?.method||'GET'});
    if(options?.method==='POST')throw Object.assign(new Error('conflict'),{status:409,code:'revision_conflict'});
    return {project:{...state.project,revision:10}};};`);
  assert.equal(await run(`handleTimelineEdit({action:'sequence_trim_edge',start:0,end:3,edge:'end',time:2})`),null);
  assert.equal(run('state.project.revision'),10);
  assert.equal(run('state.manualSelection'),null);
  assert.deepEqual(plain(run('selections')),[]);
  assert.deepEqual(plain(run('seeks')),[]);
  assert.match(run('messages.at(-1)'),/select the clip again and retry/);
});

test('ordinary trim failure restores the saved selection for a retry without seeking',async()=>{
  const {run}=app();
  run(`state.manualSelection={start:0,end:3};api=async()=>{throw new Error('Connection interrupted');};`);
  assert.equal(await run(`handleTimelineEdit({action:'sequence_trim_edge',start:0,end:3,edge:'end',time:2})`),null);
  assert.deepEqual(plain(run('selections')),[{start:0,end:3}]);
  assert.deepEqual(plain(run('seeks')),[]);
  assert.match(run('messages.at(-1)'),/Connection interrupted/);
});

for (const action of ['undo','redo']) for (const mode of ['edit','source']) {
  test(`${action} in ${mode} seeks directly to the restored cursor without decoding the first clip`, async () => {
    const {run} = app();
    run(`
      renderDraft=realRenderDraft;
      seekSourcePreview=realSeekSourcePreview;
      renderLayerTrackControls=renderAiDraftNotice=renderDirectorOutcomeNotice=renderInstructionResults=
        updateStudioStatus=setupPreviewSources=renderDecisions=renderDraftWarning=renderReelCandidates=
        renderTranscript=renderCaptionInspector=renderCameraDetection=()=>{};
      currentAiDraftNotice=editStyleById=()=>null;
      state.project.settings.aspect='16:9';
      state.preview.mode='${mode}';
      state.timeline.playhead=4.5;
      refreshEmbeddedCropControls=applyPreviewPipGeometry=applyCompositionCrop=updateMediaPreview=
        updatePreviewUI=publishPreviewPlayhead=()=>{};
      for (const slot of ['A','B']) {
        const el=elements['preview'+slot];
        el.paused=true;
        el.src=slot+'.mp4';
        Object.defineProperty(el,'currentTime',{get:()=>0,set:value=>seeks.push([slot,value])});
      }
    `);
    const updated=await run(`applyManualEdit('${action}')`);
    assert.ok(updated,run('messages.join(" ")'));
    assert.deepEqual(plain(run('seeks.filter(([slot])=>slot==="A")')),[['A',15.5]]);
    if (mode==='edit') assert.deepEqual(plain(run('seeks.filter(([slot])=>slot==="B")')),[['B',10.5]]);
    run('seeks.length=0;renderDraft()');
    assert.equal(run('seeks.filter(([slot])=>slot==="A").length'),1,'opening a fresh draft still initializes preview');
  });
}

for(const action of ['undo','redo']) test(`${action} clears a stale trimmed selection and mark-in while retaining the playhead`,async()=>{
  const {run}=app();
  run(`state.editTarget='A';state.manualSelection={start:0,end:3};
    state.markIn={projectId:'p',time:.5};state.timeline.playhead=1.5;
    api=async(url,options)=>{
      requests.push({url,body:JSON.parse(options.body)});
      const restored=JSON.parse(JSON.stringify(state.project));
      restored.revision++;restored.editor_sequence.source_tracks.A[0].end=2;
      return {project:restored};};`);
  assert.ok(await run(`applyManualEdit('${action}')`));
  assert.equal(run('requests[0].body.action'),action);
  assert.equal(run('targetEditableClips()[0].end'),2);
  assert.equal(run('state.manualSelection'),null);
  assert.equal(run('state.markIn'),null);
  assert.deepEqual(plain(run('selections')),[]);
  assert.deepEqual(plain(run('seeks')),[1.5]);
  assert.equal(run('state.timeline.playhead'),1.5);
  assert.equal(run('activeEditTarget()'),'A');
});


for(const pinned of [false,true])test(`media insertion conflict never replays stale ripple coordinates, with pinned guard=${pinned}`,async()=>{
  const {run}=app();
  run(`state.manualSelection={start:1,end:2};api=async(url,options)=>{
    requests.push({url,method:options?.method||'GET'});
    if(options?.method==='POST')throw Object.assign(new Error('conflict'),{status:409,code:'revision_conflict'});
    return {project:{...state.project,revision:10}};};`);
  assert.equal(await run(`applyManualEdit('media_insert',{asset_id:'asset',start:1},${pinned?'{isCurrent:()=>state.project.revision===7}':'{}'})`),null);
  assert.deepEqual(plain(run('requests.map(item=>item.method)')),['POST','GET']);
  assert.equal(run('state.project.revision'),10);assert.equal(run('state.manualSelection'),null);
  assert.equal(run('renderCount'),1);assert.equal(run('state.manualEditBusy'),false);
  assert.match(run('messages.at(-1)'),/latest version.*insertion point.*retry/);
});
test('project navigation during conflict refresh cannot reinstall the old insert project',async()=>{
  const {run}=app();
  run(`api=async(url,options)=>{
    requests.push({url,method:options?.method||'GET'});
    if(options?.method==='POST')throw Object.assign(new Error('conflict'),{status:409,code:'revision_conflict'});
    const old={...state.project,revision:10};state.project={...state.project,id:'other',revision:3};return {project:old};};`);
  assert.equal(await run(`applyManualEdit('media_insert',{asset_id:'asset',start:1})`),null);
  assert.equal(run('state.project.id'),'other');assert.equal(run('state.project.revision'),3);
  assert.deepEqual(plain(run('requests.map(item=>item.method)')),['POST','GET']);
});
