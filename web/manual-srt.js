// This standalone download uses only authored/imported captions on the edit
// clock. It never opens the media, requests a transcript or renders a video.
function srtMilliseconds(seconds) {
  // Match round(seconds * 1000) in cutroom/captions.py, including half ties.
  const scaled = seconds * 1000, floor = Math.floor(scaled);
  return scaled - floor === .5 ? floor + floor % 2 : Math.round(scaled);
}

function srtTime(ms) {
  const clock = [Math.floor(ms / 3600000), Math.floor(ms / 60000) % 60, Math.floor(ms / 1000) % 60];
  return clock.map(n => String(n).padStart(2, '0')).join(':') + ',' + String(ms % 1000).padStart(3, '0');
}

function cueBody(text, vtt) {
  if (vtt) return cueBody(text, false).replaceAll("<","&lt;").replaceAll(">","&gt;");
  // A blank line ends an SRT cue. Keep normal line breaks and literal text
  // that would otherwise look like formatting or another timing line.
  return text.trim().split(/\r\n?|\n|\u2028|\u2029/).filter(line => line.trim()).join('\r\n')
    .replace(/&(?=#|[a-z][a-z\d]*;)/gi, '&amp;').replace(/<(?=\/?[a-z\d!])/gi, '&lt;').replaceAll('-->', '--&gt;');
}

export function manualCaptionSrt(clips, vtt = false) {
  const rows = (clips ?? []).filter(clip => clip?.kind === 'caption' && clip.enabled !== false);
  for (const row of rows) {
    if (!Number.isFinite(row.start) || !Number.isFinite(row.end) || row.start < 0 ||
        !Number.isSafeInteger(srtMilliseconds(row.end)) || srtMilliseconds(row.end) <= srtMilliseconds(row.start) ||
        typeof row.text !== 'string' || !row.text.trim()) {
      throw new Error('Check the text and timing of your captions before downloading.');
    }
  }
  rows.sort((a, b) => a.start - b.start || a.end - b.end);
  if (!rows.length) return "";
  const stamp = t => vtt ? srtTime(srtMilliseconds(t)).replace(",",".") : srtTime(srtMilliseconds(t));
  return (vtt ? "WEBVTT\r\n\r\n" : "") + rows.map(({start, end, text}, index) =>
    `${index + 1}\r\n${stamp(start)} --> ${stamp(end)}\r\n${cueBody(text, vtt)}\r\n\r\n`
  ).join('');
}

function captionFilename(projectName) {
  // Leave room for the extension even with four-byte Unicode characters.
  const base = String(projectName ?? '').normalize('NFC')
    .replace(/[\p{Cc}\p{Bidi_Control}.<>:"/\\|?*]+/gu, ' ').replace(/\s+/g, ' ').trim();
  return (Array.from(base).slice(0, 60).join('').trim() || 'CUTROOM') + '-captions.srt';
}

export function downloadManualSrt(clips, projectName, format = "SRT") {
  const vtt = format === "VTT";
  const content = manualCaptionSrt(clips, vtt);
  if (!content) return false;
  const link = document.createElement('a');
  link.hidden = true;
  link.download = captionFilename(projectName);
  if (vtt) link.download = link.download.slice(0,-3)+"vtt";
  const blob = vtt ? new Blob([content], {type:"text/vtt;charset=utf-8"}) : new Blob(['\uFEFF', content], {type: 'application/x-subrip;charset=utf-8'});
  const url = URL.createObjectURL(blob);
  try {
    link.href = url;
    document.body.append(link);
    link.click();
    return true;
  } finally {
    link.remove();
    // Give the browser time to start reading the blob before releasing it.
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
}
