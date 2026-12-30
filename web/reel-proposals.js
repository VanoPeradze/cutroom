// Existing alternatives only. Structural eligibility is not editorial approval.
export function supportsReelReview(project) {
  return Boolean(project?.sources?.A) && !(project.sources.B || "source_tracks" in (project.manual || {}) || "sequence" in (project.manual || {}));
}

let activeReview = null;

// The shelf preview is truncated at the opening. Resolve each edge against the
// selected transcript IDs and the actual staged source times instead.
function boundaryExcerpt(project, proposal, edge) {
  const shelf = project.analysis?.review_candidates;
  const segments = project.analysis?.transcript?.segments;
  if (shelf?.revision !== proposal.revision || !Array.isArray(shelf?.items) || !Array.isArray(segments)) return "";
  const ids = shelf.items.find(item => item?.id === proposal.candidate_id)?.segment_ids;
  if (!Array.isArray(ids) || !ids.length) return "";
  const index = edge === "start" ? 0 : -1;
  const range = proposal.ranges.at(index);
  const id = ids.at(index);
  const row = segments.find(segment => id != null && segment?.id === id);
  if (typeof row?.text !== "string" || row[edge] !== range[edge] ||
      !(range.start <= row.start && row.start < row.end && row.end <= range.end)) return "";
  const text = row.text.replace(/\p{Bidi_Control}/gu, "").replace(/\s+/gu, " ").trim();
  const chars = Array.from(text);
  if (chars.length <= 90) return text;
  return edge === "start" ? chars.slice(0, 90).join("").trimEnd() + "…" : "…" + chars.slice(-90).join("").trimStart();
}

// Review ranges use the source clock, including subsecond edit boundaries.
// The general transport formatter intentionally drops that precision.
export function formatReelReviewTime(seconds) {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0 || !Number.isSafeInteger(Math.round(seconds * 1000))) return "—";
  const milliseconds = Math.round(seconds * 1000);
  const whole = Math.floor(milliseconds / 1000);
  const hours = Math.floor(whole / 3600);
  const pad = value => String(value).padStart(2, "0");
  return `${hours ? pad(hours) + ":" : ""}${pad(Math.floor(whole / 60) % 60)}:${pad(whole % 60)}.${String(milliseconds % 1000).padStart(3, "0")}`;
}

export class ReelProposalReview {
  constructor(options) {
    this.options = options;
    this.closed = false;
    this.applying = false;
    this.previewed = false;
    this.rangeIndex = 0;
    this.jumpButtons = [];
    this.abort = new AbortController();
  }

  label(he, en) { return this.options.copy(he, en); }

  async open() {
    activeReview?.close();
    activeReview = this;
    const node = (tag, text, className) => {
      const element = document.createElement(tag);
      if (text) element.textContent = text;
      if (className) element.className = className;
      return element;
    };
    this.dialog = node("dialog", "", "sheet-dialog");
    this.dialog.setAttribute("aria-labelledby", "reelReviewTitle");
    this.dialog.style.maxWidth = "min(720px, 94vw)";
    const shell = node("div", "", "dialog-shell");
    shell.style.overflowWrap = "anywhere";
    const title = node("h2", this.label("סקירת הצעת עריכה", "Review edit proposal"));
    title.id = "reelReviewTitle";
    this.message = node("p", this.label("טוען הצעה…", "Loading proposal…"));
    this.message.setAttribute("role", "status");
    this.ranges = node("p");
    this.ranges.dir = "ltr";
    this.request = node("p");
    this.request.dir = "auto";
    this.video = node("video");
    this.video.controls = true;
    this.video.playsInline = true;
    this.video.preload = "metadata";
    this.video.style.cssText = "width:100%;max-height:45vh;background:#000";
    this.video.setAttribute("aria-label", this.label("תצוגת טווחי המקור", "Source range preview"));
    this.applyButton = node("button", this.label("החל את ההצעה", "Apply proposal"), "button primary");
    this.applyButton.type = "button";
    this.applyButton.disabled = true;
    this.keepButton = node("button", this.label("השאר את העריכה הנוכחית", "Keep current edit"), "button ghost");
    this.keepButton.type = "button";
    const boundaries = node("div");
    const actions = node("div");
    actions.style.cssText = "display:flex;flex-wrap:wrap;gap:8px;margin-block-start:16px";
    actions.append(this.applyButton, this.keepButton);
    shell.append(title, this.message, this.request, this.ranges, this.video, boundaries, actions);
    this.dialog.append(shell);
    document.body.append(this.dialog);
    this.keepButton.addEventListener("click", () => this.close());
    this.dialog.addEventListener("cancel", event => { event.preventDefault(); if (!this.applying) this.close(); });
    this.dialog.addEventListener("close", () => { if (!this.closed) this.close(); });
    this.applyButton.addEventListener("click", () => this.apply());
    this.video.addEventListener("loadedmetadata", () => {
      if (this.closed || this.failed || this.applying) return;
      this.seekRange();
      for (const button of this.jumpButtons) button.disabled = false;
    });
    this.video.addEventListener("playing", () => {
      if (!this.proposal || this.closed || this.failed || this.applying) return;
      this.previewed = true;
      this.applyButton.disabled = !this.options.isCurrent();
    });
    this.video.addEventListener("timeupdate", () => {
      if (!this.proposal || this.closed) return;
      const range = this.proposal.ranges[this.rangeIndex];
      if (this.video.currentTime < range.start - 0.1) this.seekRange();
      if (this.video.currentTime >= range.end) {
        if (this.rangeIndex + 1 < this.proposal.ranges.length && !this.video.paused) {
          this.rangeIndex++;
          this.seekRange();
        } else this.video.pause();
      }
    });
    this.video.addEventListener("error", () => {
      if (this.closed || this.applying) return;
      this.failed = true;
      this.previewed = false;
      this.applyButton.disabled = true;
      for (const button of this.jumpButtons) button.disabled = true;
      this.message.textContent = this.label("לא ניתן לנגן את המקור. העריכה לא שונתה.", "Source playback failed. Your edit is unchanged.");
    });
    this.dialog.showModal();
    this.keepButton.focus();
    try {
      const {project, candidateId, api} = this.options;
      const payload = await api(`/api/projects/${encodeURIComponent(project.id)}/reel-proposal`, {
        method: "POST", signal: this.abort.signal,
        body: JSON.stringify({candidate_id: candidateId, expected_revision: project.revision}),
      });
      if (this.closed) return;
      if (!this.options.isCurrent()) throw new Error(this.label("הפרויקט השתנה. יש לפתוח סקירה חדשה.", "The project changed. Open a fresh review."));
      const proposal = payload.proposal;
      if (!proposal || proposal.project_id !== project.id || proposal.revision !== project.revision ||
          proposal.candidate_id !== candidateId || !Array.isArray(proposal.ranges) || !proposal.ranges.length) {
        throw new Error("Invalid proposal response");
      }
      this.proposal = proposal;
      const format = formatReelReviewTime;
      const request = proposal.request || {};
      this.request.textContent = this.label("בקשה: ", "Request: ") + (request.instruction || "—") +
        this.label(" | סגנון: ", " | Style: ") + (request.style || "—") +
        this.label(" | הגדרת משך: ", " | Duration setting: ") + `${request.target_duration ?? "—"}s (${request.duration_mode || "—"})`;
      this.ranges.textContent = `${proposal.ranges.map(range => `${format(range.start)}–${format(range.end)}`).join(" · ")} | ${format(proposal.output_duration)}`;
      const sourceReview = proposal.kind === "unverified_source_candidate";
      this.message.textContent = sourceReview ? this.label(
        "ה־AI לא אימת את התוכן או התמלול. נגנו ובדקו אם הקטע מתחיל או מסתיים באמצע משפט. העריכה תשתנה רק לאחר החלה. אפשר לבטל באמצעות Undo.",
        "AI did not verify the content or transcript. Play the clip and check whether it starts or ends mid-sentence. Your edit stays unchanged until Apply. Undo remains available.") : this.label(
        "טווחי המקור לאחר העריכות הידניות. לחצו לניגון לפני החלה. זו הצעה לבדיקה; תוכן, תמלול ועיצוב סופי לא אושרו. אפשר לבטל החלה באמצעות Undo.",
        "Source ranges after manual edits. Play before applying. This proposal still needs review of content, transcription and final layout. Apply can be undone.");
      if (sourceReview) {
        boundaries.style.cssText = "display:grid;gap:8px;margin-block-start:12px";
        const [range] = proposal.ranges;
        const single = proposal.ranges.length === 1;
        for (const edge of ["start", "end"]) {
          const start = edge === "start";
          const row = node("div");
          row.style.cssText = "display:flex;flex-wrap:wrap;gap:4px 12px;align-items:center;font-size:14px;line-height:1.45";
          if (single) {
            const ending = range.end - range.start > 4 ? this.label("4 שניות לסיום", "Last 4 seconds") : this.label("לסוף הקטע", "Ending");
            const button = node("button", start ? this.label("לתחילת הקטע", "Jump to start") : ending, "button compact");
            button.type = "button";
            button.disabled = true;
            button.style.cssText = "min-height:44px;flex:0 1 9rem";
            button.setAttribute("data-reel-jump", edge);
            button.setAttribute("aria-describedby", "reel-line-" + edge);
            if (!start) button.title = this.label("עד ארבע שניות לפני סוף הקטע", "Up to four seconds before the end");
            button.addEventListener("click", () => {
              if (button.disabled || this.closed) return;
              this.video.currentTime = start ? range.start : Math.max(range.start, range.end - 4);
            });
            this.jumpButtons.push(button);
            row.append(button);
          } else {
            row.append(node("strong", start ? this.label("תחילת הקטע", "Opening") : this.label("סוף הקטע", "Ending")));
          }
          const text = boundaryExcerpt(project, proposal, edge);
          const line = node("bdi", text || this.label("אין שורת תמלול זמינה", "Transcript line unavailable"));
          line.id = "reel-line-" + edge;
          line.dir = "auto";
          line.style.cssText = "flex:1 1 12rem;min-width:0";
          line.setAttribute("data-reel-line", edge);
          row.append(line);
          boundaries.append(row);
        }
      }
      this.video.src = this.options.sourceUrl;
      this.video.load();
    } catch (error) {
      if (!this.closed) this.message.textContent = error.message;
    }
  }

  seekRange() {
    if (this.proposal && !this.closed) this.video.currentTime = this.proposal.ranges[this.rangeIndex].start;
  }

  async apply() {
    if (this.closed || this.applying || this.failed || !this.previewed || !this.proposal) return;
    if (!this.options.isCurrent()) {
      this.applyButton.disabled = true;
      this.message.textContent = this.label("הפרויקט השתנה. יש לפתוח סקירה חדשה.", "The project changed. Open a fresh review.");
      return;
    }
    this.applying = true;
    this.applyButton.disabled = this.keepButton.disabled = true;
    for (const button of this.jumpButtons) button.disabled = true;
    this.video.pause();
    try {
      const updated = await this.options.apply(this.proposal);
      if (updated) this.close();
      else this.message.textContent = this.label("ההצעה לא הוחלה. יש לסגור ולבדוק שוב.", "Proposal was not applied. Close and review again.");
    } catch (error) {
      this.message.textContent = error.message;
    } finally {
      this.applying = false;
      if (!this.closed) {
        this.failed = true;
        this.keepButton.disabled = false;
      }
    }
  }

  close() {
    if (this.closed) return;
    this.closed = true;
    this.abort.abort();
    this.video.pause();
    this.video.removeAttribute("src");
    this.video.load();
    this.dialog.close();
    this.dialog.remove();
    if (activeReview === this) activeReview = null;
  }
}
