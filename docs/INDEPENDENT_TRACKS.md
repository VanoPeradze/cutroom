# Editing together or independently

The timeline is your edited video, not the original recording's clock. Each clip also has a **Source in** position inside its recording. Original media is never overwritten.

## Start here

1. Click the ruler to seek. Space plays or pauses without changing the editing tool or preview mode.
   Zoom in/out centers on the playhead, clamped at timeline boundaries. Fit still shows everything; Zoom to selection still targets the selected range.
2. Choose **Range**, drag over an unwanted section, then **Remove from video**.
3. Choose **Select / Move** to drag one cut. **Cut** clicks split at one point; dragging with Cut also moves a clip, without switching tools.
4. **Undo** reverses manual edits. Changes save automatically.
5. Open **Output** for aspect ratio, resolution, export quality and 24/25/30/50/60 FPS.

To move just part of a clip, select it with **Range**, switch to **Select / Move**, and drag inside the selection. Only that range moves, not its enclosing recording. This works in Together, A only and B only. Clicking outside the range picks a different individual cut.

## Read-only original source navigation

`librarySourceMatch` maps an imported video's active half-open edit interval to `(video_source_start ?? source_start ?? 0) + (edit_time - start) * speed`. This is the independent picture clock, never the normal-speed embedded-audio clock. It rejects unavailable/non-video targets, invalid timing, times outside the occurrence and source exhaustion; it never falls back to A/B or silently clamps a held-frame location. Disabled/covered occurrences are allowed because this is original-source inspection, not a claim about the visible composite.

The inspector command preserves the edit cursor. Select/Move timeline double-click first validates then seeks the clicked edit time. Both reuse native source review, pause playback and seek once after matching metadata. Pending saves/gestures, unsaved captions or Full source mode block without flushing or submitting edits. A project/revision/occurrence/source identity pins delayed metadata and later submit actions. Existing In/Out values and browser-saved marks are unchanged; only explicit Save marks persists them. Original source sound is normal speed and is not the edited mix. Browser seeking remains approximate; no frame-accurate match or rendered-effect reproduction is promised.

## Choose the editing scope

| Mode | Remove | Move / duplicate |
| --- | --- | --- |
| Together (A+B), or Whole video with one source | Timeline Range/Cut out removes that time from both sources, layout and supported added media/text; closes the gap. | Closes the origin and inserts the selected cut with its paired source and layout; destination footage shifts without being overwritten. Duplicate inserts a copy. |
| A only / B only | Removes only that source and leaves a gap. | Closes the origin and inserts on that track only; the other stays still. |

**Selected-layer Split** is separate from Together source splitting. The main Split button, eligible profile shortcut, media inspector and Blade use the actual selected imported-media/custom-text occurrence. They preserve timeline duration, other occurrences and A/B protection, select the right piece and use shared Undo/Redo. Source A/B locks do not lock independent occurrences. A stale layer selection never redirects Split to underlying footage. Native layer split times align to output frames; each piece must be at least 0.08 seconds. Individual splits retain the original gain at each side of the cut using optional fade endpoint pairs. Pan/zoom animation still requires a static clip. Automatic transcript captions are not split by this tool.

**Selected-layer Trim / extend:** the native inspector edge buttons, active-profile trim shortcuts and imported-media/custom-text edge gestures share `media_trim` / `text_trim` actions (`clip_id`, `edge: start|end`, `time`). They edit one occurrence in place, preserve its ID and opposite endpoint, leave sequence duration and every other layer unchanged, and use shared Undo/Redo. Head edits advance normal audio and independent picture clocks; static unfaded edges may extend within edit/source bounds. A/B locks do not lock independent layers. A stale layer or automatic-caption selection never falls through to source trimming. Native gestures frame-align only the moved edge, preview the canonical guarded patch, and cancel without writes on Escape. Minimum retained duration is 0.08 seconds; custom text still obeys the 16-simultaneous limit.

Resizing visual pan/zoom, extending a faded edge, negative source/picture time and source overflow reject atomically. Removed-side fades clear only once the retained edge reaches the flat part; the opposite outer fade and retained content stay unchanged. No-op edges consume no history. Source Q/W semantics and whole-occurrence moves remain unchanged. Existing numeric Start/End fields remain explicit `media_update` / `text_update` timing edits, not the new retained-content trim action; Media Source in now uses guarded Slip. Pending geometry/project changes and revision conflicts cancel stale native trim commands instead of replaying them against a newer clip.

**Imported-media Slip:** `media_slip` (`clip_id`, absolute normal-clock `source_start`) changes content inside one fixed video/audio occurrence. The picture in-point advances by source delta times picture speed, retaining any independent offset; no clock is clamped. Timeline endpoints, duration, occurrence ID, effects/framing, both fades, motion phase and every other layer stay unchanged. Faded/animated video is supported because its phase does not restart. Images, custom text, automatic captions and source A/B are explicitly unsupported. Source bounds reject the full operation. Legacy `media_update` Source in changes also reject negative picture time rather than silently clamping it.

The explicit Slip tool previews the canonical source patch, frame-aligns the signed delta only, saves once on release and cancels on Escape. Right means later source content; left means earlier. The Media inspector Source in field and Earlier/Later 1f buttons share the same action, project/geometry/revision guards and Undo. No new keyboard binding or Alt behavior. Existing numeric Start/End edits and whole-clip moves retain their previous semantics.

**Selected-layer fixed-duration Move:** `media_move` / `text_move` require `clip_id` and explicit destination `start`. The original occurrence identity, complete length, source/picture clocks, picture speed, audio/fade envelope, framing/motion and text/template styling are retained. No ripple, sequence extension, truncation, extra occurrence or asset mutation. Motion/fades are safe because their complete local phase moves with the occurrence. Whole-clip bounds, ready media, valid text overlap and shared pending/identity/revision checks reject atomically; a no-op consumes no history or redo. Movement remains available at occurrence capacity because no new row is created.

Native inspector **Visual stacking** exposes `media_reorder` with `position: backward | forward | back | front` for imported video/image occurrences. The operation permutes only existing visual slots in `manual.media_clips`; audio-only rows retain their exact slots and every occurrence retains its ID, timing, source clocks, fades, motion and other fields. This global order includes non-overlapping occurrences and is not persistent track assignment. All existing timeline assets must be ready/known, and the full ordered media identity is pinned across pending saves; a conflict loads the latest state without replaying a relative reorder. Boundary no-ops retain redo. The selected ID and playhead survive the shared Undo-capable transaction. Preview and export use the same saved order. Custom text and captions remain a separate upper layer; preview custom text now stays above all 200 supported media occurrences, matching export. No text/source/audio stacking API or timeline tool is implied.

**Direct viewer frame editing:** imported video/image occurrences use `media_transform {clip_id,x,y,w,h}` for one atomic geometry-only change. All four normalized coordinates are required and rounded to the existing nine-decimal media domain; x/y are 0..1, w/h .01..1, and the box must fit the canvas. Unknown fields, unavailable/nonvisual targets and invalid media are rejected. Validation does not rewrite unrelated source clocks, sound, fades, motion, metadata or timing. Equal geometry retains redo. Existing A/B locks do not lock independent pictures.

The native **Position & size → Edit frame in viewer** mode requires the selected enabled ready picture to be active at the paused edit cursor. Eight handles resize the outer frame with independent axes; dragging its body moves it. Fit/Fill, pan/zoom and chroma remain inside that frame, and stacking is unchanged. Fractional percentage controls remain the numeric/keyboard alternative with explicit 1% scrub/arrow steps. Preview uses a separate transient override, never the pending numeric-save map. It does not write the project before release. Escape, selection/project/cursor/output/viewport changes, invalid context or a new pending edit cancel a gesture and restore the saved picture; each valid release dispatches once. Saved project/clip/asset/output identity and revision are rechecked before commit, without stale conflict retries. Undo/Redo/reopen preserve the result and same selected occurrence. This adds no global tool, new timeline gesture, source transform, text transform, rotation, perspective or automatic aspect lock.

**Non-destructive occurrence availability:** `media_set_enabled` / `text_set_enabled` accept the selected `clip_id` and a strict boolean `enabled`. Absent means enabled for existing projects; native disabling stores `false`, and re-enabling removes that optional field. The transaction changes only that occurrence's flag, keeps the same ID/playhead and saved content, uses revision checks without stale retries, and is one Undo step. Repeated valid saved-state requests are no-ops. Disabling unavailable imported media is allowed so it can be bypassed without deleting its metadata; re-enabling requires the normal ready-asset and clip validation. Disabled rows remain editable and are included in capacity, overlap, gap-occupation and mixed-edit safety rules; Split/Duplicate inherit the state.


Preview releases disabled media players and their sound/chroma resources, excludes them from audible groups, and filters disabled custom text. Export omits those media inputs, used-only chroma targets, custom text burn-in and custom-caption SRT lines; source A/B and automatic transcript captions retain their own settings. Retained data is not removed from the project, timeline or searchable Index. An edit with no A/B clips but retained disabled layers is not an empty editor: playback/export remain available and show lower content or black where no picture contributes. This is not a track mute, audio-only mute, source disable or AI-caption visibility feature.

Native inspector **Timeline placement** offers Move to playhead (output-frame-aligned destination) and +/-1f (relative to the existing fractional start, at output FPS). Existing body dragging uses the same canonical start/end preview and awaited commit, retaining magnets, Alt bypass and boundary clamp. Blocked previews restore saved geometry; Escape/pointer cancellation or changed pointer scale do not save. The same ID remains selected, playhead stays fixed, Undo/Redo/reopen preserve the result. Source A/B movement, automatic-caption timing, edge Trim, Slip and numeric Start/End remain their distinct operations. No new profile shortcut or timeline tool.

The four media/text Start/End fields now use valid fractional numeric input plus explicit 0.01-second scrub/ArrowUp/Down stepping. These opted-in controls preserve their fractional anchor; their native one-second fallback spinners are hidden. Other numeric controls, Source in and default numeric-scrub semantics are unchanged. This fixes a browser step-mismatch found after a real frame nudge without converting numeric timing edits into Move.

**Selected-layer Duplicate at playhead:** main Clip tools and the media/custom-text inspectors copy the actual selected occurrence, then select the new ID. `media_duplicate` and `text_duplicate` accept `clip_id` and destination `start`; their API default remains the original position when `start` is omitted. Native UI always sends the output-frame-aligned edit cursor, including Full source audition's mapped cursor. The complete occurrence length, source/picture clocks and speed, fades, motion phase, framing and text/template fields are retained. Original occurrences, assets, A/B footage and sequence duration stay fixed; there is no ripple, overwrite, truncation, extension or source-file copy. Source A/B locks do not lock independent layers.

Whole-copy bounds, ready assets, the 200-media / 2,000-text capacities and 16 simultaneous custom-text limit reject before history changes. Pending geometry/asset/project changes or revision conflicts cancel stale requests rather than replay them; readiness follows seek/playback and existing pending-save gates. One shared Undo removes the copy, Redo and reopen retain it. Automatic transcript captions and stale layer selections never fall through to source duplication. Without independent layer selection, existing A/B Duplicate remains unchanged. No new gesture or keyboard binding is added.

**Timeline Together Cut out:** crossing imported video, audio, still images and custom text retain their left/right pieces with exact source clocks and styling; wholly selected occurrences leave the timeline, later occurrences shift left. The first retained piece keeps its identity. Original files and media-pool assets are never deleted. Review **Cut out preview** in timeline navigation for the duration change and removed/trimmed/split/shifted counts. One Undo restores all layers; Redo and saved reopen preserve the result. The whole edit may be emptied and populated again.

Partial pan/zoom animation, a newly cut boundary inside an audio fade, a retained media/text piece under 0.08 seconds, capacity limits, affected source locks, timed audio plans, active caption alternatives or ambiguous/overlapping reviewed automatic captions block the complete operation. Ordinary automatic captions follow retained source words. A/B-only removal and selected-media/text Delete retain their independent behavior. This specific command does not change Source Review removal, edge trimming, source reorder/insert/overwrite semantics.

Together is the default. Switching the mode preserves your selection. Clicking a lane never silently changes the mode. Together sections are divided at every A/B clip boundary; a Blade split can align both sources at the same time.

Dragging or **Move to start** now uses ripple insertion: the origin closes, and destination footage shifts without being overwritten. Drops beyond the end append without adding black time. The destination is a final edit position, after closing the origin. Existing intentional gaps remain until explicitly closed. **Undo** restores the complete move. Legacy API insert and overwrite modes remain supported.

In **Select / Move**, select a clip, then drag a white edge to shorten it or reveal more original footage into a gap. Extension stops at the media boundary or the next clip: it does not stretch/freeze frames or overwrite neighbors. Together shortening removes time from both tracks and their layout; source-only shortening leaves the other source untouched. Crop settings remain attached to clips. Zoom in to access handles on tiny clips.

**Close gaps** appears when the selected scope has empty time. **Together** removes only intervals empty across A/B, added video/audio/images and custom text/captions. Later clips on all those layers move left by the same removed time, keeping their relative alignment, source offsets, fades and styling. A music bed, title or other clip spanning an interval keeps that interval occupied, even when muted. A/B-only closes gaps on that source without moving the other source or added layers; an edit that would strand another layer beyond the new end is rejected. A protected source that would move blocks the whole operation. One **Undo** restores all affected layers, and **Redo** reapplies them. Original recordings and transcripts remain untouched. Close gaps, imported-video Insert and timeline Together Cut out each explicitly handle supported added layers; source reordering and other source-only commands keep their separate behavior. Active saved caption alternatives, independently retimed transcript captions and caption edits with uncertain ownership or source spans that would merge block Together gap closure rather than silently reverting the reviewed captions. Ordinary source-linked wording corrections and custom text/caption layers are supported. No-op closures remain available.

## More editing tools

### Frame each cut separately

Select a clip (or a range), open **Layout → Clip framing**, and choose source A or B. Horizontal focus, vertical focus and zoom save only to that section on that source, with Undo. Without a selection, the controls target the clip at the playhead; the displayed time range identifies the scope. Full source mode disables per-cut framing.

Framing follows clips through moves, copies and splits and is applied in both preview and export. An explicit clip crop fills that source's panel, even if the global layout uses Fit. Other clips keep their existing framing. For a camera embedded in one recording, these controls move the screen within the bottom panel without changing the camera window; zoom is unavailable for that layout.

**More tools** opens the inspector, without displacing the timeline.

- **Range…** accepts exact edit times as seconds or mm:ss.mmm.
- **Original footage** opens a large source player and the complete original timeline. Green sections are in the current edit; red sections are removed. Click a section or drag any range, preview it, then **Restore to edit** or **Remove from edit**. Previous/Next removed and zoom help review long recordings. Source and edited playback stay separate.
- Restore inserts only missing portions of the selected recording, near the next source neighbor (or after the preceding one). Existing clips keep their relative order even if you rearranged the story. Together restores the original synchronized A/B mapping and layout; source-only restores just that track, filling a corresponding gap when possible. Remove affects all uses of the selected interval, including copies; Together closes the gap, source-only leaves it. Each action is one Undo step. Original media and transcripts are not rewritten.
- **Place selected footage...** carries the reviewed original range and chosen scope into the placement form. Choose Insert or Overwrite and review the destination before applying; opening or cancelling the form does not change the edit.
- **Duplicate clip** copies the selected section. In Together it includes both tracks and layouts.
- **Cut out** removes the interval between two clicks.
- **Keys / Shortcuts** selects a supported keyboard profile. These cover CUTROOM's available actions, not every command from another editor.
- **Reset to AI draft** resets the complete manual sequence after confirmation; it is undoable.

In the Together inspector, Start / End select exact times; use **Remove from video** for removal. **Move to start** uses Start as the final position and preserves the selected section's length. In A-only/B-only, **Apply trim** changes clip boundaries and Source in independently.

An empty timeline is valid and stays empty when reopened. Use Original footage to restore a selection, or Undo to continue. Export is unavailable until a source clip or imported media/custom-text occurrence exists on the edit.

### Three-point source placement

1. Optionally select a destination range on the edited timeline first.
2. Open **Original footage**, choose A or B, and drag the source section you want. Choose Together or This source only, then **Place selected footage...**. The source selection is retained instead of resetting to the first five seconds.
3. Choose **Insert (shift source tracks)** or **Overwrite (keep timing)**.
4. Use **At edit position** to place the Source In/Out range at the displayed edit time. Or choose **Selected edit range** to use its captured start and duration. In that mode, Source In remains editable and Source Out is calculated automatically. Switching back restores the manually entered Out and destination.
5. Review the operation and apply. A single Undo reverses it; Redo restores it.

**Insert** retains the existing source insertion behavior. Together shifts A/B and framing, inserts only the chosen source and leaves the other source empty during the new footage. Source-only inserts on that lane. Independent added video/audio, images and titles retain their existing times; this is not a general all-layer ripple command.

**Overwrite** replaces only the destination interval and never ripples or extends the edit. Together removes A/B footage in that interval and sets its layout to the chosen source. Source-only replaces that lane and leaves the other source and layout unchanged. Later clips, added media/audio and custom text stay at the same times, including layers overlapping the replacement. Existing audio routing is retained, so the selected audio source can be silent where Together removes it. Source-linked captions follow the resulting footage; existing corrections on surviving uses are preserved.

The selected edit range is captured when the placement form opens. Its duration determines how much footage is taken after Source In; this never loops, freezes or changes playback speed. Insufficient source footage, extension past the edit end, protected tracks, unsupported tiny surviving fragments and stale source/timeline changes are rejected. Select a shorter range or use Insert where appropriate. Source selections preserve fractional-frame precision in the numeric fields, but browser source preview is not a frame-accurate monitor.

This workflow is an original CUTROOM implementation informed by [Kdenlive's three-point editing documentation](https://docs.kdenlive.org/en/tips_and_tricks/useful_info/insert_overwrite_advanced_timeline_editing.html). No Kdenlive source code is included. It supports CUTROOM's existing A/B scope, not Kdenlive's unlimited track targeting, nested sequences or every editing mode.

## Layout, captions and playback

Select a section and choose a composition in **Layout**: the choice saves immediately. **Entire edit** clears the range so the next choice applies throughout. **Exact range…** exposes numeric scope controls. Source setup (roles, audio, framing and synchronization) remains a whole-edit setting.

When one source is missing, the other fills the frame. If both are missing, the frame is black. Audio follows the explicitly chosen audio source and is silent in its gaps, without silently switching recordings. Captions follow that source's clip mapping. Caption text corrections save separately from timing edits.

When a requested B/split layout has a gap covered by real A picture, Export automatically uses A for that interval. The export dialog and saved export review report the substitution and its duration. Existing B coverage still uses the requested layout. The saved edit and selected audio do not change, so selected B audio remains silent in its gaps. Uncovered A or missing source files still need attention; this fallback is not a guarantee that every project can render.

**Edited video** uses the sequence clock; **Full source** browses original footage without changing the edit. Arrow stepping uses output FPS in the edited sequence and source FPS in Full source. A camera embedded in one file uses crop/layout controls; it is not a recovered separate recording.

## Workspace

On larger screens, drag the video/timeline divider to resize either area; double-click resets it. The video-only **Full screen** includes both sources, captions and transport. Escape returns to editing. The fallback is a video-only overlay if native fullscreen is unavailable.

**How to edit** gives a short five-step guide. Advanced source behavior is collapsed under an optional explanation. AI draft settings are below output settings, so optional model setup does not obstruct everyday editing or export.

## Safety and current boundaries

- Manual sequence actions require the current project revision. A conflict loads the latest version and asks for a new selection rather than replaying a destructive action at stale coordinates.
- A/B are two source tracks, not unlimited layers or a per-clip audio mixer.
- New operations require at least one frame at the selected output FPS. Unsupported tiny leftover fragments are rejected atomically, never silently discarded.
- Sequence length can grow, but each clip must use footage that exists in its recording. Linked edits cannot repair incorrectly synchronized input files.
- Synthetic UI and real 30/60 FPS FFmpeg regressions cover linked edits, gaps, captions and audio. These do not certify transcription accuracy, real user satisfaction, or long/reordered 4K performance.
- Timeline editing, previews and exports remain local. CUTROOM remains free and open source. Optional cloud AI sends audio/transcript context to the provider selected by the user; its quotas and possible charges are separate. See [AI connection choices](AI_CONNECTIONS.md).

Tests: `node --test tests/frontend_*.test.cjs` and `.venv/Scripts/python.exe -m pytest -o addopts='' -q`.


## Saved AI proposal review and explicit application

A Director commit that preserves a manual sequence records a private origin tied to the saved draft/source metadata and generation request. Public availability is derived from that receipt, not a short-lived job list. Older AI drafts remain honestly labelled saved drafts; manual source-review edits are not reclassified as AI. Normal Undo default-field normalization does not invalidate an otherwise unchanged receipt.

The read-only `ai-draft-proposal` endpoint stages the existing `sequence_reset` on a detached copy under revision/job guards. Its current and prospective duration/source counts come from actual editor projections. It reports existing lock/caption/layer-bounds blockers, preserves imported media/text exactly or blocks, and never invents a layer-retiming policy. Source A passages can be auditioned at normal speed, explicitly not a B/composite/effects/mix preview or semantic-quality approval.

`apply_ai_draft` requires that exact review digest and displayed revision. The server rechecks the full project and local original/proxy identities, including retained chroma backgrounds, then delegates the same undoable reset. No conflict retry can silently apply a different proposal. Consumed origin is part of normal history: Apply/Redo hides it, Undo restores availability, and later manual edits do not resurrect it. Keep/Escape has no server mutation. Current settings/mixer/crop remain; this does not undo settings changed earlier by generation. Current-edit headers do not borrow an unapplied proposal's title/summary/engine. Export still uses the active timeline.

## Project save state and explicit draft protection

The existing header derives status from current project queues, media/text saves, caption/transcript drafts, Chroma candidates and camera saves. A settings PATCH acknowledgement cannot overwrite another editor's unsaved status. Persisted next-AI preferences remain distinct from unsaved data. Browser unload checks include pending and in-flight queues, including background-project queues; this is best-effort browser protection, not persisted draft recovery.

Chroma candidates are bound to their original normalized saved effect and foreground/background identities. Unrelated revisions retain them. A changed effect or media identity retains a visible conflict instead of rebasing or clearing the candidate; Apply/Reset remain blocked while that conflict exists; local Discard returns to the current saved state. Discard does not call the edit API, while Reset retains its prior undoable semantics. Chroma conflicts refresh the latest project once and never automatically replay the effect. A stale successful receipt cannot clear a candidate or claim Saved for a different current source/effect.

Navigation checks explicit caption/Chroma drafts before autosaves and pins the project/view through every awaited flush stage. A blocked Home/New/Open/new Export reveals the actual pending editor rather than opening another project or focusing hidden setup. Welcome now awaits the existing action Promise, retaining its repeated-click and failure guards. Failed media autosaves keep the prior rollback semantics and now force the saved value into focused inspector/mixer inputs without blurring; ordinary typing still stays untouched. No project schema, renderer, AI inference or export algorithm changed in this checkpoint.


## Editor AI request isolation

The existing brief/length/fallback/readiness/action and progress nodes are relocated while the workbench AI pane is active and restored synchronously when leaving. No duplicate settings or generation controller is introduced. The host pins project/view before save flush, checks explicit drafts again before dispatch, serializes request admission and sends the reviewed revision plus an explicit preserve-edit header for existing editor drafts. Provider/model readiness remains the actual existing pipeline, after deterministic request review.

Protected generation stores one versioned private candidate draft/analysis plus exact request provenance, not live render inputs. A newer result replaces the previous unapplied candidate; the request review states this. Review and guarded Apply are authoritative; an isolated candidate cannot become current via ordinary sequence reset. Apply retains current output controls, routing/crop/name and imported layer times and rejects unsupported caption/routing/bounds cases. Exact draft/analysis restoration is part of Apply's Undo/Redo boundary. Existing active sequences receive this isolation even from legacy generation; a non-sequence old draft uses it only for the explicit protected editor request. First-draft generation is unchanged.

A terminal editor refresh is in-place only when all current render inputs match its captured session. Otherwise normal authoritative hydration is used. Deterministic pipeline tests and encoded-output equivalence are distinct from real AI inference/quality evaluation.


## Scoped settings persistence

Every bound standard setting now supplies an explicit field patch. Rebuild reasons remain advisory scope labels, not an excuse to serialize the whole form. Request preferences map to their single fields in every workspace; output/caption/audio events identify their exact leaf. Goal/style/audio presets produce explicit canonical bundles, preserving fields they do not define. `audio_cleanup` alone receives a one-level merge in `ProjectStore.patch` under the existing project lock. Explicit null threshold retains its Auto meaning. Other nested settings/manual replacement semantics are unchanged. Frontend queued/coalesced patches and revision retries preserve their exact field intent.

Generic output changes no longer call the source crop-preview transaction. Layout refresh uses the existing non-staging composition sync. Caption scale uses a one-percent range step matching the validated persisted integer domain. AI request review also reads accepted saved settings after the flush, including legacy Setup; only missing keys fall back to controls. Direct-rebuild versus isolated-proposal policy is unchanged. Native export flushes pending saves, then passes no quality/FPS override: production rendering reads accepted project settings, not stale controls. This changes no render algorithm, AI model, timeline duration or rebuild policy.


## Temporary mixed-layer arrangement

`layers_move` accepts 2–200 unique existing imported-media/custom-text IDs and one finite delta with the displayed expected revision. It is a single transaction and history entry across `manual.media_clips` and `manual.text_clips`, not a loop of independent edits. Source A/B tracks, automatic captions, source files and sequence duration are unchanged. Disabled occurrences remain editable.

The complete translated arrangement is staged before validating bounds and the 16-concurrent-custom-text limit. No occurrence is individually clamped, shortened, retimed or reordered. All non-endpoint fields retain their raw saved values. Media endpoints use nine-decimal precision and text endpoints six, with the same half-up rounding in preview and commit. A validated zero/rounded-away move preserves revision, history and redo. Stale revisions are rejected without automatic delta replay.

Temporary selection is presentation state, cleared on project change, with no persistent grouping schema. Single-item trim/split/slip/duplicate commands are blocked while multiple clips are selected; removal uses the explicit atomic selection action below. Index checkboxes and the existing inspector placement controls complement Ctrl/Cmd-click and body drag; no new permanent timeline tool is introduced.

### Atomic non-ripple occurrence removal

`layers_remove` accepts only 2–200 distinct canonical `media_`/`text_` occurrence IDs plus `expected_revision`. Both collections are filtered in one locked transaction and one history entry. Every surviving raw row, order, source clock, effect, mixer, asset, original file and explicit sequence duration stays unchanged. This does not delete source files, remove primary A/B footage or retime automatic captions. Even removal of all independent layers keeps the saved duration and remains undoable.

The server requires a valid editor-sequence snapshot and structurally valid, unambiguous layer identities. Removal deliberately does not require ready assets or run move/content normalization: offline or disabled occurrences remain cleanable. The host uses identity-only selection admission, separate strict move readiness, gesture/unsaved-draft guards, preflush identity checks and one-shot revision admission. A stale remove refreshes the latest saved edit without replay; late/older results cannot overwrite another view or newer snapshot. Selection clears only on confirmed installed success, and Undo restores occurrences rather than the ephemeral selected set. The inspector, main Remove and eligible profile shortcut share this operation; source-range Cut out semantics remain separate.

The native Index still requires retained asset metadata and usable timing to display a media row. The backend accepts removal of canonical occurrences whose asset record is missing, but this does not add a general corrupted-project recovery UI.


## Contextual primary-source recovery

The original A/B SourceReview can dock its existing shell/player/canvas in Media as a nonmodal region. The modal fallback remains available to callers without a dock. No virtual asset, new source-binding schema or editing algorithm is introduced. Coverage still unions normal source_start plus occurrence duration, not picture-speed/video_source_start coverage. Restore/Remove retain their established A/B scope, audio routing and layer treatment. Exact Place closes without focus restoration and hands the actual source slot, scope and endpoints to the existing Insert/Overwrite form.

The dock pins project/view, source identity, reviewed revision and open generation. Accepted own recovery adopts only the currently installed matching result while retaining source selection/player/zoom; unrelated revisions require explicit refresh. Queued actions recheck admission after saves, use strict revision handling and never replay a conflict. Navigation invalidates the session; late results cannot revive it or steal newer focus. The exact-placement handoff also pins reviewed revision/view and declines stale placement or late selection/seek. Primary/imported source cards are mutually exclusive and local source shortcuts do not enter program/group editing handlers. Original audition stays at 1×; source and program transports pause each other.

This is a workflow/lifecycle change only. It does not unify source A/B recovery with imported mixed-layer insertion, retime existing overlays, change renderer behavior or claim new AI inference. Existing source locks, validation and explicit-draft protections remain authoritative.


## Timeline-first display workspace

Workspace proportions remain presentation state, never project state. The unsaved default uses roughly 48% of the measured split area (bounded to 300-480 px before viewport limits), with minimum timeline 184 px and a larger maximum retaining 220 px for the program dock and transport. Existing v4 normal-height preferences remain authoritative within bounds. Temporary desktop expansion uses the maximum without storing it; restore/exit/compact transitions recover the normal preference. An explicit completed divider resize adopts the chosen ordinary size; cancellation restores its prior preference and expansion state. No tab or clip selection automatically changes layout.

A synchronous optional host guard refuses explicit expansion/restoration/divider actions during coordinate-owning timeline/source/viewer/numeric gestures, pending selection/source navigation and pending geometry edits. Ordinary redraw callbacks do not cancel gestures. Actual video/canvas nodes, edit clock, zoom, selection and source bindings remain in place. This adds no save/API/AI operation, schema or rendering change.

Workspace expansion itself does not create tracks. Legacy projects retain automatically packed display rows until explicit conversion to the saved track model described below.


## Follow A/B moves

The optional track setting `follow_moves` is stored only when true. A Together ripple move relocates fully enclosed layer clips and shifts displaced clips with their footage. The destination is measured after lifting the range. Crossing boundaries and locked clips prevent the whole move. Single-source moves, Insert and Cut out retain their existing behavior. Save a copy before using 2.3 tracking or partial fades if you need to reopen the original in an older editor.

## Persisted independent-layer tracks, version 1

`manual.layer_tracks = {version: 1, tracks: [{id, kind, name}]}` adds real user-owned visual/audio/text identities; every imported-media/custom-text occurrence has `track_id`. Per-kind array order is bottom-to-top; empty tracks persist. Same-track interval overlap greater than 1e-8 is invalid, including disabled clips. The existing global 16-simultaneous-custom-text limit remains. A/B source tracks, layout intervals and automatic captions remain separate fixed systems, not virtual members of these tracks. B add/replacement/removal retains the independent-layer model with its existing clips; A replacement/removal retains the established full manual-timeline reset policy and removes its dependent model together with those clips. B still clears its existing draft/history as before. For a converted legacy draft without an explicit sequence, the old timeline is canonically materialized before any B source/file mutation; the resulting sequence/source mapping anchors retained layers during re-analysis. Draftless persistence requires that full sequence to validate and does not make the editor or export ready.

Conversion is an explicit one-Undo `layer_tracks_enable`, never an eager GET/load/settings migration. Current new projects also remain legacy until enabled. Deterministic order-constrained interval packing preserves every earlier overlapping visual/text pair's priority; audio packing does not alter role/mix. Original occurrence arrays and raw content stay intact. Undo records model presence, not only value, and returns to the exact legacy absence. Add, rename, within-kind reorder, remove-empty and one atomic `layer_move` are revision-qualified actions. A pure vertical assignment preserves fractional endpoints exactly even for disabled or failed known-kind assets. Moving time uses existing ready-media validation and endpoint precision. Group arrangement remains time-only.

Every affected operation validates the complete staged arrangement. New occurrences receive a compatible destination without moving old ones; split/ripple pieces inherit membership. Library/source placement defaults to Automatic; the explicit destination assembly contract below permits a chosen typed track without reallocating it. Explicit tracked vertical dragging never falls back to a horizontal save on a bad target. Whole-track ordering supersedes legacy per-occurrence Visual stacking. The manager exposes actual saved membership, including empty tracks; headers and Index use stable track identities.

Preview changes only imported visual z-order and custom-text paint order. Production inventory preserves original media input/audio summation order, while visual overlay execution and custom-text ASS read order follow tracks. Track render identity includes relevant ordering, not rename/empty-track metadata. A stale render is not registered if relevant order changes. Future/malformed models or orphan memberships fail closed at preview/edit/storage and before render-job admission, with an actionable `layer_tracks_incompatible` response; raw read remains available. Older binaries are not certified to support this schema and must not be used to edit converted projects.

Verified production migration and Undo preserve decoded pictures and audio with ducking disabled, including mixed A/B, independent picture/sound clocks, effects and captions. The existing enabled-ducking pipeline can differ slightly even when rendering identical inputs repeatedly; this milestone preserves its filter/input ordering and does not claim bit-identical ducked output. Track migration itself did not redefine the prior browser custom-text/automatic-caption z-order discrepancy; the later canonical subtitle-preview checkpoint below corrects that browser plane to match unchanged ASS Layer 0/1. No per-track mute/solo/lock/FX, group vertical mapping, cross-plane text/picture order, unlimited source tracks or full Resolve equivalence is claimed.


## Deliberate destination-track assembly

The existing `media_add`, `media_insert` and `media_append` accept optional `track_id`. Omission retains the exact automatic allocation policy. Presence, including an invalid null or empty value, requires a current compatible saved track and pins only the new placed occurrence. No implicit conversion, kind change, occupied-lane fallback or second move transaction occurs. The final staged arrangement is validated after Insert opens time and splits/shifts crossing layers; inherited pieces keep their membership and content clocks. Existing fade/motion/caption/lock limits still apply. Add is bounded by edit end; only video can Insert/Append time. Same-track overlap includes disabled clips.

The Media pool and imported Source monitor share a local Destination track chooser. Automatic remains default, selected names refresh without changing IDs, and a missing or incompatible choice remains visibly blocked until the user changes it. Choosing a destination is not a project save. It resets on project change; source marks, current selection, file identity and existing timeline are not rewritten. The Source monitor retains its player/range after accepted sequential placement. Primary A/B recovery and custom-text creation remain separate.

In converted projects, pool dragging requires an actual compatible saved visual/audio row. The ghost and feedback identify that destination. A/B/layout/automatic-caption/custom-text rows, blank/ruler space and incompatible or occupied targets reject the entire drop; there is no horizontal-only or Automatic fallback. Use the pool/source chooser for Automatic placement, including a project with no named tracks. Legacy unconverted pool dragging retains its previous behavior. Shift Insert still opens time across all supported tracks, not just the destination lane.

Explicit placement pins project/view, revision, source identity and destination through pending saves; stale admission refreshes without replay. One accepted transaction and one Undo cover creation, ripple and assignment. Preview/export read the saved destination using the existing track-order contract; audio summation/roles and all original files are unchanged. The later explicit retained-edit activation below handles compatible draftless timelines without changing placement semantics.


## Explicit retained-edit activation after source reset

`retained_edit` is a derived read-only status for draftless projects with saved edit evidence. It does not migrate a GET. Projects/Home summaries expose only cheap evidence and a supported explicit duration, not a readiness claim. Validation requires the existing version-1 sequence, finite duration, continuous camera plan, explicit A mapping and empty B mapping, valid independent-layer identities/content/membership, and contained existing originals for mapped A, retained media occurrences and enabled/used Chroma backgrounds selected by the renderer. Missing/unsupported data is blocked without substituting the full recording; an explicit zero-duration edit remains empty.

`POST /retained-edit/resume` accepts the displayed `expected_revision`, uses the normal project/import/job gate and a locked update, and publishes only a neutral draft scaffold. Full-A source passages remain in original-source time while output duration comes from the retained edit clock. Raw manual state, source mappings, track model, layer arrays, mixer/effects, settings, assets, analysis and remaining history are not normalized or rewritten. Activation adds no Undo entry and clears no history. Existing B reset is unchanged: lost B placement, analysis, automatic captions and AI audio/decision metadata are not recovered or invented. Render parity is with the neutral post-reset state, not the pre-reset film.

The host pins project/view, saved identity and revision through pending saves and one admission. Repeated requests, stale/malformed receipts and older same-project results cannot replace newer data. A conflict refreshes once without replay; an accepted late result may update the same project without reopening an abandoned pane or seeking. Old Manual initialization, retained manual mutations and AI generation/refine cannot bypass explicit activation; imports are refused until Resume. Name/settings saves remain available. Edited mode masks stale pixels and disables transport/edit/export until ready, while Full source excludes retained mappings and stays read-only. The first subsequent edit uses normal history and Undo.

Resume readiness does not certify every export setting, unused source dependency or later filesystem change. This is conservative recovery of a validated retained edit, not general damaged-project repair, restoration of missing files, a new AI run, or a replacement for backups. Old timelines without a valid explicit sequence require a compatible recovery path rather than guessed full-A initialization.


## Explicit primary-source insertion across all layers

`sequence_insert_all` is a distinct revision-qualified operation. Existing `sequence_insert`, `sequence_insert_linked` and `sequence_overwrite` retain their meanings. The existing Place form defaults to **Insert (sources only)**; **Insert (ripple all layers)** is an explicit Together-only choice. Source-only scope refuses rather than widening itself. Placement lies within the current edit, including the tail, and both source locks must be unlocked. The original source interval is at least one output frame; resulting duration cannot exceed 24 hours.

The new action opens time in both A/B planes and their framing, inserts only the chosen original source and leaves the other source plane empty there. It stages the existing mixed-layer splitter in the same transaction: supported crossing imported media/custom text split, later portions move, and existing track IDs, disabled state, raw content and independent picture/audio clocks are retained. No imported occurrence is created, so no extra media slot is reserved. All final collision/capacity/content checks and one Undo/Redo boundary remain authoritative. Global source audio routing, roles, effects and mix are not changed; selecting B picture does not select B sound. A gap in the currently routed source can be silent.

Middle insertion shares the imported Insert policy for timed audio plans, alternative/dormant/manual caption ownership and crossing motion/fades/minimum pieces. Unsupported content refuses atomically instead of approximating its phase. Tail insertion does not split or shift earlier layers. Automatic source-aligned captions use the resulting source mapping; this is not unrestricted caption retiming. A selected edit range supplies destination and inserted length, not replacement. Full-precision placement fields and project/view/revision/source/layer/field-intent pins prevent stale or changed forms from silently issuing a different operation. Conflicts refresh without replay, and accepted late results cannot restore an abandoned form. Original files stay unchanged.


## Independent-track editing protection

A saved track can be locked from its real timeline header or its existing Tracks manager row. Selection, Index navigation, source audition, playback and export remain available. Locks protect the saved occurrences (including disabled clips), membership and relative same-kind track ordering, not the final rendered appearance. Rename is still metadata-only; global mix, output and original A/B settings are not frozen. Source A/B retain their separate protection system.

Version 1 is unchanged on read. The first explicit true `layer_track_lock {track_id, locked}` upgrades the model to version 2, whose records require exact `id`, `kind`, `name` and boolean `locked` fields. False on version 1 is a no-op. Unlocking a version-2 project does not silently downgrade it. Old readers that only understand version 1 refuse version 2 rather than ignoring its protection. A normal new version-2 track starts unlocked. Render ordering, inventory and output fingerprints ignore protection-only metadata.

Lock/unlock is a persistent editor preference outside media Undo/Redo: it adds no history step and preserves Redo. Current protection is reapplied by ID when an old history state is restored; historical lock flags are not revived. Undo/Redo that would change protected contents, remove a locked track/model, or cross its prior relative ordering is refused without consuming history. Unlock first to undo such an operation. Once no locks remain, Undo of the original track conversion can still restore exact legacy absence.

Each staged edit and final store save checks protected members, order and referenced original/effect identity. Numeric edits, framing, Trim, Slip, Split, Move, Remove, group edits and any ripple that actually changes protected clips refuse atomically; safe edits elsewhere remain available. A locked empty track cannot be removed, and other tracks cannot cross it. Duplicate may read protected content, but new occurrences use an unlocked compatible destination. Explicit locked destinations refuse; automatic allocation skips them. Asset-keyed Chroma and regenerated stabilization originals used by locked occurrences are also protected, while ordinary proxy/status preparation is allowed. Source-file replacement/removal and rollback preflight these constraints before file moves. B resets retain the independent model/protection under the existing explicit reset policy.

The client rechecks canonical action readiness before preview and after awaited saves, then submits one strict-revision action. Lock changes refresh in place without restarting Program playback, changing the playhead or clearing selection. Protected local text buffers remain available for unlock/retry or local discard; their unsupported overrides do not paint over saved protected content. Shared Chroma candidates likewise remain local and recoverable. Locks are accidental-edit protection, not access control, immutable media storage, a guarantee that composited pixels never change, or a replacement for backups. Whole-project deletion remains its existing separate operation.

Unlocking an already protected track is a local-draft recovery action: it does not apply or discard pending text/media/Chroma changes. Real in-flight saves and gestures still block it. After unlocking, explicitly retry or discard the retained draft; creating a new lock still requires normal save readiness.


## Canonical subtitle preview without an output migration

Public project snapshots now include a derived `caption_preview` version-1 edited-clock scene. The automatic event planner is shared with ASS generation: canonical event text/highlight chunks, centisecond event bounds, order, output dimensions and font/anchor metrics come from the accepted saved project. The private ASS lines stay server-side. Existing ASS bytes, caption edits, project schema and `editor_captions` are unchanged; no GET migration, model call, job or extra save is introduced. Invalid ranges/models or missing active drafts expose an unavailable scene rather than a legacy approximation.

Each event retains its aligned `export_item_id`, but its selectable `item_id` is bound only through a unique positive provenance overlap with a raw editor item. Matching uses segment/source/speech fingerprint/origin, never wording or a first/best guess, and is indexed once per aligned item. Export-only or ambiguous events retain their picture with an explicit nonselectable reason. No editor caption is retimed or rewritten to make selection fit.

The existing Program caption node and same-class siblings render all active events. Selection affects only the editing outline. Project/revision checks, complete clear/Full-source release and scoped resize observation prevent stale captions or paused geometry from surviving a context change. Saved output/caption settings remain authoritative while a new settings request is pending. Browser collision avoidance is deterministic for the current active set, not dependent on playback history; explicit-position events are not auto-stacked.

Automatic captions occupy the plane above imported media and below custom text, matching ASS Layer 0/1 rather than the prior browser discrepancy. Custom text uses the existing ASS centisecond event bounds, while chapter opacity follows the edit clock and installed libass's fade-in-first rule for overlapping 250 ms fades. Paused seeks do not restart a wall-clock CSS animation. Saved endpoints and the renderer's existing short-cue behavior are preserved.

Output-relative metrics and semantic event/layer agreement do not claim browser/libass glyph, wrapping, box or collision pixel identity. Final encoded output remains the typography reference. This checkpoint is preview fidelity, not a new text/track schema, a transcription-quality claim, phase-preserving media editing or a change to export layering.

## Atomic selected-arrangement duplication

`layers_duplicate` accepts only `clip_ids` (2–200 unique imported/custom-text occurrence IDs), `start` and the existing revision field. The start anchors the earliest selected occurrence. One common translation uses established media/text precision; zero translation preserves raw endpoints. The action stages all detached copies, validates full capacities and text overlap, and either commits one history entry or publishes nothing. It never shortens members, ripples the edit, extends duration, changes a source file or migrates a legacy model.

Raw media/text append order is retained, including embedded-video audio enumeration. A detached track-allocation order follows the selected visual/text tracks' actual painter priority rather than selection-click or raw-array order. Automatic placement uses unlocked compatible lanes above pre-existing overlapping visual/text content; it may append empty destinations but never changes an existing occurrence or lock. Locked originals are readable for duplication. The existing renderer and all source/picture clocks, fades, motion and disabled/style fields are reused unchanged.

The locked server transaction returns a response-only `created:[{source_id,clip_id}]` mapping. It is not stored in the project. The client verifies every original, copy, mapping, destination and project/revision before installing the result; no asset/time/last-row heuristic chooses the new selection. Group admission pins membership, view, destination and saved content across flushes, including legacy projects; revision conflicts refresh without replay. Accepted late saves do not reopen panes, seek the clock or replace newer selection. Successful current copies select the mapped complete group. Undo/Redo use existing history; stale temporary selections reconcile normally rather than inventing a saved selection.

This is not persistent grouping, a cross-project clipboard, vertical group remapping, a track-format upgrade or a phase-editing rollout. The separate synthetic Pan/Zoom study remains deferred because fractional/translated sampling requires an explicit retained-content invariant before any schema change. Existing animated-cut and fade-interior safety refusals remain.


## Same-kind group track placement (2026-11-16)

A temporary selection of 2–200 imported visuals, imported audio clips, or custom text clips can move between existing compatible saved tracks as one atomic edit (`layers_relocate`). All members must have the same track kind. The clicked occurrence is the drag anchor, not a request to change the selection's primary member. The destination determines one signed offset in the saved same-kind track list, including empty tracks; every selected member retains its relative track spacing. No track is created, renamed, reordered or removed.

The planner stages all destinations simultaneously. Every selected source and destination must be unlocked, all members must fit the edit, disabled clips still occupy their tracks, and unselected destination collisions refuse the whole operation. Intermediate locked tracks do not block a jump because their membership/order is untouched. Legacy auto-packed and mixed-kind selections retain time-only group movement.

A pure vertical move retains exact raw fractional endpoints and all source/picture clocks, fades, motion, enabled/muted state and role. Combined time movement uses existing group-Move precision and limits; it is not a trim and does not reset a sampling window. Do not infer arbitrary translated decoded-frame invariance from saved-clock preservation. Unknown track models fail closed; no schema version is added.

The timeline draws destination-row ghosts over saved originals. For a row-changing drag, Program stays on the saved scene until drop; temporary time-only overrides are cleared. Escape/invalid targets save nothing. A native destination chooser in the existing selected-group panel provides keyboard/touch placement without changing time. The save pins revision/layout/member identities, verifies the returned raw changes, refreshes conflicts without replay or navigation, and is one Undo/Redo step.


## Named-track levels (2026-11-16)

Track levels are saved linear gain/mute factors for imported audio and embedded sound on visual tracks, before existing role processing. A track may contain several roles; this does not introduce a routed bus, track Solo, meters, automation or a change to original A/B sound. Track edit locks protect occurrences and placement, not track or role mixing. Per-clip effects, gain and fades remain protected.

The first nonneutral `layer_track_audio` change deliberately upgrades an existing v1/v2 track model to strict v3 in its ordinary Undo entry. Reads and neutral requests do not migrate. The model is `{version:3, protection_version:1|2, tracks:[...]}`; each row has a boolean `locked`; visual/audio rows have exact `audio:{gain_db,muted}` and text rows have no audio key. Gain is finite -60..12 dB. Unknown keys, missing fields, incompatible versions and invalid provenance refuse. `protection_version` preserves whether independent protection was ever adopted, so history restores the historical mixing schema without reviving historical lock flags or dropping protection acquired later. Old CUTROOM builds explicitly refuse this format.

The API accepts sparse gain and/or mute leaves plus exact track ID and expected revision. Untouched fractional values survive mute-only updates; no-op consumes no history/revision. Preview and render multiply the same factor before role gain, ducking, normalization and Master. Muting a track retains its picture; wholly muted voice tracks do not provide a ducking key. Existing role Solo is still preview-only. Legacy unity render graph and identity are unchanged. Nonneutral sound participates in render identity only for canonical audible occurrences, not names or empty lanes.

Automatic media placement selects an unlocked compatible neutral lane or creates one. Explicit named placement or relocation adopts the destination levels. Duplicate selects a matching-effective-level lane or creates one, preserving the copied arrangement's sound without altering source lanes. Split/ripple retain membership. Save a copy, B reset and explicit retained-edit Resume preserve v3; existing A-reset clearing semantics are unchanged.

The existing Audio pane has one compact named-track strip. Range audition is transient until release, which queues one sparse save; Escape/cancel writes nothing. Numeric input retains exact values and unfinished/invalid text until correction or Escape. Unresolved input blocks structural actions, project navigation and Save a copy rather than silently excluding it. Project/view/model ownership prevents copied same-ID tracks from receiving stale events. Strict conflicts refresh in place with no automatic replay, seek or pane resurrection. No additional whole-model validation/serialization or whole-level-map copy is introduced on each playback frame.

Browser Web Audio is the live preview path. Existing fallback volume limits, loudness-window approximation, ducking dynamics and Master limiter remain their previous behavior; do not claim arbitrary bit-identical browser/FFmpeg mastering. Encoded output remains the reference. This v3 is only named-track gain/mute, not the deferred motion-phase or adjacent-cut experiments.
