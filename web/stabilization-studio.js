// Optional local preprocessing creates a reusable copy, never a source replacement.
export class StabilizationStudio {
  constructor(root, options) {
    this.options = options;
    this.uploading = false;
    this.capability = null;
    this.node = document.createElement('details');
    this.node.className = 'stabilization-tool';
    this.node.dataset.editorShortcuts = 'off';
    this.node.innerHTML = `
      <summary>Stabilize footage <span>Local copy</span></summary>
      <p class="media-help">Smooth camera shake in a separate copy. Stabilization may crop the edges. Your edit stays unchanged.</p>
      <div class="stabilization-controls">
        <label>Footage<select data-stabilize-source aria-label="Footage to stabilize"></select></label>
        <label>Range<select data-stabilize-range aria-label="Range to stabilize">
          <option value="source">Full recording</option>
          <option value="clip">Clip at playhead</option>
        </select></label>
      </div>
      <p class="media-help" data-stabilize-span hidden></p>
      <div class="stabilization-controls">
        <button type="button" data-stabilize-create>Create stabilized copy</button>
      </div>
      <p class="media-status" data-stabilize-status role="status" aria-live="polite">Checking local stabilization support…</p>
      <button type="button" class="stabilization-check" data-stabilize-check hidden>Check again</button>
      <a class="stabilization-download" data-stabilize-download hidden>Download stabilized copy</a>`;
    root.append(this.node);
    this.source = this.node.querySelector('[data-stabilize-source]');
    this.scope = this.node.querySelector('[data-stabilize-range]');
    this.span = this.node.querySelector('[data-stabilize-span]');
    this.create = this.node.querySelector('[data-stabilize-create]');
    this.status = this.node.querySelector('[data-stabilize-status]');
    this.retry = this.node.querySelector('[data-stabilize-check]');
    this.download = this.node.querySelector('[data-stabilize-download]');
    this.create.onclick = () => this.createCopy();
    this.node.ontoggle = () => { if (this.node.open) this.render(); };
    this.source.onchange = this.scope.onchange = () => this.render();
    this.retry.onclick = () => this.checkCapability();
    this.render();
    this.checkCapability();
  }

  project() { return this.options.project(); }

  selection(time) {
    if (this.scope?.value !== 'clip') return {};
    if (this.options.sourceMode?.()) return {issue:'Switch to Edited video to choose a clip.'};
    const slot = this.source.value, project = this.project();
    const clips = project?.editor_sequence?.source_tracks?.[slot];
    if (!clips?.length) return {issue:`Add a clip to track ${slot} or choose Full recording.`};
    const at = time ?? this.options.time();
    // Match the timeline's half-open clip edges, including fractional frames.
    const fps = Number(project.settings?.fps) || 30;
    const frame = Math.round(at * fps) / fps;
    const arrived = edge => at >= edge || (Math.abs(at - frame) <= 5.1e-10 && Math.abs(edge - frame) <= 5.1e-10);
    let lo = 0, hi = clips.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (arrived(clips[mid].start)) lo = mid + 1;
      else hi = mid;
    }
    const clip = clips[lo - 1];
    if (!clip || arrived(clip.end)) return {issue:`Move the playhead onto a clip on track ${slot}.`};
    const source = project.sources?.[slot], start = clip.video_source_start ?? clip.source_start;
    if (!source || !clip.id || !Number.isFinite(start)) return {issue:'This clip is unavailable. Choose another clip.'};
    const end = Math.min(source.duration, start + (clip.end - clip.start) * (clip.video_speed ?? 1));
    if (!Number.isFinite(end) || (end - start) * (source.fps || 30) < 2 - 1e-6)
      return {issue:'Choose a clip with at least two source frames to stabilize.'};
    return {id:clip.id, start, end, index:lo};
  }

  updateCursor(time) {
    if (!this.node.open || this.scope.value !== 'clip' || this.uploading || this.starting) return;
    const {id, issue} = this.selection(time);
    if (id !== this.lastClip || issue !== this.lastIssue) this.render(time);
  }

  async checkCapability() {
    if (this.checking || this.uploading) return;
    this.checking = true;
    this.status.textContent = 'Checking local stabilization support…';
    this.retry.hidden = true;
    this.render();
    try {
      this.capability = await this.options.api('/api/stabilization/capability');
      this.status.textContent = this.capability.available
        ? 'Ready. No AI or cloud service is used.'
        : this.capability.message || 'This FFmpeg build does not support stabilization.';
    } catch (error) {
      this.capability = null;
      this.status.textContent = error.message || 'Could not check local stabilization support.';
    } finally {
      this.checking = false;
      this.retry.hidden = Boolean(this.capability?.available);
      this.render();
    }
  }

  render(time) {
    const project = this.project();
    if (this.activeProjectId !== project?.id) {
      this.activeProjectId = project?.id;
      this.status.textContent = this.checking ? 'Checking local stabilization support…'
        : this.capability?.available ? 'Ready. No AI or cloud service is used.'
        : this.capability?.message || 'Checking local stabilization support…';
    }
    const selected = this.source.value;
    const choices = ['A', 'B'].filter(slot => project?.sources?.[slot]);
    // Rebuilding source labels does not disturb focus, selection or progress.
    const key = JSON.stringify(choices.map(slot => [slot, project.sources[slot].name]));
    if (key !== this.sourceKey) {
      this.source.replaceChildren();
      for (const slot of choices) {
        const option = document.createElement('option');
        option.value = slot;
        option.textContent = `${slot} · ${project.sources[slot].name || 'Original footage'}`;
        this.source.append(option);
      }
      if (choices.includes(selected)) this.source.value = selected;
      this.sourceKey = key;
    }
    const slot = this.source.value;
    const source = project?.sources?.[slot];
    const preparation = source?.preparation;
    const ready = !preparation || preparation === 'ready';
    const busy = this.starting || this.uploading || this.options.busy();
    const shot = this.pendingShot ?? this.selection(time);
    this.lastClip = shot.id;
    this.lastIssue = shot.issue;
    this.span.hidden = this.scope.value !== 'clip';
    if (!this.span.hidden) {
      this.span.textContent = shot.issue ||
        `${slot}${shot.index} · Source ${shot.start.toFixed(3)}–${shot.end.toFixed(3)} s · ${(shot.end-shot.start).toFixed(3)} s. Original picture and sound at 1×, before timeline effects or holds.`;
    }
    this.source.disabled = this.scope.disabled = busy || !choices.length;
    this.create.disabled = busy || this.checking || !choices.length || !ready || !!shot.issue || !this.capability?.available;
    this.create.textContent = this.uploading ? 'Creating copy…' : 'Create stabilized copy';
    this.retry.disabled = this.checking || busy;
    const asset = project?.assets?.[this.downloadId];
    const show = !this.starting && !shot.issue && asset?.status === 'ready' && asset.download_url &&
      this.downloadProjectId === project.id && this.downloadSlot === slot && this.downloadGeneration === source?.generation &&
      this.downloadShot?.id === shot.id && this.downloadShot?.start === shot.start && this.downloadShot?.end === shot.end;
    this.download.hidden = !show;
    if (show) this.download.href = asset.download_url;
    else this.download.removeAttribute('href');
  }

  async createCopy() {
    if (this.starting || this.uploading || this.options.busy() || !this.capability?.available) return;
    const projectId = this.project()?.id;
    const slot = this.source.value;
    const source = this.project()?.sources?.[slot];
    if (!projectId || !source || (source.preparation && source.preparation !== 'ready')) return;
    const generation = source.generation;
    const viewToken = this.options.viewToken?.();
    const sameView = () => this.project()?.id === projectId && this.options.viewToken?.() === viewToken;
    const cursor = this.options.time?.();
    const shot = this.selection(cursor);
    if (shot.issue) { this.render(); return; }
    this.pendingShot = shot;
    this.starting = true;
    this.options.pause();
    this.download.hidden = true;
    this.render();
    try {
      if (this.options.flush && !(await this.options.flush())) return;
      if (!sameView()) return;
      this.uploading = true;
      this.options.busyChanged?.();
      this.render();
      await this.options.flushSettings(projectId);
      if (!sameView()) return;
      const current = this.selection();
      if (!this.project().sources?.[slot] || generation !== this.project().sources[slot].generation ||
          current.issue || current.id !== shot.id || current.start !== shot.start || current.end !== shot.end)
        throw new Error('The footage or playhead changed. Review the selected range and try again.');
      this.status.textContent = 'Creating a local copy. Use Stop process to cancel.';
      const result = await this.options.api(`/api/projects/${encodeURIComponent(projectId)}/stabilize`, {
        method: 'POST', body: JSON.stringify({slot, expected_revision: this.project().revision, ...(shot.id ? {clip_id:shot.id} : {})}),
      });
      try {
        await this.options.acceptUpload(result, projectId);
      } finally {
        // The upload refresh rebuilds the viewer at time zero, including
        // after cancellation. Return to this shot only in the original view.
        if (shot.id && sameView() && !this.options.sourceMode?.() && !this.options.playing?.()
            && this.project().sources?.[slot]?.generation === generation && this.selection(cursor).id === shot.id)
          this.options.restoreCursor?.(cursor);
      }
      if (!sameView()) return;
      const asset = this.project().assets?.[result.asset_id];
      if (asset?.status !== 'ready' || !asset.download_url) throw new Error('The copy is not ready. Retry it in the media library.');
      this.download.href = asset.download_url;
      this.download.download = asset.name || 'stabilized.mp4';
      this.download.hidden = false;
      this.downloadProjectId = projectId;
      this.downloadSlot = slot;
      this.downloadId = result.asset_id;
      this.downloadGeneration = generation;
      this.downloadShot = shot;
      this.status.textContent = 'Ready in the media library. Download the copy, or add it as extra footage. Your original edit is unchanged.';
    } catch (error) {
      if (sameView()) this.status.textContent = error.message || 'The copy could not be created. Your original is unchanged.';
    } finally {
      this.pendingShot = null;
      this.uploading = false;
      this.starting = false;
      this.render();
      this.options.busyChanged?.();
    }
  }
}
