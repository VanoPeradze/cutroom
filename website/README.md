# CUTROOM website

The public introduction and beta-download website lives at **https://cutroom-studio.expo.app/**.
For Hebrew, use **https://cutroom-studio.expo.app/?lang=he**.

This folder is the maintained website source inside the public [CUTROOM repository](https://github.com/VanoPeradze/cutroom).
It does not run the editor, receive footage, process video, or handle user API keys.
The previous separate website checkout is not needed for future updates.

## Interactive preview

The Edit and Clips links switch between two real December 12 screenshots. Each still opens its PNG with JavaScript off. The sound demo builds three short musical parts in the browser. Its waveforms come from the same samples you hear. Playback starts on request and stops when the demo leaves the screen. The demo uses no microphone, user media or external audio files.

The ZIP sizes describe the compressed downloads. First setup can install additional components. Local AI models are separate downloads.

## 2.3 Beta · Independent tracks

In Media, open Tracks and turn on Follow A/B moves for titles or video. Drag in Together mode to move those clips with the footage. Leave music off the list to keep it in place. Splitting a single imported clip now preserves its audio fade.

## 2.2 Beta · Check both ends of a clip

Read the opening and closing lines before you use a clip. Choose Jump to start or Last 4 seconds, then play the recording to hear the cut. A complete answer can run shorter than your target. Check the wording when speakers interrupt each other or switch languages.

## 2.1 Beta · Find spoken clips

Start a Short with one recording and local transcription. Choose Smart or a talking or interview style. Leave the brief and source context blank, then select Find spoken clips. Preview up to three excerpts at their original timestamps. Your timeline changes only when you accept one. Check names and listen for missing context. Lite mode skips optional local model ranking.

## 2.0 Beta

The [caption review tour](https://cutroom-studio.expo.app/#manual-captions) shows the editor with synthetic footage. Search jumps between custom text clips. The review filter leaves the edit and both subtitle downloads unchanged.

## 1.9 Beta

The [manual captions tour](https://cutroom-studio.expo.app/#manual-captions) shows a synthetic two-camera edit in the packaged editor. Open the screenshot for a full-size view. The tour explains keyboard entry, selected ranges, and which captions go into a separate SRT file. Both languages remain readable without a network call to an AI service.

## 1.8 Beta

The [timeline tour](https://cutroom-studio.expo.app/#flow) shows a synthetic two-camera edit from the 1.8 editor. The full-resolution screenshot opens with a click or Enter. Escape returns to the same image. With JavaScript disabled, the link opens the PNG directly. The shortcuts apply in the desktop editor.

## 1.7 Beta

The [before and after example](https://cutroom-studio.expo.app/#picture) shows the same frame in the editor with and without the effects on clip A2. The top camera keeps its color. Use the two radio buttons to compare, even with JavaScript disabled. The three images come from an isolated demo project in the packaged app.

## 1.6 Beta

The [cut example](https://cutroom-studio.expo.app/#sync) pairs the monitor and timeline at frames 134 and 135 of a 30 fps two-source test edit. The four `sync16-*.png` images are direct captures of the 1.6 editor with synthetic footage. They show the camera change. Use the downloadable editor to check playback and sound on your own material. The comparison uses native radio controls and works without JavaScript.

## 1.5 Beta

The **Compare drafts** walkthrough uses three unedited captures from the packaged editor. In the same twelve seconds of synthetic footage the current A track is missing 2–4.5 seconds. The proposed draft uses 0–3 and 8–11. The comparison shows 4.5 seconds left out and 1 second added. Visitors switch lists without uploading a recording, granting audio access or requesting an AI run.

The **Sound at playhead** screenshot shows a synthetic two-camera edit with independent levels and fades. Visitors can try three live faders, mute one part and restore the mix in the interactive preview. The larger editor and gallery images keep their original capture dates.

The website links to three assets for this build. The Windows ZIP contains the Windows editor, the combined ZIP has separate `windows` and `mac` folders, and the source ZIP is for development. The Mac button and the combined download use the same archive.

## Night Drive: the interactive opening

The homepage now opens with an original three-shot illustration sequence. Play it once, seek with the native slider, jump between shots, or compare two differently timed orders. The poster is labeled as a website study, not footage or UI from the downloadable editor. The real, dated editor captures and exact beta downloads are still linked separately. English and Hebrew share the same study without losing the current edit or position on language change.

The study is local HTML, CSS, SVG and JavaScript: no uploads, audio, remote dependencies, external fonts, or tracking. The poster and actual downloads work without JavaScript. The site-wide motion preference stops the ambient field and illustration pans; explicit playback can still step through static shots.

Local verification: run `npm run prepare:download`, `npm test` and `npm run check` from this directory. The test command prepares the canonical website assets before checking the gallery. No deploy command is needed for review.

## Previous screening-room website redesign

A substantial visual redesign replaces the previous white/mint composition with graphite, violet and cyan with cool lavender-paper sections, an original lightweight animated film-frame field, immediate platform downloads, a real workspace tour and bilingual installation guidance. No tracking or external runtime was added. Motion can be paused from the opening, mobile menu or footer and respects the device's reduced-motion setting. See [DESIGN.md](DESIGN.md) for rationale and [WEBSITE-REDESIGN-VALIDATION.md](WEBSITE-REDESIGN-VALIDATION.md) for verified checks and remaining limits.

That earlier redesign kept the then-current pins: `v1.3-beta-20261111-hebrew1`, source `ba67003726e80e0d394b1927b6b710f191a60157`. The 3 current and 48 historical archives remain pinned to their existing exact bytes. Historical app screenshots stay visibly dated; they are not presented as captures of this release.

## Previous 1.3 beta - 11 November 2026 gray update (history)

The gray and Hebrew update uses product source `4fc52aef210cca74722b356c852a1cc5a24ad371` and release tag `v1.3-beta-20261111-gray1`. The exact Windows, combined Mac/Windows and source ZIPs are pinned in `release.json`. Release qualification and publication status must be checked there; the review run is [42965402773](https://github.com/VanoPeradze/cutroom/actions/runs/42965402773).

Light mode now uses neutral gray workspace surfaces without changing media-preview colors or dark mode. Automatic Hebrew refinement uses an already-cached local model only, keeps the original transcript when the candidate is weak, and does not download a new model. Mixed Hebrew-English caption rendering is corrected. Real-speech transcription accuracy has not been measured.

Limited headless-browser checks used an isolated synthetic clip: Home, all six editor tabs, export dialog reopening and Escape, dark/light switching and light-theme persistence, plus compact Home. Targeted Home/editor/captions/export screenshots were visually reviewed. This is not physical-device or human-listening acceptance. The website gallery keeps its explicitly archived originals, not these test captures.

The previous 8 November 1.3 release and latest 1.2 release are retained. All 45 historical download archives remain checksum-pinned; no old archive is deleted by this website update. Clean-OS Windows installation, the packaged batch launcher, physical Mac UI/Finder/Gatekeeper/Safari and representative speech/model acceptance remain unverified.

## Previous 1.3 beta - 6 November 2026 (history)

Product source is `34113eb3ce3d30c4b66976c6ee9c51c9a1ac85c3`; the public release is [v1.3-beta-20261106-stability1](https://github.com/VanoPeradze/cutroom/releases/tag/v1.3-beta-20261106-stability1). Windows setup no longer waits for an automatic Ollama installation; optional local AI can be configured after opening the editor. The Mac download uses the `mac/` folder in the exact combined archive.

Unavailable FFprobe now produces a repair-and-retry message instead of a misleading missing-project error. Failed replacements preserve saved source media and edits. The source-bound packages include the reviewed showcase artwork; no new editor design or Desktop rewrite is included.

The exact Windows and combined archives passed automated checks on configured hosted Windows, Apple Silicon and Intel runners. Clean Windows installation, the packaged batch launcher, physical-device UI, Mac Finder/Gatekeeper, human listening, model inference and transcription acceptance remain unverified.

## Previous 1.3 beta - 3 November 2026 (history)

Product source is `3caa23d2119e3963c044fc3281615227b2bea8e0` and the release tag is `v1.3-beta-20261103-ui2`. The exact Windows and combined archives passed automated candidate checks in [run 41710068813](https://github.com/VanoPeradze/cutroom/actions/runs/41710068813). The combined archive supplies the `mac/` folder; there is no separate Mac rebuild.

Windows setup and synthetic exports were tested on a configured hosted runner. Clean-OS and packaged batch-launcher testing, physical devices, human listening, Finder/Gatekeeper and model/transcription acceptance remain pending.

## Previous 1.3 beta - 2 November 2026 (history)

Product source is `538eef2adc6cad2ca60b20679fbf027dea142826` and the release tag is `v1.3-beta-20261102-ui1`. The exact Windows and combined archives were tested in [run 41441683099](https://github.com/VanoPeradze/cutroom/actions/runs/41441683099). The combined archive supplies the `mac/` folder; there is no separate Mac rebuild. The source, Windows and combined ZIP hashes are preserved in `retained-downloads.json`.

Windows direct setup and synthetic portrait export were tested on a configured hosted runner, but clean-OS installation and the batch launcher remain untested. Physical-device, human listening, Gatekeeper and model/transcription acceptance remain untested.

## Previous 1.3 beta - 25 October 2026 (history)

The exact product source is `bd62ec2a6857aeb2c0bd7ed55ef8f717bd83bbf6`, tree `16c2fdd875f1f173494e591def1842650b0f2d8c`. The release is [v1.3-beta-20261025-audiofix1](https://github.com/VanoPeradze/cutroom/releases/tag/v1.3-beta-20261025-audiofix1). Exact Mac ARM64 and Intel automated qualification passed in [run40189484448](https://github.com/VanoPeradze/cutroom/actions/runs/40189484448), tied to qualification head `6bbdb8f6b7476d9a7aace4b9d7788a8f38eb18cd` and the frozen combined archive. Both architectures passed empty-App installation, missing-pip recovery, synthetic exports and application restart/persistence. Physical UI, human listening and model transcription were not performed. Publication remains a separate action.

Windows uses `CUTROOM-1.3-Beta-Windows-review-bd62ec2.zip`. Mac uses the exact combined `CUTROOM-1.3-Beta-combined-review-bd62ec2.zip` and its `mac/` folder; there is no standalone Mac publication. `SOURCE-bd62ec2.zip` is the matching source archive. Old public downloads and mirrors remain available.

The update gives newly added videos their source sound by default when present, adds explicit layer sound/volume/mute controls, and keeps saved silent overlays unchanged. The AI draft length notice is compact and expandable, retains actual/target information and remains outside the preview.

Windows clean-install/export/restart/persistence qualification is **incomplete**, not passed. The earlier 50843dd candidate's one clean Windows attempt ended in a resource abort; it does not qualify these changed bytes. The 1.3 beta relies on separately recorded decoded export/API/UI/path checks and disclosed limits, with exact Mac evidence pinned in `release.json`. Hebrew accuracy, automatic speaker-linked framing and physical-device/manual acceptance remain unfinished.

## What belongs here

- `public/`: the English/Hebrew page, styling, scripts and generated copies of the real product screenshots and user guides.
- `app.json`: the existing Expo website project identity, not a credential.
- `release.json`: exact filenames, sizes, checksums and provenance for Windows, the shared Mac/combined archive and the source ZIP, their tag-specific GitHub URLs and retained Expo mirrors.
- `prepare-download.mjs`: restores those approved artifacts locally without committing ZIPs to Git. A shared Mac/combined artifact is verified once; conflicting shared metadata is rejected.
- `retained-downloads.json`: historical 1.1, 1.2 and previous 1.3 archives that remain verified and deployed at their original mirror paths, including on a fresh checkout.
- `prepare-assets.mjs`: copies the canonical repository assets and guides into `public/`, entirely offline.

Edit screenshots in `docs/images/{welcome,editor,ai-options}.png`, user guides in
`docs/USER_GUIDE_EN.md` and `docs/USER_GUIDE_HE.md`, and the license in the root `LICENSE`.
Their copies under `public/assets/` and `public/downloads/` are generated and ignored by
Git. The helper checks all source and destination paths before writing, rejects symbolic
links, preserves the exact bytes, and leaves already-matching copies untouched.
The favicon and approved ZIP checksum sidecar remain maintained website files.

The Windows ZIP has its launcher beside `App/` and `START HERE.html`. Mac uses the `mac/` folder in the exact combined archive; its launcher, `START HERE.html` and `App/` remain together. The combined ZIP has exactly two top-level folders: `windows/` and `mac/`. Both contain the same approved application source, with platform-specific setup/help files. Never remove or rename `App` independently of its launcher. The combined builder preserves the complete Windows ZIP selected by `packaging/windows/release-baseline.json`. A product update needs a newly built and reviewed Windows baseline; a documentation refresh changes no application or launcher payload. See the distinct release paths below and [Mac validation](../docs/MAC_BETA.md).

The marketing page uses an original editorial studio design informed by public video-editor website references; see DESIGN.md and PRODUCT.md.
The hero and screenshot tour display the real PNG originals directly. Each image opens that same file, with an optional keyboard-accessible image viewer and a full-resolution link. The tour covers Home, six editing workspaces, AI connection, Projects and the export dialog. The seven Home/workspace originals are dated 19 October 2026 (1600 × 900). Projects and export are archived 15 October files (1440 × 900); the AI capture date is unrecorded. These are existing captures, not a newly captured release candidate. [Full inventory and missing captures](../docs/GALLERY.md).

`prepare-assets.mjs` copies only the explicitly allowed public originals, pinned guides and license, byte for byte. The original demo and synthetic test imagery contain no customer footage or API keys. Current-source windows that are not yet captured are listed in the gallery; do not describe this set as complete or current until a fresh capture pass is reviewed.

Only `public/` is deployed. Never put recordings, project files, keys or model weights there.

## Publish a website update

GitHub source changes and Expo deployment are separate steps. Review and commit the
intended files, then use a normal non-force Git push to the reviewed branch of the
public CUTROOM repository. The legacy `PUBLISH.bat git` commands still require a
private target and reject this public repository; keep that guard intact. See the
[publishing guide](../docs/PUBLISHING.md) for the source and packaging workflow.

The `master` branch is protected. Push a feature branch and open a pull request;
repository checks, dependency audit and CodeQL must pass before merging. Direct
pushes, force pushes and branch deletion are blocked, including for administrators.

Install Node.js 22 or newer and sign in to the owning Expo account using its official CLI:

```sh
cd website
npx --yes eas-cli@24.7.0 login
npm run deploy
```

`npm run deploy` restores the approved download, prepares the canonical assets, checks the ZIP's size and SHA-256,
runs the small website tests and link checks, then publishes to the existing Expo project.
It does not deploy to the previous host, push source changes to GitHub, purchase a plan,
upload private app data, or change CUTROOM's local editing engine.

No framework build, global CLI installation, or npm dependency installation is required.
Authentication stays in Expo's normal local credential storage, never in this repository.

### Prepare without publishing

From a fresh clone, prepare and verify the screenshots, guides and license offline:

```sh
cd website
npm run prepare:assets
npm run check:assets
npm test
```

`npm run check:assets` is read-only and fails if a generated file is missing or stale.
CI runs this offline preparation and verification without downloading the ZIP or deploying.
For the complete website check, also restore the approved download:

```sh
npm run prepare:download
npm run check
```

`npm run check` refreshes canonical assets automatically before checking every public link.

The ZIPs are downloaded from the pinned GitHub Release. Historical Expo URLs remain
available as mirrors, and deployment includes the current verified files under
`public/downloads/`. Never remove them when changing the primary links. If GitHub is unavailable,
provide the already-approved local archive instead:

```sh
node prepare-download.mjs PATH_TO_APPROVED_COMBINED_ZIP
```

The optional local path restores the combined ZIP; restore the Windows and source files
from their exact local approved archives or listed URLs into `public/downloads/` as needed, then run the normal
checks. If an older preview returns HTTP 404 or 410, the helper tries the same filename on the production Expo site. It verifies the pinned byte count and SHA-256 before saving either copy. A checksum mismatch stops the download.

An existing ZIP with the wrong checksum is rejected, not overwritten. Review and move it
out of the download folder yourself before retrying. All ZIP files in that folder remain
ignored by Git. Canonical source assets and release checksums are tracked; generated copies are not.

## Change the beta download deliberately

### Prepared beta: 19 October 2026

The release uses dated public filenames:

- Windows: `CUTROOM-1.2-Beta-Windows-20261019.zip`
- Mac: `CUTROOM-1.2-Beta-Mac-20261019.zip`
- Optional Windows + Mac: `CUTROOM-1.2-Beta-20261019.zip`
- Exact source: `SOURCE-20261019.zip`

Use tag `v1.2-beta-20261019` for the primary GitHub links. Each file has a matching
`.sha256` sidecar. The standalone Mac archive puts `START CUTROOM.command` beside
`App/`; only the optional combined ZIP requires opening the `mac/` folder first.
Public filenames are byte-identical copies of the qualified review archives and
projection. Do not rebuild them after qualification. Root release metadata must
record the frozen source commit, actual archive hashes and new native results
before publishing. Current local link preparation does not establish publication.

### Previous public beta: 18 October 2026

The `v1.2-beta-20261018` release targets application source
`fe35453119305a33e0890a25e627a4fa47ad353d`. It preserves the original review ZIP names
and bytes. Windows uses `CUTROOM-1.2-Beta-Windows-review-fe35453.zip`; Mac uses
`CUTROOM-1.2-Beta-combined-review-fe35453.zip` and must open its `mac/` folder.
`SOURCE-fe35453.zip` is the matching source archive. There is no separate tested Mac ZIP.

This is an explicitly authorized public beta with accepted limits, not a fully
qualified production release. Native automated Apple Silicon/Intel evidence is
run [39139136807](https://github.com/VanoPeradze/cutroom/actions/runs/39139136807)
at orchestration head `7e18c1c622968985cbcbc33abdb33a185a2b2bd3`, distinct from
the application source. Each architecture passed 69 offline checks, 340 feature
tests and all 50 required cases with zero skips, including fresh App setup, missing-pip
recovery and restart persistence. Transcription and model accuracy, Ollama/cloud AI,
physical clean-device installation, Finder/Gatekeeper/Safari and representative
English/Hebrew editing and listening acceptance remain pending. The beta preparation
gate requires exact native provenance and explicit acceptance of those limits.

A pristine Windows 10 Sandbox first run, after installing WinGet 1.29.380,
private Python 3.12, FFmpeg and Ollama, failed a native DLL check (launcher exit 1,
no health endpoint). Microsoft Visual C++ x64 runtime is a prerequisite that the
launcher does not install. In a separate fresh Windows 10 Sandbox with WinGet
1.29.380 and Microsoft-signed Visual C++ x64 runtime 14.51.36247.0 installed first,
the unchanged launcher completed setup and `/api/health` reported `ok: true`,
FFmpeg/FFprobe available, `1.2-beta` and no models. The runtime installer exited 0
without a reboot; all three checked MSVC DLLs were absent before and present afterward.
The final fresh-guest probe also received the homepage with HTTP 200, confirmed
the default configuration was unchanged and found no model files. This establishes
conditional setup and first HTTP launch, while full guest, physical-device,
restart and UI acceptance remain pending.
The [official Microsoft x64 runtime download](https://aka.ms/vc14/vc_redist.x64.exe)
is linked separately in the English/Hebrew installation help.

Retain historical releases and Expo mirrors, including all three October 18 archives.
The October 18 production deployment is immutable at
`https://cutroom-studio--jph8u884uj.expo.app/`; its identifier is `jph8u884uj`.
The older October 15 deployment `mkiullrc9j` also remains available.
An authorized rollback can use the existing pinned CLI:

```sh
npx --yes eas-cli@24.7.0 deploy:alias --prod --id=jph8u884uj --non-interactive
```

### Release qualification and promotion

An editor update must reach the Windows and Mac payloads from the same frozen,
reviewed source. Use the existing [review-candidate workflow](../packaging/REVIEW_CANDIDATES.md)
and [publishing guide](../docs/PUBLISHING.md), verify manifests and archive inventories,
and run the required native checks against those exact candidate bytes. Keep
historical validation pins intact. Prior-release test results cannot qualify a new
application package.

Update `release.json`, checksum sidecars, visible download links, provenance and
website checks together. Restore each distinct archive locally, verify its size
and hash, then run the website checks before the authorized production deployment.
Download the public ZIPs again afterward and compare their bytes, checksums, build
identity and representative application files. A successful deployment alone does
not establish that the downloads contain the new editor.

For a documentation-only archive refresh, use the supported packaging workflow
and its exact existing baseline requirements. Do not substitute another payload
under an existing beta filename. Do not use a documentation refresh for code changes.

Website checks do not prove AI editing quality or a successful installation on
another computer. Expo hosting remains subject to its plan limits and terms;
video editing stays local.

The editor workflow is **Media → Edit → Layout → Audio → Captions → Output**.
Green screen lives in **Edit → Effects · Green screen**; Layout contains picture
composition, sizing and framing. Current screenshots must show this actual workflow.

## Editor captures in 2.3

The site copies the editor screenshot from `docs/images/readme-hero.png` during asset preparation. The editor screenshot and track detail come from the Windows beta on 30 December 2026. The demo uses two crops of [Grand Canyon South Rim at Sunset](https://commons.wikimedia.org/wiki/File:Grand_Canyon_South_Rim_at_Sunset.jpg) by Mgimelfarb (CC0), with a synthetic test tone. The Clips board capture is from 12 December 2026.
