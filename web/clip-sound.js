// A sound decision belongs to a single occurrence, even when the same file
// appears twice. Source clocks and picture-only speed stay out of this UI.
export function clipSoundRows(project, time, defaultSlot, media = [], mixer = {}, levels = {}, selectedSlot = null) {
  const seq = project?.editor_sequence;
  const rows = [];
  if (!seq?.source_tracks || seq.error || !Number.isFinite(time) || !(seq.duration > 0)) return rows;
  const at = Math.max(0, Math.min(time, seq.duration - 1e-7));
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
      explicit:original && typeof clip.audio_enabled === 'boolean'});
  }
  for (const slot of ['A','B']) {
    if (selectedSlot && slot !== selectedSlot) continue;
    const clips = seq.source_tracks[slot] || [];
    const clip = clips.find(c => c.start <= at && at < c.end);
    if (clip) add(clip, slot, project.sources?.[slot], clip.audio_enabled ?? (slot === defaultSlot), 'source');
  }
  for (const clip of media) {
    const asset = project.assets?.[clip.asset_id];
    add(clip, null, asset, !clip.muted && (asset?.kind === 'audio' || Boolean(clip.audio_enabled)), clip.role || 'music');
  }
  return rows;
}

export function clipSoundChange(row, reset = false) {
  if (row.issue || (reset && !row.explicit)) return null;
  if (row.slot) return {slot:row.slot, clip_id:row.id, audio_enabled:reset ? null : !row.on};
  return !row.on && row.kind === 'video' ? {muted:false, audio_enabled:true} : {muted:row.on};
}

export function initClipSound({audio, edit, snapshot, format, save, notice}) {
  if (!audio || !edit) return null;
  let pending = false, from = Infinity, until = -Infinity;
  const panels = [audio, edit];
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
      panel === edit ? 'Sound follows the full clip. Select Auto to restore the project default.' :
      'Mix both recordings or mute them separately. Original controls their combined level.';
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
        function control(reset) {
          const button = document.createElement('button');
          button.type = 'button';
          const key = (row.slot || 'media') + ':' + row.id + (reset ? ':auto' : '');
          button.dataset.soundKey = key;
          button.dataset.soundAction = reset ? 'reset' : row.slot || 'media';
          button.dataset.blocked = String(Boolean(row.issue));
          button.textContent = reset ? 'Auto' : row.on ? 'On' : 'Off';
          if (!reset) button.setAttribute('aria-pressed',String(row.on));
          button.title = row.issue || (reset ? 'Follow the project default (' + s.defaultSlot + ')' :
            (row.on ? 'Mute ' : 'Enable sound for ') + title + ' · ' + bounds);
          button.setAttribute('aria-label', (reset ? 'Use default sound for ' : 'Sound for ') + title + ' · ' + bounds);
          button.addEventListener('click', async () => {
            const current = snapshot(), change = clipSoundChange(row, reset);
            if (!change || pending || current.busy || current.sourceMode || current.view !== s.view ||
                current.project?.id !== projectId || current.project.revision !== revision ||
                !list.contains(button)) return;
            pending = true;
            sync();
            try {
              if (!await save(row,change,current)) notice('Sound change was not saved. Check the track and try again.');
            } catch (e) { notice(e.message || 'Sound change was not saved.'); }
            finally { pending = false; sync(); }
          });
          line.append(button);
        }
        if (row.explicit) control(true);
        control(false);
        list.append(line);
      }
      if (focused) [...list.querySelectorAll('button')].find(b => b.dataset.soundKey === focused)?.focus({preventScroll:true});
    }
    for (const button of list.querySelectorAll('button')) button.disabled = blocked || button.dataset.blocked === 'true';
  }
  function sync(position) {
    const s = snapshot();
    const seq = s.project?.editor_sequence;
    const available = s.open && seq?.source_tracks && !seq.error;
    const selected = s.selection;
    edit.hidden = !available || !selected;
    audio.hidden = !available;
    from = Infinity; until = -Infinity;
    if (!available) return;
    if (!edit.hidden && !edit.closest('[hidden]')) render(edit,s,selected.start,[]);
    if (audio.closest('[hidden]')) return;
    const time = Number.isFinite(position) ? position : s.time;
    const media = s.media();
    // Rebuild the active list only at clip edges, also when scrubbing backwards.
    from = 0; until = Infinity;
    for (const clips of [seq.source_tracks.A,seq.source_tracks.B,media]) {
      for (const clip of clips || []) for (const edge of [clip.start,clip.end]) {
        if (edge > time) until = Math.min(until,edge);
        else from = Math.max(from,edge);
      }
    }
    render(audio,s,time,media);
  }
  return {sync, updateCursor(time) {
    if (!audio.hidden && (time < from || time >= until) && !audio.closest('[hidden]')) sync(time);
  }};
}
