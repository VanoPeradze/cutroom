"""Per-occurrence source sound, verified against decoded synthetic MP4 audio."""
from __future__ import annotations

import copy
import shutil
import subprocess
import threading
from types import SimpleNamespace

import pytest

from cutroom import render
from cutroom.config import DEFAULTS, Settings
from cutroom.editing import apply_manual_edit
from cutroom.ffmpeg_compat import export_capabilities
from cutroom.jobs import Job, JobContext
from cutroom.projects import ProjectStore
from cutroom.range_export import ExportRange
from cutroom.render_inventory import compile_render_inputs
from test_media_render import samples, tone_level
from test_source_tracks_render import clip, media, project


def source_mix():
    value = project("A")
    value["manual"].pop("source_tracks")
    value["manual"]["source_mixer"]["sync_offset"] = 0.5
    for slot, time in (("A", 1.2), ("A", 2.4), ("B", 2), ("B", 3)):
        apply_manual_edit(value, {"action": "sequence_split", "slot": slot, "time": time})
    for slot, start, enabled in (("A", 1.2, False), ("B", 0.5, True), ("B", 3, True)):
        row = next(item for item in value["manual"]["source_tracks"][slot] if item["start"] == start)
        apply_manual_edit(value, {"action": "sequence_clip_audio", "slot": slot,
                                  "clip_id": row["id"], "audio_enabled": enabled})
    first_b = value["manual"]["source_tracks"]["B"][0]
    apply_manual_edit(value, {"action": "sequence_speed", "slot": "B", "clip_id": first_b["id"], "speed": 2})
    return value


def test_explicit_sound_routes_do_not_change_picture_or_caption_ownership():
    value = source_mix()
    original = copy.deepcopy(value)
    graph, _, has_audio = render.build_filter_graph(value, 160, 100)
    assert has_audio and "[1:a]" in graph and "[1:v]" not in graph
    inventory = compile_render_inputs(value)
    assert inventory.needs_source_b(graph) and inventory.demand(graph)["audio_streams"] == 2
    assert render._effective_audio_slot(value) == "A"
    assert value == original

    # Missing selected sound never restores B implicitly. Its explicitly
    # enabled pieces still play, even when the camera plan only shows A.
    value["sources"]["A"]["has_audio"] = False
    graph, _, has_audio = render.build_filter_graph(value, 160, 100)
    assert has_audio and "[1:a]" in graph and "[0:a]" not in graph
    assert render._effective_audio_slot(value) is None
    value["draft"]["audio_policy"] = {"normalize": True}
    estimate = render._estimate_render_storage(value, 160, 100, "fast", SimpleNamespace(render={}))
    assert estimate["has_audio"] and estimate["normalization_stage_bytes"] > 0


@pytest.mark.parametrize("slot,other", [("A", "B"), ("B", "A")])
def test_inherited_route_preserves_legacy_graph_and_muting_never_substitutes(slot, other):
    value = project()
    value["manual"]["source_mixer"]["audio_slot"] = slot
    before = render.build_filter_graph(value, 160, 100)
    signature = render._render_input_fingerprint(value)
    for lane in (slot, other):
        for row in value["manual"]["source_tracks"][lane]:
            row["audio_enabled"] = lane == slot
    assert render.build_filter_graph(value, 160, 100) == before
    for row in value["manual"]["source_tracks"][slot]:
        row["audio_enabled"] = False
    for row in value["manual"]["source_tracks"][other]:
        row.pop("audio_enabled")
    graph, _, has_audio = render.build_filter_graph(value, 160, 100)
    assert has_audio and "anullsrc" in graph and "[0:a]" not in graph and "[1:a]" not in graph
    assert render._render_input_fingerprint(value) != signature


def test_range_export_keeps_normal_speed_audio_when_picture_is_slowed():
    value = project("A")
    value["sources"]["B"]["duration"] = 60
    value["manual"]["source_tracks"]["B"] = [
        {**clip(0, 4, 20), "audio_enabled": True, "video_speed": 0.25, "video_source_start": 1},
    ]
    limits = render._range_source_limits(value, ExportRange(0, 90, 30))
    assert limits["B"] >= 23


@pytest.mark.parametrize("fps", [30, 60])
def test_rendered_gain_and_linear_fades_are_per_occurrence_in_a_real_mix(tmp_path, media, fps):
    ffmpeg, _, paths = media
    value = source_mix()
    value["settings"]["fps"] = fps
    for slot, start, levels in [
        ("A", 0.5, {"audio_gain": 0.5}),
        ("B", 0.5, {"audio_gain": 1.5, "fade_in": 0.6, "fade_out": 0.6}),
        ("A", 2.4, {"audio_gain": 0}),
    ]:
        clip_id = next(row["id"] for row in value["manual"]["source_tracks"][slot] if row["start"] == start)
        apply_manual_edit(value, {"action": "sequence_clip_audio", "slot": slot, "clip_id": clip_id, **levels})
    graph, maps, has_audio = render.build_filter_graph(value, 160, 100)
    assert has_audio
    script, output = tmp_path / "mix.txt", tmp_path / "mix.mp4"
    script.write_text(graph, encoding="utf-8")
    subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(paths[0]), "-i", str(paths[1]),
                    *export_capabilities(ffmpeg).graph_file_args(script), *maps, "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", "-r", str(fps), "-t", "4", str(output)],
                   check=True, capture_output=True, timeout=25)
    decoded = samples(ffmpeg, output)
    # B's first picture runs at 2x. Its audio is on the 0.5–2.0 s clock and
    # the other B occurrence retains its original level.
    normal = tone_level(decoded, 3.4, 1320)
    assert 0.09 < normal < 0.15
    assert tone_level(decoded, 0.75, 440) == pytest.approx(normal * 0.5, rel=0.12)
    assert tone_level(decoded, 1.2, 880) == pytest.approx(normal * 1.5, rel=0.12)
    for at in (0.75, 1.65):
        assert tone_level(decoded, at, 880) == pytest.approx(normal * 0.75, rel=0.12)
    assert tone_level(decoded, 2.8, 660) < 0.003


@pytest.mark.parametrize("mute_source", [False, True])
def test_real_export_mixes_selected_tones_gaps_added_video_and_faded_music(tmp_path, media, mute_source):
    ffmpeg, ffprobe, paths = media
    data = tmp_path / "data"
    projects, exports, cache = (data / name for name in ("projects", "exports", "cache"))
    for folder in (projects, exports, cache):
        folder.mkdir(parents=True)
    settings = Settings(copy.deepcopy(DEFAULTS), tmp_path, data, projects, exports, cache, ffmpeg, ffprobe)
    store = ProjectStore(settings)
    saved = store.create("Independent clip sound")
    root = store.project_dir(saved["id"])
    saved.update(source_mix())
    saved["settings"].update(aspect="source", resolution="720", captions=False, burn_captions=False)
    for slot, source in zip(("A", "B"), paths):
        path = f"media/{slot}.mp4"
        shutil.copyfile(source, root / path)
        saved["sources"][slot]["relative_path"] = path
    asset_id = "asset_" + "a" * 32
    music = f"media/assets/{asset_id}/music.wav"
    (root / music).parent.mkdir(parents=True)
    subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
                    "sine=frequency=1100:sample_rate=48000:duration=4", str(root / music)],
                   check=True, capture_output=True, timeout=10)
    # Reuse the fixture's second half as a separate imported video. Its 660 Hz
    # tone plays when the A recording itself is still at 440 Hz.
    video_id = "asset_" + "b" * 32
    video = f"media/assets/{video_id}/overlay.mp4"
    (root / video).parent.mkdir(parents=True)
    shutil.copyfile(paths[0], root / video)
    saved["assets"] = {
        asset_id: {"id": asset_id, "kind": "audio", "path": music, "duration": 4, "has_audio": True},
        video_id: {"id": video_id, "kind": "video", "path": video, "duration": 4, "has_audio": True,
                   "picture_end": 4, "width": 160, "height": 100},
    }
    saved["manual"].update(
        media_clips=[{"id": "song", "asset_id": asset_id, "start": 0, "end": 4, "role": "music",
                      "fade_in": 0.5, "fade_out": 0.5},
                     {"id": "overlay", "asset_id": video_id, "start": 0.5, "end": 1.5, "source_start": 2.5,
                      "w": 0.25, "h": 0.25, "audio_enabled": True, "role": "voice"}],
        audio_mixer={"source_muted": mute_source, "source_db": -6, "ducking": False},
    )
    store.save(saved)
    context = JobContext(Job("source-mix", "render", saved["id"]), threading.Lock())
    export = render.render_project(context, saved["id"], store, settings,
                                   {"quality": "fast", "_force_software": True})["export"]
    assert export["duration"] == pytest.approx(4, abs=1 / 30)
    decoded = samples(ffmpeg, settings.exports_dir / export["name"])
    # A changes from 440 to 660 Hz. B starts half a second later, with
    # 880 then 1320 Hz. Neither the camera choice nor picture speed retimes B.
    for at, expected in [(0.2, {440}), (0.7, {440, 880}), (1.7, {880}),
                         (2.1, set()), (2.6, {660}), (3.4, {660, 1320})]:
        levels = {hz: tone_level(decoded, at, hz) for hz in (440, 660, 880, 1320)}
        for hz, level in levels.items():
            if at == 0.7 and hz == 660:
                assert level > 0.08, (at, levels)
            elif not mute_source and hz in expected:
                assert 0.045 < level < 0.08, (at, levels)
            else:
                assert level < 0.003, (at, levels)
    # Muting either clip or the entire Source bus leaves library fades intact.
    bed = tone_level(decoded, 2.1, 1100)
    assert bed > 0.08 and tone_level(decoded, 0.7, 1100) > 0.08
    assert tone_level(decoded, 0, 1100) < bed * 0.3
    assert tone_level(decoded, 3.9, 1100) < bed * 0.3
