<p align="center">
  <a href="docs/images/showcase/cover-20261106.jpg?raw=1"><img src="docs/images/showcase/cover-20261106.jpg" alt="CUTROOM: Every cut. Your call. Video, sound and captions, in one local editing studio." width="1200"></a>
</p>

<p align="center">
  <strong>A free, local-first video editor for YouTube, Shorts and Reels.</strong><br>
  Cut your recording, frame every shot, mix the sound and add captions.<br>
  Start by hand, or let optional AI draft a first cut that you review and change.
</p>

<p align="center">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-2.3%20Beta-1bd9ce?style=flat-square" alt="Version 2.3 Beta"></a>
  <a href="docs/BETA_STATUS.md"><img src="https://img.shields.io/badge/status-beta-d6c247?style=flat-square" alt="Beta software"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-a38bd0?style=flat-square" alt="MIT license"></a>
  <a href="docs/PLATFORMS.md"><img src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux%20(source)-2b3740?style=flat-square" alt="Windows, macOS and Linux from source"></a>
  <a href="docs/AI_CONNECTIONS.md"><img src="https://img.shields.io/badge/AI-optional-1bd9ce?style=flat-square" alt="AI is optional"></a>
  <a href="https://github.com/VanoPeradze/cutroom/releases"><img src="https://img.shields.io/github/downloads/VanoPeradze/cutroom/total?style=flat-square&amp;label=GitHub%20downloads&amp;color=1bd9ce" alt="GitHub release asset downloads (all releases)"></a>
</p>

<p align="center">
  <a href="https://cutroom-studio.expo.app/"><strong>Website</strong></a> ·
  <a href="https://github.com/VanoPeradze/cutroom/releases/download/v2.2-beta-20261230-story1/CUTROOM-2.2-Beta-Windows-bf807cf.zip"><strong>Windows ZIP</strong></a> ·
  <a href="https://github.com/VanoPeradze/cutroom/releases/download/v2.2-beta-20261230-story1/CUTROOM-2.2-Beta-combined-bf807cf.zip"><strong>Mac ZIP</strong></a> ·
  <a href="docs/USER_GUIDE_EN.md">User guide</a> ·
  <a href="docs/README_HE.md">Hebrew README</a>
</p>

**Click any image to open that exact file at full size.** The Home capture is from 23 November 2026; the other nine views are from 22 November 2026. They show the real interface using an empty test project or synthetic demo material, not AI editing quality or every control in the current beta. [Screenshot dates and coverage](docs/GALLERY.md) · [Artwork and provenance](docs/images/showcase/README.md)

## Contents

[What's new](#whats-new) · [Highlights](#highlights) · [Quick start](#quick-start) · [How it works](#how-it-works) · [AI, your way](#ai-your-way) · [Privacy](#privacy) · [Requirements](#requirements) · [Beta status](#beta-status) · [Documentation](#documentation) · [Contributing and support](#contributing-and-support) · [License and credits](#license-and-credits)

## What's new

**2.3 Beta · Move layers with the edit.** Enable editable tracks and turn on **Follow A/B moves** for a title, video or sound track. Drag a section in **Together** mode. Whole clips follow the footage, while a music bed can stay in place. Split a crossing clip at the indicated time first. Use Undo to reverse the move. [Editing limits](docs/QUALITY_AND_LIMITS.md).

**Find spoken clips.** Start a Short with one recording and local speech recognition. Choose Smart or a talking or interview style, leave the brief and source context blank, and select **Find spoken clips**. Review up to three excerpts at their original timestamps. Read the opening and closing lines and jump to **Last 4 seconds** to check the ending. A suggestion may run short to keep a thought together. The timeline stays unchanged until you accept an excerpt. Lite mode skips optional local model ranking. [How we test the suggestions](docs/PODCAST_BENCHMARK.md).

**2.0 Beta · Caption review.** Review manual and imported captions in **Captions**. Choose **Needs review** to find overlaps, lines under 0.8 seconds and lines above 20 characters per second. These are suggestions. Search and press **Enter** for the next match or **Shift+Enter** for the previous one. **Save VTT** and **Save SRT** include all enabled custom captions, even when filtered.

**1.9 Beta · Write captions without AI.** Place the playhead, press **Shift+C**, type a line and press **Enter**. Choose **Save SRT** to download your enabled manual and imported captions. [Caption shortcuts and timing](docs/USER_GUIDE_EN.md#write-captions-without-ai).

**1.8 Beta · Find a frame without losing your place.** Press **Shift+F** to focus on a selection or the current clip. Drag the window under the tracks to look around. Choose **Center** to find the playhead, or press **Shift+F** again to return. **G** accepts a time, a step like **+12f** or a jump like **-2s**. [See the timeline](https://cutroom-studio.expo.app/#flow) · [Timeline guide](docs/USER_GUIDE_EN.md#navigate-the-timeline-in-18-beta).

**1.7 Beta · One shot at a time.** Park the playhead on a clip, open **Edit** and choose **Effects**. Pick **Source A** or **Source B** in **Clip picture**. Try a slow push in, adjust the color and click **Show before** to compare. **Copy** and **Paste** transfer the look and motion without changing the cut or sound. [Compare the same frame before and after](https://cutroom-studio.expo.app/#picture).

**Stabilize footage** can process just the shot at the playhead. It makes a separate copy you can place from the media pool. [Read the short guide](docs/USER_GUIDE_EN.md#adjust-one-shot-in-17-beta).

**Two-camera playback** reduces unnecessary jumps during A/B playback when a split continues the same recording. Each side of the cut remains editable. On a busy timeline, try **Proxy** for lighter playback and **Original** to inspect detail. Export uses the original files. [Step across a cut in the demo](https://cutroom-studio.expo.app/#sync).

**Hear what a saved draft would leave out.** Open the draft review, choose **Left out** or **New**, then **Play all**. Return to **Draft** to hear the proposed passages. These previews use source A in recording order. Your current edit stays in place until you apply the draft. [See the same recording in all three views](https://cutroom-studio.expo.app/#compare).

**Audio** lets you level a quiet mic without changing the next cut. In **Audio**, set a clip's level and fades, or detach the sound from an added video to trim it separately. **Export** flags gaps you can jump to before rendering.

Before you try another cut, save a named version from **Projects**. Restoring a version reuses your recordings. Keep the original files and a separate backup. [See the path to 2.0](docs/EDITOR_ROADMAP.md).

**Choose what you hear.** Open **Audio** and look under **Sound at playhead**. Keep your mic on A, bring in B for a single highlight, or mute an added video while the music continues. **Auto** restores the default for that source clip.

**Check the cut.** Press **Shift+P** to play across the nearest cut and return to it. Use **Previous** and **Next** in **Clip tools** to review the sequence. Saved AI proposals show matching transcript excerpts from source A. [2.2 Beta downloads and checks](https://github.com/VanoPeradze/cutroom/releases/tag/v2.2-beta-20261230-story1).

**December 2026 Pro editor beta.** Switch between lightweight editing proxies and original footage, link media in place, and tailor the workspace with saved panel layouts. Roll and Slide are available on the Pro timeline. Preview LUTs live and check color with scopes.

[![Real CUTROOM Pro Edit workspace with RGB Parade, two tracks and picture-in-picture](https://github.com/VanoPeradze/cutroom/blob/master/website/public/assets/cutroom-pro-rgb-20261212.png?raw=true)](https://github.com/VanoPeradze/cutroom/blob/master/website/public/assets/cutroom-pro-rgb-20261212.png?raw=true)

Real December beta capture, using original synthetic demonstration footage. [See the same edit in Clips, with two manually saved ranges](https://github.com/VanoPeradze/cutroom/blob/master/website/public/assets/cutroom-composed-clips-20261212.png?raw=true). The gallery below keeps its original capture dates.

**Clips follow your edit.** Set up your camera and screen in **Layout**, then open **Clips → My edit**. Suggested clips use the edited timeline, not just the raw recording. If you've arranged a stacked 9:16 layout, the clip preview and MP4 show both sources where both are present.

To pick your own moments, set **In/Out** in **Edited video** and choose **Add to Clips**. Keep watching without losing your place, then export one saved range or batch-export several as separate MP4s. If a later edit changes what a saved range contains, review it before exporting.

[28 November Clips beta release](https://github.com/VanoPeradze/cutroom/releases/tag/v1.3-beta-20261128-clips2) · [Changelog](CHANGELOG.md)

The earlier [Source B update](https://github.com/VanoPeradze/cutroom/releases/tag/v1.3-beta-20261124-source-b1) lets you add a second recording in parallel from Layout in a saved manual edit. With A available and B empty, choose **Add Source B** without resetting the edit. Frame A and B separately and adjust B-only timing while leaving A intact. Review timing if the recordings started independently.

Also included in this beta:

| Feature | What you get |
| --- | --- |
| **Posting kit** | Get suggested titles, a description and hashtags based on saved transcript or gameplay notes. You can copy the text, or use **Write with AI** to draft alternatives. You upload the exported MP4 yourself; CUTROOM does not post to social platforms. |
| **Gameplay YouTube videos** | Condenses a long recording toward your target length, helps remove menus, loading screens and dead air, and proposes draft chapters, a cold open and short punch-in zooms. Review the suggestions before export. |
| **Five edit-style families** | Auto, Highlights, Talking Clips, Story and Long YouTube group the available options. Try Talking Clips for a complete spoken moment or Long YouTube for an explainer or condensed gameplay. Saved styles stay unchanged. |
| **Local video map** | Estimates speaker changes, sound events and topic shifts to help guide the edit. Treat these as suggestions, not speaker identification. |
| **Framing that follows you** | Automatic vertical framing now pans with your face through the clip instead of holding one position. A manual reframe always wins. |
| **Color & motion** | Ready looks, exposure, contrast, saturation and warmth, your own `.cube` LUT, and zoom keyframes that ease between points. The preview updates live; the LUT applies on export. |
| **Edit quality checks** | Score an edit against what you marked in your own recordings, one project or a whole set. [Edit evaluation](docs/EDIT_EVALUATION.md) |

The 1.3 Beta release also added a neutral-gray light theme, Hebrew-first local transcription and source sound for added videos by default. This update smooths interface transitions and respects your reduced-motion setting; each [release](https://github.com/VanoPeradze/cutroom/releases) lists its exact source and recorded checks.

## Highlights

- **Six focused workspaces.** Media, Edit, Layout, Audio, Captions and Output share one player and one timeline.
- **Clips board for Shorts.** Review suggested moments or save your own ranges, then export in the layout you arranged. Titles, descriptions and hashtags are optional suggestions.
- **Independent A/B tracks.** Cut, trim and move a camera and a screen recording together or separately, with Undo/Redo and track locks. [Timeline controls](docs/INDEPENDENT_TRACKS.md)
- **Camera and screen layouts.** Stacked, side by side, picture in picture, camera only or screen only, for a selected range or the entire edit.
- **Track mixer.** Balance Original, Music, Voiceover, Effects and Master with live level meters. Mute applies to preview and export; Solo is for preview only.
- **Text and captions.** Add titles and captions, import SRT or VTT, and correct and style an optional AI transcript.
- **Color and motion.** Looks, color sliders, your own `.cube` LUT and zoom keyframes for the whole edit.
- **Green screen and stabilization.** Apply a chroma key to any video source, or create an optional stabilized local copy. [Green screen](docs/CHROMA_KEY.md) · [Stabilization](docs/STABILIZATION.md)
- **Local MP4 export.** Landscape, vertical, square, portrait or the source shape, from 720p to 4K at up to 60 FPS, with no CUTROOM watermark.
- **Gameplay vision for Shorts.** A compatible installed local Story model looks at sampled frames to propose action moments and filter menus and loading screens. Frames stay on your computer. [Models](docs/MODELS.md#gameplay-vision)
- **AI is optional.** Manual editing needs no AI model, API key or account.

<table>
  <tr>
    <td width="50%"><a href="docs/images/readme/studio-home-20261123.png?raw=1"><img src="docs/images/readme/studio-home-20261123.png" alt="Home: start a Short or Reel, a YouTube video or a manual edit"></a></td>
    <td width="50%"><a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-media.png"><img src="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-media.png" alt="Media workspace: source recordings and project media in the actual editor"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>Home</strong> · <a href="docs/images/readme/studio-home-20261123.png?raw=1">Original PNG</a></td>
    <td align="center"><strong>Media</strong> · <a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-media.png">Original PNG</a></td>
  </tr>
  <tr>
    <td><a href="docs/images/readme/studio-edit-20261122.png?raw=1"><img src="docs/images/readme/studio-edit-20261122.png" alt="Edit workspace: preview, clip controls and timeline"></a></td>
    <td><a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-layout.png"><img src="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-layout.png" alt="Layout workspace: composition and framing controls"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>Edit</strong> · <a href="docs/images/readme/studio-edit-20261122.png?raw=1">Original PNG</a></td>
    <td align="center"><strong>Layout</strong> · <a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-layout.png">Original PNG</a></td>
  </tr>
  <tr>
    <td><a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-audio.png"><img src="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-audio.png" alt="Audio workspace: aligned channel faders, gain values and live meters"></a></td>
    <td><a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-captions.png"><img src="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-captions.png" alt="Captions workspace: editable text and caption style controls"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>Audio</strong> · <a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-audio.png">Original PNG</a></td>
    <td align="center"><strong>Captions</strong> · <a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-captions.png">Original PNG</a></td>
  </tr>
  <tr>
    <td><a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-output.png"><img src="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-output.png" alt="Output workspace: output presets, resolution, frame rate and quality"></a></td>
    <td><a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-ai-setup.png"><img src="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-ai-setup.png" alt="AI connection: local models and optional cloud-provider choices"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>Output</strong> · <a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-output.png">Original PNG</a></td>
    <td align="center"><strong>AI connection</strong> · <a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-ai-setup.png">Original PNG</a></td>
  </tr>
  <tr>
    <td><a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-projects.png"><img src="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-projects.png" alt="Projects window: find and open local projects, archived demo capture"></a></td>
    <td><a href="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-export-dialog.png"><img src="https://cutroom-studio--lt8fzio6pl.expo.app/assets/studio-export-dialog.png" alt="Export confirmation: review output settings, archived demo capture"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>Projects</strong> · <sub>22 November 2026</sub></td>
    <td align="center"><strong>Export confirmation</strong> · <sub>22 November 2026</sub></td>
  </tr>
</table>

These ten views show the main editing windows. [Open the original Clips screenshot](docs/images/readme/studio-clips-20261122.png?raw=1) (22 November, before the **My edit** and manual range controls). See the [full screen gallery](docs/GALLERY.md) for the capture dates, the Clips and edit-style screens, and what the screenshots do not cover.

## Quick start

### Download for Windows or macOS

| Platform | Download | Launcher |
| --- | --- | --- |
| **Windows** | [Windows ZIP](https://github.com/VanoPeradze/cutroom/releases/download/v2.2-beta-20261230-story1/CUTROOM-2.2-Beta-Windows-bf807cf.zip) | **START CUTROOM.bat** |
| **macOS** | [Mac ZIP](https://github.com/VanoPeradze/cutroom/releases/download/v2.2-beta-20261230-story1/CUTROOM-2.2-Beta-combined-bf807cf.zip) | **START CUTROOM.command** |

1. Extract the entire ZIP into a fresh folder. Keep **App**, **START HERE.html** and the launcher together.
2. Open the launcher beside **App** and let setup finish. In a combined ZIP, open **windows** or **mac** first.
3. Edit in your browser. Keep the launch window open while you work; closing the browser alone does not stop CUTROOM.

**These are source-based beta packages. First setup needs internet.** Python, FFmpeg, the local Story engine and AI models are not bundled. If the browser does not open, use the address shown in the launch window. The Mac launcher is unsigned; the [platform guide](docs/PLATFORMS.md) explains setup and security prompts.

> [!IMPORTANT]
> Before the first Windows launch, make sure WinGet is available and install the [official Microsoft Visual C++ x64 runtime](https://aka.ms/vc14/vc_redist.x64.exe). The CUTROOM launcher does not install this prerequisite.

The [28 November Clips beta release](https://github.com/VanoPeradze/cutroom/releases/tag/v1.3-beta-20261128-clips2) includes the exact source, recorded checks and SHA-256 sidecars. Downloads can differ from the current repository. To update, extract a fresh copy separately and back up projects before moving them. The [24 October 1.2 beta](https://github.com/VanoPeradze/cutroom/releases/tag/v1.2-beta-20261024-update1) remains available for rollback.

### Run from source

- **Windows:** run `run_windows.bat` from the repository root.
- **macOS:** follow the [Mac setup guide](https://github.com/VanoPeradze/cutroom/blob/master/docs/MAC_BETA.md).
- **Linux:** install **Python 3.12** with `venv` and `pip`, **FFmpeg/FFprobe** and **Bash**, then run:

```sh
chmod +x setup_linux.sh run_linux.sh
bash setup_linux.sh
bash run_linux.sh
```

Setup creates a local virtual environment and installs the Python dependencies. FFmpeg needs the encoding and subtitle filters listed in the [Linux prerequisites](docs/PLATFORMS.md#linux-source-based-development-path).

## How it works

1. **Bring your footage.** Start with one recording, or add a camera and a screen recording as sources A and B.
2. **Build your edit.** Edit by hand, or review an AI-assisted YouTube cleanup or Short/Reel draft.
3. **Make it yours.** Trim and arrange clips, adjust framing and sound, add captions, then export an MP4 and watch the result.

The library stays on the left, the preview in the centre, properties on the right and the timeline below. Select a clip or caption to open its tools. Imported audio has per-clip volume and fades; Audio controls whole mixer groups. Drag a divider, or focus it and use the arrow keys, to resize the workspace.

| Workspace | What you do there |
| --- | --- |
| **Media** | Import recordings, images, music and voiceover. Search and filter the project library. Your original files stay untouched. |
| **Edit** | Split, trim, move and restore clips. Protect a track with a lock. Apply a green screen in **Effects**. |
| **Layout** | Choose the composition, assign camera and screen roles, set the framing and adjust the sync offset. |
| **Audio** | Mix Original, Music, Voiceover, Effects and Master with live meters, Mute and Solo. |
| **Captions** | Add text and captions, import SRT or VTT, correct the transcript and style the subtitles. |
| **Output** | Choose the shape, resolution, frame rate and quality, grade the color and add zoom keyframes, then export. |

[User guide](docs/USER_GUIDE_EN.md) · [Keyboard shortcuts](docs/KEYBOARD_SHORTCUTS.md) · [Shortcut profiles](docs/KEYBOARD_PROFILES.md)

## AI, your way

| Mode | What it does | What it needs |
| --- | --- | --- |
| **Manual editing** | You make the cuts, add media and captions, and export. | No AI model, API key or account. |
| **Local AI** | Transcribes speech and proposes an edit using models on your computer. | Separate model downloads, disk space and processing time. Story AI needs a separate local engine. |
| **Cloud AI (optional)** | Uses Groq or a compatible provider for transcription and edit planning. | Your own API account, compatible models and your explicit consent. Provider limits and billing apply. |

- **You stay in control.** A new AI draft does not replace your manual timeline until you choose **Apply new AI draft**, and Undo stays available.
- **Plan for model downloads.** Auto mode uses stronger transcription and Story models when already installed and supported by available GPU memory. A missing selected speech model can download on first use. [Download behavior](docs/THIRD_PARTY_NOTICES.md)
- **Know your limits.** Mac transcription currently runs on the CPU. A chat subscription does not include API access, and free tiers have usage limits.

[AI connections and privacy](docs/AI_CONNECTIONS.md) · [Models and download sizes](docs/MODELS.md)

## Privacy

- **Local work.** Editing, preview and MP4 export run on your computer. Projects and working media are stored locally.
- **Cloud AI only with consent.** When cloud AI is enabled, selected audio is sent to your provider for transcription, and transcript text and editing context for planning. Video frames are not sent. The local video map and optional video background note are not sent to cloud Story AI. The provider's retention and privacy terms apply.
- **No CUTROOM account.** There is no CUTROOM subscription, account or export watermark.

## Requirements

| Platform | Status |
| --- | --- |
| **Windows** | Source-based beta ZIP with launcher. WinGet and the Microsoft Visual C++ x64 runtime are prerequisites; see [Quick start](#quick-start). Physical-device coverage remains pending. |
| **macOS** | Source-based Mac beta ZIP for macOS 15 or later on Apple Silicon and Intel. Finder, Gatekeeper and Safari behavior still need manual verification; see the dated release for automated checks. |
| **Linux** | Source checkout only: Python 3.12, FFmpeg/FFprobe and Bash. No Linux download, and the full Linux installation is not yet verified end to end. |

See the [platform guide](docs/PLATFORMS.md) for exact prerequisites, commands and troubleshooting.

## Beta status

CUTROOM 2.3 Beta is for testing. Start with a short recording, keep your originals, and review captions, AI selections, synchronization, sound and the exported MP4 before publishing. The default YouTube cleanup keeps your recording's order.

With two recordings, confirm that both sources show the same moment. A camera appears only where its track has footage. Added media and custom text do not generally follow source reordering; **Together → Close gaps** moves them with the edit. Saved transcript-caption corrections follow surviving source speech. See [timeline controls and limits](docs/INDEPENDENT_TRACKS.md).

Automated checks and synthetic renders do not prove real-footage quality or installation on every computer. Exact package checks belong to each [dated release](https://github.com/VanoPeradze/cutroom/releases); physical-device setup, Mac security prompts and representative English/Hebrew editing remain in the [manual acceptance protocol](https://github.com/VanoPeradze/cutroom/blob/master/packaging/REVIEW_ACCEPTANCE.md).

[Beta status](docs/BETA_STATUS.md) · [Known limits](docs/QUALITY_AND_LIMITS.md) · [Mac validation](https://github.com/VanoPeradze/cutroom/blob/master/docs/MAC_BETA.md) · [Changelog](CHANGELOG.md)

## Documentation

| Guide | Covers |
| --- | --- |
| [User guide](docs/USER_GUIDE_EN.md) · [Hebrew user guide](docs/USER_GUIDE_HE.md) | The complete editing workflow |
| [Platform setup](docs/PLATFORMS.md) | Windows, macOS and Linux installation and troubleshooting |
| [AI connections](docs/AI_CONNECTIONS.md) · [Models](docs/MODELS.md) | Local and cloud AI, privacy, model sizes |
| [Timeline controls](docs/INDEPENDENT_TRACKS.md) | Working with sources A and B |
| [Green screen](docs/CHROMA_KEY.md) · [Stabilization](docs/STABILIZATION.md) | Effects and their limits |
| [Keyboard shortcuts](docs/KEYBOARD_SHORTCUTS.md) | Commands and shortcut profiles |
| [Edit evaluation](docs/EDIT_EVALUATION.md) | Measuring edit quality on your own recordings |
| [Test on another PC](docs/TEST_ON_ANOTHER_PC.md) | First-run checks and common setup problems |
| [All guides](docs/README.md) | The full documentation index |

## Contributing and support

- **Found a problem?** [Open an issue](https://github.com/VanoPeradze/cutroom/issues/new/choose) with your operating system, browser, steps to reproduce and a short, redacted error message. The [tester feedback guide](docs/BETA_FEEDBACK.md) explains what helps most.
- **Want to contribute?** Start with [development setup and checks](docs/CONTRIBUTING.md) and the [contribution guidelines](.github/CONTRIBUTING.md). CUTROOM is built with Python, plain JavaScript and FFmpeg.
- **Security issue?** Please follow the private process in the [security policy](.github/SECURITY.md) instead of opening a public issue.

## License and credits

CUTROOM is released under the **[MIT License](LICENSE)**. Third-party tools and AI models keep their own licenses; see the [third-party notices](docs/THIRD_PARTY_NOTICES.md).

Thanks to the open-source projects behind CUTROOM, including FFmpeg, faster-whisper, ivrit.ai and the local Story engine listed in the [third-party notices](docs/THIRD_PARTY_NOTICES.md). CUTROOM is independent of external AI providers.
