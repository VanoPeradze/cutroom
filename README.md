<h1 align="center">CUTROOM</h1>

<p align="center">
  <strong>Turn a recording into a YouTube video, a Short or a Reel.</strong><br>
  Edit on your computer. Cut by hand or start with an AI suggestion you can change.
</p>

<p align="center">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-2.3%20Beta-1bd9ce?style=flat-square" alt="Version 2.3 Beta"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-a38bd0?style=flat-square" alt="MIT license"></a>
  <a href="docs/PLATFORMS.md"><img src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux%20(source)-2b3740?style=flat-square" alt="Windows, macOS and Linux from source"></a>
  <a href="https://github.com/VanoPeradze/cutroom/releases"><img src="https://img.shields.io/github/downloads/VanoPeradze/cutroom/total?style=flat-square&amp;label=GitHub%20downloads&amp;color=1bd9ce" alt="GitHub release asset downloads (all releases)"></a>
</p>

<p align="center">
  <a href="https://github.com/VanoPeradze/cutroom/releases/download/v2.3-beta-20261231-studio1/CUTROOM-2.3-Beta-Windows-a1c8a8a.zip"><strong>Download for Windows</strong></a> &nbsp; · &nbsp;
  <a href="https://github.com/VanoPeradze/cutroom/releases/download/v2.3-beta-20261231-studio1/CUTROOM-2.3-Beta-combined-a1c8a8a.zip"><strong>Download for Mac</strong></a> &nbsp; · &nbsp;
  <a href="#quick-start">Setup</a> &nbsp; · &nbsp;
  <a href="https://cutroom-studio.expo.app/">Website</a> &nbsp; · &nbsp;
  <a href="docs/README_HE.md">Hebrew guide</a>
</p>

<a href="docs/images/readme-hero.png?raw=1"><img src="docs/images/readme-hero.png" width="100%" alt="CUTROOM 2.3 showing a two-camera edit, timeline thumbnails, audio waveform and clip controls"></a>

<sub>Captured in CUTROOM 2.3 Beta. Demo footage uses [Grand Canyon South Rim at Sunset](https://commons.wikimedia.org/wiki/File:Grand_Canyon_South_Rim_at_Sunset.jpg) by Mgimelfarb, CC0.</sub>

## Quick start

**CUTROOM is free and open source.** Manual editing and MP4 export work without an account, an AI model or an API key. The first setup needs internet to install local tools. Download the ZIP for your system and extract the whole folder before opening the launcher.

| System | Before you start | Open after extracting |
| --- | --- | --- |
| [Windows ZIP](https://github.com/VanoPeradze/cutroom/releases/download/v2.3-beta-20261231-studio1/CUTROOM-2.3-Beta-Windows-a1c8a8a.zip) | Check that WinGet is available and install the [Microsoft Visual C++ x64 runtime](https://aka.ms/vc14/vc_redist.x64.exe). | **START CUTROOM.bat** beside the **App** folder |
| [Mac ZIP](https://github.com/VanoPeradze/cutroom/releases/download/v2.3-beta-20261231-studio1/CUTROOM-2.3-Beta-combined-a1c8a8a.zip) | macOS 15 or later on Apple silicon or Intel. The launcher is unsigned. Read the [Mac setup guide](https://github.com/VanoPeradze/cutroom/blob/master/docs/MAC_BETA.md). | Open **mac** in the combined ZIP and run **START CUTROOM.command** |
| [Linux source](docs/PLATFORMS.md) | Development setup with Python 3.12, Bash and FFmpeg. | Run `bash setup_linux.sh` once, then `bash run_linux.sh` |

Keep the launch window open while you edit. CUTROOM opens in your browser and stores projects on your computer. If the browser stays closed, open the address printed in the launch window.

### Your first edit

1. Choose **Edit it yourself** and import a short recording. Add a second recording if you want a separate camera angle or screen capture.
2. In **Edit**, press **Space** to play or pause. Select a clip, move the playhead and choose **Split**. Press **Shift+P** to check the nearest cut.
3. In **Layout**, choose **16:9** for a wide video or **9:16** for vertical. Frame the camera and screen separately.
4. In **Audio**, listen to each source and mute any duplicate sound. Press **Shift+C** to write a caption, or import an SRT or WebVTT file in **Captions**.
5. Open **Output** and export an MP4. Watch the saved file before sharing it. Export options go up to 4K and 60 fps.

[User guide](docs/USER_GUIDE_EN.md) · [Keyboard shortcuts](docs/KEYBOARD_SHORTCUTS.md) · [Shortcut profiles](docs/KEYBOARD_PROFILES.md) · [Project copies](docs/PROJECT_COPIES.md)

## What changed in 2.3 Beta

**Move the title with a shot and keep the music in place.** Open **Media**, expand **Tracks** and choose **Enable editable tracks**. Turn on **Follow A/B moves** for the title track. Leave it off for music. Drag a section in **Together** mode to move the footage and its title in one undoable edit.

Only whole clips move. If a clip crosses the boundary, split it at the time CUTROOM shows or turn off Follow for that track. Moving A or B alone keeps other layers in place.

**Cut through a fade.** Split or shorten an individual imported clip without restarting its volume ramp. Group edits can still require a cut outside the fade.

**Check spoken clips.** The local picker handles more examples of quoted questions, incomplete answers and sponsorships in Hebrew and English. Listen to the first and last few seconds before accepting a suggestion.

[See the track control](https://github.com/VanoPeradze/cutroom/blob/master/website/public/assets/cutroom-23-follow.png) · [Release files and checks](https://github.com/VanoPeradze/cutroom/releases/tag/v2.3-beta-20261231-studio1) · [Changelog](CHANGELOG.md) · [Editing limits](docs/INDEPENDENT_TRACKS.md)

## Choose how to use AI

| Mode | What you need | What happens to your footage |
| --- | --- | --- |
| **Manual** | Just the editor | Cut, mix, caption and export locally. |
| **On my computer** | Separate speech model downloads and a local engine for Story AI | Transcription and draft suggestions run locally. Larger models need more disk space and processing time. |
| **Online** | Your own Groq key or a compatible provider with speech and chat models for the features you use | With your consent, transcription sends audio and Story AI sends text and editing instructions. Preview and export stay local. |

Groq offers a free tier with quotas. Your provider may charge for API use. Check your account limits before processing a long recording.

For a spoken Short, start with one recording and local speech recognition. Choose Smart or a talking style and leave the brief and source context blank. Select **Find spoken clips** to compare up to three excerpts before building the timeline. Check names, language switches and sentence endings against the original.

[AI setup and privacy](docs/AI_CONNECTIONS.md) · [Models and download sizes](docs/MODELS.md) · [How suggestions are tested](docs/PODCAST_BENCHMARK.md)

## Updating and getting help

This is a beta. Extract updates into a fresh folder and [back up your projects](docs/PROJECT_COPIES.md) first. Older versions may have trouble opening projects with linked moves or partial fades. Keep the original recordings.

- **Trouble starting?** Check the [platform guide](docs/PLATFORMS.md) and [beta status](docs/BETA_STATUS.md).
- **Found a bug?** [Open an issue](https://github.com/VanoPeradze/cutroom/issues/new/choose) with your system, browser, steps and expected result. Leave out private footage, transcripts and keys.
- **Found a security issue?** Follow the [private reporting process](.github/SECURITY.md).
- **Want to contribute?** Start with the [developer setup and tests](docs/CONTRIBUTING.md) and [contribution guide](.github/CONTRIBUTING.md). The editor uses Python, JavaScript and FFmpeg.

## License

CUTROOM uses the [MIT License](LICENSE). Thanks to the contributors behind FFmpeg, faster-whisper and ivrit.ai, and to Groq for offering a free API tier. Third-party tools and models have [their own licenses](docs/THIRD_PARTY_NOTICES.md).
