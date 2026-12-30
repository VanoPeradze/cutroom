# CUTROOM 2.3 Beta — Windows, macOS and Linux source

CUTROOM is a free, MIT-licensed video editor for YouTube, Shorts and Reels. It runs on your computer and opens its editing interface in your browser. Import footage, trim and move clips, add media and captions, mix audio, and export MP4 video. Manual editing needs no AI account or models.

## Start from this download

Extract the entire Windows or Mac ZIP into a writable folder. Its launcher, **START HERE.html**, and **App** are together at the top level. If using the compatible combined ZIP, open its **windows** or **mac** folder first. Keep them together. This README lives inside App; [open your platform's offline startup guide](../START%20HERE.html).

| Platform | Launcher and prerequisites | Beta status |
| --- | --- | --- |
| **Windows** | Double-click **START CUTROOM.bat** beside **App** (inside **windows** for the combined ZIP). Setup uses an existing Python 3.12 or downloads a private one; FFmpeg/FFprobe are required and setup can attempt installation through Windows Package Manager. | Windows beta. First setup needs internet; clean-computer and broad hardware QA remain ongoing. |
| **macOS** | Double-click **START CUTROOM.command** beside **App** (inside **mac** for the combined ZIP). Requires macOS 15+ on Apple Silicon or Intel, native Python 3.12 and compatible FFmpeg/FFprobe. Setup can offer Python 3.12 and **ffmpeg@7** through an existing Homebrew installation after approval. | Source launcher, not a signed/notarized `.app`. Publication requires current-source macOS 15 automation on both architectures; Finder/Gatekeeper and Safari manual QA remain needed. |
| **Linux** | Use the separate [GitHub source](https://github.com/VanoPeradze/cutroom), with its `setup_linux.sh` and `run_linux.sh` scripts. See the [Linux prerequisites and commands](https://github.com/VanoPeradze/cutroom/blob/master/docs/PLATFORMS.md#linux-source-based-development-path). | Development path only. This download has no Linux folder or Linux installer; end-to-end Linux installation/edit/export QA is not verified. |

On Mac, FFmpeg needs libass subtitles, libx264, AAC and the command options used by this beta. `ffmpeg@7` is the documented compatible Homebrew choice. CUTROOM does not install Homebrew; use its [official installation instructions](https://docs.brew.sh/Installation) if needed. Python 3.13+ is not supported by these setup scripts. The Mac launcher checks native architecture and uses separate Python dependency constraints. If macOS blocks the launcher, consult **START HERE.html** and record the message; do not disable Gatekeeper or remove quarantine globally.

The ZIP contains source and launchers, **not** bundled runtimes or model weights. Setup downloads dependencies. Windows setup can start an existing Ollama installation but does not install it. For local Story AI, use AI connection to get Ollama separately; manual editing does not require it. Keep the console or Terminal open while editing; closing the browser alone does not stop the server. The editor normally opens at **http://127.0.0.1:8765**; open that address yourself if necessary. On Mac, use **Control-C** in Terminal to stop CUTROOM.

## Make the first edit

1. Start with **Edit it yourself** and a short copy of a recording you know well.
2. Import footage, review the preview, make a few cuts and add text or imported SRT/VTT captions.
3. Export an MP4, watch it outside CUTROOM and reopen the saved project.

[English user guide](docs/USER_GUIDE_EN.md) · [Hebrew user guide](docs/USER_GUIDE_HE.md) · [Keyboard shortcuts](docs/KEYBOARD_SHORTCUTS.md) · [Windows troubleshooting](docs/TEST_ON_ANOTHER_PC.md) · [Mac setup and QA details](https://github.com/VanoPeradze/cutroom/blob/master/docs/MAC_BETA.md)

Projects, working media and exports live in **App/data** by default. Keep originals separately. Back up saved work before updating; extract a new release into a separate folder rather than overwriting an existing installation. Do not copy Windows runtimes or virtual environments into Mac/Linux installations. [Upgrade notes](docs/UPGRADE_HE.md).

## Optional AI and privacy

Local transcription and Story AI need separate models chosen and confirmed in the editor. Mac transcription currently runs on the **CPU**; Apple GPU transcription is not implemented. Local Story AI requires Ollama and a compatible model. No models are bundled, and the Mac setup does not download them automatically.

Cloud AI requires your own compatible provider account, endpoint and API key. Selected audio/transcript context is sent after consent; provider quotas and charges are separate from CUTROOM. Manual editing and export remain local. Review transcripts and AI-selected cuts before sharing. [AI connections and privacy](docs/AI_CONNECTIONS.md) · [Model requirements](docs/MODELS.md).

## Try the editor in 2.3 Beta

To make a Short from an interview, start with one recording. If Story AI offers source sections for review, compare the openings and endings before choosing a clip. Check that the answer still makes sense without the surrounding conversation.

Place the playhead where the words should appear. Open **Captions** and choose **Write a caption**, or press **Shift+C**. Type the caption and press **Enter** to add it. Use **Shift+Enter** for a new line. **Save SRT** downloads just your custom captions. These controls work without a transcript or AI.

Drag the playhead along the timeline to find a shot. The preview may skip frames while you drag quickly. Release the playhead to see the frame at the position you chose.

Save a version first. Select one clip on A or B, adjust its color or motion and play across the cut to compare it with the next shot.

To smooth just one shot, pause **Edited video** on the clip. In **Media**, open **Stabilize footage**, choose A or B and set **Range** to **Clip at playhead**. Choose **Create stabilized copy** and review the result before adding it from the library. The copy uses the original frames and sound at normal speed. Stabilization can crop the edges and requires FFmpeg with vidstab. Your original stays in place.

Split a clip and play across both pieces. The player can continue through a split in the same recording while you keep independent trim and mix controls. For heavy two-camera projects, choose **Proxy** for lighter playback or **Original** to check detail. Review sync in the exported file.

Open a saved draft review. Compare **Draft**, **Left out** and **New** for the original A recording. **Play all** plays the selected list. **Keep current edit** closes the review without replacing the timeline. Check the final picture and mix separately. The comparison needs a matching source clock.

- In an open edit, choose **Projects**, then **Version history**. Name the cut and choose **Save version**. Versions share your original media and are deleted with the project. Keep a separate backup.
- Open **Audio**, then **Sound at playhead**, to set a clip's level and fades. To move sound separately from an added video, select the clip in **Media**, enable **Include source sound** and choose **Detach audio**.
- In **Export**, select a **Check before export** warning to inspect a possible picture or sound gap. The check reads the timeline. Watch the exported file to catch silent recordings or black frames within clips.

Package manifests identify each build with a build ID and checksums. See the [changelog](CHANGELOG.md) for details.

Check the [Mac test results](https://github.com/VanoPeradze/cutroom/actions/workflows/macos.yml) for your build's source commit. Review AI choices and source sync with your own recordings.

Mac Finder/Gatekeeper, Safari, real Ollama/cloud integration, real-footage transcription and long-project performance still require manual Mac QA. Linux source operation has not received end-to-end Linux QA. [Detailed beta status](docs/BETA_STATUS.md) · [Quality limits](docs/QUALITY_AND_LIMITS.md) · [Platform installation guide](https://github.com/VanoPeradze/cutroom/blob/master/docs/PLATFORMS.md).

Report your OS/version, architecture, build ID, browser, exact steps and a short redacted error excerpt in a [reproducible issue](https://github.com/VanoPeradze/cutroom/issues/new/choose). Do not include API keys, private footage or your entire App folder.

**עברית:** הורידו וחלצו את כל החבילה. ב־Windows פתחו `START CUTROOM.bat`; ב־Mac פתחו `START CUTROOM.command`. השאירו את חלון ההפעלה פתוח. Linux זמין דרך קוד המקור ב־GitHub בלבד, ללא חבילת Linux מאומתת. התחילו בעריכה ידנית של סרטון קצר ובדקו את היצוא. [מדריך המשתמש בעברית](docs/USER_GUIDE_HE.md).
