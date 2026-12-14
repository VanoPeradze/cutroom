// Read-only transport. The native edited preview owns decoding, sound, seeks and its
// single animation clock. This controller never creates media, intervals or API calls.
function transportIssue(s) {
  if (!s || !s.editor || !s.id || !Number.isInteger(s.revision) || !Number.isFinite(s.duration) || s.duration <= 0)
    return 'Open a saved timeline to review the edit.';
  if (!s.editMode) return 'Choose Edited video to review the timeline.';
  if (s.busy) return 'Finish the current operation before reviewing the edit.';
  if (s.dirtyRange) return 'Apply or cancel the time entry first.';
  return '';
}
function eligible(s) {
  const issue = transportIssue(s);
  if (issue) return issue;
  if (s.occurrence || !Number.isFinite(s.start) || !Number.isFinite(s.end) || s.start < 0 || s.end > s.duration || s.end <= s.start)
    return 'Mark a range on the timeline to audition the edited picture and mix.';
  // Tighter windows cannot usefully audition the browser's asynchronously seeking players.
  if (s.end - s.start < .25 - 1e-9) return 'Mark at least a quarter second to loop.';
  return '';
}
function sameEdit(a, b) {
  return a && b && a.id === b.id && a.revision === b.revision && a.view === b.view && a.duration === b.duration;
}
function current(a, b) {
  if (!sameEdit(a, b)) return false;
  if (a.kind === 'cut') return !transportIssue(b) && a.target === b.target;
  return !eligible(b) && a.start === b.start && a.end === b.end;
}

function nearest(points, position) {
  let lo = 0, hi = points.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid] < position) lo = mid + 1;
    else hi = mid;
  }
  if (lo && (lo === points.length || position - points[lo - 1] < points[lo] - position)) return lo - 1;
  return lo;
}

export function initRangeAudition(bar, { snapshot, seek, play, pause, isPlaying, format, ready, notice, review, now = () => performance.now() }) {
  const doc = bar?.ownerDocument;
  if (!doc || !bar.querySelector('.timeline-timecode-form')) return null;
  const button = doc.createElement('button');
  button.id = 'timelineLoopRange'; button.type = 'button'; button.textContent = 'Loop range';
  button.setAttribute('aria-label', 'Loop range');
  bar.insertBefore(button, bar.querySelector('.timeline-timecode-form'));
  let ticket = null, destroyed = false, preparing = false, started = 0;
  function prepare() { preparing = typeof ready === 'function'; if (preparing) started = now(); }

  // Index only the saved edit. Pointer movement and playback never scan clips.
  let indexed = null, points = [], shown = -1, blocked = '';
  function updateCursor(position) {
    if (destroyed || !points.length) return;
    const i = ticket?.kind === 'cut' ? ticket.index : nearest(points, position);
    if (i === shown) return;
    shown = i;
    const track = indexed.target === 'edit' ? 'Together' : indexed.target;
    review.status.textContent = `${track} · ${i + 1} of ${points.length} · ${format(points[i])}`;
    review.previous.disabled = Boolean(blocked) || i === 0;
    review.next.disabled = Boolean(blocked) || i === points.length - 1;
  }
  function paintReview(s) {
    if (!review?.root) return;
    if (!s?.editor) {
      indexed = null; points = []; review.root.hidden = true; return;
    }
    if (!sameEdit(indexed, s) || indexed.target !== s.target) {
      indexed = s;
      const edges = review.clips().flatMap(c => [c.start, c.end]);
      points = [...new Set(edges.filter(t => Number.isFinite(t) && t > 0 && t < s.duration))].sort((a,b) => a-b);
      shown = -1;
    }
    review.root.hidden = !points.length;
    if (!points.length) return;
    const issue = transportIssue(s);
    if (blocked !== issue) { shown = -1; blocked = issue; }
    const active = ticket?.kind === 'cut';
    review.play.disabled = Boolean(blocked);
    review.play.textContent = active ? 'Stop' : 'Play cut';
    review.play.title = blocked || (active ? 'Pause here' : 'Play up to one second either side, then return to this cut');
    updateCursor(review.position());
  }
  function paint(s = snapshot()) {
    paintReview(s);
    const issue = eligible(s), active = Boolean(ticket && ticket.kind !== 'cut');
    button.hidden = !s?.editor;
    button.disabled = !active && Boolean(issue);
    button.setAttribute('aria-pressed', String(active));
    button.title = active ? 'Stop looping the selected range and pause here.'
      : issue || `Loop ${format(s.start)} to ${format(s.end)} in the edited picture and mix. Click again or press Pause to stop.`;
  }
  function clear() {
    if (!ticket) return;
    ticket = null; preparing = false; paint();
  }
  function sync() {
    if (destroyed) return;
    const s = snapshot();
    if (ticket && !current(ticket, s)) {
      ticket = null; preparing = false; paint(s); pause(); return;
    }
    paint(s);
  }
  function toggle() {
    if (destroyed) return;
    if (ticket && ticket.kind !== 'cut') { clear(); pause(); return; }
    const s = snapshot();
    if (eligible(s)) { paint(s); return; }
    start(s);
  }
  function reviewCut(step = 0) {
    if (destroyed || !review?.root) return false;
    if (!step && ticket?.kind === 'cut') { clear(); pause(); return true; }
    const s = snapshot();
    paintReview(s);
    if (transportIssue(s) || !points.length) {
      notice?.(transportIssue(s) || 'There are no cuts on this track yet.');
      return false;
    }
    const index = shown + step, cut = points[index];
    if (cut == null) return false;
    // A review always runs at normal speed, including after J/K/L shuttle.
    pause();
    if (!sameEdit(s, snapshot())) return false;
    start({ ...s, kind: 'cut', index, cut, start: Math.max(0, cut - 1), end: Math.min(s.duration, cut + 1) });
    return true;
  }
  function start(s) {
    // Starting while ordinary playback runs should seek, not start a second clock.
    const owner = ticket = s;
    prepare(); // Native players seek once while paused, even if ordinary playback was running.
    seek(s.start);
    const after = snapshot();
    if (ticket !== owner || !current(owner, after)) { clear(); paint(after); return; }
    paint(after);
    const failed = () => { if (ticket === owner) { clear(); pause(); } };
    try { Promise.resolve(play()).then(() => { if (ticket === owner && !isPlaying()) clear(); }, failed); }
    catch { failed(); }
  }
  function next(time) {
    if (!ticket) return null;
    const s = snapshot();
    if (!current(ticket, s) || !Number.isFinite(time) || time < ticket.start - 1e-6) {
      clear(); return false; // The host must pause before presenting a different edit.
    }
    if (preparing) {
      const at = ticket.start;
      let readyState;
      try { readyState = ready(); } catch { readyState = null; }
      if (readyState !== true) {
        if (readyState === false && now() - started < 5000) return { at, hold: true };
        clear();
        notice?.('The selected media is not ready to play. Playback paused. Check its preview or choose a longer range.');
        return false;
      }
      preparing = false;
      return { at, hold: false }; // Resume every layer on the same edit clock.
    }
    if (time >= ticket.end && ticket.kind === 'cut') {
      const at = ticket.cut;
      clear();
      return { at, stop: true };
    }
    // Restart at In, never skip its first frames after a late/background tick.
    if (time >= ticket.end) { prepare(); return ticket.start; }
    return null;
  }
  const onHide = () => { if (ticket && doc.hidden) { clear(); pause(); } };
  const controls = review?.root ? [[review.previous, -1], [review.play, 0], [review.next, 1]]
    .map(([node, step]) => [node, () => reviewCut(step)]) : [];
  for (const [node, fn] of controls) node.addEventListener('click', fn);
  button.addEventListener('click', toggle);
  doc.addEventListener('visibilitychange', onHide);
  paint();
  return { clear, sync, next, reviewCut, updateCursor, get preparing() { return preparing; }, destroy() {
    if (destroyed) return; destroyed = true;
    if (ticket) { clear(); pause(); }
    button.removeEventListener('click', toggle);
    for (const [node, fn] of controls) node.removeEventListener('click', fn);
    doc.removeEventListener('visibilitychange', onHide);
    button.remove();
  } };
}
