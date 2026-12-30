# Beta status and limitations

## 2.3 Beta | December 2026

**Moving between versions.** Make a project copy before using Follow A/B moves or cutting through an audio fade. Earlier releases may reject the new track settings and partial fades. Group and insert operations can still require a cut outside a fade.

**Check the ends.** For one recording with local transcription, use **Find spoken clips** to compare excerpts. Read the first and last lines and listen at both ends before applying a clip. A shorter clip may be marked **Below target**. Automatic punctuation, interruptions and changes of subject can still hide a missing word.

**Shorts from one recording.** When Story AI cannot verify a full edit, an eligible project can show up to three original sections for review. Listen for missing context and check names, especially when speakers switch between Hebrew and English. No suggestion guarantees a complete story.

**Manual captions.** Press **Shift+C** to write a caption without speech recognition. Insert the line before saving an SRT. The file contains text and timing for enabled manual and imported captions only. Review line breaks and timing in your target player. [Caption guide](USER_GUIDE_EN.md#write-captions-without-ai).

**Timeline navigation.** Focus and Back affect the visible window only. Fit or a new zoom level replaces the saved view. The rail includes space for extending the sequence. Time jumps use the output frame rate and stay within the actual edit. [Timeline guide](USER_GUIDE_EN.md#navigate-the-timeline-in-18-beta).

**Per-shot effects.** Color and motion apply to editable A/B clips before layout crops. Check embedded camera framing and compare a short export against the monitor. CSS color previews approximate FFmpeg. A stabilized copy is a separate, normal-speed asset that uses extra space. Check its framing, especially around abrupt cuts. [Shot guide](USER_GUIDE_EN.md#adjust-one-shot-in-17-beta).

**Playback and sync.** The preview reduces unnecessary seeks across continuous cuts and the timeline does less repeated work. Two cameras may still drift in a busy browser. If playback stutters, try **Proxy**, then check the final export around cuts. Recordings that started at different times still need alignment.

**Draft review.** A saved draft can be auditioned as original A passages. Difference lists compare coverage in source order. They do not reconstruct the finished mix, retimed footage or camera switches. Very short passages may be imprecise in the browser. Local transcription can still split words if there is no usable pause. Existing transcripts are preserved.

This beta is for editors who can keep a separate backup and review their export. Download the [current public build](https://cutroom-studio.expo.app/) for Windows or Mac. Check the [release notes](https://github.com/VanoPeradze/cutroom/releases) for the exact source and tests. Linux remains a development path.

- Open **Projects** and save a version before trying a new direction. History uses the original recordings and lives inside the project. Keep an independent backup. Restore requires the original media to be available and unchanged.
- **Audio** controls level and fades per cut. You can detach sound from imported video. A and B keep their source controls. Listen to the final mix on headphones and speakers.
- The export check finds uncovered timeline ranges. A black video or silent audio file still covers its track.
- Speech timing can improve cuts. Review spoken words, names, humor and context, especially when a speaker changes languages. [Compare drafts locally](EDIT_EVALUATION.md) or [try a manual edit](USER_GUIDE_EN.md).
- [The road to 2.0](EDITOR_ROADMAP.md) includes long-session performance, clean installations and real project reviews. The sections below record older builds and their specific limitations.

## Earlier release notes

## Source candidate: whole-utterance context and extractive rough cuts - 2026-10-17

- Story selections retain the full original ASR utterances of their selected source units, including negations and qualifications. Displayed summaries quote those utterances verbatim. Source retention does not establish that the model understood their meaning or chose a coherent story.
- Precision selection requires explicit source quotations for every planned role and required context chapter. Missing roles, unknown quotations and duplicate response keys fail without heuristic role recovery. A model may explicitly refuse a complete selection; that refusal stops before critic review or any rough-cut fallback. Valid source attribution stays provisional until the later semantic review.
- **For Shorts, allow an extractive rough cut if Story AI cannot verify a story** is an optional Director setting, off by default. After an eligible failed story review, this path can retain the same selected source utterances in chronology, with only verified internal speech-free pauses shortened. It does not add excluded/optional footage, repeat footage or pad silence to fill a target. A selection that cannot meet the duration safely is refused with a source-specific duration explanation.
- The result is labelled **EXTRACTIVE ROUGH CUT**, requires review, and retains the failed generative review. Custom story instructions and cross-gap references remain unverified. Unclear transcription, interrupted sentences and speaker identity still need listening and manual review before a polished export. This is a separate rough-cut path, not successful generative story acceptance.
- These source changes require their own final-source, exact-package and platform validation. Historical counts below describe their stated revisions; check the downloaded manifest and release evidence for the actual build.

## 1.2 Beta - 2026-10-15

- New in this version: caption items you can select, move, trim, hide and correct on the timeline; a mixer with typed values, preview loudness normalization and an export limiter at about −1 dBTP; length top-up and per-step length notes for Shorts; gameplay moments with **Uncertain** and **Not live gameplay**; text templates; and a local check of each export. Details: [changelog](../CHANGELOG.md) and the stage reports in `docs/plans/STAGE1` to `STAGE5`.
- Local checks on Windows 10: the full Python suite (2,162 tests) and 617 frontend tests passed. Browser checks used an isolated synthetic project. The talk and gameplay AI changes were measured on private recordings that stayed on the test computer; no transcript text, frames or descriptions from them are in this repository.
- Not verified for this version: macOS on real hardware (the macOS CI jobs run before publication), CPU-only and 16 GB computers, variable-frame-rate sources, a full-screen facecam read as gameplay, and whether talk Shorts read as a coherent story. A person has not listened to the mixer changes or reviewed the length top-up for editorial quality.

## Continuity review quality pass - 2026-10-01

Missing or contradictory AI continuity responses require review. Requested repairs are distinguished from changes that survive the final story selection; ignored or restored actions remain visible as unresolved. An explicit AI rebuild refreshes older reviews without repeating cached transcription or forcing model setup when opening a project. These are verified pipeline safeguards, not a claim that every preset produces a coherent finished story.

## Chroma Key and AI draft controls - 2026-10-01

- [Green screen / Chroma key](CHROMA_KEY.md) supports A/B and ready Media videos with independent saved settings. Media videos can reveal earlier layers and the moving main edit through the removed color. Color/image replacement remains available. Edited playback previews the saved key; an exact native-size FFmpeg frame refreshes after Apply. Original footage mode stays unkeyed. Browser edges can differ from the exact frame/export. Apply/Reset support Undo/Redo; missing media/filters are reported. Direct transparent A/B compositing and alpha-channel MP4 output are not supported. High tolerance warns when it can erase the foreground; older saved settings are preserved.
- AI results keep an existing manual timeline until **Apply new AI draft** is confirmed; Undo restores it. Single-moment styles use their duration budget, while Clean VOD retains natural cleanup. Requested/selected Story models and an installed fallback are reported explicitly; missing models are not downloaded automatically.
- These source changes require current-source and exact-package release checks. See the release manifest for the public build. No new representative Hebrew/English accuracy, semantic edit-quality or real-footage performance result is claimed here; native/manual platform limits below still apply.

## Editor reliability, mixer and stabilization - 2026-09-30

- The candidate passed **1,816 Python regressions** (3 skipped on Windows) and **538 frontend checks**. Python includes frontend wrappers, so these totals overlap. These local results used baseline `8a8c7e6957f02536e44701b27aee78a798c0fab5` plus the editor changes; the earlier commit does not already contain them.
- Fixed sub-frame A/B availability boundaries rejecting edits during sequence materialization. Actual FFmpeg renders at 30/60 FPS verified the boundary behavior; explicit cuts, source endpoints, gaps and timing remain deliberate.
- Manual projects and Original footage now use prepared waveforms for the correct A/B source without Director/AI analysis. Decoded audio padding no longer creates bins beyond source duration. FFmpeg/FFprobe text output is decoded as UTF-8 for Unicode media names.
- The compact mixer shows measured browser sample peaks/dBFS. Pause/seek clear stale levels, Original follows the selected A/B audio, volume/mute persist, and Solo stays preview-only. These are preview meters, not calibrated loudness certification; export normalization can change final loudness.
- **Media > Stabilize footage** creates a separate local MP4 asset with optional FFmpeg vidstab filters. It offers progress, cancellation, retry, download and reuse as added footage while preserving originals and the edit. It may zoom/crop edges and cannot repair every kind of shake, blur or rolling shutter. No AI, model download or upload is involved. See [stabilization details](STABILIZATION.md).
- Local Chrome/Windows checks exercised waveforms, A/B review, zoom/scroll, live mixer levels and stabilization controls. Synthetic footage verified stabilization output/timing and unchanged originals. These are not clean-machine setup, representative real-footage quality or long-session benchmarks.
- Earlier Mac automation passed for earlier release payloads. This editor revision requires current-source macOS 15 Apple Silicon/Intel checks before publication; [GitHub Actions](https://github.com/VanoPeradze/cutroom/actions/workflows/macos.yml) records the tested commit. Finder/Gatekeeper, Safari, real Ollama/cloud integrations and native Linux end-to-end testing remain unverified here.
- The label stays **1.1 Beta** with a new manifest build ID/checksums. Download the new revision, extract it separately and back up projects before migration. Source/test success alone does not establish publication of the ZIP or website.

## Project management and custom text — 2026-09-28

- All 1,539 Python regressions and 516 frontend checks passed. Python includes frontend wrappers, so these totals overlap. Coverage includes project focus and revision conflicts, confirmed deletion, original-file preservation, subtitle parsing, text autosave, timeline bounds and export behavior. Tests used synthetic projects; no paid AI calls or user recordings were used.
- An isolated browser project verified rename/search/delete cancellation, bilingual SRT import and replacement, immediate text edits, independent text dragging, Undo, reload persistence, source/edit preview switching and Space playback. Welcome, project dialogs and captions were checked at 390 pixels without page-level horizontal overflow. Stale layer selection is cleared so a second Delete cannot target a previously selected footage range.
- The lobby and Projects expose Open editor, Rename and confirmed permanent Delete; Projects also searches and sorts names. Deleting refuses active work without cancelling it. The confirmation explains which imported copies, project files and CUTROOM exports are removed, and that original files outside CUTROOM remain untouched.
- Custom titles/captions preview immediately, save after typing pauses and have editable timeline layers. UTF-8 SRT/VTT import is limited to 1 MiB and 2,000 cues; project text is limited to 2,000 items, 1,000 characters each and 16 simultaneous items. Imports keep text/timing, using CUTROOM's style presets instead of file-specific formatting.
- Custom text uses edited-video time and always burns into the MP4, independently of AI subtitle burning. Optional SRT combines AI and custom captions, excluding titles. Text does not automatically ripple with A/B; shortening that would leave a layer past the new end is rejected. Same-position text can overlap, and three positions/style presets do not provide a full motion-graphics or professional NLE toolset.
- App and website surfaces and controls are softer, with decorative diagonal arrows removed. This source validation does not certify a clean-PC installation, long-project performance or AI quality. The website release manifest identifies the actual downloadable build; source changes alone do not establish that its archive or deployment has been updated.

## Editor precision and track protection — 2026-09-28

- All 1,492 Python regressions and 481 frontend checks passed. Python coverage includes frontend wrappers, so these totals are not independent scenarios. This includes 43 new backend protection checks. Repository link and diff-whitespace checks passed.
- An isolated synthetic two-source browser project verified Snap-on extension into a gap, the bounded saved edge, Undo/Redo and reselection with the restored duration, Space play/pause, and Original footage review. Toolbar layouts at 390 and 768 pixels had no page-level horizontal overflow. No real AI calls, model downloads or user footage were used.
- Snap is optional and starts off. It aligns trims/ranges and source reorder starts; added-media moves can align either edge. Added media remains on its independent clock during A/B reordering. Frame readouts use integer output FPS, not source/drop-frame timecode or a guarantee of frame-exact browser decoding.
- A/B edit locks persist when reopening and stay outside Undo/Redo. Browser checks verified protected pointer/keyboard edits, editing and undoing on the other source, toggling protection without stopping playback, and read-only Original footage on a locked scope. No browser warnings/errors were observed; the new protection controls introduced no page-level horizontal overflow at 390 pixels.
- Synthetic FFmpeg smoke exports passed at 60 FPS in 16:9 and 9:16. Locks leave the rendering graph and render-input fingerprint unchanged. This is not a long-4K benchmark or a clean-machine installation test.
- Website checks passed (24; two file-symlink cases skipped on Windows). The public editor image is an actual capture of the current synthetic project, not a mockup.
- This increment is prepared for the source ZIP and matching website download. The website release manifest identifies the exact downloadable archive; [the editor roadmap](EDITOR_ROADMAP.md) describes remaining gaps and subsequent verification gates. Packaging or deployment failure must be reported, not treated as a release.

## Media, mixing and quality update — 2026-09-23

- All 1,410 Python regressions and 420 frontend checks passed in this update. Synthetic FFmpeg checks cover added video/images/audio, fades, mixer buses, picture-only speed, cancellation and QHD/4K output dimensions. AI/provider responses were mocked; no billable requests or model downloads were used.
- An isolated browser project verified image/audio import, visible media lanes, waveforms, autosaved volume and fades, continuous mixer playback and scrollable timeline bounds. Failed/cancelled imports expose Retry; imports release editing controls when finished.
- Added media currently fits inside the existing edit. Main-timeline changes and AI rebuilds that would strand those clips are rejected without deleting them. Picture speed keeps duration and original speech timing, so it can lose lip sync or hold the final picture. Solo is preview-only; export normalization/limiting may change final loudness.
- Local bilingual recovery is bounded and flags low-confidence lines for human review. These tests do not demonstrate a measured improvement on real Hebrew/English recordings. Clean-PC setup, long 4K sessions and multilingual accuracy still need real-user validation.
- The public archive is named `CUTROOM-1.1-Beta.zip`; its internal manifest retains a unique build ID and checksums. Models, runtimes and private projects remain excluded.

## Keyboard preset update — 2026-09-20

- All 1,260 Python regressions and 378 frontend checks passed, including new tests for profile focus, per-binding help, snapping, Premiere Extract and reviewing original footage without a selection.
- Browser checks used disposable synthetic footage: selecting Premiere immediately enabled C/S, Pro Tools F7/F8 selected the range/move tools, and closing shortcut help returned focus to the timeline. Shift+R opened Original footage without an edited-timeline selection. No browser console errors were observed.
- These are supported keyboard subsets, not complete emulations of other editors. The help distinguishes adaptations and unassigned actions. No real media, AI inference or clean-PC installation was tested in this pass.

## Simplified Windows download — 2026-09-20

- The ZIP now opens to only `START CUTROOM.bat`, `START HERE.html`, and `App/`. Complete source, guides, tests and license files remain in App; the existing editor and installer are unchanged.
- All 1,260 Python regressions and 10 website tests passed. Windows launcher tests used harmless stubs to check normal/error exit codes, a folder name containing spaces and special characters, and clear help when App is missing. Offline guide links and legacy ZIP verification are covered.
- This layout change does not reorganize an existing installation or migrate its projects. New first-run installation still requires separate clean-PC testing.

## Initial 1.1 Beta validation — 2026-09-20

- 1,238 Python regression tests, 369 frontend tests and 9 website tests passed. The final cloud-transport cleanup also passed 121 focused cloud, cache and publishing checks.
- Real synthetic FFmpeg exports passed for horizontal and vertical output, 60 FPS, two separate sources, and a single recording with an embedded camera. Pixel checks confirmed camera above gameplay in the embedded layout.
- Browser checks covered the updated AI choices, custom endpoint/model fields, destination consent text and a narrow viewport without horizontal overflow. Repository and Windows installer static checks passed.
- Cloud tests use simulated responses and sockets. No real provider key, billable inference or user recording was used; this does not certify every compatible provider or AI editing quality.
- This is still not a clean-PC installation test. The fresh downloadable source ZIP excludes personal data, API keys, installed runtimes and model weights.

## Historical validation record — 2026-09-12

The results below describe that packaging pass, not a continuously updated test counter or certification of the latest source. The website identifies its specific downloadable build; source changes may be newer than that archive.

- All 1,087 Python regression tests and all 324 frontend regression tests passed in this packaging pass, including 16 package/document checks.
- Windows installer scripts passed static verification: files, syntax and bootstrap guards. This is not a fresh-PC installation test.
- Recent isolated browser checks covered linked/independent editing, original-footage restore, gap closing, edge trims, clip moves, saved state and playhead-centered zoom.
- Synthetic FFmpeg tests cover actual rendering, output shape, captions and 30/60 FPS sequence behavior. They do not benchmark real speech/story quality.
- Packaging uses an allowlist and fresh defaults, excluding personal projects, recordings, logs, runtimes and weights. TEST_BUILD.json lists per-file SHA-256 hashes.
- The extracted source package passed isolated HTTP startup, a horizontal YouTube cleanup/export, a vertical embedded-camera export with pixel checks, 70 targeted Python checks and all 324 frontend tests. These reused this PC's existing Python dependencies and FFmpeg; they are not proof of clean-machine setup.

## Still unverified

- Clean Windows first installation without the developer's environment, including external installers/download services.
- Real Finder/Gatekeeper launch, Safari behavior and real Mac Ollama/cloud integrations. Current-source Apple Silicon/Intel automation is a separate publication gate; prior passing runs cover their recorded earlier payloads.
- Native Linux installation/edit/export and stabilization on actual distributions; Linux remains a source development path.
- Stabilization on representative footage, Mac/Linux FFmpeg builds and nonlocal filesystem configurations. Runtime filter detection establishes availability, not output quality.
- Transcription and editorial quality across languages, accents, noise and overlapping speech. No multilingual WER/CER acceptance benchmark is complete.
- Quality on representative editor-owned gameplay, explanations and long-form footage; no blind professional-editor comparison.
- Long/reordered 4K sessions, low-memory machines, non-NVIDIA performance and broad codec/hardware coverage.
- Usability and real time saved for new users.

## Boundaries

Default YouTube cleanup is chronological, not a full narrative rewrite. Styles are pacing/selection presets, not creator replicas or reliable visual gameplay-event detectors. Camera proposals need confirmation. There are two main sources plus bounded media/text layers, not unlimited NLE tracks. Those added layers do not automatically ripple with source edits. Source-only edits may intentionally leave gaps or change synchronization. Lower-rate footage exported at 60 FPS repeats frames.

Keep backups and use copies, not urgent client deliveries. Review the exported file. Do not expose the server publicly. This is not a frozen offline executable: allowed dependency versions can change between installations.

Start with a few editors across different PCs, including CPU-only and NVIDIA systems. Separate installation problems from editing and AI-quality feedback. Use the [feedback form](BETA_FEEDBACK.md), measure correction time and fix repeatable blockers before expanding.

Older validation notes describe historical checks, not certification of this build. This document and the current package manifest are the beta entry points.
