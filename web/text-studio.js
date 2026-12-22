// Advisory review only. Compare each start to the furthest open end so nested
// captions are caught without a quadratic scan. Compare across text tracks.
export function captionReview(rows) {
  const notes = new Map();
  const mark = (id, reason) => {
    if (!notes.has(id)) notes.set(id, new Set());
    notes.get(id).add(reason);
  };
  let last;
  for (const row of rows.filter(c => c.kind === 'caption' && c.enabled !== false).sort((a,b)=>a.start-b.start)) {
    if (last && row.start < last.end - 1e-7) {
      mark(last.id,'Overlap');
      mark(row.id,'Overlap');
    }
    if (!last || row.end > last.end) last = row;
    if (row.end-row.start < .8-1e-7) mark(row.id,'Short');
    if (Array.from(row.text.trim()).length > 20*(row.end-row.start)+1e-7) mark(row.id,'Fast');
  }
  return notes;
}

// User-authored text lives on the edit clock, independently of the AI transcript.
const TEXT_TEMPLATES = [
  {id:'plain',name:'Plain text',detail:'Text at your chosen position.'},
  {id:'lower_third',name:'Lower third',detail:'Name and optional second line, fixed at the lower left.'},
  {id:'chapter',name:'Chapter card',detail:'A centered heading with an optional second line.'},
  {id:'callout',name:'Callout',detail:'A boxed note, fixed at the upper left.'},
  {id:'highlight',name:'Highlight',detail:'Yellow emphasis at your chosen position.'},
];
export function textStyle(clip, width, height, previewHeight) {
  const base = Math.max(28, Math.min(72, Math.round(height * (height >= width ? .048 : .042))));
  const size = Math.max(20, Math.min(108, Math.round(base * (clip.scale || 100) / 100)));
  const ratio = previewHeight / height;
  const stroke = clip.style === 'bold' ? Math.max(2, Math.round(size * .09)) : Math.max(1, Math.round(size * .055));
  return {font: size * ratio, stroke: stroke * ratio, margin: Math.max(32, Math.round(height * .075)) * ratio,
    horizontal:42 / width * 100, box:Math.max(3,Math.round(size*.12))*ratio};
}


// ASS writes centisecond event bounds with Python's ties-to-even rounding.
// Keep saved edit-clock endpoints intact; this is display timing only.
function textEventMilliseconds(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return NaN;
  const scaled = value * 100, lower = Math.floor(scaled), fraction = scaled - lower;
  const rounded = lower + (fraction > .5 || fraction === .5 && lower % 2 !== 0 ? 1 : 0);
  return Math.max(0, rounded) * 10;
}
function textRenderMilliseconds(time) {
  if (typeof time !== 'number' || !Number.isFinite(time)) return NaN;
  // Remove only floating multiplication noise at an exact millisecond.
  return Math.floor(time * 1000 + 1e-7);
}
function textPreviewActive(clip, time) {
  const now = textRenderMilliseconds(time), start = textEventMilliseconds(clip?.start), end = textEventMilliseconds(clip?.end);
  return Number.isFinite(now) && Number.isFinite(start) && Number.isFinite(end) && end > start && now >= start && now < end;
}
export function textPreviewOpacity(clip, time) {
  if (!textPreviewActive(clip, time)) return 0;
  if (clip.template !== 'chapter') return 1;
  const start = textEventMilliseconds(clip.start), end = textEventMilliseconds(clip.end), now = textRenderMilliseconds(time);
  const elapsed = now - start, duration = end - start;
  // Match installed libass fad(250,250): fade-in wins when fades overlap.
  // Very short chapter cues must not be replaced by a triangular min() curve.
  if (elapsed < 250) return elapsed / 250;
  if (elapsed < duration - 250) return 1;
  return (duration - elapsed) / 250;
}

export class TextStudio {
  constructor(root, stage, options) {
    this.root=root; this.stage=stage; this.options=options; this.projectId=null; this.selected=null;
    this.pending=new Map(); this.overrides=new Map(); this.dragOverrides=new Map(); this.groupOverrides=new Map(); this.saving=null; this.timer=null; this.importing=false; this.limit=100;
    root.innerHTML=`<section class="manual-caption-box" aria-labelledby="manualCaptionLabel" data-editor-shortcuts="off">
      <div class="manual-caption-heading"><label id="manualCaptionLabel" for="manualCaptionInput">Write a caption</label><kbd>Shift+C</kbd></div>
      <p class="manual-caption-hint">No transcript or AI needed. Included in the video.</p>
      <textarea id="manualCaptionInput" dir="auto" rows="3" maxlength="1000" placeholder="Type your own words…" aria-describedby="manualCaptionTiming manualCaptionHelp"></textarea>
      <div class="manual-caption-line"><span id="manualCaptionTiming" dir="ltr"></span>
        <select id="manualCaptionPosition" aria-label="New caption position"><option value="bottom">Bottom</option><option value="center">Center</option><option value="top">Top</option></select>
      </div>
      <div class="manual-caption-options">
        <button type="button" id="manualCaptionRange" hidden>Use selected range</button>
        <button type="button" id="manualCaptionAnchor" hidden>Use playhead</button>
        <button type="button" id="manualCaptionCancel" hidden>Clear</button>
      </div>
      <div class="manual-caption-buttons"><button type="button" id="manualCaptionInsert">Insert caption</button>
        <button type="button" id="manualCaptionNext" title="Insert and start the next caption at the end of this one. Ctrl/Cmd+Enter">Insert &amp; next</button></div>
      <p id="manualCaptionHelp">Enter inserts · Shift+Enter adds a line</p>
      <p id="manualCaptionMessage" role="status" aria-live="polite" hidden></p>
      </section>
      <div class="text-actions text-files"><button type="button" data-add="title">Add text</button><button type="button" id="manualCaptionSrt" title="Download enabled manual and imported captions without titles or AI subtitles">Save SRT</button><button type="button" id="manualCaptionVtt" title="Save enabled manual and imported captions for web video">Save VTT</button></div>
      <details class="text-import inspector-section"><summary>Import caption file</summary><button type="button" data-import>Choose SRT / VTT</button>
      <input type="file" accept=".srt,.vtt" aria-label="Import captions file" hidden>
      <label class="text-replace"><input type="checkbox" data-replace> Replace my existing custom captions when importing</label>
      <p class="text-help">Times refer to the edited video, not the original recording. Imported text does not replace the AI transcript. Turn off AI subtitles below if you do not want both.</p></details>
      <p class="text-status" role="status" aria-live="polite"></p>
      <div class="text-recovery" hidden><button type="button" data-retry>Retry save</button><button type="button" data-discard>Discard unsaved text changes</button></div>
      <label class="text-search">Find custom text<input type="search" data-search placeholder="Search titles and captions"></label>
      <div class="caption-review" hidden>
        <div><button type="button" data-review-step="-1" aria-label="Previous matching text">Previous</button>
        <button type="button" data-review-step="1" aria-label="Next matching text">Next</button></div>
        <button type="button" data-review-filter aria-pressed="false">Needs review</button>
        <small data-review-count role="status"></small>
        <small data-review-help hidden>Enabled captions only. Short means under 0.8 s, fast means over 20 characters/s. Overlap may be intentional.</small>
      </div>
      <div class="text-clip-list" aria-label="Custom titles and captions"></div><button type="button" data-more hidden>Show more</button>
      <p class="text-selection-empty">Select custom text from the list to edit its template and timing.</p>
      <section class="text-inspector" hidden data-editor-shortcuts="off"><h4>Edit selected text</h4><p class="text-help" data-layer-protection hidden></p>
        <label class="layer-enabled-control"><input type="checkbox" data-text-enabled aria-describedby="textEnabledNote" disabled> Enabled in preview &amp; export</label>
        <p class="text-help layer-enabled-note" id="textEnabledNote" data-text-enabled-note></p>
        <label>Text<textarea data-text="text" dir="auto" rows="3" maxlength="1000"></textarea></label>
        <section class="text-template-section" aria-label="Text template">
          <h5>Template</h5>
          <div class="text-template-picker" role="radiogroup" aria-label="Text template" aria-describedby="textTemplateDescription">${TEXT_TEMPLATES.map((template,index)=>`<button type="button" data-template-choice="${template.id}" role="radio" aria-checked="${index===0}" tabindex="${index===0?0:-1}"><span class="text-template-mark" aria-hidden="true">Aa</span><span>${template.name}</span></button>`).join('')}</div>
          <p class="text-template-description" id="textTemplateDescription"></p>
          <select data-text="template" hidden aria-label="Text template">${TEXT_TEMPLATES.map(template=>`<option value="${template.id}">${template.name}</option>`).join('')}</select>
        </section>
        <div class="text-fields"><label>Start (seconds)<input type="number" data-text="start" min="0" step="any" data-scrub-step="0.01" title="Exact seconds; Arrow Up/Down or scrub changes 0.01 s"></label><label>End (seconds)<input type="number" data-text="end" min="0.08" step="any" data-scrub-step="0.01" title="Exact seconds; Arrow Up/Down or scrub changes 0.01 s"></label>
        <label data-template-field="subtext">Second line<input type="text" data-text="subtext" dir="auto" maxlength="200" placeholder="Role, label or date"></label>
        <label data-template-field="position">Position<select data-text="position"><option value="top">Top</option><option value="center">Center</option><option value="bottom">Bottom</option></select></label>
        <label>Style<select data-text="style"><option value="clean">Clean</option><option value="bold">Bold</option><option value="boxed">Boxed</option></select></label>
        <label>Size (%)<input type="number" data-text="scale" min="75" max="150" step="5"></label></div>
        <details class="inspector-section layer-move-controls"><summary>Timeline placement</summary>
          <div class="text-actions" role="group" aria-label="Move the whole selected clip" aria-describedby="textMoveHelp"><button type="button" data-move="playhead" disabled>Move to playhead</button><button type="button" data-move="-1" disabled>Move 1f earlier</button><button type="button" data-move="1" disabled>Move 1f later</button></div>
          <p class="text-help" id="textMoveHelp">Move preserves length, source content and effects. Other layers stay put. Start/End are separate timing edits; arrows or scrub change them by 0.01 s.</p>
        </details>
        <div class="text-actions"><button type="button" data-preview>Preview at start</button><button type="button" data-trim-start disabled>Trim start</button><button type="button" data-trim-end disabled>Trim end</button><button type="button" data-duplicate disabled>Duplicate at playhead</button><button type="button" data-remove>Remove text</button></div>
        <p class="text-help">Changes preview immediately and save automatically. Drag this text clip or its edges on the timeline. Simultaneous text in the same position can overlap.</p>
      </section>`;
    this.status=root.querySelector('.text-status'); this.inspector=root.querySelector('.text-inspector');
    this.emptySelection=root.querySelector('.text-selection-empty');
    this.templatePicker=root.querySelector('.text-template-picker'); this.templateDescription=root.querySelector('.text-template-description');
    this.layer=document.createElement('div'); this.layer.className='custom-text-layer'; this.layer.setAttribute('aria-hidden','true'); stage.append(this.layer);
    const onClick=event=>{
      const button=event.target.closest('button'); if(!button)return;
      if(button.dataset.templateChoice) this.chooseTemplate(button.dataset.templateChoice);
      else if(button.dataset.add) void this.add(button.dataset.add);
      else if(button.hasAttribute('data-import')) this.find('input[type=file]').click();
      else if(button.dataset.reviewStep) void this.stepText(Number(button.dataset.reviewStep));
      else if(button.hasAttribute('data-review-filter')){
        this.reviewOnly=!this.reviewOnly;this.limit=100;this.renderList();
      }
      else if(button.dataset.textId) void this.select(button.dataset.textId,true);
      else if(button.hasAttribute('data-retry')) void this.flush();
      else if(button.hasAttribute('data-discard')) { if(!this.saving){this.saveError=null;this.pending.clear();this.overrides.clear();this.render(true);this.options.preview();this.status.textContent='Unsaved text changes discarded.';this.options.saveStateChanged?.();} }
      else if(button.hasAttribute('data-trim-start')) void this.trim('start');
      else if(button.hasAttribute('data-trim-end')) void this.trim('end');
      else if(button.hasAttribute('data-duplicate')) void this.duplicate();
      else if(button.dataset.move) void this.movePlacement(button.dataset.move);
      else if(button.hasAttribute('data-remove')) void this.action('text_remove',{clip_id:this.selected});
      else if(button.hasAttribute('data-preview')) { const clip=this.clips().find(c=>c.id===this.selected);if(clip)this.options.seek(clip.start); }
      else if(button.hasAttribute('data-more')) {this.limit+=100;this.renderList();}
    };
    root.addEventListener('click',onClick);
    root.addEventListener('change',event=>{if(event.target.matches('[data-text-enabled]'))void this.setOccurrenceEnabled(event.target.checked);});
    root.querySelector('input[type=file]').addEventListener('change',event=>{const file=event.target.files[0];event.target.value='';if(file)void this.importFile(file);});
    root.querySelector('[data-search]').addEventListener('input',()=>{this.limit=100;this.renderList();});
    root.addEventListener('input',event=>{
      const key=event.target.dataset.text; if(!key||!this.selected)return;
      const value=['start','end','scale'].includes(key) ? (event.target.value==='' ? NaN : Number(event.target.value)) : event.target.value;
      if(key==='template')this.renderTemplates(value);
      this.queueClip(this.selected,{[key]:value});
    });
    this.templatePicker.addEventListener('keydown',event=>this.templateKeydown(event));
    this.observer=new ResizeObserver(()=>this.options.preview()); this.observer.observe(stage);
    root.querySelector('[data-search]').addEventListener('keydown',event=>{
      if(event.key!=='Enter'||event.isComposing||event.keyCode===229)return;
      event.preventDefault();event.stopPropagation();
      if(!event.repeat)void this.stepText(event.shiftKey?-1:1);
    });
    this.libraryRoot=options.libraryRoot;
    if(this.libraryRoot){
      for(const node of [...root.children]) if(node!==this.inspector&&node!==this.emptySelection)this.libraryRoot.append(node);
      this.libraryRoot.addEventListener('click',onClick);
    }
  }
  find(selector){return this.root.querySelector(selector)||this.libraryRoot?.querySelector(selector);}
  project(){return this.options.project();}
  clips(includeGroup=true, {id,readOnly=false}={}){
    let rows=this.project()?.manual?.text_clips||[];
    if(id!=null){
      const row=rows.find(c=>c.id===id);
      if(!row)return [];
      rows=[row];
    }
    // The timeline and inspectors own their copies. Synchronous preview reads
    // can borrow unmodified rows, including when only one cue is being dragged.
    const group=includeGroup?this.groupOverrides:null;
    if(!this.overrides.size&&!this.dragOverrides.size&&!group?.size)
      return readOnly?rows:rows.map(c=>({...c}));
    let protection;
    return rows.map(c=>{
      const edit=this.overrides.get(c.id),drag=this.dragOverrides.get(c.id),move=group?.get(c.id);
      if(!edit&&!drag&&!move)return readOnly?c:{...c};
      const patch={...edit,...drag,...move};
      protection??=this.options.mutationPlanner?.() || this.options.mutationIssue;
      if(Object.keys(patch).length && protection?.("text_remove",{clip_id:c.id}))return readOnly?c:{...c};
      return {...c,...patch};
    });
  }
  dirty(){return Boolean(this.pending.size||this.saving||this.importing);}
  render(force=false){
    const p=this.project();
    this.composer?.render();
    const previousSelection=this.selected;
    if(this.projectId!==p?.id){this.saveError=null;clearTimeout(this.timer);this.pending.clear();this.overrides.clear();this.dragOverrides.clear();this.groupOverrides?.clear();this.selected=null;this.projectId=p?.id;this.limit=100;this.reviewOnly=false;this.find('[data-search]').value='';force=true;}
    for(const host of [this.root,this.libraryRoot].filter(Boolean))for(const b of host.querySelectorAll('[data-add],[data-import]'))b.disabled=!p?.draft||this.importing||this.options.busy();
    const clip=this.clips().find(c=>c.id===this.selected);
    if(this.selected&&!clip)this.selected=null;
    if(previousSelection&&previousSelection!==this.selected)this.options.selectionRemoved?.(previousSelection);
    this.inspector.hidden=!clip;
    if(this.emptySelection){this.emptySelection.hidden=Boolean(clip);this.emptySelection.textContent=p?.draft?'Select custom text from the list to edit its template and timing.':'Create an edit before adding text and templates.';}
    if(clip) for(const input of this.root.querySelectorAll('[data-text]')) {
      if(force||document.activeElement!==input)input.value=clip[input.dataset.text] ?? (input.dataset.text==='template' ? 'plain' : '');
      input.disabled=this.importing||(this.options.busy()&&!this.saving);
    }
    this.renderTemplates(clip?.template||'plain');
    this.find('.text-recovery').hidden=!this.pending.size;
    this.find('.text-search').hidden = !this.clips().length;
    this.renderList();
    this.updateTrimAvailability();
    this.updateDuplicateAvailability();
    this.updateMoveAvailability();
    this.updateEnabledAvailability();
    this.updateProtectionAvailability();
    this.options.saveStateChanged?.();
  }
  updateProtectionAvailability() {
    const issue=this.selected ? this.options.mutationIssue?.('text_remove',{clip_id:this.selected}) || '' : '';
    for(const input of this.root?.querySelectorAll?.('[data-text], [data-template-choice], [data-remove]') || []) {
      input.disabled=Boolean(!this.selected||issue||this.importing||(this.options.busy()&&!this.saving));
      if(issue){if(input.layerProtectionTitle===undefined)input.layerProtectionTitle=input.title||'';input.title=issue;}
      else if(input.layerProtectionTitle!==undefined){input.title=input.layerProtectionTitle;delete input.layerProtectionTitle;}
    }
    const note=this.root?.querySelector?.('[data-layer-protection]');if(note){note.hidden=!issue;note.textContent=issue && this.pending?.has(this.selected) ? issue+' Saved text is shown while locked; your unsaved draft is kept. Unlock to review and retry it, or discard it locally.' : issue;}
  }
  updateEnabledAvailability() {
    if(typeof this.options.enabledPreview!=='function')return;
    const input=this.root?.querySelector?.('[data-text-enabled]');if(!input)return;
    const clip=this.clips().find(row=>row.id===this.selected),enabled=clip?.enabled!==false;
    const plan=this.options.enabledPreview(this.selected,!enabled),saving=Boolean(this.pending?.size||this.saving||this.importing||this.changingEnabled);
    const busy=this.options.busy()||this.options.trimBusy?.();
    input.checked=Boolean(clip)&&enabled;
    input.disabled=!clip||busy||saving||Boolean(plan?.issue)||!plan?.patch;
    input.title=busy||saving?'Wait for current changes to finish saving.':plan?.issue||'Enable or disable this occurrence in preview and export. Timing and settings stay unchanged; Undo restores it.';
    const note=this.root?.querySelector?.('[data-text-enabled-note]');
    if(note)note.textContent=enabled?'Included in preview and export. Disable to compare without removing this occurrence.':'Disabled in preview and export. Its timeline position and all edits are retained.';
  }
  async setOccurrenceEnabled(enabled) {
    const id=this.selected,projectId=this.project()?.id;
    if(!id||!projectId||this.changingEnabled||this.importing||this.options.busy()||this.options.trimBusy?.()||typeof this.options.setEnabled!=='function'){this.updateEnabledAvailability();return null;}
    this.changingEnabled=true;this.updateEnabledAvailability();
    try{return await this.options.setEnabled(id,enabled);}
    catch(error){if(this.project()?.id===projectId)this.status.textContent=error.message;return null;}
    finally{this.changingEnabled=false;this.updateEnabledAvailability();}
  }
  moveDestination(mode,time) {
    if(!this.selected)return NaN;
    const clip=this.clips(true,{id:this.selected,readOnly:true})[0];if(!clip)return NaN;
    const configured=Number(this.options.frame?.()),frame=Number.isFinite(configured)&&configured>0 ? configured : 1/30;
    if(mode==='playhead') { if(!Number.isFinite(time))time=this.options.time?.();return Number.isFinite(time)?Math.round(time/frame)*frame:NaN; }
    return ['-1','1'].includes(String(mode)) ? Number(clip.start)+Number(mode)*frame : NaN;
  }
  updateMoveAvailability(time) {
    if(typeof this.options.movePreview!=='function')return;
    const saving=Boolean(this.pending?.size||this.saving||this.importing),busy=this.options.busy()||this.options.trimBusy?.();
    for(const mode of ['playhead','-1','1']) {
      const button=this.root?.querySelector?.(`[data-move="${mode}"]`);if(!button)continue;
      const plan=this.options.movePreview(this.selected,this.moveDestination(mode,time)),unchanged=!plan?.patch||!Object.keys(plan.patch).length;
      button.disabled=busy||saving||Boolean(plan?.issue)||unchanged;
      button.title=busy||saving?'Wait for the current changes to finish saving before moving.':plan?.issue||(unchanged?'The clip is already at this position.':`Move the whole clip to ${Number(plan.patch.start).toFixed(3)} s. Source content, length and other layers stay unchanged. One Undo restores it.`);
    }
  }
  async movePlacement(mode) {
    const id=this.selected,projectId=this.project()?.id,start=this.moveDestination(mode);
    if(!id||!projectId||this.importing||this.options.busy()||this.options.trimBusy?.()||typeof this.options.move!=='function')return null;
    try{return await this.options.move(id,start);}
    catch(error){if(this.project()?.id===projectId)this.status.textContent=error.message;return null;}
  }
  updateDuplicateAvailability(time){
    if(typeof this.options.duplicatePreview!=='function')return;
    const button=this.root?.querySelector?.('[data-duplicate]');if(!button)return;
    if(!Number.isFinite(time)&&this.selected)time=this.options.time?.();
    const plan=this.options.duplicatePreview(this.selected,time),saving=Boolean(this.pending?.size||this.saving||this.importing),busy=this.options.busy()||this.options.trimBusy?.();
    button.disabled=busy||saving||Boolean(plan?.issue)||!plan?.patch;
    button.title=busy||saving?'Wait for the current changes to finish saving before duplicating.':plan?.issue||`Copy the whole text clip at ${Number(plan?.patch?.start).toFixed(3)} s. Other layers and edit duration stay unchanged; the new copy is selected. One Undo removes it.`;
  }
  async duplicate(){
    const id=this.selected,projectId=this.project()?.id,time=this.options.time?.();
    if(!id||!projectId||this.importing||this.options.busy()||this.options.trimBusy?.()||typeof this.options.duplicate!=='function')return null;
    try{return await this.options.duplicate(id,time);}
    catch(error){if(this.project()?.id===projectId)this.status.textContent=error.message;return null;}
  }
  updateTrimAvailability(time){
    if(typeof this.options.trimPreview!=='function')return;
    if(!Number.isFinite(time)&&this.selected)time=this.options.time?.();
    const saving=Boolean(this.pending?.size||this.saving||this.importing),busy=this.options.trimBusy?.()||this.options.busy();
    for(const edge of ['start','end']){
      const button=this.root?.querySelector?.(`[data-trim-${edge}]`);if(!button)continue;
      const plan=this.options.trimPreview(this.selected,edge,time),issue=plan?.issue||'',unchanged=!plan?.patch||!Object.keys(plan.patch).length;
      button.disabled=busy||saving||Boolean(issue)||unchanged;
      button.title=saving||busy?'Wait for the current changes to finish saving before trimming.':issue||(unchanged?'This edge is already at the playhead.':`Set this text clip's ${edge} to the playhead. Other layers and edit duration stay unchanged; one Undo restores it.`);
    }
  }
  async trim(edge){
    const id=this.selected,projectId=this.project()?.id,time=this.options.time?.();
    if(!id||!projectId||this.importing||this.options.busy()||this.options.trimBusy?.()||typeof this.options.trim!=='function')return null;
    try{return await this.options.trim(id,edge,time);}
    catch(error){if(this.project()?.id===projectId)this.status.textContent=error.message;return null;}
  }
  renderTemplates(template){
    this.showTemplateFields(template);
    if(!this.templatePicker)return;
    const selected=TEXT_TEMPLATES.find(item=>item.id===template)||TEXT_TEMPLATES[0];
    for(const button of this.templatePicker.querySelectorAll('[data-template-choice]')){
      const checked=button.dataset.templateChoice===selected.id;
      button.setAttribute('aria-checked',String(checked));button.tabIndex=checked?0:-1;
      // Our automatic save can briefly mark the app busy. Keep its existing
      // controls focusable while later choices queue behind that same save.
      button.disabled=!this.project()?.draft||!this.selected||this.importing||(this.options.busy()&&!this.saving)||Boolean(this.options.mutationIssue?.('text_remove',{clip_id:this.selected}));
    }
    this.templateDescription.textContent=selected.detail;
  }
  chooseTemplate(template){
    if(!TEXT_TEMPLATES.some(item=>item.id===template)||!this.project()?.draft||this.importing||(this.options.busy()&&!this.saving))return false;
    const clip=this.clips().find(item=>item.id===this.selected);if(!clip)return false;
    if((clip.template||'plain')!==template && this.queueClip(clip.id,{template})===false)return false;
    const select=this.root.querySelector('[data-text=template]');if(select)select.value=template;
    this.renderTemplates(template);return true;
  }
  templateKeydown(event){
    if(event.altKey||event.ctrlKey||event.metaKey)return;
    const steps={ArrowRight:1,ArrowDown:1,ArrowLeft:-1,ArrowUp:-1};
    if(!(event.key in steps)&&!['Home','End'].includes(event.key))return;
    const buttons=[...this.templatePicker.querySelectorAll('[data-template-choice]')].filter(button=>!button.disabled);
    const index=buttons.indexOf(event.target.closest('[data-template-choice]'));if(index<0||!buttons.length)return;
    event.preventDefault();
    const rtl=document.documentElement.dir==='rtl'&&['ArrowLeft','ArrowRight'].includes(event.key)?-1:1;
    const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+steps[event.key]*rtl+buttons.length)%buttons.length;
    if(this.chooseTemplate(buttons[next].dataset.templateChoice))buttons[next].focus();
  }
  // Lower thirds and chapter cards have a second line; they and callouts have a fixed place.
  showTemplateFields(template){
    for(const field of this.root.querySelectorAll('[data-template-field]'))
      field.hidden=field.dataset.templateField==='subtext' ? !['lower_third','chapter'].includes(template) : ['lower_third','callout','chapter'].includes(template);
  }
  async stepText(direction){
    if(this.reviewBusy||this.importing||this.options.busy()||!this.matches?.length)return;
    const ids=this.matches, index=ids.indexOf(this.selected);
    const next=index<0?(direction>0?0:ids.length-1):(index+direction+ids.length)%ids.length;
    const project=this.project()?.id;
    this.reviewBusy=true;
    try{
      if(!(await this.flush())||project!==this.project()?.id||!this.matches.includes(ids[next]))return;
      if(await this.select(ids[next],true)){
        this.find('.text-clip-list').querySelector('[aria-pressed="true"]')?.scrollIntoView({block:'nearest'});
      }
    }finally{this.reviewBusy=false;}
  }
  renderList(){
    const list=this.find('.text-clip-list'), query=this.find('[data-search]').value.trim().toLocaleLowerCase();
    const all=this.clips(), notes=captionReview(all);
    const clips=all.filter(c=>(!this.reviewOnly||notes.has(c.id))&&c.text.toLocaleLowerCase().includes(query)).sort((a,b)=>a.start-b.start);
    this.matches=clips.map(c=>c.id);
    const index=this.matches.indexOf(this.selected);
    const controls=this.find('.caption-review');
    if(controls){
      controls.hidden=!all.length;
      const filter=controls.querySelector('[data-review-filter]');
      filter.textContent=this.reviewOnly?'Show all text':'Needs review ('+notes.size+')';
      filter.setAttribute('aria-pressed',String(Boolean(this.reviewOnly)));
      controls.querySelector('[data-review-help]').hidden=!this.reviewOnly;
      controls.querySelector('[data-review-count]').textContent=index<0?clips.length+' results':(index+1)+' of '+clips.length;
      for(const btn of controls.querySelectorAll('[data-review-step]'))btn.disabled=!clips.length;
    }
    list.replaceChildren();
    if(!clips.length){const empty=document.createElement('p');empty.className='text-list-empty';empty.textContent=this.reviewOnly?'No matching captions need review.':query?'No custom text matches your search.':'Your saved captions and titles will appear here.';list.append(empty);}
    const start=index>=this.limit?index-this.limit+1:0;
    for(const clip of clips.slice(start,start+this.limit)) {
      const button=document.createElement('button');button.type='button';button.dataset.textId=clip.id;button.setAttribute('aria-pressed',String(clip.id===this.selected));
      const label=document.createElement('span');label.textContent=clip.text;label.dir='auto';
      const kind={lower_third:'Lower third',chapter:'Chapter',callout:'Callout',highlight:'Highlight'}[clip.template]||(clip.kind==='title'?'Text':'Caption');
      const time=document.createElement('small');time.textContent=`${kind} · ${clip.start.toFixed(2)}–${clip.end.toFixed(2)}s`;
      button.append(label,time);
      if(notes.has(clip.id)){
        const reason=document.createElement('small');reason.className='caption-issue';
        reason.textContent=[...notes.get(clip.id)].join(' · ');button.append(reason);
      }
      list.append(button);
    }
    this.find('[data-more]').hidden=clips.length<=this.limit;
  }
  async select(id,seek=false){
    if(this.selected!==id && !(await this.flush()))return false;
    this.selected=id;this.render(true);this.options.selected?.(id);
    const clip=this.clips().find(c=>c.id===id);if(seek&&clip)this.options.seek(Math.max(clip.start,Math.round(clip.start*100)/100));
    return true;
  }
  queueClip(id,patch){
    const issue=this.options.mutationIssue?.("text_update",{clip_id:id,...this.pending.get(id),...patch}) || this.options.trackPatchIssue?.(id,{...this.pending.get(id),...patch});
    if(issue){this.render(true);this.status.textContent=issue;return false;}
    this.overrides.set(id,{...this.overrides.get(id),...patch});this.pending.set(id,{...this.pending.get(id),...patch});
    this.dragOverrides.delete(id);this.options.preview();this.renderList();this.find('.text-recovery').hidden=false;
    this.saveError=null;this.status.textContent='Unsaved changes…';clearTimeout(this.timer);this.timer=setTimeout(()=>void this.flush(),500);this.options.saveStateChanged?.();
  }
  previewGroup(patches){this.groupOverrides=new Map((patches||[]).map(({clip_id,start,end})=>[clip_id,{start,end}]));}
  previewClip(id,patch){if(patch)this.dragOverrides.set(id,patch);else this.dragOverrides.delete(id);this.options.preview();}
  async flush(){
    clearTimeout(this.timer);
    if(this.importing)return false;
    if(this.saving){const ok=await this.saving;return ok ? this.flush():false;}
    if(!this.pending.size)return true;
    const p=this.project(), projectId=p?.id;
    if(this.options.busy()){this.status.textContent='Finish the active process, then retry saving text.';return false;}
    const save=async()=>{
      while(this.pending.size && this.project()?.id===projectId){
        const [id,patch]=this.pending.entries().next().value;
        const issue=this.options.mutationIssue?.("text_update",{clip_id:id,...patch});
        if(issue){this.saveError=this.status.textContent=issue+" Your unsaved text is kept. Unlock to retry, or discard locally.";return false;}
        const clip=this.clips().find(c=>c.id===id);
        if(!clip||!clip.text.trim()||!Number.isFinite(clip.start)||!Number.isFinite(clip.end)||clip.start<0||clip.end-clip.start<.08-1e-9||clip.end>this.options.duration()+1e-9||!Number.isInteger(clip.scale)||clip.scale<75||clip.scale>150){
          this.saveError=this.status.textContent='Enter text, valid start/end times within the edit, and a size from 75 to 150. Nothing was saved.';return false;
        }
        let result;
        try{result=await this.options.edit('text_update',{clip_id:id,...patch});}catch(error){this.saveError=this.status.textContent=error.message;return false;}
        if(!result){this.saveError=this.status.textContent='Text was not saved. Retry or discard these changes before leaving.';return false;}
        if(this.project()?.id!==projectId)return false;
        if(this.pending.get(id)===patch){this.pending.delete(id);this.overrides.delete(id);}
      }
      this.saveError=null;this.status.textContent='Saved';return true;
    };
    this.saving=save();this.options.saveStateChanged?.();
    try{return await this.saving;}finally{this.saving=null;this.render();this.options.preview();this.options.saveStateChanged?.();}
  }
  async action(action,detail){
    const issue=this.options.mutationIssue?.(action,detail);if(issue){this.status.textContent=issue;return null;}
    const projectId=this.project()?.id;if(!projectId||this.options.busy()||!(await this.flush()))return null;
    if(this.project()?.id!==projectId)return null;
    const result=await this.options.edit(action,detail);
    if(result&&this.project()?.id===projectId){this.render(true);this.status.textContent='Saved';this.options.preview();}
    return result;
  }
  async add(kind){
    if(kind==='caption')return this.composer?.focus();
    const duration=this.options.duration();if(duration<.08)return;
    const start=Math.max(0,Math.min(this.options.time(),duration-.08));
    const result=await this.action('text_add',{kind,start,end:Math.min(duration,start+3),text:'Your title'});
    if(result&&this.project()?.id===result.id){await this.select(result.manual.text_clips.at(-1).id,true);const field=this.root.querySelector('[data-text=text]');field.focus();field.select();}
  }
  async importFile(file){
    const projectId=this.project()?.id;if(!projectId||this.options.busy()||this.importing||!(await this.flush()))return;
    if(file.size>1024*1024){this.status.textContent='Choose an SRT or VTT file smaller than 1 MB.';return;}
    const format=file.name.split('.').at(-1).toLowerCase();if(!['srt','vtt'].includes(format)){this.status.textContent='Choose an .srt or .vtt file.';return;}
    const replace=this.find('[data-replace]').checked;
    this.importing=true;this.render();this.status.textContent='Reading caption file…';
    try{
      const content=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
      if(this.project()?.id!==projectId)return;
      const result=await this.options.edit('text_import',{format,content,replace});
      if(this.project()?.id===projectId){this.status.textContent=result ? 'Captions imported. Check their timing in the edited video. Undo reverses this import.' : 'Import failed. Existing captions were not replaced.';}
    }catch(error){if(this.project()?.id===projectId)this.status.textContent=`Could not import: ${error.message}. Save the file as UTF-8 SRT or VTT.`;}
    finally{this.importing=false;this.render(true);this.options.preview();}
  }
  sync(time,sourceMode=false){
    if(!this.inspector?.hidden){
      this.updateTrimAvailability(time);
      this.updateDuplicateAvailability(time);
      this.updateMoveAvailability(time);
    }
    const p=this.project(),tracked=p?.manual && Object.hasOwn(p.manual,"layer_tracks");
    // Keep the bounds check live for in-place edits, seeks and undo. Only
    // nearby cues need exact ASS rounding (up to half a centisecond).
    const clips=!sourceMode&&p?.draft&&Number.isFinite(time)
      ?this.clips(true,{readOnly:true}).filter(c=>c.enabled!==false&&c.start<=time+.01&&c.end>=time-.01&&textPreviewActive(c,time)):[];
    const order=clips.length?this.options.trackOrder?.(p):null;
    if(order?.issue || (tracked && !order))clips.length=0;
    if(tracked && order?.enabled && !order.issue)clips.sort((a,b)=>order.text.get(a.id)-order.text.get(b.id));
    const draft=this.composer?.preview;
    if(draft&&!sourceMode&&p?.draft&&time>=draft.start-.005&&time<draft.end)clips.push(draft);
    const hidden=clips.length===0;
    if(this.layer.hidden!==hidden)this.layer.hidden=hidden;
    const [w,h]=this.options.dimensions();
    const signature=JSON.stringify([clips,w,h,this.stage.clientHeight]);
    if(signature===this.signature){
      // Clock-only updates retain cue nodes, including while paused or seeking.
      for(let i=0;i<clips.length;i++)if(clips[i].template==='chapter'){
        const style=this.layer.children[i].style,opacity=String(textPreviewOpacity(clips[i],time));
        if(style.opacity!==opacity)style.opacity=opacity;
      }
      return;
    }
    this.signature=signature;
    this.layer.replaceChildren();if(!clips.length)return;
    const previewHeight=this.stage.getBoundingClientRect().height;
    for(const clip of clips){
      const item=document.createElement('div'),style=textStyle(clip,w,h,previewHeight);item.className='custom-text-cue';item.dataset.position=clip.position;item.dataset.style=clip.style;item.dir='auto';
      item.dataset.template=clip.template||'plain';item.dataset.textClipId=clip.id;
      // A live draft follows the insertion point before ASS rounds the saved event.
      item.style.opacity=clip===draft?'1':String(textPreviewOpacity(clip,time));
      const main=document.createElement('span');main.className='custom-text-main';main.textContent=clip.text;
      if(clip.subtext&&['lower_third','chapter'].includes(clip.template)){
        const sub=document.createElement('span');sub.className='custom-text-sub';sub.textContent=clip.subtext;
        if(clip.template==='chapter')item.append(sub,main);else item.append(main,sub);
      } else item.append(main);
      if(clip.template==='callout')item.prepend(Object.assign(document.createElement('span'),{className:'custom-text-accent',textContent:'\u258c '}));
      item.style.fontSize=`${style.font}px`;item.style.left=`${style.horizontal}%`;item.style.right=`${style.horizontal}%`;
      item.style.setProperty('--text-stroke',`${style.stroke}px`);item.style.setProperty('--text-margin',`${style.margin}px`);item.style.setProperty('--text-box',`${style.box}px`);this.layer.append(item);
    }
  }
}
