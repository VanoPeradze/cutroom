// Work in output frames, not media time. An intentional choice pins the exact
// visible marks and saved project revision across asynchronous settings/track saves.
const rates = new Set([24, 25, 30, 50, 60]);
export function makeExportRangePlan(s, fps) {
  if (!s?.editor || !s.editMode || s.occurrence || s.dirtyRange || !s.id || !Number.isInteger(s.revision)
      || !rates.has(fps) || !Number.isFinite(s.duration) || !(s.duration > 0)
      || !Number.isFinite(s.start) || !Number.isFinite(s.end)
      || s.start < 0 || s.end <= s.start || s.end > s.duration) return null;
  const frame = t => Math.floor(t * fps + .5);
  const start = frame(s.start), end = frame(s.end);
  if (start >= end || end > frame(s.duration)) return null;
  return {id:s.id, view:s.view, duration:s.duration, inTime:s.start, outTime:s.end,
    range:{start_frame:start, end_frame:end, fps, expected_revision:s.revision}};
}
export function sameExportRangePlan(a, b) {
  if (!a || !b) return false;
  return ['id','view','duration','inTime','outTime'].every(k => a[k] === b[k])
    && ['start_frame','end_frame','fps','expected_revision'].every(k => a.range[k] === b.range[k]);
}
export function exportFrameTime(frame, fps) {
  const sec = Math.floor(frame / fps);
  return [Math.floor(sec/3600), Math.floor(sec/60)%60, sec%60, frame%fps].map(n => String(n).padStart(2,'0')).join(':');
}
export function exportRangeLabel(range) {
  return `${exportFrameTime(range.start_frame,range.fps)} → ${exportFrameTime(range.end_frame,range.fps)} · ${range.end_frame-range.start_frame} frames`;
}

// Timeline coverage only. We cannot infer silence or actual black pixels from
// metadata, and a deliberate pause or blackout should never prevent export.
export function deliveryIssues(project, defaultSlot, fps, range = null) {
  const seq = project?.editor_sequence;
  if (!seq?.source_tracks || seq.error || !rates.has(fps) || !(seq.duration > 0)) return [];
  const frame = t => Math.floor(t * fps + .5);
  const start = range?.start_frame ?? 0, end = range?.end_frame ?? frame(seq.duration);
  if (end <= start || range && range.fps !== fps) return [];
  const manual = project.manual || {}, mixer = manual.audio_mixer || {};
  const visual = [], sound = [];
  const include = (items, c, until=c.end) => {
    const lo = Math.max(start,frame(c.start)), hi = Math.min(end,frame(Math.min(c.end,until)));
    if (hi > lo) items.push([lo,hi]);
  };
  for (const slot of ['A','B']) {
    const src = project.sources?.[slot];
    if (!src) continue;
    for (const clip of seq.source_tracks[slot] || []) {
      const video = Number(src.video_duration || src.duration);
      include(visual,clip,video && clip.video_speed == null ?
        clip.start + video - (clip.source_start || 0) : clip.end);
      if (src.has_audio && (clip.audio_enabled ?? (slot === defaultSlot)) && clip.audio_gain !== 0 && !mixer.source_muted)
        include(sound,clip);
    }
  }
  const mutedTracks = new Set((manual.layer_tracks?.tracks || []).filter(t => t.audio?.muted).map(t => t.id));
  for (const clip of manual.media_clips || []) {
    const asset = project.assets?.[clip.asset_id];
    if (!asset || clip.enabled === false || asset.status && asset.status !== 'ready') continue;
    if (!clip.audio_only && ['video','image'].includes(asset.kind) && clip.opacity_percent !== 0) include(visual,clip);
    if ((asset.kind === 'audio' || asset.has_audio && (clip.audio_only || clip.audio_enabled)) &&
        !clip.muted && !mutedTracks.has(clip.track_id) && !mixer[(clip.role || 'music')+'_muted']) include(sound,clip);
  }
  const issues = [];
  function firstGap(items, kind, minFrames, label) {
    let cursor = start;
    items.sort((a,b) => a[0]-b[0]);
    for (const [lo,hi] of [...items,[end,end]]) {
      if (lo-cursor >= minFrames) {
        const length = lo-cursor;
        const duration = length < fps ? length + (length===1 ? ' frame' : ' frames') : (length/fps).toFixed(1)+' s';
        issues.push({kind, frame:cursor, end:lo, label:label+' for '+duration});
        return;
      }
      cursor = Math.max(cursor,hi);
    }
  }
  firstGap(visual,'picture',1,'No video or image');
  firstGap(sound,'sound',Math.min(end-start,Math.ceil(fps*.5)),'No active audio');
  return issues;
}
