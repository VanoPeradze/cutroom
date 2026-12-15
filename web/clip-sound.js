// A sound decision belongs to a single occurrence, even when the same file
// appears twice. Source clocks and picture-only speed stay out of this UI.
export function clipSoundRows(project, time, defaultSlot, media = [], mixer = {}, levels = {}, selectedSlot = null) {
  const seq = project?.editor_sequence;
  const rows = [];
  if (!seq?.source_tracks || seq.error || !Number.isFinite(time) || !(seq.duration > 0)) return rows;
  const fps = Number(project.settings?.fps) || 30;
  const frame = Math.round(time*fps)/fps;
  const at = Math.max(0, Math.min(Math.abs(time-frame) <= 5.1e-10 ? frame+5.1e-10 : time, seq.duration - 1e-7));
  function add(clip, slot, asset, on, bus) {
    if (!asset || !clip?.id || !(clip.start <= at && at < clip.end)) return;
    const track = levels[clip.track_id];
    const original = Boolean(slot);
    const hasSound = asset.kind === 'audio' || asset.has_audio === true;
    if (!original && asset.kind === 'image') return;
    const locked = original ? project.manual?.track_locks?.[slot] :
      project.manual?.layer_tracks?.tracks?.find(t => t.id === clip.track_id)?.locked;
    const issue = !hasSound ? 'No audio stream' : locked ? 'Track locked' : clip.enabled === false ? 'Clip disabled' : '';
    const busName = {source:'Original',voice:'Voiceover',effects:'Effects',music:'Music'}[bus] || bus;
    const note = issue || (!on ? '' : mixer.master_muted ? 'Master muted' :
      track?.muted ? 'Track muted' : mixer[bus + '_muted'] ? busName + ' muted' : '');
    rows.push({slot, id:clip.id, start:clip.start, end:clip.end, name:asset.name || slot || busName,
      kind:asset.kind, on:hasSound && on, issue, note, busName,
      explicit:original && typeof clip.audio_enabled === 'boolean',
      level:original ? Math.round((clip.audio_gain ?? 1) * 100) : (clip.volume_db ?? 0),
      fade_in:clip.fade_in ?? 0, fade_out:clip.fade_out ?? 0});
  }
  for (const slot of ['A','B']) {
    if (selectedSlot && slot !== selectedSlot) continue;
    const clips = seq.source_tracks[slot] || [];
    const clip = clips.find(c => c.start <= at && at < c.end);
    if (clip) add(clip, slot, project.sources?.[slot], clip.audio_enabled ?? (slot === defaultSlot), 'source');
  }
  for (const clip of media) {
    const original = project.assets?.[clip.asset_id];
    const asset = clip.audio_only && original?.kind === 'video' ? {...original,kind:'audio',name:original.name+' · Audio'} : original;
    add(clip, null, asset, !clip.muted && (asset?.kind === 'audio' || Boolean(clip.audio_enabled)), clip.role || 'music');
  }
  return rows;
}

export function clipSoundChange(row, reset = false) {
  if (row.issue || (reset && !row.explicit)) return null;
  if (row.slot) return {slot:row.slot, clip_id:row.id, audio_enabled:reset ? null : !row.on};
  return !row.on && row.kind === 'video' ? {muted:false, audio_enabled:true} : {muted:row.on};
}

export function soundLimits(row, field) {
  if (field === 'level') return row.slot ? [0, 200] : [-60, 12];
  const opposite = field === 'fade_in' ? row.fade_out : row.fade_in;
  const available = row.end - row.start - (row.slot ? 0 : opposite);
  return [0, Math.max(0, Math.floor(available * 1000 + 1e-6) / 1000)];
}

export function clipMixChange(row, field, value) {
  if (row.issue || !row.on || !['level','fade_in','fade_out'].includes(field) || !Number.isFinite(value)) return null;
  const [min,max] = soundLimits(row,field);
  if (value < min || value > max || row[field] === value) return null;
  const patch = field !== 'level' ? {[field]:value} :
    row.slot ? {audio_gain:value / 100} : {volume_db:value};
  return row.slot ? {slot:row.slot,clip_id:row.id,...patch} : patch;
}

export function initClipSound({audio, edit, snapshot, format, save, notice, audition}) {
  if (!audio || !edit) return null;
  let pending = false, from = Infinity, until = -Infinity;
  let gesture = null;
  const panels = [audio, edit];
  const sameView = (a,b) => a.view === b.view && a.project?.id === b.project?.id &&
    a.project?.revision === b.project?.revision;
  function previewClip(clip,slot) {
    if (!gesture || !clip || slot !== gesture.row.slot || clip.id !== gesture.row.id ||
        !sameView(gesture.state,snapshot())) return clip;
    return {...clip,...gesture.patch};
  }
  function cancelPreview() {
    if (!gesture) return;
    gesture = null;
    audition?.();
  }
  function render(panel, s, time, media) {
    const list = panel.querySelector('[data-sound-rows]');
    const rows = clipSoundRows(s.project, time, s.defaultSlot, media, s.mixer, s.levels,
      panel === edit ? s.selection?.slot : null);
    const hint = panel.querySelector('[data-sound-hint]');
    const {id:projectId, revision} = s.project;
    const identity = JSON.stringify([projectId, revision, s.view, s.defaultSlot, rows]);
    const blocked = pending || s.busy || s.sourceMode;
    hint.textContent = s.sourceMode ? 'Choose Edited video to hear the mix.' :
      !rows.length ? 'Move the playhead over a clip with sound.' :
      panel === edit ? 'Level and fades affect only this cut. Auto resets the sound switch.' :
      'Adjust each clip separately. Original sets the combined level of A and B.';
    if (panel.soundIdentity !== identity) {
      panel.soundIdentity = identity;
      const focused = panel.ownerDocument.activeElement?.dataset?.soundKey;
      list.replaceChildren();
      for (const row of rows) {
        const line = document.createElement('div');
        line.className = 'clip-sound-line';
        const label = document.createElement('div');
        const name = document.createElement('strong'), detail = document.createElement('small');
        const title = (row.slot ? row.slot + ' · ' : '') + row.name;
        name.textContent = title;
        name.dir = 'auto';
        name.title = title;
        const bounds = format(row.start) + ' – ' + format(row.end);
        detail.textContent = bounds + (row.note ? ' · ' + row.note : row.slot ? '' : ' · ' + row.busName);
        label.append(name,detail);
        line.append(label);
        const keyBase = (row.slot || 'media') + ':' + row.id;
        const allowed = el => {
          const current = snapshot();
          return !pending && !current.busy && !current.sourceMode && sameView(current,s) && list.contains(el);
        };
        async function commit(el, change) {
          if (!change || !allowed(el)) { cancelPreview(); return; }
          const current = snapshot();
          pending = true;
          sync();
          try {
            if (!await save(row,change,current)) notice('Sound change was not saved. Check the track and try again.');
          } catch (e) { notice(e.message || 'Sound change was not saved.'); }
          finally {
            pending = false;
            cancelPreview();
            if (list.contains(el)) panel.soundIdentity = null;
            sync();
            if (panel.ownerDocument.activeElement === panel.ownerDocument.body) {
              [...list.querySelectorAll('[data-sound-key]')].find(b => b.dataset.soundKey === el.dataset.soundKey)?.focus({preventScroll:true});
            }
          }
        }
        function control(reset) {
          const button = document.createElement('button');
          button.type = 'button';
          const key = keyBase + (reset ? ':auto' : '');
          button.dataset.soundKey = key;
          button.dataset.soundAction = reset ? 'reset' : row.slot || 'media';
          button.dataset.blocked = String(Boolean(row.issue));
          button.textContent = reset ? 'Auto' : row.on ? 'On' : 'Off';
          if (!reset) button.setAttribute('aria-pressed',String(row.on));
          button.title = row.issue || (reset ? 'Follow the project default (' + s.defaultSlot + ')' :
            (row.on ? 'Mute ' : 'Enable sound for ') + title + ' · ' + bounds);
          button.setAttribute('aria-label', (reset ? 'Use default sound for ' : 'Sound for ') + title + ' · ' + bounds);
          button.addEventListener('click', () => commit(button,clipSoundChange(row,reset)));
          line.append(button);
        }
        if (row.explicit) control(true);
        control(false);
        list.append(line);
        if (!row.on || row.issue) continue;
        const mix = document.createElement('div');
        mix.className = 'clip-mix';
        for (const [field,caption] of [['level','Level'],['fade_in','Fade in (s)'],['fade_out','Fade out (s)']]) {
          const label = document.createElement('label'), input = document.createElement('input');
          const level = field === 'level', unit = row.slot ? '%' : ' dB';
          label.textContent = caption;
          input.type = level ? 'range' : 'number';
          input.dataset.soundKey = keyBase + ':' + field;
          input.dataset.mixField = field;
          input.setAttribute('aria-label',caption + ' for ' + title + ' · ' + bounds);
          [input.min,input.max] = soundLimits(row,field);
          input.step = level ? (row.slot ? '1' : '0.1') : 'any';
          const readout = document.createElement('output');
          if (level) {
            label.className = 'clip-level';
            label.append(input,readout);
          } else label.append(input);
          const update = () => {
            if (!level) return;
            readout.textContent = input.value + unit;
            input.setAttribute('aria-valuetext',readout.textContent);
          };
          const reset = () => { input.value = row[field]; update(); cancelPreview(); };
          input.value = row[field];
          update();
          input.addEventListener('input', () => {
            update();
            if (!allowed(input)) return reset();
            const patch = clipMixChange(row,field,input.valueAsNumber);
            if (!patch) return cancelPreview();
            gesture = {input,row,state:s,patch};
            audition?.();
          });
          input.addEventListener('change', () => {
            const patch = clipMixChange(row,field,input.valueAsNumber);
            if (!patch || !allowed(input)) {
              if (input.valueAsNumber !== row[field]) notice(caption + ' must be between ' + input.min + ' and ' + input.max + '.');
              return reset();
            }
            void commit(input,patch);
          });
          input.addEventListener('keydown', event => {
            if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); reset(); }
            if (!level && event.key === 'Enter') { event.preventDefault(); input.blur(); }
          });
          input.addEventListener('pointercancel',reset);
          mix.append(label);
        }
        const resetMix = document.createElement('button');
        resetMix.type = 'button';
        resetMix.textContent = 'Reset mix';
        resetMix.dataset.soundKey = keyBase + ':mix-reset';
        resetMix.dataset.blocked = String(row.level === (row.slot ? 100 : 0) && !row.fade_in && !row.fade_out);
        resetMix.setAttribute('aria-label','Reset level and fades for ' + title);
        resetMix.addEventListener('click', () => commit(resetMix,row.slot ?
          {slot:row.slot,clip_id:row.id,audio_gain:1,fade_in:0,fade_out:0} : {volume_db:0,fade_in:0,fade_out:0}));
        mix.append(resetMix);
        list.append(mix);
      }
      if (focused) [...list.querySelectorAll('[data-sound-key]')].find(b => b.dataset.soundKey === focused)?.focus({preventScroll:true});
    }
    for (const control of list.querySelectorAll('button,input')) control.disabled = blocked || control.dataset.blocked === 'true';
  }
  function sync(position) {
    const s = snapshot();
    const seq = s.project?.editor_sequence;
    const available = s.open && seq?.source_tracks && !seq.error;
    const selected = s.selection;
    edit.hidden = !available || !selected;
    audio.hidden = !available;
    from = Infinity; until = -Infinity;
    if (gesture && (!available || s.sourceMode || !sameView(gesture.state,s))) cancelPreview();
    if (!available) return;
    if (!edit.hidden && !edit.closest('[hidden]')) render(edit,s,selected.start,[]);
    if (audio.closest('[hidden]')) {
      if (!pending && gesture?.input.closest('[hidden]')) cancelPreview();
      return;
    }
    const time = Number.isFinite(position) ? position : s.time;
    const media = s.media();
    // Rebuild the active list only at clip edges, also when scrubbing backwards.
    from = 0; until = Infinity;
    const fps = Number(s.project.settings?.fps) || 30;
    for (const clips of [seq.source_tracks.A,seq.source_tracks.B,media]) {
      for (const clip of clips || []) for (const edge of [clip.start,clip.end]) {
        const frame = Math.round(edge*fps)/fps;
        const boundary = Math.abs(frame-edge) <= 5.1e-10 ? Math.min(frame,edge) : edge;
        if (boundary > time) until = Math.min(until,boundary);
        else from = Math.max(from,boundary);
      }
    }
    render(audio,s,time,media);
    if (gesture && !pending && (!gesture.input.isConnected || gesture.input.closest('[hidden]'))) cancelPreview();
  }
  return {sync, previewClip, updateCursor(time) {
    if (!audio.hidden && (time < from || time >= until) && !audio.closest('[hidden]')) sync(time);
  }};
}
