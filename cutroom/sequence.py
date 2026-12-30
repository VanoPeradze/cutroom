"""Versioned edit-clock clips, projected lazily from legacy source-clock drafts."""
from __future__ import annotations

import copy
from typing import Any

from .composition import default_reels_stack
from .frame_rates import EXPORT_FPS_CHOICES
from .grading import GradingError, clip_picture
from .source_tracks import (
    EPSILON, MAX_SEQUENCE_SECONDS, SOURCE_LEVEL_DEFAULTS, SourceTrackError, _duration, _finite, _new_id,
    _inside_source_fade, _number, _preserve_caption_origins,
    _shift_video_start, _source_piece, _trim_source_clip, _validated, aligned_source_b_clips,
    attached_b_generation, has_sequence, minimum_clip_seconds, source_track_clips,
    timeline_duration, uses_default_b_alignment, validate_sequence_version,
)

SOURCE_SOUND_FIELDS = frozenset({"audio_enabled", *SOURCE_LEVEL_DEFAULTS})
SEQUENCE_ACTION_FIELDS = {
    "sequence_split": {"slot", "time"},
    "sequence_remove_range": {"slot", "start", "end"},
    "sequence_trim": {"slot", "clip_id", "start", "end", "source_start"},
    "sequence_place": {"slot", "clip_id", "start"},
    "sequence_move": {"slot", "clip_id", "start", "mode"},
    "sequence_duplicate": {"slot", "clip_id", "start"},
    "sequence_insert": {"slot", "start", "source_start", "source_end"},
    "sequence_overwrite": {"slot", "start", "source_start", "source_end", "scope"},
    "sequence_ripple_delete": {"start", "end"},
    # Several Together removals in one Undo step (one-click cleanup).
    "sequence_ripple_delete_ranges": {"ranges"},
    "sequence_split_all": {"time"},
    "sequence_move_range": {"start", "end", "to", "mode", "slot"},
    "sequence_duplicate_range": {"start", "end", "to"},
    "sequence_insert_linked": {"slot", "start", "source_start", "source_end"},
    "sequence_insert_all": {"slot", "start", "source_start", "source_end"},
    "sequence_layout": {"start", "end", "layout"},
    "sequence_crop": {"slot", "start", "end", "x", "y", "zoom"},
    "sequence_podcast_frame": {"slot", "start", "end", "focus", "panel_split", "source_generation", "confirmed_stacked_clean"},
    "sequence_speed": {"slot", "clip_id", "speed"},
    "sequence_clip_audio": {"slot", "clip_id", *SOURCE_SOUND_FIELDS},
    "sequence_clip_picture": {"slot", "clip_id", "picture"},
    "sequence_source_restore": {"slot", "source_start", "source_end", "scope"},
    "sequence_source_remove": {"slot", "source_start", "source_end", "scope"},
    "sequence_close_gaps": {"slot"},
    "sequence_trim_edge": {"start", "end", "edge", "time", "slot"},
    "sequence_reset": set(),
}
SEQUENCE_ACTIONS = frozenset(SEQUENCE_ACTION_FIELDS)
SEQUENCE_LAYOUTS = {"A", "B", "screen", "camera", "stacked", "side_by_side", "pip", "embedded_stack"}


def _legacy_keeps(project: dict[str, Any]) -> list[tuple[float, float]]:
    draft = project.get("draft") or {}
    duration = _duration(project, "A")
    raw = draft.get("keep_ranges") if "keep_ranges" in draft else draft.get("camera_plan")
    if raw is None:
        raw = [{"start": 0, "end": duration}]
    clips = sorted((max(0.0, _finite(row.get("start"))), min(duration, _finite(row.get("end"))))
                   for row in raw if isinstance(row, dict)) if isinstance(raw, list) else []
    result = []
    cursor = 0.0
    for start, end in clips:
        start = max(cursor, start)
        if end > start + EPSILON:
            result.append((start, end))
            cursor = end
    return result


def editor_keep_ranges(project: dict[str, Any]) -> list[dict[str, float]]:
    """The draft's kept ranges exactly as the editor lays them end to end."""
    return [{"start": start, "end": end} for start, end in _legacy_keeps(project)]


def materialize_sequence(project: dict[str, Any], *, for_edit: bool = False) -> tuple[dict[str, Any], float]:
    """Return a detached sequence project and its edit duration; never save it.

    Deterministic virtual IDs are the API's stable selection contract. The
    expected project revision protects them if the underlying draft changes.
    Physical source metadata, original draft ranges, and transcript stay intact.
    Set for_edit to carry edited captions through clip identity changes.
    """
    validate_sequence_version(project)
    if not isinstance(project.get("draft"), dict):
        raise SourceTrackError("Generate a draft before editing clips")
    value = copy.deepcopy(project)
    align_b = uses_default_b_alignment(value)
    attachment = attached_b_generation(value)
    if has_sequence(value):
        sequence = value["manual"]["sequence"]
        duration = _number(sequence.get("duration"), "sequence duration")
        if duration < 0 or duration > MAX_SEQUENCE_SECONDS:
            raise SourceTrackError("The edit timeline must be between zero and 24 hours")
        tracks = value["manual"].get("source_tracks")
        if not isinstance(tracks, dict) or not isinstance(sequence.get("camera_plan"), list):
            raise SourceTrackError("Sequence data is invalid; reset the sequence to recover the draft")
        for slot in ("A", "B"):
            tracks[slot] = (aligned_source_b_clips(value, tracks["A"]) if slot == "B" and align_b
                            else _validated(value, slot, tracks.get(slot, [])))
            if for_edit and not (slot == "B" and align_b):
                _preserve_caption_origins(value, tracks[slot])
        if attachment:
            sequence["attached_b_generation"] = attachment
        return value, duration
    keeps = _legacy_keeps(value)
    duration = round(sum(end - start for start, end in keeps), 9)
    if duration <= 0 or duration > MAX_SEQUENCE_SECONDS:
        raise SourceTrackError("The draft must contain a valid edit shorter than 24 hours")
    slots = {slot: [] if slot == "B" and align_b else source_track_clips(value, slot) for slot in ("A", "B")}
    draft = value["draft"]
    camera_rows = sorted((row for row in draft.get("camera_plan") or [] if isinstance(row, dict)),
                         key=lambda row: (_finite(row.get("start")), _finite(row.get("end"))))
    explicit_edges = {_finite(edge, -1) for edge in draft.get("edit_points") or []}
    explicit_edges.update(_finite(row.get(edge), -1) for row in camera_rows for edge in ("start", "end"))
    stored_tracks = (value.get("manual") or {}).get("source_tracks")
    stored_tracks = stored_tracks if isinstance(stored_tracks, dict) else {}
    implicit_edges: dict[str, set[float]] = {"A": set(), "B": set()}
    for slot, clips in slots.items():
        if for_edit:
            # Mark the detached projection only. Writing implicit clips into
            # stored_tracks would turn automatic A/B edges into explicit cuts
            # and change the source lanes restored by sequence_reset.
            _preserve_caption_origins(value, clips)
        target = explicit_edges if slot in stored_tracks else implicit_edges[slot]
        target.update(clip[edge] for clip in clips for edge in ("start", "end"))
    automatic_edges = (implicit_edges["A"] | implicit_edges["B"]) - explicit_edges
    foreign_edges = {slot: implicit_edges[other] - explicit_edges for slot, other in (("A", "B"), ("B", "A"))}
    edges = explicit_edges | implicit_edges["A"] | implicit_edges["B"]
    tracks: dict[str, list[dict[str, Any]]] = {"A": [], "B": []}
    origins = {"A": None, "B": None}
    projected_effects = []
    cameras = []
    camera_keep = None
    # Match the stored-clip read contract, including a later 60 -> 30 fps export.
    # Only availability-generated pieces are joined; user cuts remain deliberate.
    read_minimum = 1.0 / max(EXPORT_FPS_CHOICES)
    camera_minimum = 1.0 / min(EXPORT_FPS_CHOICES)
    cursor = 0.0
    for keep_index, (start, end) in enumerate(keeps):
        boundaries = sorted({start, end, *(point for point in edges if start + EPSILON < point < end - EPSILON)})
        for piece_index, (left, right) in enumerate(zip(boundaries, boundaries[1:])):
            midpoint = (left + right) / 2
            edit_start, edit_end = round(cursor + left - start, 9), round(cursor + right - start, 9)
            for slot, clips in slots.items():
                clip = next((clip for clip in clips if clip["start"] <= midpoint < clip["end"]), None)
                if clip is not None:
                    piece = {
                        **clip, **_shift_video_start(clip, left - clip["start"]),
                        "id": f"{slot}:sequence:{keep_index}:{piece_index}",
                        "start": edit_start, "end": edit_end,
                        "source_start": round(clip["source_start"] + left - clip["start"], 9),
                    }
                    previous = tracks[slot][-1] if tracks[slot] else None
                    origin = (keep_index, clip["id"])
                    merge_short = (previous is not None and origins[slot] == origin and left in foreign_edges[slot]
                            and abs(previous["end"] - edit_start) <= EPSILON
                            and min(previous["end"] - previous["start"], edit_end - edit_start) < read_minimum - EPSILON)
                    # A legacy camera or adjacent keep boundary can occur in
                    # the middle of a ramp. Keep that audio clip continuous;
                    # the camera plan and the other lane retain their seams.
                    fading = "fade_in" in clip or "fade_out" in clip
                    merge_fade = (fading and previous is not None and origins[slot][1] == clip["id"]
                                  and _inside_source_fade(clip, left)
                                  and abs(previous["end"] - edit_start) <= EPSILON
                                  and abs(previous["source_start"] + previous["end"] - previous["start"] - piece["source_start"]) <= EPSILON)
                    if merge_short or merge_fade:
                        # Same original clip and keep: audio/picture time, framing
                        # and the leftmost selection ID stay continuous. Never
                        # extend the other source across its actual EOF or gap.
                        previous["end"] = edit_end
                    else:
                        tracks[slot].append(piece)
                        if fading or "picture" in clip:
                            projected_effects.append((clip, piece, left))
                    origins[slot] = origin
            camera = next((str(row.get("camera") or "A") for row in reversed(camera_rows)
                           if _finite(row.get("start")) <= midpoint < _finite(row.get("end"))), "A")
            camera = camera if camera in SEQUENCE_LAYOUTS else "A"
            previous_camera = cameras[-1] if cameras else None
            if (previous_camera is not None and camera_keep == keep_index and left in automatic_edges
                    and previous_camera["camera"] == camera
                    and min(previous_camera["end"] - previous_camera["start"], edit_end - edit_start) < camera_minimum - EPSILON):
                # Same automatic layout is not a user cut. Remove its redundant
                # seam even for a later lower-FPS export; the renderer still
                # resolves availability from the unchanged track endpoints.
                previous_camera["end"] = edit_end
            else:
                cameras.append({"start": edit_start, "end": edit_end, "camera": camera})
            camera_keep = keep_index
        cursor += end - start
    for clip, piece, left in projected_effects:
        # After seam merging, retain only the true outer fades. A missing
        # chunk within a ramp cannot be represented by a new full-length fade.
        part = _source_piece(clip, left, left + piece["end"] - piece["start"])
        if "picture" in part:
            piece["picture"] = part["picture"]
        for key in ("fade_in", "fade_out"):
            if key not in part:
                piece.pop(key, None)
    manual = value.setdefault("manual", {})
    manual["sequence"] = {
        "version": 1, "duration": duration, "camera_plan": cameras,
        "base_source_tracks": copy.deepcopy(manual.get("source_tracks")),
    }
    manual["source_tracks"] = tracks
    for slot in ("A", "B"):
        # Do not insert B's availability seams into the old A clips or plan.
        tracks[slot] = (aligned_source_b_clips(value, tracks["A"]) if slot == "B" and align_b
                        else _validated(value, slot, tracks[slot]))
    if attachment:
        manual["sequence"]["attached_b_generation"] = attachment
    return value, duration


def editor_sequence_snapshot(project: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(project.get("draft"), dict):
        return None
    value, duration = materialize_sequence(project)
    sequence = value["manual"]["sequence"]
    # Internal reset provenance does not belong in the UI projection.
    return {
        "active": has_sequence(project), "duration": duration,
        "sequence": {key: copy.deepcopy(sequence[key]) for key in ("version", "duration", "camera_plan")},
        "source_tracks": copy.deepcopy(value["manual"]["source_tracks"]),
    }


def _validate_range(project: dict[str, Any], payload: dict[str, Any]) -> tuple[float, float]:
    start, end = _number(payload.get("start"), "start"), _number(payload.get("end"), "end")
    if start < 0 or end > timeline_duration(project) + EPSILON:
        raise SourceTrackError("Choose a range inside the edit timeline")
    if end - start < minimum_clip_seconds(project) - EPSILON:
        raise SourceTrackError("Select at least one output frame")
    return start, min(end, timeline_duration(project))


def _automatic_layout(project: dict[str, Any]) -> str:
    """Auto inherits current routing, not stale source-clock AI timestamps.

    Once clips are rearranged, their edit-clock ranges no longer identify the
    original Storyline intervals. An explicit mixer default is authoritative;
    otherwise use the Reels stack or primary semantic role (or the sole source).
    """
    if not (project.get("sources") or {}).get("B"):
        draft = project.get("draft") or {}
        embedded = draft.get("layout") == "embedded_stack" or any(
            isinstance(row, dict) and row.get("camera") == "embedded_stack"
            for row in draft.get("camera_plan") or []
        )
        return "embedded_stack" if embedded else "A"
    mixer = (project.get("manual") or {}).get("source_mixer") or {}
    default = str(mixer.get("default_layout") or "auto")
    if default in SEQUENCE_LAYOUTS - {"embedded_stack"}:
        return default
    if default_reels_stack(project):
        return "stacked"
    return "camera" if mixer.get("primary_role") == "camera" else "screen"


def _insert_at(clips: list[dict[str, Any]], moving: dict[str, Any], slot: str) -> list[dict[str, Any]]:
    """Insert at a final edit-clock position; split/ripple this lane only."""
    start, duration = moving["start"], moving["end"] - moving["start"]
    updated = []
    for clip in clips:
        if clip["end"] <= start:
            updated.append(clip)
        elif clip["start"] >= start:
            updated.append({**clip, "start": clip["start"] + duration, "end": clip["end"] + duration})
        else:
            updated.append(_source_piece(clip, clip["start"], start))
            updated.append({**_source_piece(clip, start, clip["end"]), "id": _new_id(slot),
                            "start": start + duration, "end": clip["end"] + duration})
    return [*updated, moving]


def _slice_rows(rows: list[dict[str, Any]], start: float, end: float, *,
                at: float = 0.0, slot: str | None = None,
                duplicate: bool = False) -> list[dict[str, Any]]:
    """Copy a time window into a new position without losing local-media time.

    Keeping a clip's leftmost piece preserves its selection ID. Other pieces
    receive distinct IDs, including every copied clip in a duplicate operation.
    Positive sub-frame fragments are retained for validation, never discarded.
    """
    result = []
    for row in rows:
        left, right = max(start, row["start"]), min(end, row["end"])
        if right <= left + EPSILON:
            continue
        piece = _source_piece(row, left, right) if slot is not None else row.copy()
        piece.update(start=round(at + left - start, 9), end=round(at + right - start, 9))
        if slot is not None:
            if duplicate or left > row["start"] + EPSILON:
                piece["id"] = _new_id(slot)
            if duplicate and "caption_origin" in piece:
                piece["caption_origin"] = piece["id"]
        result.append(piece)
    return result


def _time_block(manual: dict[str, Any], start: float, end: float, *, duplicate: bool = False) -> dict[str, Any]:
    return {
        "duration": round(end - start, 9),
        "source_tracks": {slot: _slice_rows(manual["source_tracks"][slot], start, end, slot=slot, duplicate=duplicate)
                          for slot in ("A", "B")},
        "camera_plan": _slice_rows(manual["sequence"]["camera_plan"], start, end),
    }


def _without_time(rows: list[dict[str, Any]], start: float, end: float, *,
                  slot: str | None = None) -> list[dict[str, Any]]:
    """Lift a region without moving any surviving footage on the timeline."""
    limit = max([end, *(row["end"] for row in rows)])
    return [*_slice_rows(rows, 0, start, slot=slot),
            *_slice_rows(rows, end, limit, at=end, slot=slot)]


def _overwrite_time(manual: dict[str, Any], start: float, end: float, at: float, slot: str | None = None) -> None:
    """Move only the selected block; overwrite its destination, never ripple."""
    # Do not inspect or split the other lane's fades for a one-lane move.
    block = _time_block(manual, start, end) if not slot else {
        "source_tracks": {slot: _slice_rows(manual["source_tracks"][slot], start, end, slot=slot)}
    }
    length = end - start
    sequence = manual["sequence"]
    duration = sequence["duration"]
    if at + length > MAX_SEQUENCE_SECONDS:
        raise SourceTrackError("The edit timeline cannot exceed 24 hours")
    for track_slot in ((slot,) if slot else ("A", "B")):
        remaining = _without_time(manual["source_tracks"][track_slot], start, end, slot=track_slot)
        remaining = _without_time(remaining, at, at + length, slot=track_slot)
        manual["source_tracks"][track_slot] = [*remaining,
            *_slice_rows(block["source_tracks"][track_slot], 0, length, at=at, slot=track_slot)]
    if slot:
        return  # _finish extends the edit and its default layout when needed.
    cameras = _without_time(sequence["camera_plan"], at, at + length)
    if at > duration + EPSILON:
        camera = str((sequence["camera_plan"] or [{}])[-1].get("camera") or "A")
        cameras.append({"start": duration, "end": at, "camera": camera})
    cameras.extend(_slice_rows(block["camera_plan"], 0, length, at=at))
    sequence["camera_plan"] = sorted(cameras, key=lambda row: row["start"])
    sequence["duration"] = round(max(duration, at + length), 9)


def _remove_time(manual: dict[str, Any], start: float, end: float) -> None:
    sequence = manual["sequence"]
    duration = sequence["duration"]
    for slot in ("A", "B"):
        rows = manual["source_tracks"][slot]
        manual["source_tracks"][slot] = [*_slice_rows(rows, 0, start, slot=slot),
                                          *_slice_rows(rows, end, duration, at=start, slot=slot)]
    rows = sequence["camera_plan"]
    sequence["camera_plan"] = [*_slice_rows(rows, 0, start), *_slice_rows(rows, end, duration, at=start)]
    sequence["duration"] = round(duration - (end - start), 9)


def _insert_time(manual: dict[str, Any], block: dict[str, Any], at: float) -> None:
    """Insert a whole time block, rippling both tracks and their layout together."""
    sequence = manual["sequence"]
    duration, length = sequence["duration"], block["duration"]
    new_duration = round(max(duration, at) + length, 9)
    if new_duration > MAX_SEQUENCE_SECONDS:
        raise SourceTrackError("The edit timeline cannot exceed 24 hours")
    for slot in ("A", "B"):
        rows = manual["source_tracks"][slot]
        manual["source_tracks"][slot] = [
            *_slice_rows(rows, 0, min(at, duration), slot=slot),
            *_slice_rows(block["source_tracks"][slot], 0, length, at=at, slot=slot),
            *_slice_rows(rows, at, duration, at=at + length, slot=slot),
        ]
    rows = sequence["camera_plan"]
    gap = []
    if at > duration + EPSILON:
        camera = str((rows or [{}])[-1].get("camera") or "A")
        gap = [{"start": duration, "end": at, "camera": camera}]
    sequence["camera_plan"] = [*_slice_rows(rows, 0, min(at, duration)), *gap,
                               *_slice_rows(block["camera_plan"], 0, length, at=at),
                               *_slice_rows(rows, at, duration, at=at + length)]
    sequence["duration"] = new_duration


def _placement_time(payload: dict[str, Any], key: str = "to") -> float:
    time = _number(payload.get(key), key)
    if time < 0 or time > MAX_SEQUENCE_SECONDS:
        raise SourceTrackError("Place clips between zero and 24 hours")
    return time


def _close_sequence_gaps(value: dict[str, Any], slot: str | None = None) -> dict[str, Any] | None:
    """Close empty time, preserving every participating layer's relative timing.

    Together uses the union of source, media/audio and custom-text coverage.
    Therefore no attached clip crosses a removed interval: translation is
    sufficient and never changes its local source time, fades or identity.
    Source-only closing deliberately leaves independent layer clocks alone.
    """
    manual, duration = value["manual"], timeline_duration(value)
    clips = manual["source_tracks"][slot] if slot else [clip for rows in manual["source_tracks"].values() for clip in rows]
    attached = [*(manual.get("media_clips") or []), *(manual.get("text_clips") or [])]
    if not slot:
        for row in attached:
            if not isinstance(row, dict) or any(type(row.get(key)) not in (int, float) for key in ("start", "end")):
                raise SourceTrackError("Added media or text has invalid timing. Repair it before closing gaps.")
            start, end = _number(row.get("start"), "layer start"), _number(row.get("end"), "layer end")
            if start < 0 or end <= start or end > duration + EPSILON:
                raise SourceTrackError("Added media or text extends outside the edit. Repair it before closing gaps.")
        # Independent shots/audio/titles occupy edit time too. In particular,
        # a library insert deliberately leaves A/B empty beneath its footage.
        clips = [*clips, *attached]
    gaps, cursor = [], 0.0
    for clip in sorted(clips, key=lambda row: row["start"]):
        if clip["start"] > cursor + EPSILON:
            gaps.append((cursor, clip["start"]))
        cursor = max(cursor, clip["end"])
    if cursor < duration - EPSILON:
        gaps.append((cursor, duration))
    if not gaps:
        return None
    before = copy.deepcopy(manual)
    for start, end in reversed(gaps):
        if slot:
            rows = manual["source_tracks"][slot]
            manual["source_tracks"][slot] = [*_slice_rows(rows, 0, start, slot=slot),
                *_slice_rows(rows, end, duration, at=start, slot=slot)]
        else:
            _remove_time(manual, start, end)
            for row in attached:
                if row["start"] >= end - EPSILON:
                    row["start"] = round(row["start"] - (end - start), 9)
                    row["end"] = round(row["end"] - (end - start), 9)
    if slot:
        # Do not shorten another recording. Only genuinely empty output tail
        # can go; its layout rows must shrink with the sequence duration.
        end = max([0.0, *(c["end"] for rows in manual["source_tracks"].values() for c in rows)])
        manual["sequence"]["duration"] = round(end, 9)
        manual["sequence"]["camera_plan"] = _slice_rows(manual["sequence"]["camera_plan"], 0, end)
    _finish(value)
    return manual if manual != before else None


def _gap_caption_anchor(item: dict[str, Any]) -> dict[str, Any]:
    """Ignore only contiguous same-origin subdivisions, not changed speech."""
    anchor = item["_caption_anchor"]
    spans = []
    for span in anchor["spans"]:
        if (spans and spans[-1]["origin"] == span["origin"]
                and abs(spans[-1]["end"] - span["start"]) <= EPSILON):
            spans[-1]["end"] = span["end"]
        else:
            spans.append(dict(span))
    return {**anchor, "spans": spans}


def _validate_gap_caption_state(project: dict[str, Any], staged_manual: dict[str, Any]) -> None:
    """Do not silently expire or reassign a reviewed transcript-caption layer.

    Custom text has an independent edit clock and is translated above. Ordinary
    transcript wording follows its source via the existing ownership remap;
    independently retimed or uncertain transcript captions need a later policy.
    """
    from .caption_alternatives import status as caption_status
    from .render import project_caption_items
    if caption_status(project)["active_id"] != "original":
        raise SourceTrackError("An alternative caption version is active. Switch back to original captions before closing gaps together; no layers were changed.")
    manual = project.get("manual") or {}
    if manual.get("caption_dormant_overrides"):
        raise SourceTrackError("Some caption edits have uncertain ownership. Resolve them before closing gaps together; no layers were changed.")
    overrides = manual.get("caption_overrides") or {}
    if overrides:
        items = {row["id"]: row for row in project_caption_items(project, aligned=False)}
        if not isinstance(overrides, dict) or any(key not in items for key in overrides):
            raise SourceTrackError("Some caption edits have uncertain ownership. Resolve them before closing gaps together; no layers were changed.")
        for edit in overrides.values():
            if not isinstance(edit, dict) or any(_number(edit.get(key, 0), key) != 0 for key in ("start_delta", "end_delta")):
                raise SourceTrackError("A transcript caption has custom timing. Reset that caption's timing before closing gaps together; no layers were changed.")
        after_items = project_caption_items({**project, "manual": staged_manual}, aligned=False)
        for key in overrides:
            # Closing a gap can join two adjacent pieces of one sentence into
            # one caption. A partial wording/style edit must not spread to the
            # whole sentence or displace another edit into dormant history.
            # Materializing a legacy sequence can subdivide a source span at
            # camera/B-track boundaries without changing its caption lineage.
            anchor = _gap_caption_anchor(items[key])
            if sum(_gap_caption_anchor(row) == anchor for row in after_items) != 1:
                raise SourceTrackError("Closing these gaps would merge or change an edited transcript caption. Keep those gaps or resolve the caption edits first; no layers were changed.")


def _validate_mixed_delete_captions(project: dict[str, Any], staged_manual: dict[str, Any],
                                    start: float, end: float) -> None:
    """Refuse ambiguous reviewed-caption ownership during a new all-layer cut.

    Keep source-only legacy deletion behavior unchanged. Custom text is handled
    explicitly as edit-time layers; automatic captions follow source words.
    """
    from .caption_alternatives import status as caption_status
    from .render import project_caption_items

    if caption_status(project)["active_id"] != "original":
        raise SourceTrackError("An alternative caption version is active. Switch back to original captions before mixed-layer range removal; no layers were changed.")
    manual = project.get("manual") or {}
    if manual.get("caption_dormant_overrides"):
        raise SourceTrackError("Some caption edits have uncertain ownership. Resolve them before mixed-layer range removal; no layers were changed.")
    overrides = manual.get("caption_overrides") or {}
    if not overrides:
        return
    items = {row["id"]: row for row in project_caption_items(project, aligned=False)}
    if not isinstance(overrides, dict) or any(key not in items for key in overrides):
        raise SourceTrackError("Some caption edits have uncertain ownership. Resolve them before mixed-layer range removal; no layers were changed.")
    for key, edit in overrides.items():
        if not isinstance(edit, dict) or any(_number(edit.get(field, 0), field) != 0 for field in ("start_delta", "end_delta")):
            raise SourceTrackError("An edited automatic caption has custom timing. Reset its timing before mixed-layer range removal; no layers were changed.")
        item = items[key]
        if item["start"] < end - EPSILON and item["end"] > start + EPSILON:
            raise SourceTrackError("The range overlaps a manually edited automatic caption. Resolve that caption edit or choose a different range; no layers were changed.")
    after_items = project_caption_items({**project, "manual": staged_manual}, aligned=False)
    for key in overrides:
        anchor = _gap_caption_anchor(items[key])
        if sum(_gap_caption_anchor(row) == anchor for row in after_items) != 1:
            raise SourceTrackError("Range removal would merge or change an edited automatic caption. Resolve that caption edit first; no layers were changed.")


def _follow_layer_moves(manual: dict[str, Any], start: float, end: float, at: float) -> None:
    """Move whole layer occurrences alongside a Together lift and insert.

    The drop time is measured after the lift. Clips in the displaced interval
    move in the opposite direction, including clips hidden or muted for review.
    """
    tracks = {t["id"]: t for t in (manual.get("layer_tracks") or {}).get("tracks", [])
              if t.get("follow_moves")}
    if not tracks:
        return
    length = end - start
    displaced = (at, start, length) if at < start else (end, at + length, -length)
    for key in ("media_clips", "text_clips"):
        for row in manual.get(key, []):
            track = tracks.get(row.get("track_id"))
            if not track:
                continue
            for left, right, delta in ((start, end, at - start), displaced):
                if row["end"] <= left + EPSILON or row["start"] >= right - EPSILON:
                    continue
                if track.get("locked"):
                    raise SourceTrackError(f'Unlock "{track["name"]}" before moving its clips with A/B.')
                if row["start"] < left - EPSILON or row["end"] > right + EPSILON:
                    boundary = left if row["start"] < left - EPSILON else right
                    raise SourceTrackError(
                        f'Split the clip on "{track["name"]}" at {boundary:.3f}s or turn off Follow A/B moves for this track.'
                    )
                row["start"] = round(row["start"] + delta, 9)
                row["end"] = round(row["end"] + delta, 9)
                break


def _ripple_move(value: dict[str, Any], start: float, end: float, at: float, slot: str | None = None) -> dict[str, Any] | None:
    """Lift and insert, closing the origin and pushing destination footage.

    Unlike legacy insert/overwrite, a drop beyond the end is clamped: dragging
    cannot create a new black tail. Existing intentional gaps remain explicit.
    """
    manual, duration = value["manual"], timeline_duration(value)
    length = end - start
    if slot:
        rows = manual["source_tracks"][slot]
        block = _slice_rows(rows, start, end, slot=slot)
        if not block:
            return None
        remaining = [*_slice_rows(rows, 0, start, slot=slot), *_slice_rows(rows, end, duration, at=start, slot=slot)]
        at = min(at, max([0.0, *(row["end"] for row in remaining)]))
        if abs(at - start) <= EPSILON:
            return None
        manual["source_tracks"][slot] = [*_slice_rows(remaining, 0, at, slot=slot),
            *_slice_rows(block, 0, length, at=at, slot=slot),
            *_slice_rows(remaining, at, duration, at=at + length, slot=slot)]
    else:
        at = min(at, max(0.0, duration - length))
        if abs(at - start) <= EPSILON:
            return None
        block = _time_block(manual, start, end)
        if not any(block["source_tracks"].values()):
            return None
        _follow_layer_moves(manual, start, end, at)
        _remove_time(manual, start, end)
        _insert_time(manual, block, at)
    _finish(value)
    return manual


def _trim_sequence_edge(value: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any] | None:
    start, end = _validate_range(value, payload)
    edge, slot = payload.get("edge"), payload.get("slot")
    if edge not in ("start", "end"):
        raise SourceTrackError("Choose the start or end edge")
    if "slot" in payload and (not isinstance(slot, str) or slot not in {"A", "B"} or _duration(value, slot) <= 0):
        raise SourceTrackError("Choose an existing source track A or B")
    time = _placement_time(payload, "time")
    boundary = start if edge == "start" else end
    if abs(time - boundary) <= EPSILON:
        return None
    new_start, new_end = (time, end) if edge == "start" else (start, time)
    if new_end - new_start < minimum_clip_seconds(value) - EPSILON:
        raise SourceTrackError("Keep at least one output frame")
    manual = value["manual"]
    slots = (slot,) if slot else ("A", "B")
    if not any(c["start"] < end and c["end"] > start for s in slots for c in manual["source_tracks"][s]):
        raise SourceTrackError("Select a clip before dragging its edge")
    shortening = time > start if edge == "start" else time < end
    if shortening:
        left, right = (start, time) if edge == "start" else (time, end)
        # A drag on an existing clip edge moves its fades with the edge.
        # Other clips that the range crosses still use the cut protections.
        for s in slots:
            for clip in manual["source_tracks"][s]:
                if "fade_in" not in clip and "fade_out" not in clip:
                    continue
                if abs(clip[edge] - boundary) > EPSILON or not clip["start"] < time < clip["end"]:
                    continue
                if edge == "start":
                    _trim_source_clip(clip, time, clip["end"], clip["source_start"] + time - clip["start"])
                    clip["id"] = _new_id(s)
                else:
                    _trim_source_clip(clip, clip["start"], time, clip["source_start"])
        if slot:
            manual["source_tracks"][slot] = _without_time(manual["source_tracks"][slot], left, right, slot=slot)
        else:
            _remove_time(manual, left, right)
    else:
        left, right = (time, start) if edge == "start" else (end, time)
        extended = False
        for s in slots:
            rows = manual["source_tracks"][s]
            if any(c["start"] < right - EPSILON and c["end"] > left + EPSILON for c in rows):
                raise SourceTrackError("The next clip blocks this edge. Choose one source to adjust it independently.")
            for clip in rows:
                if abs(clip[edge] - boundary) > EPSILON:
                    continue
                if edge == "start":
                    _trim_source_clip(clip, time, clip["end"], clip["source_start"] + time - start)
                else:
                    _trim_source_clip(clip, clip["start"], time, clip["source_start"])
                extended = True
        if not extended:
            raise SourceTrackError("No source footage touches this edge")
        if not slot:
            cameras = manual["sequence"]["camera_plan"]
            midpoint = start + EPSILON if edge == "start" else end - EPSILON
            camera = next((r["camera"] for r in cameras if r["start"] <= midpoint < r["end"]), _automatic_layout(value))
            manual["sequence"]["camera_plan"] = sorted([*_without_time(cameras, left, right),
                {"start": left, "end": right, "camera": camera}], key=lambda r: r["start"])
            manual["sequence"]["duration"] = max(timeline_duration(value), new_end)
    _finish(value)  # Checks media bounds and preserves each clip's own framing.
    return manual


def _overwrite_source(value: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """Replace a source zone inside the edit without changing any timeline clock.

    Together replaces A/B and their layout only in the destination window.
    Independent media, titles, mixer settings and the original transcript are
    not lifted or shifted. Captions are projected from the resulting clips by
    the existing editing transaction, including its correction remapping.
    """
    slot = payload.get("slot")
    scope = payload.get("scope", "source")
    if not isinstance(slot, str) or slot not in {"A", "B"} or _duration(value, slot) <= 0:
        raise SourceTrackError("Choose an existing source track A or B")
    if scope not in ("source", "edit"):
        raise SourceTrackError("Choose this source or Together for overwrite")
    from .track_locks import require_tracks_unlocked
    require_tracks_unlocked(value, (slot,) if scope == "source" else ("A", "B"))
    source_start = _number(payload.get("source_start"), "source_start")
    source_end = _number(payload.get("source_end"), "source_end")
    if source_start < 0 or source_end > _duration(value, slot) + EPSILON:
        raise SourceTrackError(f"The clip extends beyond source {slot}'s media")
    length = round(source_end - source_start, 9)
    if length < minimum_clip_seconds(value) - EPSILON:
        raise SourceTrackError("Select at least one output frame")
    start = _placement_time(payload, "start")
    end = round(start + length, 9)
    if end > timeline_duration(value) + EPSILON:
        raise SourceTrackError("Overwrite must fit inside the edit. Use Insert to extend it.")
    manual = value["manual"]
    for track_slot in ((slot,) if scope == "source" else ("A", "B")):
        manual["source_tracks"][track_slot] = _without_time(manual["source_tracks"][track_slot], start, end, slot=track_slot)
    manual["source_tracks"][slot].append({"id": _new_id(slot), "start": start, "end": end, "source_start": source_start})
    if scope == "edit":
        cameras = _without_time(manual["sequence"]["camera_plan"], start, end)
        manual["sequence"]["camera_plan"] = sorted([*cameras, {"start": start, "end": end, "camera": slot}], key=lambda row: row["start"])
    _finish(value)
    return manual


def _prepare_linked_edit(value: dict[str, Any], payload: dict[str, Any], action: str) -> dict[str, Any] | None:
    manual, duration = value["manual"], timeline_duration(value)
    if action == "sequence_split_all":
        time = _number(payload.get("time"), "time")
        if time < 0 or time > duration + EPSILON:
            raise SourceTrackError("Choose a split inside the edit timeline")
        changed = False
        for slot in ("A", "B"):
            clips = manual["source_tracks"][slot]
            if any(clip["start"] + EPSILON < time < clip["end"] - EPSILON for clip in clips):
                manual["source_tracks"][slot] = [*_slice_rows(clips, 0, time, slot=slot),
                                                  *_slice_rows(clips, time, duration, at=time, slot=slot)]
                changed = True
        if not changed:
            return None
    elif action in {"sequence_insert_linked", "sequence_insert_all"}:
        slot = str(payload.get("slot") or "").upper()
        if slot not in {"A", "B"} or _duration(value, slot) <= 0:
            raise SourceTrackError("Choose an existing source track A or B")
        start, end = _number(payload.get("source_start"), "source_start"), _number(payload.get("source_end"), "source_end")
        if start < 0 or end > _duration(value, slot) + EPSILON:
            raise SourceTrackError(f"The clip extends beyond source {slot}'s media")
        if end - start < minimum_clip_seconds(value) - EPSILON:
            raise SourceTrackError("Select at least one output frame")
        length = round(end - start, 9)
        block = {"duration": length, "source_tracks": {"A": [], "B": []},
                 "camera_plan": [{"start": 0, "end": length, "camera": slot}]}
        block["source_tracks"][slot] = [{"id": _new_id(slot), "start": 0, "end": length, "source_start": start}]
        at = _placement_time(payload, "start")
        if action == "sequence_insert_all":
            from .media_library import _insert_layer_time, validate_middle_insert_policy
            if at > duration:
                raise SourceTrackError("Choose an insertion point inside the current edit")
            if at < duration - 1e-9:
                validate_middle_insert_policy(value, manual, at)
                layers = _insert_layer_time(value, at, length, duration, reserved_media=0)
                for key in ("media_clips", "text_clips"):
                    if key in manual:
                        manual[key] = layers[key]
        _insert_time(manual, block, at)
    else:
        start, end = _validate_range(value, payload)
        if action == "sequence_ripple_delete":
            if manual.get("media_clips") or manual.get("text_clips"):
                from .media_library import remove_layer_time
                if (value.get("draft") or {}).get("audio_plan"):
                    raise SourceTrackError("This draft has a timed audio plan. Mixed-layer range removal is not supported for this plan; no layers were changed.")
                manual.update(remove_layer_time(value, start, end, duration))
            _remove_time(manual, start, end)
        else:
            at = _placement_time(payload)
            if action == "sequence_move_range" and payload.get("mode") == "ripple":
                return _ripple_move(value, start, end, at, payload.get("slot"))
            if action == "sequence_move_range" and abs(at - start) <= EPSILON:
                return None
            if action == "sequence_move_range" and payload.get("mode") == "overwrite":
                _overwrite_time(manual, start, end, at, payload.get("slot"))
                _finish(value)
                return manual
            block = _time_block(manual, start, end, duplicate=action == "sequence_duplicate_range")
            if action == "sequence_move_range":
                _remove_time(manual, start, end)
            _insert_time(manual, block, at)
    _finish(value)
    return manual


def _finish(value: dict[str, Any]) -> None:
    manual = value["manual"]
    sequence = manual["sequence"]
    duration = max([timeline_duration(value), *(clip["end"] for clips in manual["source_tracks"].values() for clip in clips)])
    if duration > MAX_SEQUENCE_SECONDS:
        raise SourceTrackError("The edit timeline cannot exceed 24 hours")
    old_duration = timeline_duration(value)
    sequence["duration"] = round(duration, 9)
    for slot in ("A", "B"):
        manual["source_tracks"][slot] = _validated(value, slot, manual["source_tracks"].get(slot, []))
    if duration > old_duration + EPSILON:
        camera = str((sequence.get("camera_plan") or [{}])[-1].get("camera") or "A")
        sequence.setdefault("camera_plan", []).append({"start": old_duration, "end": duration, "camera": camera})


MAX_BATCH_RANGES = 2000


def _ripple_delete_ranges(project: dict[str, Any], ranges: Any) -> dict[str, Any] | None:
    """Remove several edit-time ranges from every source track at once.

    Ranges are applied from the end of the edit backwards, so each one keeps
    the edit-time position the user approved. Edits with imported media or
    text layers use single removals, which carry their own caption and layer
    checks.
    """
    manual = project.get("manual") or {}
    if manual.get("media_clips") or manual.get("text_clips"):
        raise SourceTrackError("This edit has media or text layers. Remove these ranges one at a time with Cut out.")
    if not isinstance(ranges, list) or not ranges or len(ranges) > MAX_BATCH_RANGES:
        raise SourceTrackError(f"Choose between 1 and {MAX_BATCH_RANGES} ranges to remove")
    rows: list[tuple[float, float]] = []
    for row in ranges:
        if not isinstance(row, dict):
            raise SourceTrackError("Each range needs a start and an end")
        start, end = _number(row.get("start"), "start"), _number(row.get("end"), "end")
        if end - start < MIN_BATCH_RANGE - EPSILON:
            raise SourceTrackError("Each range must be at least 0.08 seconds")
        rows.append((start, end))
    rows.sort()
    for (_, left_end), (right_start, _) in zip(rows, rows[1:]):
        if right_start < left_end - EPSILON:
            raise SourceTrackError("Ranges to remove must not overlap")
    value, duration = materialize_sequence(project, for_edit=True)
    if rows[-1][1] > duration + EPSILON or rows[0][0] < -EPSILON:
        raise SourceTrackError("Choose ranges inside the edited timeline")
    changed = False
    for start, end in reversed(rows):
        result = _prepare_linked_edit(value, {"action": "sequence_ripple_delete", "start": start, "end": end}, "sequence_ripple_delete")
        if result is not None:
            value["manual"] = result
            changed = True
    return value["manual"] if changed else None


MIN_BATCH_RANGE = 0.08


def prepare_sequence_edit(project: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any] | None:
    """Return staged manual state, or None for a no-op; mutations are atomic."""
    action = str(payload.get("action") or "").strip().lower()
    if action not in SEQUENCE_ACTIONS:
        raise SourceTrackError("Unknown sequence edit action")
    if action in {"sequence_move", "sequence_move_range"} and payload.get("mode", "insert") not in {"insert", "overwrite", "ripple"}:
        raise SourceTrackError("Choose insert, overwrite or ripple move mode")
    if action == "sequence_move_range" and "slot" in payload:
        if payload["slot"] not in {"A", "B"} or _duration(project, payload["slot"]) <= 0:
            raise SourceTrackError("Choose an existing source track A or B")
        if payload.get("mode") not in {"overwrite", "ripple"}:
            raise SourceTrackError("Independent range moves require overwrite or ripple mode")
    if action == "sequence_reset":
        if not has_sequence(project):
            return None
        manual = copy.deepcopy(project.get("manual") or {})
        original_tracks = manual.pop("sequence").get("base_source_tracks")
        if isinstance(original_tracks, dict):
            manual["source_tracks"] = original_tracks
        else:
            manual.pop("source_tracks", None)
        return manual
    if action == "sequence_ripple_delete_ranges":
        return _ripple_delete_ranges(project, payload.get("ranges"))
    mixed_delete = action == "sequence_ripple_delete" and bool(
        (project.get("manual") or {}).get("media_clips") or (project.get("manual") or {}).get("text_clips"))
    value, duration = materialize_sequence(project, for_edit=True)
    manual = value["manual"]
    if action == "sequence_podcast_frame":
        from .podcast_framing import podcast_crop
        start, end = _validate_range(value, payload)
        crop = podcast_crop(value, {**payload, "start": start, "end": end})
        payload = {"action": "sequence_crop", "slot": "A", "start": start, "end": end, **crop}
        action = "sequence_crop"
    initial_tracks = copy.deepcopy(manual["source_tracks"])
    if action == "sequence_overwrite":
        return _overwrite_source(value, payload)
    if action == "sequence_trim_edge":
        return _trim_sequence_edge(value, payload)
    if action == "sequence_close_gaps":
        slot = payload.get("slot")
        if "slot" in payload and (not isinstance(slot, str) or slot not in {"A", "B"} or _duration(value, slot) <= 0):
            raise SourceTrackError("Choose an existing source track A or B")
        result = _close_sequence_gaps(value, slot)
        if result is not None and not slot:
            # Check the original selection before materialization can change
            # its geometry. A no-op must remain available without new history.
            _validate_gap_caption_state(project, result)
        return result
    if action in {"sequence_source_restore", "sequence_source_remove"}:
        from .source_review import prepare_source_review
        return prepare_source_review(value, payload)
    if action in {"sequence_ripple_delete", "sequence_split_all", "sequence_move_range", "sequence_duplicate_range", "sequence_insert_linked", "sequence_insert_all"}:
        result = _prepare_linked_edit(value, payload, action)
        if result is not None and mixed_delete:
            start, end = _number(payload.get("start"), "start"), _number(payload.get("end"), "end")
            _validate_mixed_delete_captions(project, result, start, end)
        return result
    if action == "sequence_layout":
        start, end = _validate_range(value, payload)
        camera = str(payload.get("layout") or "").strip()
        if camera == "auto":
            camera = _automatic_layout(value)
        if camera not in SEQUENCE_LAYOUTS:
            raise SourceTrackError("Unknown source layout")
        if camera in {"B", "camera", "stacked", "side_by_side", "pip"} and not (project.get("sources") or {}).get("B"):
            raise SourceTrackError("Add a second source before using this layout")
        updated = []
        for row in manual["sequence"].get("camera_plan") or []:
            if row["end"] <= start or row["start"] >= end:
                updated.append(row)
            else:
                if row["start"] < start:
                    updated.append({**row, "end": start})
                if row["end"] > end:
                    updated.append({**row, "start": end})
        updated.append({"start": start, "end": end, "camera": camera})
        manual["sequence"]["camera_plan"] = sorted(updated, key=lambda row: (row["start"], row["end"]))
        return manual
    slot = str(payload.get("slot") or "").upper()
    if slot not in {"A", "B"} or _duration(project, slot) <= 0:
        raise SourceTrackError("Choose an existing source track A or B")
    clips = _validated(value, slot, manual["source_tracks"][slot])
    if action == "sequence_move" and payload.get("mode") == "ripple":
        clip = next((clip for clip in clips if clip["id"] == payload.get("clip_id")), None)
        if clip is None:
            raise SourceTrackError("The clip changed; select it again")
        return _ripple_move(value, clip["start"], clip["end"], _placement_time(payload, "start"), slot)
    if action == "sequence_clip_audio":
        clip = next((clip for clip in clips if clip["id"] == payload.get("clip_id")), None)
        if clip is None:
            raise SourceTrackError("The clip changed; select it again")
        fields = SOURCE_SOUND_FIELDS.intersection(payload)
        enabled = payload.get("audio_enabled")
        if not fields or (enabled is not None and not isinstance(enabled, bool)):
            raise SourceTrackError("Set audio_enabled to true, false or null (project default)")
        if (enabled is not None or fields != {"audio_enabled"}) and not value["sources"][slot].get("has_audio"):
            raise SourceTrackError(f"Source {slot} has no audio track")
        for key in fields:
            if key == "audio_enabled" and enabled is None:
                clip.pop(key, None)
            else:
                clip[key] = payload[key]  # _finish validates and omits neutral levels.
    elif action == "sequence_clip_picture":
        clip = next((clip for clip in clips if clip["id"] == payload.get("clip_id")), None)
        if clip is None:
            raise SourceTrackError("The clip changed. Select it again.")
        if not isinstance(payload.get("picture"), dict):
            raise SourceTrackError("Choose picture settings for the selected clip.")
        try:
            picture = clip_picture(clip.get("picture", {}), patch=payload["picture"])
        except GradingError as exc:
            raise SourceTrackError(str(exc)) from exc
        if picture:
            clip["picture"] = picture
        else:
            clip.pop("picture", None)
    elif action == "sequence_speed":
        speed = _number(payload.get("speed"), "speed")
        if not 0.25 <= speed <= 4:
            raise SourceTrackError("Picture speed must be between 0.25 and 4")
        clip = next((clip for clip in clips if clip["id"] == payload.get("clip_id")), None)
        if clip is None:
            raise SourceTrackError("The clip changed; select it again")
        clip.update(video_speed=speed, video_source_start=clip.get("video_source_start", clip["source_start"]))
    elif action == "sequence_crop":
        start, end = _validate_range(value, payload)
        crop = {key: _number(payload.get(key), key) for key in ("x", "y", "zoom")}
        selected = _slice_rows(clips, start, end, at=start, slot=slot)
        if not selected:
            raise SourceTrackError("Select footage in this source before changing its framing")
        for clip in selected:
            clip["crop"] = crop
        clips = [*_slice_rows(clips, 0, start, slot=slot), *selected,
                 *_slice_rows(clips, end, duration, at=end, slot=slot)]
    elif action == "sequence_split":
        time = _number(payload.get("time"), "time")
        if any(abs(time - clip[edge]) <= EPSILON for clip in clips for edge in ("start", "end")):
            return None
        clip = next((clip for clip in clips if clip["start"] < time < clip["end"]), None)
        if clip is None:
            raise SourceTrackError("There is no source clip at the playhead")
        clips.append({**_source_piece(clip, time, clip["end"]), "id": _new_id(slot)})
        clips[clips.index(clip)] = _source_piece(clip, clip["start"], time)
    elif action == "sequence_remove_range":
        start, end = _validate_range(value, payload)
        updated = []
        for clip in clips:
            if clip["end"] <= start or clip["start"] >= end:
                updated.append(clip)
                continue
            if clip["start"] < start:
                updated.append(_source_piece(clip, clip["start"], start))
            if clip["end"] > end:
                updated.append({**_source_piece(clip, end, clip["end"]),
                                "id": _new_id(slot) if clip["start"] < start else clip["id"]})
        clips = updated
    else:
        if action == "sequence_insert":
            source_start = _number(payload.get("source_start"), "source_start")
            source_end = _number(payload.get("source_end"), "source_end")
            clip = {"id": _new_id(slot), "source_start": source_start, "start": 0.0, "end": source_end - source_start}
        else:
            clip = next((clip for clip in clips if clip["id"] == payload.get("clip_id")), None)
            if clip is None:
                raise SourceTrackError("The clip changed; select it again")
            if action != "sequence_duplicate":
                clips = [item for item in clips if item["id"] != clip["id"]]
            clip = copy.deepcopy(clip)
            if action == "sequence_duplicate":
                clip["id"] = _new_id(slot)
                if "caption_origin" in clip:
                    clip["caption_origin"] = clip["id"]
        start = _number(payload.get("start"), "start")
        if start < 0 or start > MAX_SEQUENCE_SECONDS:
            raise SourceTrackError("Place clips between zero and 24 hours")
        if action == "sequence_trim":
            source_start = _number(payload.get("source_start"), "source_start")
            _trim_source_clip(clip, start, _number(payload.get("end"), "end"), source_start)
            clips.append(clip)
        else:
            clip.update(end=start + clip["end"] - clip["start"], start=start)
            overlap = any(item["start"] < clip["end"] - EPSILON and item["end"] > start + EPSILON for item in clips)
            if action == "sequence_move" and payload.get("mode") == "overwrite":
                clips = [*_without_time(clips, start, clip["end"], slot=slot), clip]
            elif overlap and action in {"sequence_move", "sequence_duplicate", "sequence_insert"}:
                clips = _insert_at(clips, clip, slot)
            else:
                clips.append(clip)
    manual["source_tracks"][slot] = clips
    _finish(value)
    if manual["source_tracks"] == initial_tracks:
        return None
    return manual
