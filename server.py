from __future__ import annotations

import copy
import hashlib
import http.client
import json
import math
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from pathlib import Path
from typing import Any

from flask import Flask, Response, current_app, has_app_context, g, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import BadRequest, HTTPException, RequestEntityTooLarge

from cutroom import __version__, __version_label__
from cutroom.config import ROOT, Settings, load_settings
from cutroom.ai_runtime import AIRuntime, ollama_environment, resolve_ollama_executable, open_ollama, read_ollama_json
from cutroom.director import analyze_project, refine_project
from cutroom.edit_styles import UnknownEditStyle, get_edit_style, public_edit_styles, public_style_families
from cutroom.editing import ManualEditError, apply_manual_edit, apply_source_review_edit, strip_private_edit_history
from cutroom.reel_proposals import reel_proposal
from cutroom.project_versions import VersionError
from cutroom.grading import LUT_MAX_BYTES, GradingError, lut_path, normalize_color, normalize_keyframes, save_lut
from cutroom.posting_kit import PostingKitError, PostingKitUnavailable, ai_posting_kit, build_posting_kit
from cutroom.auto_style import recommend_style
from cutroom.clip_board import ClipBoardError, build_clip_board, DEFAULT_COUNT as DEFAULT_CLIP_COUNT, DEFAULT_LENGTH as DEFAULT_CLIP_LENGTH
from cutroom.ai_draft_proposals import ai_draft_proposal, ai_draft_review_status
from cutroom.review_candidates import media_identity as source_review_media_identity, checked_source_candidate
from cutroom.sequence import SEQUENCE_ACTION_FIELDS, SOURCE_SOUND_FIELDS, editor_sequence_snapshot
from cutroom.source_b_attachment import reviewed_a_generation
from cutroom.source_tracks import SourceTrackError, TimelineVersionError, validate_sequence_version
from cutroom.timeline_bindings import (
    ID_ACTIONS, PUBLIC_BINDING_ERROR, TimelineBindingError, build_timeline_bindings, primary_track_binding,
)
from cutroom.caption_items import CAPTION_ACTION_FIELDS, apply_corrections, corrections
from cutroom.caption_alternatives import register as register_caption_alternative, review as review_caption_alternative, status as caption_alternative_status
from cutroom.composition import CHROMA_KEY_ACTION_FIELDS, chroma_background_asset, chroma_source, chroma_video_source, source_chroma_key
from cutroom.effects import build_chroma_key_nodes, chroma_key_capability
from cutroom.stabilization import StabilizationError, stabilization_capability
from cutroom.stabilization_assets import pinned_stabilization_source, prepare_stabilized_asset, stabilization_clip
from cutroom.track_locks import TrackLockedError, require_tracks_unlocked
from cutroom.intelligence import story_ai_status
from cutroom.cloud_ai import ConnectionStore, CloudAIError, enabled as cloud_enabled, require_connection
from cutroom.manual_start import start_manual_draft
from cutroom.retained_edit import retained_edit_status, resume_retained_edit, has_retained_edit, public_retained_edit_issue
from cutroom.local_models import (
    OLLAMA_INSTALL_URL, catalog as local_model_catalog,
    install_transcription, supported_install,
)
from cutroom.audio import analyze_audio
from cutroom.captions import (
    normalize_caption_accent,
    CAPTION_POSITION_CHOICES,
    CAPTION_SCALE_RANGE,
    CAPTION_STYLE_CHOICES,
    CAPTION_WORDS_PER_LINE_RANGE,
)
from cutroom.jobs import JobAdmissionError, JobCancelled, JobContext, JobManager
from cutroom.frame_rates import validate_export_fps, validate_export_resolution
from cutroom.media import VIDEO_EXTENSIONS, MediaProbeUnavailableError, UploadTooLargeError, copy_upload, create_proxy, extract_thumbnails, probe_media
from cutroom.media_library import (
    ASSET_ID_RE, MAX_ASSETS, MEDIA_ACTION_FIELDS, AssetUploadReservation, MediaLibraryError,
    asset_kind, asset_size_limit, prepare_asset, probe_asset, safe_asset_path,
)
from cutroom.project_copy import ProjectCopyCoordinator, ProjectCopyError
from cutroom.projects import ProjectStateError, ProjectStore, apply_automatic_name, display_name, name_from_source
from cutroom.text_clips import MAX_CAPTION_IMPORT_BYTES, TEXT_ACTION_FIELDS
from cutroom.layer_tracks import LayerTrackError, validate_layer_tracks, require_layer_tracks_unlocked, require_layer_asset_unlocked
from cutroom.layer_selection import LAYER_ACTION_FIELDS, UnchangedLayerSelection, group_duplicate_receipt
from cutroom.group_split import group_split_receipt
from cutroom.group_join import group_join_receipt
from cutroom.range_export import RangeExportError
from cutroom.review_markers import MarkerError, apply_marker
from cutroom.manual_clips import ManualClipError, apply_manual_clip, public_view as manual_clip_view, require_exportable as require_exportable_clip
from cutroom.render import _dimensions as render_dimensions, _effective_audio_slot as render_audio_slot, resolve_export_range, InsufficientStorageError, LayoutCoverageError, available_encoders, ensure_render_storage, project_caption_items, caption_preview_scene, render_project, require_layout_coverage
from cutroom.utils import sanitize_filename
from cutroom.interchange import build_edl, build_fcpxml
from cutroom.caption_translation import LANGUAGES as TRANSLATION_LANGUAGES, TranslationUnavailable, translate_project_captions
from cutroom.upload_storage import CHUNK_BYTES, UploadStorage, UploadStorageError, is_storage_full
from cutroom.upload_transport import LEGACY_ASSET_UPLOAD_BYTES, MULTIPART_ALLOWANCE_BYTES
from cutroom.native_paths import native_io_path
from cutroom.vision import VISION_ANALYSIS_VERSION, analyze_faces_and_embedded_camera, normalized_vision_sample_count


JSON_BODY_LIMIT = 1024 * 1024
UPLOAD_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{16,128}")
UPLOAD_TRANSACTION_TTL_SECONDS = 10 * 60
MAX_UPLOAD_TRANSACTIONS = 512
SOURCE_TRACK_EDIT_FIELDS = {
    "track_split": {"slot", "time"},
    "track_remove_range": {"slot", "start", "end"},
    "track_restore_range": {"slot", "start", "end"},
    "track_move": {"slot", "clip_id", "start"},
    "track_trim": {"slot", "clip_id", "start", "end", "source_start"},
    "track_reset": {"slot"},
}
JSON_BODY_ENDPOINTS = {
    "fill_upload_local",
    "start_edit_proxy",
    "clip_posting_kit",
    "caption_translation",
    "review_ai_draft",
    "retained_edit_resume",
    "create_project_copy",
    "save_project_version",
    "delete_project_version",
    "restore_project_version",
    "cancel_project_copy",
    "repair_asset_preview",
    "create_project",
    "patch_project",
    "manual_edit",
    "write_review_marker",
    "write_manual_clip",
    "review_reel_candidate",
    "import_caption_alternative",
    "generate_caption_alternative",
    "generate_manual_transcript_job",
    "refresh_captions_job",
    "run_director",
    "refine",
    "render",
    "cancel_job",
    "install_model",
    "prepare_ai_runtime",
    "save_transcription_engine",
    "review_director_request",
    "stabilize_source",
    "preflight_upload",
}
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
FOREGROUND_JOB_KINDS = {"director", "refine", "render", "caption_alternative", "manual_transcript", "caption_refresh"}
INSTANCE_PROTOCOL_VERSION = 1
INSTANCE_RESPONSE_LIMIT = 4 * 1024
LEGACY_SYSTEM_RESPONSE_LIMIT = 256 * 1024
SETTINGS_FIELDS = {
    "workflow",
    "edit_style",
    "goal",
    "aspect",
    "pace",
    "target_duration",
    "duration_mode",
    "layout",
    "audio_source",
    "quality",
    "resolution",
    "fps",
    "auto_reframe",
    "editorial_effects",
    "captions",
    "burn_captions",
    "caption_style",
    "caption_position",
    "caption_scale",
    "caption_words_per_line",
    "caption_accent",
    "spoken_language",
    "performance_mode",
    "visual_ai",
    "audio_cleanup",
    "instruction",
    "source_context",
    "output_count",
    "source_continuity",
    "allow_extractive_rough_cut",
}
AUDIO_CLEANUP_FIELDS = {
    "preset",
    "silence_action",
    "silence_min_seconds",
    "silence_threshold_dbfs",
    "silence_keep_seconds",
    "max_remove_ratio",
    "quiet_action",
    "quiet_gain_db",
    "loud_action",
    "loud_gain_db",
    "normalize",
    "target_lufs",
}


class ServerStartupError(RuntimeError):
    """A local server startup failure that should be shown without a traceback."""
SETTING_CHOICES = {
    "workflow": {"ai", "manual"},
    "goal": {"short", "youtube", "podcast", "clean"},
    "aspect": {"9:16", "16:9", "1:1", "4:5", "source"},
    "pace": {"gentle", "balanced", "dynamic"},
    "layout": {"auto", "A", "B", "screen", "camera", "stacked", "side_by_side", "pip", "embedded_stack"},
    "audio_source": {"A", "B"},
    "quality": {"fast", "balanced", "quality"},
    "resolution": {"720", "1080", "1440", "2160"},
    "performance_mode": {"auto", "lite", "balanced", "quality"},
    "visual_ai": {"auto", "on", "off"},
    "caption_style": CAPTION_STYLE_CHOICES,
    "caption_position": CAPTION_POSITION_CHOICES,
}
AUDIO_CLEANUP_CHOICES = {
    "preset": {"natural", "clean", "tight"},
    "silence_action": {"keep", "shorten", "remove"},
    "quiet_action": {"keep", "boost"},
    "loud_action": {"keep", "lower"},
}
AUDIO_CLEANUP_RANGES = {
    "silence_min_seconds": (0.25, 8.0),
    "silence_threshold_dbfs": (-72.0, -18.0),
    "silence_keep_seconds": (0.08, 2.0),
    "max_remove_ratio": (0.02, 0.70),
    "quiet_gain_db": (0.0, 10.0),
    "loud_gain_db": (-10.0, 0.0),
    "target_lufs": (-24.0, -10.0),
}


class APIInputError(ValueError):
    def __init__(self, code: str, message: str, status: int = 400, **details: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details


def _host_name(value: str) -> str | None:
    try:
        return urllib.parse.urlsplit(f"//{value}").hostname
    except ValueError:
        return None


def _is_loopback_host(value: str | None) -> bool:
    if not value:
        return False
    clean = value.lower().rstrip(".")
    if clean == "localhost":
        return True
    try:
        import ipaddress

        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def _origin_matches_request(origin: str) -> bool:
    try:
        source = urllib.parse.urlsplit(origin)
        target = urllib.parse.urlsplit(f"{request.scheme}://{request.host}")
        source_port = source.port or (443 if source.scheme == "https" else 80)
        target_port = target.port or (443 if target.scheme == "https" else 80)
    except ValueError:
        return False
    if source.scheme not in {"http", "https"} or source.hostname is None or target.hostname is None:
        return False
    return (
        source.scheme == target.scheme
        and source.hostname.lower().rstrip(".") == target.hostname.lower().rstrip(".")
        and source_port == target_port
    )


def _validate_json_sanity(value: Any, *, depth: int = 0) -> None:
    if depth > 8:
        raise APIInputError("invalid_json", "JSON nesting is too deep.")
    if isinstance(value, dict):
        if len(value) > 128:
            raise APIInputError("invalid_json", "JSON object contains too many fields.")
        for key, item in value.items():
            if not isinstance(key, str) or len(key) > 80:
                raise APIInputError("invalid_json", "JSON field names must be short strings.")
            _validate_json_sanity(item, depth=depth + 1)
        return
    if isinstance(value, list):
        if len(value) > 1000:
            raise APIInputError("invalid_json", "JSON array contains too many items.")
        for item in value:
            _validate_json_sanity(item, depth=depth + 1)
        return
    if isinstance(value, str):
        if len(value) > 20_000:
            raise APIInputError("invalid_json", "JSON string is too long.")
        return
    if value is None or isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        try:
            valid_number = math.isfinite(float(value)) and abs(value) <= 1_000_000_000_000
        except (OverflowError, ValueError):
            valid_number = False
        if not valid_number:
            raise APIInputError("invalid_json", "JSON contains an invalid number.")
        return
    raise APIInputError("invalid_json", "JSON contains an unsupported value.")


def _json_object(*, caption_import: bool = False) -> dict[str, Any]:
    if request.content_length == 0:
        return {}
    if request.content_length is None and not request.is_json:
        return {}
    if not request.is_json:
        raise APIInputError("json_required", "This endpoint accepts a JSON object.", 415)
    try:
        payload = request.get_json(silent=False)
    except BadRequest as exc:
        raise APIInputError("invalid_json", "Request body is not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise APIInputError("invalid_json_type", "JSON request body must be an object.")
    if caption_import and payload.get("action") == "text_import" and isinstance(payload.get("content"), str):
        try:
            content_bytes = len(payload["content"].encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise APIInputError("invalid_field", "Caption file must contain valid Unicode.") from exc
        if content_bytes > MAX_CAPTION_IMPORT_BYTES:
            raise APIInputError("invalid_field", "Caption files must be no larger than 1 MiB.")
        _validate_json_sanity({key: value for key, value in payload.items() if key != "content"})
    else:
        _validate_json_sanity(payload)
    return payload


def _reject_unknown_fields(payload: dict[str, Any], allowed: set[str]) -> None:
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise APIInputError("unknown_field", f"Unsupported JSON field: {unknown[0]}")


def _require_optional_string(payload: dict[str, Any], key: str, *, max_length: int) -> None:
    if key in payload and (not isinstance(payload[key], str) or len(payload[key]) > max_length):
        raise APIInputError("invalid_field", f"{key} must be a string of at most {max_length} characters.")


def _validate_language(value: Any, key: str) -> None:
    if not isinstance(value, str) or not re_safe_language(value):
        raise APIInputError("invalid_field", f"{key} must be auto or a short language code such as en or he.")


def _validate_finite_number(
    value: Any,
    key: str,
    *,
    minimum: float,
    maximum: float,
    allow_none: bool = False,
) -> None:
    if allow_none and value is None:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise APIInputError("invalid_field", f"{key} must be a number between {minimum:g} and {maximum:g}.")
    number = float(value)
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise APIInputError("invalid_field", f"{key} must be between {minimum:g} and {maximum:g}.")


def _validate_settings_payload(payload: dict[str, Any]) -> None:
    _reject_unknown_fields(payload, SETTINGS_FIELDS)
    if "output_count" in payload and (type(payload["output_count"]) is not int or not 1 <= payload["output_count"] <= 10):
        raise APIInputError("invalid_field", "output_count must be an integer between 1 and 10; this generation currently supports one output.")
    if "source_continuity" in payload and payload["source_continuity"] not in ("unspecified", "required", "cuts_allowed"):
        raise APIInputError("invalid_field", "source_continuity must be unspecified, required or cuts_allowed.")
    if "fps" in payload:
        try:
            validate_export_fps(payload["fps"])
        except ValueError as exc:
            raise APIInputError("invalid_field", str(exc)) from exc
    string_limits = {
        "workflow": 16,
        "edit_style": 40,
        "goal": 24,
        "pace": 24,
        "instruction": 8000,
        "source_context": 600,
        "aspect": 16,
        "layout": 32,
        "resolution": 16,
        "quality": 24,
        "audio_source": 8,
        "spoken_language": 24,
        "performance_mode": 24,
        "visual_ai": 8,
        "caption_style": 16,
        "caption_position": 16,
        "caption_accent": 8,
    }
    for key, limit in string_limits.items():
        _require_optional_string(payload, key, max_length=limit)
    if "edit_style" in payload:
        try:
            get_edit_style(payload["edit_style"], strict=True)
        except UnknownEditStyle as exc:
            raise APIInputError("invalid_edit_style", f"Unknown edit style: {exc}") from exc
    for key, choices in SETTING_CHOICES.items():
        if key in payload and payload[key] not in choices:
            raise APIInputError("invalid_field", f"{key} has an unsupported value.")
    if "spoken_language" in payload:
        _validate_language(payload["spoken_language"], "spoken_language")
    for key in ("auto_reframe", "editorial_effects", "captions", "burn_captions", "allow_extractive_rough_cut"):
        if key in payload and not isinstance(payload[key], bool):
            raise APIInputError("invalid_field", f"{key} must be a boolean.")
    if payload.get("caption_accent") and not normalize_caption_accent(payload["caption_accent"]):
        raise APIInputError("invalid_field", "caption_accent must be a colour like #FFD400, or empty.")
    if "caption_scale" in payload:
        value = payload["caption_scale"]
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not CAPTION_SCALE_RANGE[0] <= value <= CAPTION_SCALE_RANGE[1]
        ):
            raise APIInputError(
                "invalid_field",
                "caption_scale must be an integer percentage between "
                f"{CAPTION_SCALE_RANGE[0]} and {CAPTION_SCALE_RANGE[1]}.",
            )
    if "caption_words_per_line" in payload:
        value = payload["caption_words_per_line"]
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not CAPTION_WORDS_PER_LINE_RANGE[0] <= value <= CAPTION_WORDS_PER_LINE_RANGE[1]
        ):
            raise APIInputError(
                "invalid_field",
                "caption_words_per_line must be an integer between "
                f"{CAPTION_WORDS_PER_LINE_RANGE[0]} and {CAPTION_WORDS_PER_LINE_RANGE[1]}.",
            )
    if "duration_mode" in payload and payload["duration_mode"] not in ("target", "style"):
        raise APIInputError("invalid_field", "duration_mode must be target or style.")
    if "target_duration" in payload:
        value = payload["target_duration"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < float(value) <= 86_400:
            raise APIInputError("invalid_field", "target_duration must be between 0 and 86400 seconds.")
    if "audio_cleanup" in payload:
        cleanup = payload["audio_cleanup"]
        if not isinstance(cleanup, dict):
            raise APIInputError("invalid_field", "audio_cleanup must be an object.")
        _reject_unknown_fields(cleanup, AUDIO_CLEANUP_FIELDS)
        for key, choices in AUDIO_CLEANUP_CHOICES.items():
            if key in cleanup and cleanup[key] not in choices:
                raise APIInputError("invalid_field", f"audio_cleanup.{key} has an unsupported value.")
        if "normalize" in cleanup and not isinstance(cleanup["normalize"], bool):
            raise APIInputError("invalid_field", "audio_cleanup.normalize must be a boolean.")
        for key, (minimum, maximum) in AUDIO_CLEANUP_RANGES.items():
            if key in cleanup:
                _validate_finite_number(
                    cleanup[key],
                    f"audio_cleanup.{key}",
                    minimum=minimum,
                    maximum=maximum,
                    allow_none=key == "silence_threshold_dbfs",
                )


def _validate_manual_payload(payload: dict[str, Any]) -> None:
    _reject_unknown_fields(payload, {"cuts", "keep_ranges", "camera_plan", "crop", "color", "keyframes"})
    try:
        if "color" in payload:
            normalize_color(payload["color"], strict=True)
        if "keyframes" in payload:
            normalize_keyframes(payload["keyframes"], strict=True)
    except GradingError as error:
        raise APIInputError("invalid_field", str(error)) from error
    for key in ("cuts", "keep_ranges", "camera_plan"):
        if key not in payload:
            continue
        rows = payload[key]
        if not isinstance(rows, list) or len(rows) > 500 or any(not isinstance(item, dict) for item in rows):
            raise APIInputError("invalid_field", f"{key} must be an array of at most 500 objects.")
        for item in rows:
            if set(item) - ({"start", "end", "reason", "camera", "layout"} if key == "camera_plan" else {"start", "end", "reason"}):
                raise APIInputError("invalid_field", f"{key} contains an unsupported field.")
            if "start" not in item or "end" not in item:
                raise APIInputError("invalid_field", f"{key} entries require start and end.")
            _validate_finite_number(item["start"], f"{key}.start", minimum=0.0, maximum=604_800.0)
            _validate_finite_number(item["end"], f"{key}.end", minimum=0.0, maximum=604_800.0)
            if float(item["end"]) <= float(item["start"]):
                raise APIInputError("invalid_field", f"{key} entries must end after they start.")
            if "reason" in item and (not isinstance(item["reason"], str) or len(item["reason"]) > 240):
                raise APIInputError("invalid_field", f"{key}.reason must be a short string.")
            if key == "camera_plan":
                layout = item.get("camera", item.get("layout"))
                if layout not in {"A", "B", "screen", "camera", "stacked", "side_by_side", "pip", "embedded_stack"}:
                    raise APIInputError("invalid_field", "camera_plan entries require a supported camera or layout.")
    if "crop" in payload and not isinstance(payload["crop"], dict):
        raise APIInputError("invalid_field", "crop must be an object.")
    if isinstance(payload.get("crop"), dict):
        crop = payload["crop"]
        if set(crop) - {"A", "B"}:
            raise APIInputError("invalid_field", "crop accepts only source A or B.")
        for slot, values in crop.items():
            if not isinstance(values, dict) or set(values) - {"x", "y", "zoom"}:
                raise APIInputError("invalid_field", f"crop.{slot} must contain only x, y and zoom.")
            for key in ("x", "y"):
                if key in values:
                    _validate_finite_number(values[key], f"crop.{slot}.{key}", minimum=0.0, maximum=1.0)
            if "zoom" in values:
                _validate_finite_number(values["zoom"], f"crop.{slot}.zoom", minimum=1.0, maximum=3.0)


def _safe_project_child(project_root: Path, relative: Any) -> Path | None:
    if not isinstance(relative, str) or not relative:
        return None
    root = project_root.resolve()
    # Project files are portable between Windows/Linux releases. Treat either
    # separator as a path boundary before the containment check.
    candidate = (root / relative.replace("\\", "/")).resolve()
    return candidate if root in candidate.parents else None


def _cleanup_old_source(project_root: Path, slot: str, source: Any, keep: Path | None = None) -> None:
    if not isinstance(source, dict):
        return
    keep = keep.resolve() if keep is not None else None
    for key in ("relative_path", "preview_relative_path"):
        path = _safe_project_child(project_root, source.get(key))
        if path is not None and path != keep:
            path.unlink(missing_ok=True)
    thumbnails = project_root / "cache" / f"thumbnails-{slot}"
    if thumbnails.is_dir():
        shutil.rmtree(thumbnails)
    from cutroom.edit_proxy import remove_proxies

    remove_proxies(project_root, slot)


_SCREEN_SOURCE_HINTS = frozenset({
    "capture", "desktop", "display", "game", "gameplay", "monitor", "obs", "screen", "screencast",
})
_CAMERA_SOURCE_HINTS = frozenset({
    "cam", "camera", "face", "facecam", "iphone", "phone", "selfie", "talking", "webcam",
})
_SOURCE_MIXER_LAYOUTS = frozenset({"auto", "screen", "camera", "stacked", "side_by_side", "pip"})


def _source_role_scores(source: dict[str, Any]) -> tuple[float, float]:
    """Return deterministic screen/camera evidence without pretending it is AI certainty."""

    name = Path(str(source.get("name") or "")).stem.casefold()
    tokens = set(re.findall(r"[a-z0-9]+", name))
    # Compound names such as ``face-cam`` and ``screenrecording`` are common.
    compact = "".join(tokens)
    screen_score = float(len(tokens & _SCREEN_SOURCE_HINTS) * 3)
    camera_score = float(len(tokens & _CAMERA_SOURCE_HINTS) * 3)
    if "screen" in compact or "gameplay" in compact or "screencast" in compact:
        screen_score += 3.0
    if "facecam" in compact or "webcam" in compact or "selfie" in compact:
        camera_score += 3.0

    try:
        width = max(0.0, float(source.get("width") or 0))
        height = max(0.0, float(source.get("height") or 0))
    except (TypeError, ValueError):
        width = height = 0.0
    if width > 0 and height > 0:
        ratio = width / height
        if ratio >= 1.45:
            screen_score += 1.5
        elif ratio <= 0.82:
            camera_score += 1.25
    return screen_score, camera_score


def _inferred_source_mixer(project: dict[str, Any]) -> dict[str, Any]:
    """Suggest stable roles from filenames and shape, falling back to upload order."""

    sources = project.get("sources") or {}
    source_a = sources.get("A") if isinstance(sources.get("A"), dict) else None
    source_b = sources.get("B") if isinstance(sources.get("B"), dict) else None
    if not source_a or not source_b:
        return {"screen_slot": "A", "camera_slot": "B", "primary_role": "screen", "audio_slot": "A"}

    a_screen, a_camera = _source_role_scores(source_a)
    b_screen, b_camera = _source_role_scores(source_b)
    a_as_screen = a_screen + b_camera
    b_as_screen = b_screen + a_camera
    if b_as_screen > a_as_screen:
        screen_slot, camera_slot = "B", "A"
    else:
        screen_slot, camera_slot = "A", "B"

    audio_slot = "A"
    if not source_a.get("has_audio") and source_b.get("has_audio"):
        audio_slot = "B"
    return {
        "screen_slot": screen_slot,
        "camera_slot": camera_slot,
        "primary_role": "screen",
        "audio_slot": audio_slot,
        # New vertical stacks put the camera above the larger screen panel.
        "first_slot": camera_slot if str((project.get("settings") or {}).get("aspect") or "9:16") == "9:16" else "A",
    }


def _preserved_source_mixer(project: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any] | None:
    """Keep still-valid user routing while invalidating synchronization to replaced media."""

    screen_slot = str(previous.get("screen_slot") or "").upper()
    camera_slot = str(previous.get("camera_slot") or "").upper()
    if {screen_slot, camera_slot} != {"A", "B"}:
        return None
    sources = project.get("sources") or {}
    if not all(isinstance(sources.get(slot), dict) for slot in ("A", "B")):
        return None
    primary_role = str(previous.get("primary_role") or "screen").lower()
    if primary_role not in {"screen", "camera"}:
        primary_role = "screen"
    vertical = str((project.get("settings") or {}).get("aspect") or "9:16") == "9:16"
    default_first_slot = camera_slot if vertical else "A"
    first_slot = str(previous.get("first_slot") or default_first_slot).upper()
    if first_slot not in {"A", "B"}:
        first_slot = default_first_slot
    audio_slot = str(previous.get("audio_slot") or "A").upper()
    if audio_slot not in {"A", "B"} or not (sources.get(audio_slot) or {}).get("has_audio"):
        audio_slot = (
            "A" if (sources.get("A") or {}).get("has_audio")
            else "B" if (sources.get("B") or {}).get("has_audio")
            else "A"
        )
    mixer: dict[str, Any] = {
        "screen_slot": screen_slot,
        "camera_slot": camera_slot,
        "primary_role": primary_role,
        "audio_slot": audio_slot,
        "first_slot": first_slot,
    }
    default_layout = str(previous.get("default_layout") or "").lower()
    if default_layout in _SOURCE_MIXER_LAYOUTS:
        mixer["default_layout"] = default_layout
    if previous.get("stack_fit") in {"cover", "contain"}:
        mixer["stack_fit"] = previous["stack_fit"]
    from cutroom.creator_layout import controls
    mixer.update(controls(previous))
    return mixer


def _anchor_tracked_layers_before_source_change(project: dict[str, Any], slot: str) -> None:
    """Retain the validated legacy edit clock before B invalidates its draft."""
    manual = project.get("manual") or {}
    if slot != "B" or "layer_tracks" not in manual or "sequence" in manual:
        return
    validate_layer_tracks(project)
    from cutroom.sequence import materialize_sequence
    anchored, _ = materialize_sequence(project)
    for key in ("sequence", "source_tracks"):
        manual[key] = copy.deepcopy(anchored["manual"][key])


def _reset_manual_after_source_change(
    project: dict[str, Any],
    slot: str,
    *,
    replacing: bool = False,
) -> None:
    """Drop decisions that are no longer anchored to the current footage.

    Source A owns the edit timeline, so replacing it invalidates every manual
    time range. Source B can change without invalidating A's cuts, but its
    framing, crop, synchronization and undo history must not leak to the new
    camera/screen recording.
    """

    previous = project.get("manual") if isinstance(project.get("manual"), dict) else {}
    keep_a_timeline = slot == "B"
    crop = previous.get("crop") if isinstance(previous.get("crop"), dict) else {}
    previous_cuts = previous.get("cuts") if isinstance(previous.get("cuts"), list) else []
    previous_keeps = previous.get("keep_ranges") if isinstance(previous.get("keep_ranges"), list) else []
    restored_ranges = previous.get("keeps") if isinstance(previous.get("keeps"), list) else []
    previous_mixer = previous.get("source_mixer") if isinstance(previous.get("source_mixer"), dict) else {}
    had_embedded_camera = isinstance(previous.get("embedded_camera"), dict)
    preserve_replaced_b = slot == "B" and replacing
    source_mixer = _preserved_source_mixer(project, previous_mixer) if preserve_replaced_b else None
    if source_mixer is None:
        source_mixer = _inferred_source_mixer(project)

    project["manual"] = {
        "cuts": list(previous_cuts) if keep_a_timeline else [],
        "keep_ranges": list(previous_keeps) if keep_a_timeline else [],
        "keeps": list(restored_ranges) if keep_a_timeline else [],
        "camera_plan": [],
        "camera_overrides": [],
        "source_mixer": source_mixer,
        "crop": {"A": dict(crop["A"])} if keep_a_timeline and isinstance(crop.get("A"), dict) else {},
        "history": {"undo_count": 0, "redo_count": 0},
    }
    # The grade is a look for the whole program, not tied to one recording.
    if isinstance(previous.get("color"), dict):
        project["manual"]["color"] = copy.deepcopy(previous["color"])
    previous_keys = previous.get("chroma_key")
    if isinstance(previous_keys, dict):
        retained_keys = {key: copy.deepcopy(value) for key, value in previous_keys.items()
                         if key != slot and chroma_video_source(project, key)}
        if retained_keys:
            project["manual"]["chroma_key"] = retained_keys
    # B replacement/removal must not discard independent A clip edits. B's
    # local media mapping is obsolete, however, and must never reach its new
    # recording. Preserve explicit [] as an intentional empty A track.
    previous_tracks = previous.get("source_tracks")
    if keep_a_timeline:
        for key in ("media_clips", "text_clips", "audio_mixer", "layer_tracks", "keyframes"):
            if key in previous:
                project["manual"][key] = copy.deepcopy(previous[key])
    if keep_a_timeline and isinstance(previous_tracks, dict) and "A" in previous_tracks:
        project["manual"]["source_tracks"] = {"A": copy.deepcopy(previous_tracks["A"])}
    previous_sequence = previous.get("sequence")
    if keep_a_timeline and isinstance(previous_sequence, dict) and previous_sequence.get("version") == 1:
        sequence = copy.deepcopy(previous_sequence)
        base_tracks = sequence.get("base_source_tracks")
        if isinstance(base_tracks, dict):
            base_tracks.pop("B", None)
        project["manual"]["sequence"] = sequence
        # The new/removed B has no mapping on a previously rearranged clock.
        # An explicit empty lane prevents accidental reuse or wrong alignment.
        project["manual"].setdefault("source_tracks", {"A": []})["B"] = []
    # A manual embedded facecam belongs to the exact single source A. Replacing
    # A or adding a real source B invalidates that composition, so do not leave
    # an orphaned embedded_stack setting that would hide the new footage.
    if had_embedded_camera and str((project.get("settings") or {}).get("layout") or "") == "embedded_stack":
        project.setdefault("settings", {})["layout"] = "auto"


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or load_settings()
    configured_host = str(settings.raw.get("host", "127.0.0.1")).strip()
    if not _is_loopback_host(configured_host):
        raise ValueError(
            "CUTROOM has no remote authentication and must use a loopback host "
            "such as 127.0.0.1, localhost, or ::1. Refusing to bind to a LAN/public address."
        )
    settings.raw["host"] = configured_host
    store = ProjectStore(settings)
    jobs = JobManager(
        int(settings.raw.get("job_workers", 2)),
        int(settings.raw.get("background_workers", 2)),
        persistence_path=settings.cache_dir / "jobs.json",
        max_pending=int(settings.raw.get("max_pending_jobs", 32)),
        heavy_workers=max(1, min(4, int(settings.raw.get("heavy_job_workers", 1)))),
        retention_seconds=float(settings.raw.get("job_retention_seconds", 24 * 60 * 60)),
    )
    app = Flask(__name__, static_folder=str(ROOT / "web"), static_url_path="/assets")
    max_upload_bytes = int(float(settings.raw.get("max_upload_gb", 40)) * 1024**3)
    # Leave room for multipart headers while enforcing the actual file limit in copy_upload().
    app.config["MAX_CONTENT_LENGTH"] = max_upload_bytes + 32 * 1024**2
    app.extensions["cutroom_settings"] = settings
    app.extensions["cutroom_store"] = store
    app.extensions["cutroom_jobs"] = jobs
    ai_runtime = AIRuntime(settings)
    app.extensions["cutroom_ai_runtime"] = ai_runtime
    connections = ConnectionStore(settings)
    app.extensions["cutroom_connections"] = connections
    configured_loopback = True
    # Source mutations, project deletion and job admission share one small gate.
    # This closes races where two requests both saw an idle project, or where a
    # just-deleted/replaced source received a stale preparation job afterwards.
    project_job_gate = threading.RLock()
    active_uploads: dict[str, int] = {}
    upload_transactions: dict[tuple[str, str, str], dict[str, Any]] = {}
    upload_storage = UploadStorage(settings.data_dir, projects_dir=settings.projects_dir)
    app.extensions["cutroom_upload_storage"] = upload_storage
    upload_storage.lock = project_job_gate
    copies = ProjectCopyCoordinator(store, jobs, project_job_gate,
        lambda: not (active_uploads or upload_storage.tickets or upload_storage.legacy or
                     any(x.get("active") or x.get("rollback_path") for x in upload_transactions.values())))
    app.extensions["cutroom_project_copies"] = copies
    def copy_upload_guard():
        try: copies.require_idle()
        except ProjectCopyError as exc: raise UploadStorageError(exc.code, str(exc), exc.status) from exc
    upload_storage.copy_guard = copy_upload_guard

    @app.errorhandler(ProjectCopyError)
    def handle_project_copy(error):
        return jsonify({"error": error.code, "message": str(error)}), error.status

    @app.errorhandler(VersionError)
    def handle_version_error(error):
        return jsonify({"error": "project_version", "message": str(error)}), error.status

    @app.get("/api/projects/<project_id>/versions")
    def list_project_versions(project_id):
        return jsonify(store.versions(project_id))

    def require_version_write(project_id, payload, *, confirm=False):
        _reject_unknown_fields(payload, {"expected_revision", "confirm" if confirm else "name"})
        revision = payload.get("expected_revision")
        if type(revision) is not int or revision < 1:
            raise APIInputError("invalid_field", "Use the revision of the open project.")
        if confirm and payload.get("confirm") is not True:
            raise APIInputError("invalid_field", "Confirm this version change.")
        if project_import_active(project_id) or jobs.active(project_id=project_id):
            raise APIInputError("project_busy", "Finish importing or processing before changing versions.", 409)
        return revision

    @app.post("/api/projects/<project_id>/versions")
    def save_project_version(project_id):
        payload = _json_object()
        with project_job_gate:
            revision = require_version_write(project_id, payload)
            if not isinstance(payload.get("name"), str):
                raise APIInputError("invalid_field", "Give this version a name.")
            return jsonify(store.versions(project_id, expected_revision=revision, name=payload["name"])), 201

    @app.delete("/api/projects/<project_id>/versions/<version_id>")
    def delete_project_version(project_id, version_id):
        payload = _json_object()
        with project_job_gate:
            revision = require_version_write(project_id, payload, confirm=True)
            return jsonify(store.versions(project_id, expected_revision=revision, delete_id=version_id))

    @app.post("/api/projects/<project_id>/versions/<version_id>/restore")
    def restore_project_version(project_id, version_id):
        payload = _json_object()
        with project_job_gate:
            revision = require_version_write(project_id, payload, confirm=True)
            project = store.restore_version(project_id, version_id, revision)
            return jsonify({"project_id": project_id, "revision": project["revision"]})

    @app.post("/api/projects/<project_id>/copies")
    def create_project_copy(project_id):
        payload = _json_object()
        _reject_unknown_fields(payload, {"expected_revision", "name", "operation_token"})
        result = copies.start(project_id, payload.get("expected_revision"), payload.get("name"), payload.get("operation_token"))
        return jsonify({"operation": result}), 202 if result["status"] in {"queued","running","publishing"} else 200

    @app.get("/api/project-copies/<token>")
    def get_project_copy(token):
        return jsonify({"operation": copies.public(copies.poll(token))})

    @app.get("/api/project-copies")
    def active_project_copies():
        return jsonify({"operations": copies.active()})

    @app.post("/api/project-copies/<token>/cancel")
    def cancel_project_copy(token):
        _reject_unknown_fields(_json_object(), set())
        return jsonify({"operation": copies.cancel(token)})


    def copy_safe_submit(*args, **kwargs):
        with project_job_gate:
            copies.require_idle()
            return jobs.submit(*args, **kwargs)

    def project_import_active(project_id: str, *, exclude_token: str = "") -> bool:
        return bool(active_uploads.get(project_id, 0) or upload_storage.active_for_project(project_id, exclude_token=exclude_token))

    def require_b_attachment(current, revision):
        if current.get("revision") != revision:
            raise APIInputError("revision_conflict", "The project changed. Review the saved edit and choose Source B again.", 409)
        require_tracks_unlocked(current, ("B",))
        try:
            generation = reviewed_a_generation(current)
        except SourceTrackError as error:
            raise APIInputError("source_b_attachment_unavailable", str(error), 409) from error
        path = _safe_project_child(store.project_dir(current["id"]), current["sources"]["A"].get("relative_path"))
        if path is None or not path.is_file():
            raise APIInputError("source_b_attachment_unavailable", "The original Source A file is missing.", 409)
        return generation

    def discard_upload_rollback(state: dict[str, Any]) -> None:
        expiration = state.pop("expiration", None)
        if isinstance(expiration, threading.Timer):
            expiration.cancel()
        rollback_path = state.pop("rollback_path", None)
        state.pop("previous_source", None)
        if isinstance(rollback_path, Path):
            try:
                rollback_path.unlink(missing_ok=True)
            except OSError as exc:
                app.logger.warning("Could not remove expired upload rollback: %s", exc)

    def prune_upload_transactions(now: float) -> None:
        expired = [
            key
            for key, state in upload_transactions.items()
            if not state.get("active") and now - float(state.get("updated_at", now)) > UPLOAD_TRANSACTION_TTL_SECONDS
        ]
        for key in expired:
            state = upload_transactions.pop(key, None)
            if state is not None:
                discard_upload_rollback(state)
        if len(upload_transactions) < MAX_UPLOAD_TRANSACTIONS:
            return
        inactive = sorted(
            (
                (float(state.get("updated_at", now)), key)
                for key, state in upload_transactions.items()
                if not state.get("active")
            ),
            key=lambda item: item[0],
        )
        for _updated_at, key in inactive:
            if len(upload_transactions) < MAX_UPLOAD_TRANSACTIONS:
                break
            state = upload_transactions.pop(key, None)
            if state is not None:
                discard_upload_rollback(state)

    def upload_cancel_requested(key: tuple[str, str, str], generation: str) -> bool:
        with project_job_gate:
            state = upload_transactions.get(key)
            return bool(
                state
                and state.get("generation") == generation
                and state.get("cancelled")
            )

    def expire_upload_transaction(key: tuple[str, str, str], generation: str) -> None:
        with project_job_gate:
            state = upload_transactions.get(key)
            if (
                not state
                or state.get("active")
                or state.get("generation") != generation
                or time.monotonic() - float(state.get("updated_at", 0)) < UPLOAD_TRANSACTION_TTL_SECONDS
            ):
                return
            upload_transactions.pop(key, None)
            discard_upload_rollback(state)

    def require_retained_edit_resumed(project):
        if not isinstance(project.get("draft"), dict) and has_retained_edit(project):
            raise APIInputError("retained_edit_requires_resume", "Resume the retained edit before changing its timeline or starting AI processing.", 409)

    def submit_project_job(
        kind: str,
        project_id: str,
        function,
        *args,
        validate_project=None,
        job_identity: Any = None,
        **kwargs,
    ):
        with project_job_gate:
            if project_import_active(project_id) or jobs.active(project_id=project_id, kind="prepare_asset"):
                raise APIInputError("project_busy", "Wait for media import to finish before processing this project.", 409)
            downloading = jobs.active(kind="model_install", limit=1)
            if downloading and kind in FOREGROUND_JOB_KINDS:
                raise JobAdmissionError(
                    "Finish or cancel the model download before starting AI processing or export. You can continue editing manually.",
                    code="job_conflict", active_job_id=downloading[0].id,
                )
            latest_project = store.load(project_id)
            validate_sequence_version(latest_project)
            validate_layer_tracks(latest_project)
            if kind in {"director", "refine"}:
                require_retained_edit_resumed(latest_project)
            if validate_project is not None:
                validate_project(latest_project)
            identity = json.dumps(
                {"revision": latest_project.get("revision"), "request": job_identity},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            dedupe_key = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
            for active_job in jobs.active(project_id=project_id):
                if active_job.kind in FOREGROUND_JOB_KINDS and (
                    active_job.kind != kind or active_job.dedupe_key != dedupe_key
                ):
                    raise JobAdmissionError(
                        f"A {active_job.kind} job is already active for this project.",
                        code="job_conflict",
                        active_job_id=active_job.id,
                    )
            return copy_safe_submit(kind, project_id, function, *args, dedupe_key=dedupe_key, **kwargs)

    @app.before_request
    def protect_local_api():
        if not request.path.startswith("/api/"):
            return None
        if request.endpoint in JSON_BODY_ENDPOINTS or request.endpoint in {"save_ai_connection", "manual_draft"}:
            # JSON may escape each Unicode character using six ASCII bytes;
            # the decoded subtitle content has its own strict 1 MiB limit.
            body_limit = MAX_CAPTION_IMPORT_BYTES * 6 + 4096 if request.endpoint == "manual_edit" else JSON_BODY_LIMIT
            request.max_content_length = body_limit
            if request.content_length is not None and request.content_length > body_limit:
                raise RequestEntityTooLarge()
        if request.endpoint == "upload_lut":
            # A .cube is plain text far larger than a JSON string field allows.
            request.max_content_length = LUT_MAX_BYTES
            if request.content_length is not None and request.content_length > LUT_MAX_BYTES:
                raise RequestEntityTooLarge()
        if configured_loopback and not _is_loopback_host(_host_name(request.host)):
            raise APIInputError("invalid_host", "CUTROOM's local API only accepts loopback hosts.", 421)
        if request.method in UNSAFE_METHODS:
            if request.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
                raise APIInputError("cross_site_request", "Cross-site API requests are not allowed.", 403)
            origin = request.headers.get("Origin")
            if origin and not _origin_matches_request(origin):
                raise APIInputError("invalid_origin", "The request origin does not match this CUTROOM instance.", 403)
        copy_writers = {"upload_source", "upload_asset", "preflight_upload", "append_upload", "fill_upload_local",
                        "cancel_upload", "stabilize_source", "retry_asset_preparation", "retry_source_preparation",
                        "delete_source", "cancel_source_upload", "prepare_ai_runtime",
                        "install_model", "upload_lut"}
        if request.endpoint in copy_writers or (request.view_args and "slot" in request.view_args and request.method in UNSAFE_METHODS):
            copies.begin_writer()
            g.project_copy_writer = True
        if request.endpoint in {"upload_source", "upload_asset"}:
            args = request.view_args or {}
            project_id = args.get("project_id", "")
            # Validate the namespace before allocating or parsing multipart files.
            upload_project = store.load(project_id)
            validate_sequence_version(upload_project)
            validate_layer_tracks(upload_project)
            if request.headers.get("X-Cutroom-Upload-Transport") == "chunked-v1":
                request.max_content_length = JSON_BODY_LIMIT
                if (request.content_length or 0) > JSON_BODY_LIMIT:
                    raise RequestEntityTooLarge()
                purpose = "source" if request.endpoint == "upload_source" else "asset"
                slot = str(args.get("slot", "")).upper() if purpose == "source" else None
                token = str(request.headers.get("X-Cutroom-Upload-Token") or "")
                g.upload_ticket = upload_storage.begin_finalize(project_id, token, purpose, slot)
            else:
                size = request.content_length
                if size is None:
                    raise APIInputError("upload_length_required", "This upload requires a Content-Length header.", 411)
                if size > max_upload_bytes + MULTIPART_ALLOWANCE_BYTES:
                    raise RequestEntityTooLarge()
                if request.endpoint == "upload_asset" and size > LEGACY_ASSET_UPLOAD_BYTES + MULTIPART_ALLOWANCE_BYTES:
                    raise APIInputError("chunked_upload_required", "Use chunked import for a media-library file larger than 2 GiB.", 413,
                                        transport="chunked-v1", max_multipart_bytes=LEGACY_ASSET_UPLOAD_BYTES)
                limit = max_upload_bytes if request.endpoint == "upload_source" else min(max_upload_bytes, LEGACY_ASSET_UPLOAD_BYTES)
                request.max_content_length = limit + MULTIPART_ALLOWANCE_BYTES
                lease = request.environ.get("cutroom.upload.storage_lease", "")
                if lease in upload_storage.legacy:
                    upload_storage.require(size, "multipart", legacy_id=lease, data_path=store.project_dir(project_id) / "media")
                    g.upload_legacy_lease = lease
                else:
                    # Under an unmodified WSGI server its full request may already
                    # occupy TEMP. Budget the two remaining allocations here.
                    g.upload_legacy_lease = upload_storage.admit_legacy(size, data_path=store.project_dir(project_id) / "media")
        return None

    @app.teardown_request
    def release_upload_storage(_error):
        if getattr(g, "project_copy_writer", False):
            g.project_copy_writer = False
            copies.end_writer()
        ticket = getattr(g, "upload_ticket", None)
        if ticket is not None:
            upload_storage.finish(ticket)
        lease = getattr(g, "upload_legacy_lease", None)
        if lease:
            upload_storage.release_legacy(lease)

    @app.after_request
    def headers(response: Response) -> Response:
        release_transport = request.environ.get("cutroom.upload.release_transport")
        if release_transport is not None:
            release_transport()
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.path == "/":
            # Entry HTML must discover new asset keys after an upgrade. Keep its
            # ETag/304 support; only versioned assets may stay fresh in cache.
            # Previously cached old HTML still needs reload or expiry once.
            response.headers["Cache-Control"] = "no-cache"
        else:
            response.headers["Cache-Control"] = "public, max-age=300"
        return response

    @app.errorhandler(APIInputError)
    def handle_api_input(error: APIInputError):
        return jsonify({"error": error.code, "message": error.message, **error.details}), error.status

    @app.errorhandler(UploadStorageError)
    def handle_upload_storage(error: UploadStorageError):
        return jsonify(error.public()), error.status

    @app.errorhandler(TrackLockedError)
    def handle_track_locked(error: TrackLockedError):
        return jsonify({"error": "track_locked", "message": str(error)}), 409

    @app.errorhandler(TimelineVersionError)
    def handle_timeline_version(error: TimelineVersionError):
        return jsonify({"error": "timeline_version_unsupported", "message": str(error)}), 409

    @app.errorhandler(CloudAIError)
    def handle_cloud_error(error):
        return jsonify({"error": "cloud_ai_unavailable", "message": str(error)}), 409

    @app.errorhandler(JobAdmissionError)
    def handle_job_admission(error: JobAdmissionError):
        status = 409 if error.code == "job_conflict" else 429
        return jsonify({
            "error": error.code,
            "message": str(error),
            "active_job_id": error.active_job_id,
        }), status

    @app.errorhandler(MediaProbeUnavailableError)
    def handle_unavailable_media_probe(error: MediaProbeUnavailableError):
        return jsonify({
            "error": "media_probe_unavailable",
            "message": str(error),
        }), 503

    @app.errorhandler(FileNotFoundError)
    def handle_missing_local_resource(error: FileNotFoundError):
        # A browser can legitimately remember a project from another extracted CUTROOM
        # folder. Missing local projects/files are a normal 404, not a server crash.
        return jsonify({
            "error": "not_found",
            "message": "The requested local project or file no longer exists.",
        }), 404

    @app.errorhandler(LayerTrackError)
    def handle_layer_track_compatibility(error: LayerTrackError):
        return jsonify({"error": "layer_tracks_incompatible", "message": str(error)}), 409

    @app.errorhandler(ProjectStateError)
    def handle_corrupt_project(error: ProjectStateError):
        app.logger.error("Unreadable project state: %s", error)
        return jsonify({
            "error": "corrupt_project",
            "message": "This project's local state is damaged. Restore its project.json backup or create a new project.",
        }), 409

    @app.errorhandler(Exception)
    def handle_error(error: Exception):
        if is_storage_full(error) and request.endpoint in {"upload_source", "upload_asset", "append_upload", "preflight_upload"}:
            storage_error = upload_storage.storage_error(getattr(g, "upload_ticket", None), transport="chunked-v1" if getattr(g, "upload_ticket", None) else "multipart")
            return jsonify(storage_error.public()), 507
        # RequestEntityTooLarge is an HTTPException subclass, so it must be checked first.
        if isinstance(error, RequestEntityTooLarge):
            if request.endpoint in JSON_BODY_ENDPOINTS:
                return jsonify({
                    "error": "request_too_large",
                    "message": "JSON request body is larger than the allowed limit.",
                    "max_json_body_bytes": JSON_BODY_LIMIT,
                }), 413
            return jsonify({
                "error": "file_too_large",
                "message": "The selected video is larger than the configured upload limit.",
                "max_upload_bytes": max_upload_bytes,
            }), 413
        if isinstance(error, HTTPException):
            return jsonify({"error": error.name, "message": error.description}), error.code
        if isinstance(error, RuntimeError) and str(error) == "revision_conflict":
            return jsonify({
                "error": "revision_conflict",
                "message": "The project changed before this update was saved. Reload it and try again.",
            }), 409
        if isinstance(error, RuntimeError) and str(error) in {
            "project_changed_during_analysis",
            "project_changed_during_render",
        }:
            return jsonify({
                "error": str(error),
                "message": "The project changed while CUTROOM was working. Start the operation again with the latest edit.",
            }), 409
        if isinstance(error, RuntimeError) and str(error) == "captions_out_of_date":
            return jsonify({
                "error": "captions_out_of_date",
                "message": "Captions no longer match the selected audio source or sync offset. Rebuild the Draft before exporting captions.",
            }), 409
        app.logger.exception("Unhandled error")
        return jsonify({"error": "internal_error", "message": "CUTROOM could not complete this action. Try again or check the local log for details."}), 500

    @app.get("/")
    def index():
        return send_from_directory(ROOT / "web", "index.html")

    @app.get("/favicon.ico")
    def favicon():
        # Browsers may request the legacy path before parsing the SVG link.
        return app.send_static_file("favicon.svg")

    @app.get("/api/health")
    def health():
        ffmpeg_ok = _command_ok([settings.ffmpeg, "-version"])
        ffprobe_ok = _command_ok([settings.ffprobe, "-version"])
        return jsonify({
            "ok": ffmpeg_ok and ffprobe_ok,
            "version": __version__,
            "version_label": __version_label__,
            "ffmpeg": ffmpeg_ok,
            "ffprobe": ffprobe_ok,
            "ollama": _ollama_status(settings),
        })

    @app.get("/api/stabilization/capability")
    def stabilization_info():
        return jsonify(stabilization_capability(settings))

    @app.get("/api/instance")
    def instance_info():
        response = jsonify({
            "service": "cutroom",
            "protocol": INSTANCE_PROTOCOL_VERSION,
            "instance_id": _cutroom_instance_id(settings),
            "version": __version__,
        })
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/system")
    def system_info():
        disk = shutil.disk_usage(settings.data_dir)
        instance_id = _cutroom_instance_id(settings)
        return jsonify({
            "product": "CUTROOM",
            "version": __version__,
            "version_label": __version_label__,
            "vision_analysis_version": VISION_ANALYSIS_VERSION,
            "instance_id": instance_id,
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "encoders": sorted(available_encoders(settings)),
            "models": _model_status(connections.job_settings(settings)),
            "runtime": {"state": "cloud", "available": connections.public()["configured"]} if connections.public()["mode"] != "local" else ai_runtime.snapshot(),
            "ai_connection": connections.public(),
            "transcription_engine": connections.transcription.public(),
            "edit_styles": public_edit_styles(),
            "style_families": public_style_families(),
            "data_dir": str(settings.data_dir),
            "limits": {
                "max_upload_gb": float(settings.raw.get("max_upload_gb", 40)),
                "max_upload_bytes": max_upload_bytes,
                "max_json_body_bytes": JSON_BODY_LIMIT,
                "transport_request_body_bytes": int(app.config["MAX_CONTENT_LENGTH"]),
                "disk_free_bytes": int(disk.free),
                "disk_total_bytes": int(disk.total),
            },
        })

    @app.get("/api/ai/connection")
    def ai_connection():
        return jsonify({"connection": connections.public()})

    @app.post("/api/ai/connection")
    def save_ai_connection():
        payload = _json_object()
        with project_job_gate:
            if jobs.active():
                raise APIInputError("project_busy", "Wait for active processing to finish before changing AI connection.", 409)
            try:
                selected = connections.update(payload)
            except ValueError as error:
                raise APIInputError("invalid_connection", str(error)) from error
        return jsonify({"connection": selected})

    @app.get("/api/transcription/engine")
    def transcription_engine():
        return jsonify(connections.transcription.public())

    @app.post("/api/transcription/engine")
    def save_transcription_engine():
        payload = _json_object()
        with project_job_gate:
            if jobs.active():
                raise APIInputError("project_busy", "Wait for active processing before changing transcription.", 409)
            try:
                selected = connections.transcription.update(payload)
            except ValueError as error:
                raise APIInputError("invalid_transcription_engine", str(error)) from error
        return jsonify(selected)

    @app.post("/api/runtime/prepare")
    def prepare_ai_runtime():
        payload = _json_object()
        _reject_unknown_fields(payload, {"performance_mode"})
        _validate_settings_payload(payload)
        selected_settings = connections.job_settings(settings)
        if cloud_enabled(selected_settings):
            require_connection(selected_settings)
            return jsonify({"runtime": {"state": "cloud", "available": True}, "story_ai": story_ai_status(selected_settings, payload)})
        # This explicit action only starts/checks the engine. Downloading a model
        # remains a separate, user-approved action through /api/models/install.
        runtime = ai_runtime.ensure_ready(timeout=30, retry=True)
        story = story_ai_status(settings, payload)
        return jsonify({"runtime": runtime, "story_ai": story})

    @app.get("/api/projects")
    def list_projects():
        projects = store.list()
        for project in projects:
            name = project.pop("thumbnail_name", None)
            project["thumbnail_url"] = f"/api/projects/{project['id']}/cache/thumbnails-A/{name}" if name else None
        return jsonify({"projects": projects})

    @app.post("/api/projects")
    def create_project():
        payload = _json_object()
        _reject_unknown_fields(payload, {"name", "initial_settings"})
        _require_optional_string(payload, "name", max_length=120)
        initial = payload.get("initial_settings", {})
        if not isinstance(initial, dict):
            raise APIInputError("invalid_field", "Initial settings must be an object.")
        _validate_settings_payload(initial)
        return jsonify({"project": store.create(payload.get("name") or "Untitled project", initial_settings=initial)}), 201

    @app.get("/api/projects/<project_id>")
    def get_project(project_id: str):
        with project_job_gate:
            current = store.load(project_id)
            recovered = {}
            for asset_id, asset in current.get("assets", {}).items():
                if asset.get("status") != "preparing":
                    continue
                latest = jobs.latest(project_id, "prepare_asset", dedupe_key=asset_id)
                if latest is None or latest.status not in {"queued", "running"}:
                    recovered[asset_id] = "cancelled" if latest and latest.status == "cancelled" else "failed"
            if recovered:
                def reconcile(latest_project):
                    for asset_id, status in recovered.items():
                        asset = latest_project["assets"].get(asset_id)
                        if asset and asset.get("status") == "preparing":
                            asset["status"] = status
                current = store.update(project_id, reconcile)
        return jsonify({"project": _public_project(current)})

    @app.patch("/api/projects/<project_id>")
    def patch_project(project_id: str):
        payload = _json_object()
        _reject_unknown_fields(payload, {"name", "language", "settings", "manual", "expected_revision"})
        _require_optional_string(payload, "name", max_length=120)
        _require_optional_string(payload, "language", max_length=24)
        if "language" in payload:
            _validate_language(payload["language"], "language")
        if "settings" in payload:
            if not isinstance(payload["settings"], dict):
                raise APIInputError("invalid_field", "settings must be an object.")
            _validate_settings_payload(payload["settings"])
        if "manual" in payload and not isinstance(payload["manual"], dict):
            raise APIInputError("invalid_field", "manual must be an object.")
        if "manual" in payload:
            _validate_manual_payload(payload["manual"])
        expected_revision = payload.pop("expected_revision", None)
        if expected_revision is not None and (isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 1):
            raise APIInputError("invalid_field", "expected_revision must be a positive integer.")
        if "manual" in payload:
            with project_job_gate:
                current = store.load(project_id)
                require_retained_edit_resumed(current)
                # Pin even legacy callers to this read; never race a source reset.
                revision = expected_revision if expected_revision is not None else current["revision"]
                return jsonify({"project": _public_project(store.patch(project_id, payload, expected_revision=revision))})
        return jsonify({"project": _public_project(store.patch(project_id, payload, expected_revision=expected_revision))})

    def reviewed_reel_proposal(project, candidate_id):
        if isinstance(candidate_id,str) and candidate_id.startswith("review_"):
            try:
                return reel_proposal(project,candidate_id,source_review_media_identity(project,store.project_dir(project["id"])))
            except ValueError as error:
                raise ManualEditError(str(error)) from error
        source = (project.get("sources") or {}).get("A") or {}
        identity = {}
        for key in ("relative_path", "preview_relative_path"):
            relative = source.get(key)
            if not relative and key == "preview_relative_path":
                continue
            path = _safe_project_child(store.project_dir(project["id"]), relative)
            if path is None or not path.is_file():
                raise APIInputError("source_missing", "The reviewed source is unavailable. Refresh the project.", 409)
            stat = path.stat()
            identity[key] = [str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
        return reel_proposal(project, candidate_id, identity)

    def reviewed_ai_draft_proposal(project, origin_id):
        # Bind originals/proxies used by the reviewed reset without serving or
        # copying their private filesystem paths in the public response.
        identity = {}
        entries = [(f"source:{slot}", source, ("relative_path", "preview_relative_path"))
                   for slot, source in (project.get("sources") or {}).items() if source]
        used_assets = {row.get("asset_id") for row in (project.get("manual") or {}).get("media_clips") or [] if isinstance(row, dict)}
        # Keyed visuals may retain a background file with no timeline occurrence.
        # Pin that dependency too, not just the foreground source/library files.
        for target, config in ((project.get("manual") or {}).get("chroma_key") or {}).items():
            if (target in {"A", "B"} or target in used_assets) and isinstance(config, dict) and config.get("enabled") is True and config.get("background_mode") != "transparent":
                if isinstance(config.get("background_asset_id"), str):
                    used_assets.add(config["background_asset_id"])
        entries.extend((f"asset:{asset_id}", (project.get("assets") or {}).get(asset_id) or {}, ("path", "preview_path")) for asset_id in sorted(asset_id for asset_id in used_assets if isinstance(asset_id, str)))
        for label, source, keys in entries:
            for index, key in enumerate(keys):
                relative = source.get(key)
                if not relative and index:
                    continue
                path = _safe_project_child(store.project_dir(project["id"]), relative)
                if path is None or not path.is_file():
                    raise APIInputError("source_missing", "A source used by this draft or retained layer is unavailable. Restore it before reviewing.", 409)
                stat = path.stat()
                identity[f"{label}:{key}"] = [str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
        return ai_draft_proposal(project, origin_id, identity)

    @app.post("/api/projects/<project_id>/ai-draft-proposal")
    def review_ai_draft(project_id: str):
        payload = _json_object()
        _reject_unknown_fields(payload, {"origin_id", "expected_revision"})
        origin_id, revision = payload.get("origin_id"), payload.get("expected_revision")
        if not isinstance(origin_id, str) or not 1 <= len(origin_id) <= 128:
            raise APIInputError("invalid_field", "Select the saved AI draft to review.")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise APIInputError("invalid_field", "Review requires the displayed project's expected_revision.")
        try:
            with project_job_gate:
                if project_import_active(project_id) or jobs.active(project_id=project_id):
                    raise APIInputError("project_busy", "Wait for processing or import before reviewing the AI draft.", 409)
                current = store.load(project_id)
                if current["revision"] != revision:
                    raise RuntimeError("revision_conflict")
                proposal = reviewed_ai_draft_proposal(current, origin_id)
        except (ManualEditError, SourceTrackError) as error:
            raise APIInputError("invalid_ai_draft_proposal", str(error), 409) from error
        return jsonify({"proposal": proposal})

    @app.get("/api/projects/<project_id>/style-recommendation")
    def style_recommendation(project_id: str):
        # Read-only advice from saved analysis; never changes settings.
        unknown = set(request.args) - {"goal"}
        if unknown:
            raise APIInputError("unknown_field", f"Unknown query field: {sorted(unknown)[0]}.")
        goal = request.args.get("goal")
        if goal is not None and goal not in SETTING_CHOICES["goal"]:
            raise APIInputError("invalid_field", "goal has an unsupported value.")
        return jsonify({"recommendation": recommend_style(store.load(project_id), goal)})

    @app.get("/api/projects/<project_id>/clip-board")
    def clip_board(project_id: str):
        # Read-only ranking from saved analysis; no model, render or project save.
        unknown = set(request.args) - {"length", "count", "scope"}
        if unknown:
            raise APIInputError("unknown_field", f"Unknown query field: {sorted(unknown)[0]}.")
        try:
            board = build_clip_board(store.load(project_id), length=request.args.get("length", DEFAULT_CLIP_LENGTH),
                                     count=request.args.get("count", DEFAULT_CLIP_COUNT),
                                     scope=request.args.get("scope", "source"))
        except ClipBoardError as error:
            raise APIInputError("invalid_field", str(error)) from error
        return jsonify({"board": board})

    @app.get("/api/projects/<project_id>/interchange.<kind>")
    def project_interchange(project_id: str, kind: str):
        # Read-only hand-off of the main edit to another editor (EDL / FCPXML).
        if kind not in {"edl", "fcpxml"}:
            return jsonify({"error": "not_found", "message": "Choose edl or fcpxml."}), 404
        if request.args:
            raise APIInputError("unknown_field", f"Unknown query field: {sorted(request.args)[0]}.")
        project = store.load(project_id)
        snapshot = editor_sequence_snapshot(project)
        if not snapshot or not ((snapshot.get("sequence") or {}).get("camera_plan")):
            raise APIInputError("draft_required", "Make an edit first, then export it for another editor.", 409)
        fps = (project.get("settings") or {}).get("fps") or 30
        audio_slot = render_audio_slot(project)
        stem = sanitize_filename(str(project.get("name") or "CUTROOM edit"))[:110] or "CUTROOM edit"
        if kind == "edl":
            body, mime = build_edl(project, snapshot, audio_slot, fps), "text/plain; charset=utf-8"
        else:
            paths = {}
            for slot, source in (project.get("sources") or {}).items():
                path = _safe_project_child(store.project_dir(project_id), (source or {}).get("relative_path"))
                if path is not None and path.is_file():
                    paths[slot] = path
            try:
                size = render_dimensions(project)
            except (ValueError, KeyError, TypeError):
                size = (1920, 1080)
            body, mime = build_fcpxml(project, snapshot, audio_slot, paths, fps, size), "application/xml; charset=utf-8"
        response = Response(body, mimetype=mime.split(";")[0])
        response.headers["Content-Type"] = mime
        response.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{urllib.parse.quote(stem + '.' + kind)}"
        return response

    @app.post("/api/projects/<project_id>/caption-translation")
    def caption_translation(project_id: str):
        # Read-only: returns a translated .srt; the project's captions never change.
        payload = _json_object()
        _reject_unknown_fields(payload, {"language"})
        language = payload.get("language")
        if not isinstance(language, str) or language not in TRANSLATION_LANGUAGES:
            raise APIInputError("invalid_field", "Choose a supported language.")
        project = store.load(project_id)
        try:
            validate_sequence_version(project)
            items = project_caption_items(project, aligned=False)
        except (ValueError, TypeError, KeyError):
            items = []
        try:
            result = translate_project_captions(connections.job_settings(settings), items, language)
        except TranslationUnavailable as error:
            raise APIInputError("translation_unavailable", str(error), 409) from error
        stem = sanitize_filename(str(project.get("name") or "captions"))[:100] or "captions"
        return jsonify({"translation": {**result, "name": f"{stem}.{language}.srt"}})

    @app.post("/api/projects/<project_id>/posting-kit")
    def clip_posting_kit(project_id: str):
        # Titles/description/hashtags for one board moment. Read-only: the basic
        # kit uses saved transcript/vision; use_ai asks the configured Story AI.
        payload = _json_object()
        _reject_unknown_fields(payload, {"start", "end", "use_ai", "goal"})
        use_ai = payload.get("use_ai", False)
        if not isinstance(use_ai, bool):
            raise APIInputError("invalid_field", "use_ai must be true or false.")
        goal = payload.get("goal", "short")
        if goal not in {"short", "youtube"}:
            raise APIInputError("invalid_field", "goal must be short or youtube.")
        for key in ("start", "end"):
            value = payload.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise APIInputError("invalid_field", f"{key} must be a number of seconds.")
        project = store.load(project_id)
        try:
            if use_ai:
                kit = ai_posting_kit(settings, project, payload["start"], payload["end"], goal=goal)
            else:
                kit = build_posting_kit(project, payload["start"], payload["end"], goal=goal)
        except PostingKitError as error:
            raise APIInputError("invalid_field", str(error)) from error
        except PostingKitUnavailable as error:
            raise APIInputError("posting_kit_unavailable", str(error), 409) from error
        return jsonify({"kit": kit})

    @app.post("/api/projects/<project_id>/luts")
    def upload_lut(project_id: str):
        # Stores a validated .cube by content hash; choosing it is a normal
        # manual.color save, so undo/revisions stay with the project edit.
        # The body is the raw .cube text; the display name rides in the query.
        if (request.mimetype or "") not in {"text/plain", "application/octet-stream"}:
            raise APIInputError("invalid_content_type", "Send the .cube file as plain text.", 415)
        try:
            text = request.get_data(cache=False).decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise APIInputError("invalid_lut", "The LUT must be a UTF-8 text .cube file.") from error
        store.load(project_id)
        try:
            lut_id = save_lut(store.project_dir(project_id), text)
        except GradingError as error:
            raise APIInputError("invalid_lut", str(error)) from error
        name = re.sub(r"[\x00-\x1f\x7f]", "", str(request.args.get("name") or "LUT")).strip()[:120] or "LUT"
        return jsonify({"lut": {"id": lut_id, "name": name}})

    @app.get("/api/projects/<project_id>/luts/<lut_id>")
    def read_lut(project_id: str, lut_id: str):
        # The canonical stored .cube, so the viewer can show the same LUT live.
        store.load(project_id)
        path = lut_path(store.project_dir(project_id), {"lut_id": lut_id})
        if path is None:
            raise APIInputError("lut_not_found", "This LUT is not in the project.", 404)
        response = Response(path.read_text(encoding="utf-8"), mimetype="text/plain")
        response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        return response

    @app.post("/api/projects/<project_id>/reel-proposal")
    def review_reel_candidate(project_id: str):
        payload = _json_object()
        _reject_unknown_fields(payload, {"candidate_id", "expected_revision"})
        candidate_id = payload.get("candidate_id")
        revision = payload.get("expected_revision")
        if not isinstance(candidate_id, str) or not 1 <= len(candidate_id) <= 128:
            raise APIInputError("invalid_field", "Select a Reel alternative.")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise APIInputError("invalid_field", "Review requires the displayed project's expected_revision.")
        try:
            with project_job_gate:
                if project_import_active(project_id) or jobs.active(project_id=project_id):
                    raise APIInputError("project_busy", "Wait for processing or import before reviewing an alternative.", 409)
                current = store.load(project_id)
                if current["revision"] != revision:
                    raise RuntimeError("revision_conflict")
                proposal = reviewed_reel_proposal(current, candidate_id)
        except ManualEditError as error:
            raise APIInputError("invalid_reel_proposal", str(error), 409) from error
        return jsonify({"proposal": proposal})

    @app.post("/api/projects/<project_id>/manual-transcript")
    def generate_manual_transcript_job(project_id: str):
        from cutroom.manual_transcription import LANGUAGES, generate_manual_transcript, source_for_manual_transcript

        payload = _json_object()
        _reject_unknown_fields(payload, {"language", "expected_revision"})
        revision, language = payload.get("expected_revision"), payload.get("language")
        if type(revision) is not int or revision < 1:
            raise APIInputError("invalid_revision", "Refresh the project before transcribing.")
        if not isinstance(language, str) or language not in LANGUAGES:
            raise APIInputError("invalid_field", "Choose a supported speech language or Auto-detect.")

        def validate(current):
            if current["revision"] != revision:
                raise RuntimeError("revision_conflict")
            if jobs.active(project_id=project_id, kind="prepare_source"):
                raise APIInputError("project_busy", "Wait for source preparation to finish, then transcribe.", 409)
            try:
                source_for_manual_transcript(current)
            except ValueError as error:
                raise APIInputError("manual_transcription_unavailable", str(error), 409) from error

        job = submit_project_job("manual_transcript", project_id, generate_manual_transcript, project_id,
                                 store, settings, language, revision, validate_project=validate, job_identity=payload)
        return jsonify({"job": job.public()}), 202

    @app.post("/api/projects/<project_id>/caption-refresh")
    def refresh_captions_job(project_id: str):
        # Export found captions built from another sound: transcribe the routed
        # audio again. The timeline, cuts and layout are never changed.
        from cutroom.manual_transcription import refresh_caption_transcript, source_for_caption_refresh

        payload = _json_object()
        _reject_unknown_fields(payload, {"expected_revision"})
        revision = payload.get("expected_revision")
        if type(revision) is not int or revision < 1:
            raise APIInputError("invalid_revision", "Refresh the project before updating captions.")

        def validate(current):
            if current["revision"] != revision:
                raise RuntimeError("revision_conflict")
            if jobs.active(project_id=project_id, kind="prepare_source"):
                raise APIInputError("project_busy", "Wait for source preparation to finish, then export.", 409)
            try:
                source_for_caption_refresh(current)
            except ValueError as error:
                raise APIInputError("caption_refresh_unavailable", str(error), 409) from error

        job = submit_project_job("caption_refresh", project_id, refresh_caption_transcript, project_id,
                                 store, settings, revision, validate_project=validate, job_identity=payload)
        return jsonify({"job": job.public()}), 202

    @app.get("/api/projects/<project_id>/caption-generation")
    def caption_generation_status(project_id: str):
        from cutroom.caption_generation import readiness
        try:
            selection=None
            if "start" in request.args or "end" in request.args:
                selection={"start":float(request.args.get("start","nan")),"end":float(request.args.get("end","nan"))}
            state = readiness(store.load(project_id), settings, request.args.get("language", "he"),selection)
        except ValueError:
            return jsonify({"ready":False,"message":"Caption generation is unavailable. Check Local models, the language and the selected source range, then retry."})
        return jsonify(state)

    @app.post("/api/projects/<project_id>/caption-generation")
    def generate_caption_alternative(project_id: str):
        from cutroom.caption_generation import generate, readiness
        payload = _json_object()
        _reject_unknown_fields(payload, {"language", "expected_revision", "selection"})
        revision = payload.get("expected_revision")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise APIInputError("invalid_field", "Generating requires the displayed project revision.")
        def validate(current):
            if current["revision"] != revision: raise RuntimeError("revision_conflict")
            try:
                state = readiness(current, settings, payload.get("language"),payload.get("selection"))
                if not state["ready"]: raise ValueError(state["message"])
            except ValueError as error:
                raise APIInputError("caption_generation_unavailable", "Caption generation is unavailable. Check Local models, the language and the selected source range, then retry.", 409) from error
        job = submit_project_job("caption_alternative", project_id, generate, project_id, store, settings,
            payload.get("language"), revision, payload.get("selection"), validate_project=validate, job_identity=payload)
        return jsonify({"job":job.public()}), 202

    @app.post("/api/projects/<project_id>/caption-alternatives")
    def import_caption_alternative(project_id: str):
        payload = _json_object()
        _reject_unknown_fields(payload, {"alternative", "expected_revision"})
        revision = payload.get("expected_revision")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise APIInputError("invalid_field", "Loading an alternative requires the displayed project revision.")
        try:
            with project_job_gate:
                if project_import_active(project_id) or jobs.active(project_id=project_id):
                    raise APIInputError("project_busy", "Wait for processing before loading saved captions.", 409)
                def import_saved(current):
                    register_caption_alternative(current, payload.get("alternative"))
                project = store.update(project_id, import_saved, expected_revision=revision)
        except ValueError as error:
            raise APIInputError("invalid_caption_alternative", str(error)) from error
        return jsonify({"project": _public_project(project)})

    @app.get("/api/projects/<project_id>/caption-alternatives/<alternative_id>")
    def get_caption_alternative_review(project_id: str, alternative_id: str):
        try:
            proposal = review_caption_alternative(store.load(project_id), alternative_id)
        except ValueError as error:
            raise APIInputError("invalid_caption_alternative", str(error), 409) from error
        return jsonify({"proposal": proposal})

    @app.post("/api/projects/<project_id>/review-markers")
    def write_review_marker(project_id: str):
        payload = _json_object()
        revision = payload.get("expected_revision")
        if type(revision) is not int or revision < 1:
            raise APIInputError("invalid_field", "Markers require the displayed project's saved revision.")
        try:
            with project_job_gate:
                if project_import_active(project_id) or jobs.active(project_id=project_id):
                    raise APIInputError("project_busy", "Wait for active processing before saving a marker.", 409)
                updated = store.update(project_id, lambda project: apply_marker(project, payload), expected_revision=revision)
        except MarkerError as error:
            raise APIInputError("marker_unavailable" if error.status==409 else "invalid_marker", str(error), error.status) from error
        return jsonify({"project_id": project_id, "previous_revision": revision, "revision": updated["revision"],
                        "review_markers": updated["review_markers"]})

    @app.post("/api/projects/<project_id>/manual-clips")
    def write_manual_clip(project_id: str):
        # Save, rename or remove a hand-marked range. Never cuts the timeline or renders.
        payload = _json_object()
        revision = payload.get("expected_revision")
        if type(revision) is not int or revision < 1:
            raise APIInputError("invalid_field", "Clips require the displayed project's saved revision.")
        changed: dict[str, Any] = {}
        def apply(project):
            changed["row"] = apply_manual_clip(project, payload)
        try:
            with project_job_gate:
                if project_import_active(project_id) or jobs.active(project_id=project_id):
                    raise APIInputError("project_busy", "Wait for the current export or processing to finish before changing Clips.", 409)
                updated = store.update(project_id, apply, expected_revision=revision)
        except ManualClipError as error:
            raise APIInputError("clip_unavailable" if error.status == 409 else "invalid_clip", str(error), error.status) from error
        row = changed.get("row") or {}
        return jsonify({"project_id": project_id, "previous_revision": revision, "revision": updated["revision"],
                        "clip_id": row.get("id"), "manual_clips": manual_clip_view(updated)})

    @app.get("/api/projects/<project_id>/manual-clips")
    def read_manual_clips(project_id: str):
        # Live statuses for the Clips board, without loading the whole editor projection.
        project = store.load(project_id)
        return jsonify({"project_id": project_id, "revision": project.get("revision"), "manual_clips": manual_clip_view(project)})

    @app.post("/api/projects/<project_id>/manual/edit")
    def manual_edit(project_id: str):
        payload = _json_object(caption_import=True)
        action = str(payload.get("action") or "").strip().lower()
        reviewed_ai = action == "apply_ai_draft"
        if reviewed_ai:
            _reject_unknown_fields(payload, {"action", "expected_revision", "proposal_id"})
            action = payload["action"] = "sequence_reset"
        track_fields = {"slot", "locked"} if action == "set_track_lock" else SEQUENCE_ACTION_FIELDS.get(action, SOURCE_TRACK_EDIT_FIELDS.get(action, CHROMA_KEY_ACTION_FIELDS.get(action)))
        timeline_alias = action in ID_ACTIONS and bool({"track_id", "source_ref"} & payload.keys())
        if reviewed_ai:
            track_fields = {*track_fields, "proposal_id"}
        if timeline_alias:
            track_fields = {*track_fields, "track_id", "source_ref"}
            for field in ("track_id", "source_ref"):
                if not isinstance(payload.get(field), str) or not payload[field].strip() or len(payload[field]) > 256:
                    raise APIInputError("invalid_field", "Timeline identity fields must be paired nonempty strings of at most 256 characters.")
        media_fields = MEDIA_ACTION_FIELDS.get(action, LAYER_ACTION_FIELDS.get(action))
        text_fields = TEXT_ACTION_FIELDS.get(action)
        caption_fields = CAPTION_ACTION_FIELDS.get(action)
        if action == "transcript_text_batch":
            text_fields = {"items"}
        if action == "caption_alternative":
            text_fields = {"alternative_id", "review_fingerprint"}
            _require_optional_string(payload, "alternative_id", max_length=64)
            _require_optional_string(payload, "review_fingerprint", max_length=64)
        if action == "visual_override":
            # A screen-type correction for the next AI draft.
            text_fields = {"start", "end", "screen"}
            if payload.get("screen") is not None:
                _require_optional_string(payload, "screen", max_length=24)
            for key in ("start", "end"):
                if key not in payload:
                    raise APIInputError("invalid_field", f"Required field: {key}")
                _validate_finite_number(payload[key], key, minimum=0.0, maximum=604_800.0)
        if caption_fields is not None:
            text_fields = caption_fields
            _require_optional_string(payload, "caption_id", max_length=160)
            if not payload.get("caption_id"):
                raise APIInputError("invalid_field", "Required caption field: caption_id")
            for key in ("style", "position", "scope"):
                if payload.get(key) is not None:
                    _require_optional_string(payload, key, max_length=16)
            for key in ("start", "end"):
                if key in payload:
                    _validate_finite_number(payload[key], key, minimum=0.0, maximum=604_800.0)
        _reject_unknown_fields(
            payload,
            {"action", "expected_revision", *text_fields} if text_fields is not None else {"action", "expected_revision", *media_fields} if media_fields is not None else {"action", "expected_revision", *track_fields} if track_fields is not None else {
                "action", "start", "end", "new_start", "new_end", "time", "segment_id", "text", "layout",
                "screen_slot", "camera_slot", "primary_role", "audio_slot", "first_slot", "sync_offset", "default_layout", "stack_fit", "screen_fit", "pip_scale", "pip_x", "pip_y",
                "enabled", "x", "y", "w", "h", "content_x", "content_y",
                "candidate_id", "proposal_id",
                "expected_revision",
            },
        )
        if track_fields is not None:
            optional = {"mode", "slot"} if action in {"sequence_move_range", "sequence_close_gaps", "sequence_trim_edge"} else {"mode"}
            if timeline_alias:
                optional.add("slot")
            if action == "set_chroma_key":
                optional.update({"background_asset_id", "background_mode"})
            if action == "sequence_clip_audio":
                optional.update(SOURCE_SOUND_FIELDS)
                if SOURCE_SOUND_FIELDS.isdisjoint(payload):
                    raise APIInputError("invalid_field", "Choose a sound, level or fade setting for this clip.")
            missing = sorted(track_fields - optional - payload.keys())
            if missing:
                raise APIInputError("invalid_field", f"Required source track field: {missing[0]}")
            _require_optional_string(payload, "slot", max_length=38 if action in CHROMA_KEY_ACTION_FIELDS else 1)
            _require_optional_string(payload, "clip_id", max_length=128)
            _require_optional_string(payload, "mode", max_length=16)
        expected_revision = payload.pop("expected_revision", None)
        proposal_id = payload.pop("proposal_id", None)
        if (action == "apply_review_candidate" or reviewed_ai) and proposal_id is None:
            raise APIInputError("invalid_field", "Preview the source proposal before applying it.")
        if proposal_id is not None and (
            (action not in {"apply_reel_candidate", "apply_review_candidate"} and not reviewed_ai) or not isinstance(proposal_id, str)
            or not re.fullmatch(r"[0-9a-f]{64}", proposal_id) or expected_revision is None
        ):
            raise APIInputError("invalid_field", "A reviewed proposal requires its proposal id and displayed project revision.")
        if (action in SEQUENCE_ACTION_FIELDS or media_fields is not None or text_fields is not None or action in {"set_track_lock", "set_chroma_key", "reset_chroma_key"}) and expected_revision is None:
            raise APIInputError("invalid_field", "Timeline edits require the displayed project's expected_revision.")
        if expected_revision is not None and (
            isinstance(expected_revision, bool)
            or not isinstance(expected_revision, int)
            or expected_revision < 1
        ):
            raise APIInputError("invalid_field", "expected_revision must be a positive integer.")
        try:
            with project_job_gate:
                if (proposal_id is not None or action == "caption_alternative") and (project_import_active(project_id) or jobs.active(project_id=project_id)):
                    raise APIInputError("project_busy", "Wait for processing or import before applying a reviewed alternative.", 409)
                if action == "set_track_lock" and (
                    project_import_active(project_id)
                    or any(job.kind in {"director", "refine"} for job in jobs.active(project_id=project_id))
                ):
                    raise APIInputError("project_busy", "Wait for active editing or source import to finish before changing track locks.", 409)
                if action in {"set_chroma_key", "reset_chroma_key"}:
                    if project_import_active(project_id) or jobs.active(project_id=project_id):
                        raise APIInputError("project_busy", "Wait for active processing or source import to finish before changing Chroma Key.", 409)
                    if action == "set_chroma_key" and payload.get("enabled") is True and not chroma_key_capability(settings)["available"]:
                        raise APIInputError("chroma_unavailable", "The installed FFmpeg does not support Chroma Key. Your footage and edits are unchanged.", 409)
                if (media_fields is not None or text_fields is not None) and (project_import_active(project_id) or jobs.active(project_id=project_id)):
                    raise APIInputError("project_busy", "Wait for active processing or media import to finish before editing media or text.", 409)
                created_layers = []
                def apply_requested_edit(current):
                    require_retained_edit_resumed(current)
                    validate_sequence_version(current)
                    validate_layer_tracks(current)
                    if reviewed_ai:
                        origin = ai_draft_review_status(current).get("origin_id")
                        checked = reviewed_ai_draft_proposal(current, origin)
                        if checked["proposal_id"] != proposal_id:
                            raise APIInputError("stale_ai_draft_proposal", "The source or edit changed. Review the AI draft again before applying it.", 409)
                        if not checked["apply_allowed"]:
                            raise ManualEditError(checked["apply_issue"])
                    elif proposal_id is not None:
                        checked = reviewed_reel_proposal(current, payload.get("candidate_id"))
                        if checked["proposal_id"] != proposal_id:
                            raise APIInputError("stale_reel_proposal", "The source or edit changed. Review the alternative again before applying it.", 409)
                        source_proposal = checked.get("kind") == "unverified_source_candidate"
                        if source_proposal != (action == "apply_review_candidate"):
                            raise APIInputError("invalid_field", "Use the reviewed proposal's matching apply action.")
                        if source_proposal:
                            try:
                                candidate,review_request=checked_source_candidate(current,payload.get("candidate_id"),
                                    source_review_media_identity(current,store.project_dir(project_id)))
                                return apply_source_review_edit(current,candidate,review_request)
                            except ValueError as error:
                                raise ManualEditError(str(error)) from error
                    canonical_payload = payload
                    if timeline_alias:
                        slot = next((slot for slot in ("A", "B")
                                     if payload["track_id"] == f"track:{current['id']}:{slot}"), None)
                        if slot is None or ("slot" in payload and payload["slot"] != slot):
                            raise APIInputError("invalid_timeline_binding", "Select an available primary track in this project.")
                        if not re.fullmatch(rf"primary:{slot}:[A-Za-z0-9_-]{{1,128}}", payload["source_ref"]):
                            raise APIInputError("invalid_timeline_binding", "Select an available primary source for this track.")
                        try:
                            binding = primary_track_binding(current, slot)
                        except TimelineBindingError as error:
                            raise APIInputError("invalid_timeline_binding", "Select an available primary track in this project.") from error
                        if not binding["can_edit_by_id"] or binding["source_ref"] != payload["source_ref"]:
                            raise APIInputError("source_binding_conflict", "The source changed. Refresh and select the clip again.", 409)
                        canonical_payload = {key: value for key, value in payload.items() if key not in {"track_id", "source_ref"}}
                        canonical_payload["slot"] = slot
                    # A stale ready library record must not enable keying on a
                    # missing file. Reset/disable remains available for recovery.
                    if (action == "set_chroma_key" and payload.get("enabled") is True
                            and str(payload.get("slot", "")).startswith("asset_")):
                        selected = chroma_source(current, payload["slot"])
                        if selected is not None:
                            selected_path = _safe_project_child(store.project_dir(project_id), selected.get("relative_path"))
                            if selected_path is None or not selected_path.is_file():
                                raise APIInputError("source_missing", "The selected project video file is unavailable. Import it again or disable its key.", 409)
                    if action in {"media_append","media_insert"}:
                        asset_id = payload.get("asset_id")
                        selected = (current.get("assets") or {}).get(asset_id) if isinstance(asset_id, str) else None
                        if isinstance(selected, dict) and selected.get("kind") == "video" and selected.get("status") == "ready":
                            try:
                                original = safe_asset_path(store.project_dir(project_id), selected.get("path"))
                                preview = safe_asset_path(store.project_dir(project_id), selected.get("preview_path") or selected.get("path"))
                                if not native_io_path(original).is_file() or not native_io_path(preview).is_file():
                                    raise FileNotFoundError()
                            except (FileNotFoundError, ValueError, TypeError) as error:
                                raise APIInputError("asset_unavailable", "This project video is unavailable. Retry its import before appending it.", 409) from error
                    if action == "media_replace_take":
                        for key in ("previous_asset_id", "asset_id"):
                            ident = payload.get(key)
                            asset = current.get("assets", {}).get(ident) if isinstance(ident, str) else None
                            if not isinstance(asset, dict) or asset.get("status") != "ready":
                                continue  # The detached planner will reject this identity.
                            try:
                                for name in (asset.get("path"), asset.get("preview_path") or asset.get("path")):
                                    if not native_io_path(safe_asset_path(store.project_dir(project_id), name)).is_file():
                                        raise FileNotFoundError()
                            except (OSError, TypeError, ValueError) as error:
                                raise APIInputError("asset_unavailable", "An original or prepared preview is missing. Restore or repair it before replacing this take.", 409) from error
                    if action in {"media_roll", "media_slide", "media_detach_audio"}:
                        ids = [payload.get(key) for key in {
                            "media_detach_audio": ("clip_id",),
                            "media_slide": ("left_id", "clip_id", "right_id"),
                            "media_roll": ("left_id", "right_id"),
                        }[action]]
                        for row in (current.get("manual") or {}).get("media_clips") or []:
                            if row.get("id") not in ids:
                                continue
                            asset = (current.get("assets") or {}).get(row.get("asset_id")) or {}
                            try:
                                for name in (asset.get("path"), asset.get("preview_path") or asset.get("path")):
                                    if not native_io_path(safe_asset_path(store.project_dir(project_id), name)).is_file():
                                        raise FileNotFoundError()
                            except (FileNotFoundError, TypeError, ValueError) as error:
                                raise APIInputError("asset_unavailable", "An original or preview is missing. Restore or repair it before changing this cut.", 409) from error
                    before_layers = copy.deepcopy(current) if action in LAYER_ACTION_FIELDS or action in {"transcript_text_batch", "media_roll", "media_slide", "media_track_overwrite", "media_track_lift", "media_set_opacity"} else None
                    result = apply_manual_edit(current, canonical_payload, **({"apply_isolated_proposal": True} if reviewed_ai else {}))
                    if action in {"media_track_overwrite", "media_track_lift"}:
                        if action == "media_track_overwrite":
                            placed = result["manual"]["media_clips"][-1]
                            tid, start, end = placed["track_id"], placed["start"], placed["end"]
                            needed = {placed["asset_id"]}
                        else:
                            from cutroom.track_lift import lift_window
                            from cutroom.sequence import editor_sequence_snapshot
                            start, end = lift_window(before_layers, canonical_payload, editor_sequence_snapshot(before_layers)["duration"])
                            tid, needed = canonical_payload["track_id"], set()
                        needed |= {r["asset_id"] for r in before_layers["manual"].get("media_clips", [])
                            if r.get("track_id") == tid and r["end"] > start and r["start"] < end}
                        try:
                            for aid in needed:
                                a = before_layers["assets"][aid]
                                for name in (a.get("path"), a.get("preview_path") or a.get("path")):
                                    if not native_io_path(safe_asset_path(store.project_dir(project_id), name)).is_file():
                                        raise FileNotFoundError()
                        except (OSError, TypeError, ValueError) as error:
                            # Still inside ProjectStore's detached, revision-locked update.
                            raise APIInputError("asset_unavailable", "An affected original or preview is missing. Restore it before " + ("lifting from" if action == "media_track_lift" else "overwriting") + " this track.", 409) from error
                    if action == "layers_join":
                        try:
                            group_join_receipt(before_layers, result, canonical_payload)
                        except ValueError as error:
                            raise ManualEditError(str(error)) from error
                    if action in {"layers_duplicate", "layers_split"}:
                        try:
                            receipt = group_split_receipt if action == "layers_split" else group_duplicate_receipt
                            created_layers.extend(receipt(before_layers, result, canonical_payload))
                        except ValueError as error:
                            raise ManualEditError(str(error)) from error
                    if before_layers is not None and result == before_layers:
                        # ProjectStore.update otherwise writes a revision even
                        # for an unchanged mutator. Keep this validated no-op
                        # within its revision lock without changing other edits.
                        raise UnchangedLayerSelection(result)
                    return result
                project = store.update(
                    project_id,
                    apply_requested_edit,
                    expected_revision=expected_revision,
                    safety_version=("Before AI draft" if reviewed_ai else "Before timeline reset"
                                    if action == "sequence_reset" else "Before Reel replacement"
                                    if action == "apply_reel_candidate" else None),
                )
        except UnchangedLayerSelection as unchanged:
            project = unchanged.project
        except ManualEditError as error:
            raise APIInputError("invalid_manual_edit", str(error)) from error
        return jsonify({"project": _public_project(project), **({"created": created_layers} if action in {"layers_duplicate", "layers_split"} else {})})

    @app.get("/api/chroma-key/status")
    def chroma_status():
        return jsonify(chroma_key_capability(settings))

    @app.get("/api/projects/<project_id>/chroma-preview/<slot>")
    def chroma_preview(project_id: str, slot: str):
        if set(request.args) - {"time", "revision"}:
            raise APIInputError("invalid_field", "Chroma frame preview accepts only time and revision.")
        project = store.load(project_id)
        source = chroma_source(project, slot)
        if source is None:
            raise APIInputError("source_required", "Choose an available source or ready project video.")
        revision = request.args.get("revision", "")
        if not re.fullmatch(r"[0-9]{1,20}", revision) or int(revision) != project["revision"]:
            raise APIInputError("revision_conflict", "Refresh the project before previewing this source.", 409)
        try:
            native_time = float(request.args.get("time", "0"))
        except (TypeError, ValueError, OverflowError) as error:
            raise APIInputError("invalid_field", "Frame time must be a finite source time.") from error
        duration = float(source["duration"])
        if not math.isfinite(native_time) or not 0 <= native_time < duration:
            raise APIInputError("invalid_field", "Frame time must be inside this source.")
        config = source_chroma_key(project, slot)
        if config["enabled"] and not chroma_key_capability(settings)["available"]:
            raise APIInputError("chroma_unavailable", "The installed FFmpeg does not support Chroma Key.", 409)
        root = store.project_dir(project_id)
        source_path = _safe_project_child(root, source.get("relative_path"))
        if source_path is None or not source_path.is_file():
            raise APIInputError("source_missing", "The original source file is unavailable.", 409)
        background_path = None
        background_identity = None
        try:
            background = chroma_background_asset(project, slot)
            if background is not None:
                background_path = safe_asset_path(root, background.get("path"))
                if not background_path.is_file():
                    raise FileNotFoundError("Missing project background image")
                background_stat = background_path.stat()
                background_identity = [config["background_asset_id"], background_stat.st_size, background_stat.st_mtime_ns]
        except (ValueError, OSError) as error:
            raise APIInputError("chroma_background_unavailable", "The saved background image is unavailable. Choose a ready project image, switch to solid color, or disable the key.", 409) from error
        # Render a bounded source frame with the exact export key/background
        # graph. The ordinary browser video remains an original-footage view.
        width, height = max(2, int(source["width"]) // 2 * 2), max(2, int(source["height"]) // 2 * 2)
        factor = min(1.0, 640 / max(width, height))
        preview_width, preview_height = max(2, int(width * factor) // 2 * 2), max(2, int(height * factor) // 2 * 2)
        cache = root / "cache" / "chroma-preview"
        source_stat = source_path.stat()
        identity = json.dumps([revision, slot, round(native_time, 6), source.get("generation"),
            source.get("relative_path"), source_stat.st_size, source_stat.st_mtime_ns, config, background_identity], sort_keys=True)
        # The SHA256 cache name is longer than the UUID temporary name and can
        # cross Windows MAX_PATH even when FFmpeg's temporary output is short.
        frame = native_io_path(cache / (hashlib.sha256(identity.encode()).hexdigest() + ".png"))
        if not frame.is_file():
            copies.begin_writer()
            g.project_copy_writer = True
            cache.mkdir(parents=True, exist_ok=True)
            temporary = cache / (uuid.uuid4().hex + ".png")
            # Key at the same source dimensions as export, then downscale the
            # opaque result. Never change edge sampling just for this preview.
            try:
                nodes = build_chroma_key_nodes("0:v", "keynative", config, width, height, 25, 1, prefix="keypreview",
                                               background_label="1:v" if background_path is not None else None)
            except ValueError as error:
                raise APIInputError("chroma_preview_unsupported", "This source's dimensions are not supported by Chroma Key. Disable the key to continue editing.", 422) from error
            nodes.append(f"[keynative]scale={preview_width}:{preview_height}[keyframe]")
            command = [settings.ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "1",
                       "-ss", f"{native_time:.6f}", "-i", str(source_path)]
            if background_path is not None:
                command += ["-threads", "1", "-loop", "1", "-framerate", "25", "-t", "1", "-protocol_whitelist", "file,pipe", "-i", str(background_path)]
            command += ["-filter_complex_threads", "1",
                       "-filter_complex", ";".join(nodes), "-map", "[keyframe]", "-frames:v", "1", "-an",
                       "-threads", "1", "-y", str(temporary)]
            try:
                result = subprocess.run(command, capture_output=True, timeout=15)
                if result.returncode or not temporary.is_file():
                    raise APIInputError("chroma_preview_failed", "Could not create the frame preview. Your original footage is unchanged.", 422)
                if store.load(project_id)["revision"] != project["revision"]:
                    raise APIInputError("revision_conflict", "The project changed while creating this preview. Refresh and retry.", 409)
                native_io_path(temporary).replace(frame)
            except subprocess.TimeoutExpired as error:
                raise APIInputError("chroma_preview_timeout", "Frame preview timed out. Retry at a different source time.", 503) from error
            finally:
                temporary.unlink(missing_ok=True)
        if store.load(project_id)["revision"] != project["revision"]:
            raise APIInputError("revision_conflict", "The project changed while creating this preview. Refresh and retry.", 409)
        response = send_file(frame, mimetype="image/png", conditional=False, max_age=0)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Cutroom-Project-Revision"] = str(project["revision"])
        return response

    @app.post("/api/projects/<project_id>/uploads/preflight")
    def preflight_upload(project_id: str):
        payload = _json_object()
        purpose = payload.get("purpose")
        if not isinstance(purpose, str) or purpose not in {"source", "asset"}:
            raise APIInputError("invalid_upload_target", "Choose a source or media-library import.")
        size = payload.get("size_bytes")
        if type(size) is not int or size <= 0:
            raise APIInputError("invalid_upload_size", "The selected file must have a positive integer byte size.")
        if not isinstance(payload.get("filename"), str) or not payload["filename"].strip():
            raise APIInputError("missing_file", "Choose a file to import.")
        filename = sanitize_filename(payload["filename"])
        slot = str(payload.get("slot") or "").upper() if purpose == "source" else None
        if purpose == "source":
            if slot not in {"A", "B"}:
                raise APIInputError("invalid_slot", "Slot must be A or B.")
            if Path(filename).suffix.lower() not in VIDEO_EXTENSIONS:
                raise APIInputError("unsupported_format", "Choose a supported video file.", 415)
            limit = max_upload_bytes
        else:
            try:
                limit = asset_size_limit(asset_kind(filename), max_upload_bytes)
            except MediaLibraryError as error:
                raise APIInputError("invalid_media", str(error)) from error
        if size > limit:
            raise APIInputError("file_too_large", "The file is larger than the import limit.", 413, max_upload_bytes=limit)
        token = payload.get("upload_token")
        if token is not None and not isinstance(token, str):
            raise APIInputError("invalid_upload_token", "The upload token must be a string.")
        local = payload.get("local", False)
        if type(local) is not bool:
            raise APIInputError("invalid_upload_target", "local must be true or false.")
        attach_revision = None
        if "attach_b_revision" in payload:
            attach_revision = payload["attach_b_revision"]
            if (purpose != "source" or slot != "B" or type(attach_revision) is not int
                    or not 0 < attach_revision <= 9_007_199_254_740_991):
                raise APIInputError("invalid_upload_target", "Add Source B requires the reviewed revision of a manual edit.")
        with project_job_gate:
            current = store.load(project_id)
            validate_sequence_version(current)
            validate_layer_tracks(current)
            if purpose == "source":
                if attach_revision is None:
                    require_tracks_unlocked(current)
                else:
                    require_b_attachment(current, attach_revision)
                    if jobs.active(project_id=project_id) or project_import_active(project_id):
                        raise APIInputError("project_busy", "Wait for active processing or import to finish before adding Source B.", 409)
                prune_upload_transactions(time.monotonic())
                old = upload_transactions.get((project_id, slot, token))
                if old is not None:
                    raise APIInputError("upload_cancelled" if old.get("cancelled") else "upload_token_reused", "This upload attempt has ended. Choose the file again.", 409)
            elif jobs.active(project_id=project_id) or project_import_active(project_id):
                raise APIInputError("project_busy", "Wait for active processing or import to finish before adding media.", 409)
            if active_uploads.get(project_id, 0):
                raise APIInputError("project_busy", "Wait for the current media import to finish.", 409)
            if purpose == "asset" and len(current.get("assets") or {}) >= MAX_ASSETS:
                raise APIInputError("asset_limit", f"A project can contain at most {MAX_ASSETS} media assets.")
            ticket, facts = upload_storage.admit(project_id, purpose, slot, filename, size, store.project_dir(project_id),
                                                 token, attach_b_revision=attach_revision, local=local)
        prefix = f"/api/projects/{project_id}/uploads/{ticket.token}"
        return jsonify({"upload_token": ticket.token, "chunk_size_bytes": CHUNK_BYTES,
                        "received_bytes": 0, "size_bytes": size, "expires_in_seconds": upload_storage.ttl,
                        "upload_url": prefix, "cancel_url": prefix + "/cancel", **facts}), 201

    @app.put("/api/projects/<project_id>/uploads/<upload_token>")
    def append_upload(project_id: str, upload_token: str):
        request.max_content_length = CHUNK_BYTES
        length = request.content_length
        if length is None:
            raise APIInputError("upload_length_required", "Upload chunks require a Content-Length header.", 411)
        offset = request.headers.get("X-Cutroom-Upload-Offset", "")
        if not offset.isascii() or not offset.isdigit() or len(offset) > 16:
            raise APIInputError("invalid_upload_offset", "An integer upload offset is required.")
        if request.mimetype != "application/octet-stream":
            raise APIInputError("invalid_upload_chunk", "Upload chunks must use application/octet-stream.", 415)
        received = upload_storage.append(project_id, upload_token, int(offset), length, request.stream,
                                         transport_lease=request.environ.get("cutroom.upload.transport_lease", ""))
        return jsonify({"upload_token": upload_token, "received_bytes": received})

    @app.get("/api/local-files")
    def browse_local_files():
        # Names on this computer are private: only CUTROOM's own page may list
        # them (loopback Host is already enforced for every API request).
        if request.headers.get("Sec-Fetch-Site", "same-origin").lower() not in {"same-origin", "none"}:
            raise APIInputError("cross_site_request", "Only CUTROOM's own window can list this computer's folders.", 403)
        origin = request.headers.get("Origin")
        if origin and not _origin_matches_request(origin):
            raise APIInputError("invalid_origin", "The request origin does not match this CUTROOM instance.", 403)
        from cutroom.local_files import LocalFileError, listing, roots
        path = request.args.get("path")
        if not path:
            return jsonify({"roots": roots()})
        try:
            return jsonify(listing(path))
        except LocalFileError as error:
            raise APIInputError("local_folder_unavailable", str(error), 404) from error

    @app.post("/api/projects/<project_id>/uploads/<upload_token>/local")
    def fill_upload_local(project_id: str, upload_token: str):
        from cutroom.local_files import LocalFileError, checked_file
        payload = _json_object()
        _reject_unknown_fields(payload, {"path"})
        ticket = upload_storage.get(project_id, upload_token)
        kinds = {"video"} if ticket.purpose == "source" else {"video", "audio", "image"}
        try:
            source = checked_file(payload.get("path"), kinds)
        except LocalFileError as error:
            raise APIInputError("local_file_unavailable", str(error), 404) from error
        if sanitize_filename(source.name) != ticket.filename:
            raise APIInputError("upload_target_mismatch", "The chosen file does not match this import.", 409)
        result = upload_storage.fill_from_local(project_id, upload_token, source)
        return jsonify({"upload_token": upload_token, **result})

    @app.post("/api/projects/<project_id>/uploads/<upload_token>/cancel")
    def cancel_upload(project_id: str, upload_token: str):
        with project_job_gate:
            store.load(project_id)
            # A source's cancellation contract includes its post-commit rollback.
            # Preserve it for clients using the preflight's generic cancel URL.
            ticket = upload_storage.tickets.get((project_id, upload_token))
            source_slot = ticket.slot if ticket is not None and ticket.purpose == "source" else None
            if source_slot is None:
                source_slot = next((key[1] for key in upload_transactions if key[0] == project_id and key[2] == upload_token), None)
            if source_slot is not None:
                return cancel_source_upload(project_id, source_slot, upload_token)
            known = upload_storage.cancel(project_id, upload_token)
        return jsonify({"ok": True, "cancelled": True, "known_upload": known})

    @app.post("/api/projects/<project_id>/assets")
    def upload_asset(project_id: str):
        project_root = store.project_dir(project_id)
        ticket = getattr(g, "upload_ticket", None)
        request.max_content_length = (JSON_BODY_LIMIT if ticket is not None
                                      else min(max_upload_bytes, LEGACY_ASSET_UPLOAD_BYTES) + MULTIPART_ALLOWANCE_BYTES)
        with project_job_gate:
            current = store.load(project_id)
            if project_import_active(project_id, exclude_token=ticket.token if ticket else "") or jobs.active(project_id=project_id):
                raise APIInputError("project_busy", "Wait for active processing or import to finish before adding media.", 409)
            if len(current.get("assets") or {}) >= MAX_ASSETS:
                raise APIInputError("asset_limit", f"A project can contain at most {MAX_ASSETS} media assets.")
            active_uploads[project_id] = active_uploads.get(project_id, 0) + 1
        reservation = None
        durable = False
        try:
            uploaded = ticket if ticket is not None else request.files.get("file")
            if not uploaded or not uploaded.filename:
                raise APIInputError("missing_file", "Choose a media file to import.")
            filename = sanitize_filename(uploaded.filename)
            kind = asset_kind(filename)
            limit = asset_size_limit(kind, max_upload_bytes)
            # A finalized chunked request contains metadata only; its durable
            # ticket owns the original byte count and must obey the same file
            # kind/configured limit as preflight. Never confuse body with file.
            file_size = ticket.size if ticket is not None else None
            if (file_size is not None and file_size > limit
                    or ticket is None and request.content_length and request.content_length > limit + MULTIPART_ALLOWANCE_BYTES):
                raise APIInputError("file_too_large", f"This {kind} exceeds the {limit // 1024**2} MB import limit.", 413,
                                    max_upload_bytes=limit)
            asset_id = "asset_" + uuid.uuid4().hex
            reservation = AssetUploadReservation(project_root, asset_id, filename)
            if ticket is None:
                copy_upload(uploaded, reservation.new_original_path(), limit, root=project_root)
                reservation.record_original()
            # Keep a chunked original journal-owned until validation finishes.
            metadata = probe_asset(ticket.path if ticket is not None else reservation.path, kind, settings)
            asset = {"id": asset_id, "name": filename, **metadata, "path": reservation.relative, "status": "preparing", "waveform": []}
            with project_job_gate:
                if ticket is not None and ticket.cancelled:
                    raise UploadStorageError("upload_cancelled", "The upload was cancelled.")
                if ticket is not None:
                    ticket.path.replace(reservation.new_original_path())
                    reservation.record_original()
                current = store.update(project_id, lambda value: value.setdefault("assets", {}).update({asset_id: asset}))
                durable = True
                try:
                    job = copy_safe_submit("prepare_asset", project_id, prepare_asset, project_id, asset_id, store, settings, dedupe_key=asset_id)
                except JobAdmissionError:
                    def discard_asset(value):
                        value["assets"].pop(asset_id, None)
                    store.update(project_id, discard_asset)
                    durable = False
                    raise
            public = _public_project(current)
            return jsonify({"project": public, "asset": public["assets"][asset_id], "asset_id": asset_id, "job": job.public()}), 202
        except MediaLibraryError as exc:
            raise APIInputError("invalid_media", str(exc)) from exc
        except UploadTooLargeError as exc:
            raise APIInputError("file_too_large", "The file is larger than the media import limit.", 413) from exc
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            raise APIInputError("invalid_media", "The media could not be read. Choose a valid video, image, or audio file.") from exc
        finally:
            if reservation is not None and not durable:
                reservation.discard()
            with project_job_gate:
                remaining = active_uploads.get(project_id, 0) - 1
                if remaining > 0:
                    active_uploads[project_id] = remaining
                else:
                    active_uploads.pop(project_id, None)

    def require_stabilization_storage(source: dict[str, Any], source_path: Path, clip=None) -> None:
        # Reserve room for the full-size copy, its intermediate output and editor
        # preview. CRF output varies, so this remains a conservative estimate.
        original_duration = float(source.get("duration") or 0)
        duration = clip["duration"] if clip else original_duration
        pixels = max(1, int(source.get("width") or 0) * int(source.get("height") or 0))
        fps = max(30, float(source.get("fps") or 30))
        estimate = int(duration * pixels * fps * .15 / 8 * 2)
        size = source_path.stat().st_size
        if clip:
            size = math.ceil(size * duration / original_duration)
        required = max(512 * 1024**2, size * 3, estimate) + 1024**3
        if shutil.disk_usage(settings.data_dir).free < required:
            raise APIInputError("insufficient_storage", "There is not enough free space to make a stabilized copy.", 507)

    @app.post("/api/projects/<project_id>/stabilize")
    def stabilize_source(project_id: str):
        payload = _json_object()
        _reject_unknown_fields(payload, {"slot", "expected_revision", "clip_id"})
        slot, revision = payload.get("slot"), payload.get("expected_revision")
        if "clip_id" in payload:
            clip_id = payload["clip_id"]
            if not isinstance(clip_id, str) or not clip_id.strip() or len(clip_id) > 128:
                raise APIInputError("invalid_field", "Choose a timeline clip to stabilize.")
        if not isinstance(slot, str) or slot not in {"A", "B"}:
            raise APIInputError("invalid_slot", "Choose source A or B.")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise APIInputError("invalid_field", "Stabilization requires the displayed project's expected_revision.")
        capability = stabilization_capability(settings)
        if not capability.get("available"):
            raise APIInputError("stabilization_unavailable", capability["message"], 422)
        folder = None
        durable = False
        try:
            with project_job_gate:
                current = store.load(project_id)
                if current["revision"] != revision:
                    raise RuntimeError("revision_conflict")
                if project_import_active(project_id) or jobs.active(project_id=project_id):
                    raise APIInputError("project_busy", "Wait for active processing or import to finish before stabilizing a source.", 409)
                if len(current.get("assets") or {}) >= MAX_ASSETS:
                    raise APIInputError("asset_limit", f"A project can contain at most {MAX_ASSETS} media assets.")
                source = (current.get("sources") or {}).get(slot)
                if not source or source.get("preparation") != "ready" or not source.get("generation"):
                    raise APIInputError("source_not_ready", "Wait for this source to finish preparing before stabilizing it.", 409)
                duration = float(source.get("duration") or 0)
                if (not math.isfinite(duration) or not 0 < duration <= 4 * 3600
                        or int(source.get("width") or 0) < 2 or int(source.get("height") or 0) < 2):
                    raise APIInputError("source_video_required", "Choose a video source no longer than four hours.")
                project_root = store.project_dir(project_id)
                source_path = _safe_project_child(project_root, source.get("relative_path"))
                if source_path is None or not source_path.is_file():
                    raise APIInputError("source_unavailable", "The original source is unavailable. Import it again.", 409)
                stat = source_path.stat()
                try:
                    clip = stabilization_clip(current, slot, payload["clip_id"]) if "clip_id" in payload else None
                except StabilizationError as exc:
                    raise APIInputError("stabilization_clip_unavailable", str(exc), 409) from exc
                require_stabilization_storage(source, source_path, clip)
                asset_id = "asset_" + uuid.uuid4().hex
                path = safe_asset_path(project_root, f"media/assets/{asset_id}/stabilized.mp4")
                folder = path.parent
                folder.mkdir(parents=True)
                stem = sanitize_filename(Path(source.get("name") or f"Source {slot}").stem)[:110]
                if clip:
                    duration = clip["duration"]
                    stem = f"{stem[:80]} {slot} {clip['start']:.3f}-{clip['start'] + duration:.3f}s"
                asset = {
                    "id": asset_id, "name": stem + " stabilized.mp4", "kind": "video", "duration": duration,
                    "width": source["width"], "height": source["height"], "has_audio": bool(source.get("has_audio")),
                    "path": path.relative_to(project_root).as_posix(), "status": "preparing", "waveform": [],
                    "stabilized": True, "_stabilization": {
                        "slot": slot, "generation": source["generation"], "relative_path": source["relative_path"],
                        **({"clip": clip} if clip else {}),
                        "fingerprint": {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns},
                    },
                }
                current = store.update(project_id, lambda value: value.setdefault("assets", {}).update({asset_id: asset}),
                                       expected_revision=revision)
                durable = True
                try:
                    job = copy_safe_submit("prepare_asset", project_id, prepare_stabilized_asset,
                                      project_id, asset_id, store, settings, dedupe_key=asset_id)
                except JobAdmissionError:
                    def discard_stabilized_asset(value):
                        value["assets"].pop(asset_id, None)
                    store.update(project_id, discard_stabilized_asset)
                    durable = False
                    raise
            public = _public_project(current)
            return jsonify({"project": public, "asset": public["assets"][asset_id],
                            "asset_id": asset_id, "job": job.public()}), 202
        finally:
            if folder is not None and not durable:
                try:
                    folder.rmdir()
                except OSError:
                    pass

    # Read-only decoded-original review, separate from proxies and project FPS.
    from cutroom.source_frames import SourceFrameReview, SourceFrameError
    source_frames = SourceFrameReview(store, settings)
    app.extensions["cutroom_source_frames"] = source_frames

    @app.get("/api/projects/<project_id>/assets/<asset_id>/frame-step")
    def source_frame_step(project_id: str, asset_id: str):
        try:
            if any(len(request.args.getlist(key)) != 1 for key in request.args):
                raise SourceFrameError("Choose one source-frame request.", 400)
            return jsonify(source_frames.step(project_id, asset_id, request.args.to_dict()))
        except SourceFrameError as error:
            raise APIInputError("source_frame_unavailable", str(error), error.status) from error

    @app.get("/api/projects/<project_id>/assets/<asset_id>/media")
    def asset_media(project_id: str, asset_id: str):
        return serve_asset(project_id, asset_id, thumbnail=False)

    @app.get("/api/projects/<project_id>/assets/<asset_id>/download")
    def download_asset(project_id: str, asset_id: str):
        if not ASSET_ID_RE.fullmatch(asset_id):
            raise FileNotFoundError(asset_id)
        asset = (store.load(project_id).get("assets") or {}).get(asset_id)
        if not asset or asset.get("status") != "ready":
            raise FileNotFoundError(asset_id)
        path = native_io_path(safe_asset_path(store.project_dir(project_id), asset.get("path")))
        if not path.is_file():
            raise FileNotFoundError(asset_id)
        return send_file(path, conditional=True, as_attachment=True, download_name=sanitize_filename(asset.get("name")))

    @app.post("/api/projects/<project_id>/assets/<asset_id>/repair-preview")
    def repair_asset_preview(project_id: str, asset_id: str):
        from cutroom.preview_repair import repair_asset
        from cutroom.media_library import _PREPARATION_BINDING_FIELDS

        payload = request.get_json()
        if not isinstance(payload, dict):
            raise APIInputError("invalid_request", "Expected an object", 400)
        _reject_unknown_fields(payload, {"expected_revision", "operation_token"})
        token = payload.get("operation_token")
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
            raise APIInputError(
                "invalid_token", "A repair operation token is required", 400
            )
        key = (
            "repair:" + asset_id + ":" + str(payload.get("expected_revision")) + ":" + token
        )
        with project_job_gate:
            for previous in jobs.list(kind="prepare_asset", limit=10000):
                if previous.dedupe_key.endswith(":" + token):
                    if previous.project_id != project_id or previous.dedupe_key != key:
                        raise APIInputError(
                            "repair_token_conflict",
                            "This repair token belongs to another request",
                            409,
                        )
                    return jsonify(
                        {
                            "project": _public_project(store.load(project_id)),
                            "job": previous.public(),
                        }
                    ), 200
            copies.require_idle()
            current = store.load(project_id)
            if type(payload.get("expected_revision")) is not int or payload[
                "expected_revision"
            ] != current.get("revision"):
                raise APIInputError(
                    "revision_conflict", "Reload the saved project before repairing", 409
                )
            validate_sequence_version(current)
            validate_layer_tracks(current)
            asset = (current.get("assets") or {}).get(asset_id)
            if (
                not ASSET_ID_RE.fullmatch(asset_id)
                or not isinstance(asset, dict)
                or asset.get("status") != "ready"
            ):
                raise APIInputError(
                    "repair_unavailable", "Repair requires an existing ready asset", 409
                )
            if project_import_active(project_id) or jobs.active(project_id=project_id):
                raise APIInputError(
                    "project_busy", "Wait for active processing or import", 409
                )
            binding = {k: copy.deepcopy(asset.get(k)) for k in _PREPARATION_BINDING_FIELDS}
            job = copy_safe_submit(
                "prepare_asset",
                project_id,
                repair_asset,
                project_id,
                asset_id,
                store,
                settings,
                binding,
                dedupe_key=key,
            )
            return jsonify({"project": _public_project(current), "job": job.public()}), 202

    @app.post("/api/projects/<project_id>/assets/<asset_id>/prepare")
    def retry_asset_preparation(project_id: str, asset_id: str):
        with project_job_gate:
            current = store.load(project_id)
            asset = (current.get("assets") or {}).get(asset_id)
            if not ASSET_ID_RE.fullmatch(asset_id) or not asset:
                raise FileNotFoundError(asset_id)
            if project_import_active(project_id) or jobs.active(project_id=project_id):
                raise APIInputError("project_busy", "Wait for active processing or import to finish before retrying.", 409)
            if asset.get("status") == "ready":
                return jsonify({"project": _public_project(current)})
            preparation = prepare_asset
            if asset.get("_stabilization"):
                require_layer_asset_unlocked(current, asset_id)
                capability = stabilization_capability(settings)
                if not capability.get("available"):
                    raise APIInputError("stabilization_unavailable", capability["message"], 422)
                try:
                    source_path = pinned_stabilization_source(store.project_dir(project_id), current, asset["_stabilization"])
                except StabilizationError as exc:
                    raise APIInputError("stabilization_source_changed", str(exc), 409) from exc
                require_stabilization_storage(current["sources"][asset["_stabilization"]["slot"]], source_path,
                                              asset["_stabilization"].get("clip"))
                preparation = prepare_stabilized_asset
            current = store.update(project_id, lambda value: value["assets"][asset_id].update(status="preparing"))
            try:
                job = copy_safe_submit("prepare_asset", project_id, preparation, project_id, asset_id, store, settings, dedupe_key=asset_id)
            except JobAdmissionError:
                store.update(project_id, lambda value: value["assets"][asset_id].update(status="failed"))
                raise
            return jsonify({"project": _public_project(current), "job": job.public()}), 202

    @app.get("/api/projects/<project_id>/assets/<asset_id>/thumbnail")
    def asset_thumbnail(project_id: str, asset_id: str):
        return serve_asset(project_id, asset_id, thumbnail=True)

    def serve_asset(project_id: str, asset_id: str, *, thumbnail: bool):
        if not ASSET_ID_RE.fullmatch(asset_id):
            raise FileNotFoundError(asset_id)
        asset = (store.load(project_id).get("assets") or {}).get(asset_id)
        if not asset or asset.get("status") != "ready":
            raise FileNotFoundError(asset_id)
        path = native_io_path(safe_asset_path(store.project_dir(project_id), asset.get("thumbnail_path" if thumbnail else "preview_path")))
        if not path.is_file():
            raise FileNotFoundError(asset_id)
        return send_file(path, conditional=True)

    @app.delete("/api/projects/<project_id>")
    def delete_project(project_id: str):
        with project_job_gate:
            store.load(project_id)
            if project_import_active(project_id):
                raise APIInputError(
                    "project_busy",
                    "A source upload is still in progress. Cancel it or wait before deleting the project.",
                    409,
                )
            active = jobs.active(project_id=project_id)
            if active:
                raise APIInputError(
                    "project_busy",
                    "This project has active work. Wait for it to finish or stop it in the editor before deleting the project.",
                    409,
                )
            for transaction_key in [key for key in upload_transactions if key[0] == project_id]:
                transaction = upload_transactions.pop(transaction_key)
                discard_upload_rollback(transaction)
            app.extensions["cutroom_cancel_edit_proxies"](project_id)
            try:
                store.delete(project_id)
            except OSError as exc:
                raise APIInputError(
                    "project_files_busy",
                    "Windows is still closing a project media file. Try deleting the project again in a moment.",
                    409,
                ) from exc
        return jsonify({"ok": True})

    @app.post("/api/projects/<project_id>/sources/<slot>")
    def upload_source(project_id: str, slot: str):
        slot = slot.upper()
        if slot not in {"A", "B"}:
            return jsonify({"error": "invalid_slot", "message": "Slot must be A or B."}), 400
        # Reject obviously oversized multipart requests before Flask parses the file body.
        content_length = int(request.content_length or 0)
        if content_length > max_upload_bytes + 16 * 1024**2:
            return jsonify({
                "error": "file_too_large",
                "message": "The selected video is larger than the configured upload limit.",
                "max_upload_bytes": max_upload_bytes,
            }), 413
        supplied_token = str(request.headers.get("X-Cutroom-Upload-Token") or "").strip()
        if supplied_token and not UPLOAD_TOKEN_PATTERN.fullmatch(supplied_token):
            raise APIInputError(
                "invalid_upload_token",
                "X-Cutroom-Upload-Token must contain 16-128 letters, numbers, underscores, or hyphens.",
            )
        upload_token = supplied_token or uuid.uuid4().hex
        transaction_id = uuid.uuid4().hex
        transaction_key = (project_id, slot, upload_token)
        project_root = store.project_dir(project_id)
        media_dir = project_root / "media"
        staging: Path | None = None
        destination: Path | None = None
        backup: Path | None = None
        rollback_path: Path | None = None
        previous_media_path: Path | None = None
        installed_destination = False
        previous_source: dict[str, Any] | None = None
        ticket = getattr(g, "upload_ticket", None)
        attach_revision = ticket.attach_b_revision if ticket is not None else None
        if request.headers.get("X-Cutroom-Source-Intent") == "attach-empty-b" and attach_revision is None:
            raise APIInputError("upload_target_mismatch", "Source B must be reserved without replacing the edit.", 409)
        with project_job_gate:
            current_project = store.load(project_id)
            validate_sequence_version(current_project)
            validate_layer_tracks(current_project)
            if attach_revision is None:
                require_tracks_unlocked(current_project)
            else:
                require_b_attachment(current_project, attach_revision)
                if jobs.active(project_id=project_id) or project_import_active(project_id, exclude_token=upload_token):
                    raise APIInputError("project_busy", "Wait for active processing or import to finish before adding Source B.", 409)
            now = time.monotonic()
            prune_upload_transactions(now)
            existing_transaction = upload_transactions.get(transaction_key)
            if existing_transaction is not None:
                if existing_transaction.get("cancelled"):
                    return jsonify({
                        "error": "upload_cancelled",
                        "message": "The upload was cancelled before it started.",
                        "upload_token": upload_token,
                    }), 409
                raise APIInputError(
                    "upload_token_reused",
                    "This upload token is already in use. Start the upload again with a new token.",
                    409,
                )
            if len(upload_transactions) >= MAX_UPLOAD_TRANSACTIONS:
                raise APIInputError(
                    "too_many_uploads",
                    "Too many upload transactions are active. Wait for an import to finish and try again.",
                    429,
                )
            upload_transactions[transaction_key] = {
                "generation": transaction_id,
                "cancelled": False,
                "active": True,
                "updated_at": now,
                "attach_b": attach_revision is not None,
            }
            active_uploads[project_id] = active_uploads.get(project_id, 0) + 1
        try:
            uploaded = ticket if ticket is not None else request.files.get("file")
            if not uploaded or not uploaded.filename:
                return jsonify({"error": "missing_file", "message": "Choose a video file."}), 400
            filename = sanitize_filename(uploaded.filename)
            extension = Path(filename).suffix.lower()
            if extension not in VIDEO_EXTENSIONS:
                return jsonify({"error": "unsupported_format", "message": f"Unsupported video format: {extension or 'unknown'}"}), 415
            destination = media_dir / (f"source-B-{transaction_id}{extension}" if attach_revision is not None
                                       else f"source-{slot}{extension}")
            staging = ticket.path if ticket is not None else media_dir / f".upload-{slot}-{transaction_id}{extension}"
            backup = media_dir / f".{destination.name}.{transaction_id}.backup"
            if upload_cancel_requested(transaction_key, transaction_id):
                return jsonify({
                    "error": "upload_cancelled",
                    "message": "The upload was cancelled.",
                    "upload_token": upload_token,
                }), 409
            try:
                if ticket is None:
                    copy_upload(uploaded, staging, max_upload_bytes, root=project_root)
            except UploadTooLargeError:
                return jsonify({
                    "error": "file_too_large",
                    "message": "The selected video is larger than the configured upload limit.",
                    "max_upload_bytes": max_upload_bytes,
                }), 413
            if upload_cancel_requested(transaction_key, transaction_id):
                return jsonify({
                    "error": "upload_cancelled",
                    "message": "The upload was cancelled.",
                    "upload_token": upload_token,
                }), 409
            try:
                metadata = (probe_media(staging, settings, original_filename=filename)
                            if ticket is not None else probe_media(staging, settings))
            except (ValueError, subprocess.SubprocessError):
                return jsonify({
                    "error": "invalid_media",
                    "message": "The selected file could not be read as a valid video.",
                }), 422
            if upload_cancel_requested(transaction_key, transaction_id):
                return jsonify({
                    "error": "upload_cancelled",
                    "message": "The upload was cancelled.",
                    "upload_token": upload_token,
                }), 409

            source_record = {
                "slot": slot,
                "name": filename,
                "generation": transaction_id,
                "relative_path": destination.relative_to(project_root).as_posix(),
                **metadata,
                "preview_relative_path": None,
                "preparation": "queued",
            }

            def commit_upload(project: dict[str, Any]) -> None:
                nonlocal installed_destination, previous_source, previous_media_path, rollback_path
                validate_sequence_version(project)
                validate_layer_tracks(project)
                if attach_revision is not None:
                    generation = require_b_attachment(project, attach_revision)
                    if destination.exists() or destination.is_symlink():
                        raise APIInputError("upload_conflict", "The Source B destination changed. Choose the file again.", 409)
                    source_record["parallel_a_generation"] = generation
                    staging.replace(destination)
                    installed_destination = True
                    project["sources"]["B"] = source_record
                    # Profiles for the new original will be prepared independently.
                    # Never reset the draft, analysis, manual state or edit history.
                    for profiles in (project.get("pre_analysis") or {}).values():
                        if isinstance(profiles, dict):
                            profiles.pop("B", None)
                    return
                # Source replacement clears the shared draft, so every locked
                # lane must be checked before any physical file is moved.
                require_tracks_unlocked(project)
                if slot == "A":
                    require_layer_tracks_unlocked(project)
                _anchor_tracked_layers_before_source_change(project, slot)
                current = project.setdefault("sources", {}).get(slot)
                # The first manual import establishes the full-length timeline
                # in the same transaction as the recording. No AI or second
                # revision-sensitive request is needed. Never restart an edit
                # automatically when replacing an existing recording.
                start_first_manual = (slot == "A" and current is None
                                      and project.get("settings", {}).get("workflow") == "manual"
                                      and not project.get("draft"))
                previous_source = json.loads(json.dumps(current)) if isinstance(current, dict) else None
                if previous_source is not None:
                    previous_media_path = _safe_project_child(project_root, previous_source.get("relative_path"))
                    if previous_media_path is not None and previous_media_path.is_file():
                        rollback_path = media_dir / f".rollback-{slot}-{transaction_id}{previous_media_path.suffix.lower()}"
                        previous_media_path.replace(rollback_path)
                if destination.exists():
                    destination.replace(backup)
                staging.replace(destination)
                installed_destination = True
                project["sources"][slot] = source_record
                if slot == "A":
                    apply_automatic_name(project, name_from_source(source_record.get("name")))
                project.setdefault("pre_analysis", {}).setdefault("audio", {}).pop(slot, None)
                project.setdefault("pre_analysis", {}).setdefault("vision", {}).pop(slot, None)
                project["analysis"] = None
                project["draft"] = None
                _reset_manual_after_source_change(project, slot, replacing=previous_source is not None)
                if start_first_manual:
                    start_manual_draft(project)

            with project_job_gate:
                transaction = upload_transactions.get(transaction_key)
                if not transaction or transaction.get("generation") != transaction_id or transaction.get("cancelled"):
                    return jsonify({
                        "error": "upload_cancelled",
                        "message": "The upload was cancelled.",
                        "upload_token": upload_token,
                    }), 409
                if attach_revision is not None and (jobs.active(project_id=project_id)
                        or active_uploads.get(project_id, 0) > 1
                        or upload_storage.active_for_project(project_id, exclude_token=upload_token)):
                    raise APIInputError("project_busy", "Wait for active processing or import to finish before adding Source B.", 409)
                try:
                    project = store.update(project_id, commit_upload, expected_revision=attach_revision)
                except Exception:
                    if installed_destination:
                        destination.unlink(missing_ok=True)
                    if backup.exists():
                        backup.replace(destination)
                    if rollback_path is not None and rollback_path.exists() and previous_media_path is not None:
                        previous_media_path.parent.mkdir(parents=True, exist_ok=True)
                        rollback_path.replace(previous_media_path)
                    raise

                transaction["previous_source"] = previous_source
                transaction["rollback_path"] = rollback_path
                transaction["committed"] = True
                for other_key, other_transaction in upload_transactions.items():
                    if other_key[:2] != (project_id, slot) or other_key == transaction_key:
                        continue
                    other_transaction["superseded"] = True
                    discard_upload_rollback(other_transaction)
                try:
                    backup.unlink(missing_ok=True)
                except OSError as exc:
                    app.logger.warning("Could not remove the upload rollback backup: %s", exc)
                if attach_revision is None:
                    try:
                        _cleanup_old_source(project_root, slot, previous_source, keep=destination)
                    except OSError as exc:
                        app.logger.warning("Could not remove superseded source assets: %s", exc)
                for active_job in jobs.active(project_id=project_id, kind="prepare_source"):
                    if str(active_job.dedupe_key).split(":", 1)[0] == slot:
                        jobs.cancel(active_job.id)
                try:
                    job = copy_safe_submit(
                        "prepare_source",
                        project_id,
                        _prepare_source,
                        project_id,
                        slot,
                        transaction_id,
                        store,
                        settings,
                        dedupe_key=f"{slot}:{transaction_id}",
                    )
                except JobAdmissionError as exc:
                    # The import is already durable. Report success and leave a
                    # retryable state instead of returning an error that falsely
                    # implies the user's footage was lost.
                    try:
                        _mark_source_preparation(
                            store,
                            project_id,
                            slot,
                            transaction_id,
                            "failed",
                            f"Preparation queue unavailable: {exc}",
                        )
                    except OSError as error:
                        # The original is committed. Failure to persist the
                        # retryable preparation status must not report a lost import.
                        app.logger.warning("Source imported; could not save deferred preparation status: %s", error)
                    project = store.load(project_id)
                    job = None
        finally:
            if staging is not None:
                staging.unlink(missing_ok=True)
            with project_job_gate:
                remaining_uploads = active_uploads.get(project_id, 0) - 1
                if remaining_uploads > 0:
                    active_uploads[project_id] = remaining_uploads
                else:
                    active_uploads.pop(project_id, None)
                transaction = upload_transactions.get(transaction_key)
                if transaction and transaction.get("generation") == transaction_id:
                    transaction["active"] = False
                    transaction["updated_at"] = time.monotonic()
                    if isinstance(transaction.get("rollback_path"), Path):
                        expiration = threading.Timer(
                            UPLOAD_TRANSACTION_TTL_SECONDS + 1,
                            expire_upload_transaction,
                            args=(transaction_key, transaction_id),
                        )
                        expiration.daemon = True
                        transaction["expiration"] = expiration
                        expiration.start()
                prune_upload_transactions(time.monotonic())
        public_project = _public_project(project)
        return jsonify({
            "project": public_project,
            "source": public_project.get("sources", {}).get(slot),
            "job": job.public() if job is not None else None,
            "preparation_deferred": job is None,
            "upload_token": upload_token,
        }), 201

    @app.post("/api/projects/<project_id>/sources/<slot>/uploads/<upload_token>/cancel")
    def cancel_source_upload(project_id: str, slot: str, upload_token: str):
        slot = slot.upper()
        if slot not in {"A", "B"}:
            raise APIInputError("invalid_slot", "Slot must be A or B.")
        if not UPLOAD_TOKEN_PATTERN.fullmatch(upload_token):
            raise APIInputError(
                "invalid_upload_token",
                "Upload token must contain 16-128 letters, numbers, underscores, or hyphens.",
            )

        transaction_key = (project_id, slot, upload_token)
        removed = False
        restored = False
        rollback_available = True
        with project_job_gate:
            project = store.load(project_id)
            upload_storage.cancel(project_id, upload_token)
            now = time.monotonic()
            prune_upload_transactions(now)
            transaction = upload_transactions.get(transaction_key)
            known_upload = transaction is not None
            if transaction and transaction.get("attach_b") and transaction.get("committed"):
                # An attached recording becomes project media at the atomic
                # commit boundary. A late Stop must not erase the edit by
                # entering the old source-replacement rollback path.
                return jsonify({"cancelled": False, "too_late": True, "known_upload": True,
                                "generation": transaction["generation"]}), 202
            if transaction is None:
                if len(upload_transactions) >= MAX_UPLOAD_TRANSACTIONS:
                    raise APIInputError(
                        "too_many_uploads",
                        "Too many upload transactions are active. Wait for an import to finish and try again.",
                        429,
                    )
                transaction = {
                    "generation": None,
                    "cancelled": True,
                    "active": False,
                    "updated_at": now,
                }
                upload_transactions[transaction_key] = transaction
            else:
                transaction["cancelled"] = True
                transaction["updated_at"] = now

            generation = str(transaction.get("generation") or "")
            active = bool(transaction.get("active"))
            if generation and not transaction.get("superseded"):
                current = project.get("sources", {}).get(slot)
                if isinstance(current, dict) and str(current.get("generation") or "") == generation:
                    uploaded_source = json.loads(json.dumps(current))
                    replacement_source = transaction.get("previous_source")
                    if isinstance(replacement_source, dict):
                        replacement_source = json.loads(json.dumps(replacement_source))
                    else:
                        replacement_source = None
                    rollback_path = transaction.get("rollback_path")
                    rollback_available = replacement_source is None or (
                        isinstance(rollback_path, Path) and rollback_path.is_file()
                    )
                    if rollback_available:
                        validate_sequence_version(project)
                        validate_layer_tracks(project)
                        require_tracks_unlocked(project)
                        if slot == "A":
                            require_layer_tracks_unlocked(project)
                        for active_job in jobs.active(project_id=project_id, kind="prepare_source"):
                            if str(active_job.dedupe_key) == f"{slot}:{generation}":
                                jobs.cancel(active_job.id)

                        current_path = _safe_project_child(
                            store.project_dir(project_id),
                            uploaded_source.get("relative_path"),
                        )
                        replacement_path = (
                            _safe_project_child(store.project_dir(project_id), replacement_source.get("relative_path"))
                            if replacement_source is not None
                            else None
                        )
                        cancelled_path = store.project_dir(project_id) / "media" / (
                            f".cancelled-{slot}-{generation}{current_path.suffix if current_path is not None else ''}"
                        )
                        moved_current = False
                        restored_file = False
                        if current_path is not None and current_path.is_file():
                            current_path.replace(cancelled_path)
                            moved_current = True
                        if replacement_source is not None:
                            if replacement_path is None or not isinstance(rollback_path, Path):
                                raise RuntimeError("Invalid upload rollback state")
                            replacement_path.parent.mkdir(parents=True, exist_ok=True)
                            rollback_path.replace(replacement_path)
                            restored_file = True

                        def roll_back_cancelled_upload(latest: dict[str, Any]) -> None:
                            source = latest.setdefault("sources", {}).get(slot)
                            if not isinstance(source, dict) or str(source.get("generation") or "") != generation:
                                raise RuntimeError("upload_generation_changed")
                            if replacement_source is not None:
                                replacement_source["preview_relative_path"] = None
                                replacement_source["thumbnail_names"] = []
                                replacement_source["preparation"] = "queued"
                                replacement_source.pop("preparation_error", None)
                                replacement_source["audio_profile_ready"] = False
                            _anchor_tracked_layers_before_source_change(latest, slot)
                            latest["sources"][slot] = replacement_source
                            latest.setdefault("pre_analysis", {}).setdefault("audio", {}).pop(slot, None)
                            latest.setdefault("pre_analysis", {}).setdefault("vision", {}).pop(slot, None)
                            latest["analysis"] = None
                            latest["draft"] = None
                            _reset_manual_after_source_change(
                                latest,
                                slot,
                                replacing=replacement_source is not None,
                            )

                        try:
                            project = store.update(project_id, roll_back_cancelled_upload)
                        except Exception:
                            if restored_file and replacement_path is not None and isinstance(rollback_path, Path):
                                replacement_path.replace(rollback_path)
                            if moved_current and current_path is not None and cancelled_path.exists():
                                current_path.parent.mkdir(parents=True, exist_ok=True)
                                cancelled_path.replace(current_path)
                            raise
                        else:
                            removed = True
                            restored = replacement_source is not None
                            cancelled_path.unlink(missing_ok=True)
                            transaction["rolled_back"] = True
                            transaction["superseded"] = True
                            discard_upload_rollback(transaction)
                            try:
                                _cleanup_old_source(
                                    store.project_dir(project_id),
                                    slot,
                                    uploaded_source,
                                    keep=replacement_path,
                                )
                            except OSError as exc:
                                app.logger.warning("Could not remove cancelled upload assets: %s", exc)
                            if replacement_source is not None:
                                restored_generation = str(replacement_source.get("generation") or "")
                                try:
                                    copy_safe_submit(
                                        "prepare_source",
                                        project_id,
                                        _prepare_source,
                                        project_id,
                                        slot,
                                        restored_generation,
                                        store,
                                        settings,
                                        dedupe_key=f"{slot}:{restored_generation}",
                                    )
                                except JobAdmissionError as exc:
                                    _mark_source_preparation(
                                        store,
                                        project_id,
                                        slot,
                                        restored_generation,
                                        "failed",
                                        f"Preparation queue unavailable: {exc}",
                                    )
                                    project = store.load(project_id)

        return jsonify({
            "cancelled": True,
            "active": active,
            "removed": removed,
            "restored": restored,
            "rollback_available": rollback_available,
            "known_upload": known_upload,
        }), 202

    @app.delete("/api/projects/<project_id>/sources/<slot>")
    def remove_source(project_id: str, slot: str):
        slot = slot.upper()
        if slot not in {"A", "B"}:
            return jsonify({"error": "invalid_slot", "message": "Slot must be A or B."}), 400
        previous_source: dict[str, Any] | None = None

        class SourceAlreadyMissing(RuntimeError):
            pass

        def remove(project: dict[str, Any]) -> None:
            nonlocal previous_source
            source = project.setdefault("sources", {}).get(slot)
            if not isinstance(source, dict):
                raise SourceAlreadyMissing()
            _anchor_tracked_layers_before_source_change(project, slot)
            previous_source = dict(source) if isinstance(source, dict) else None
            project["sources"][slot] = None
            project.setdefault("pre_analysis", {}).setdefault("audio", {}).pop(slot, None)
            project.setdefault("pre_analysis", {}).setdefault("vision", {}).pop(slot, None)
            project["analysis"] = None
            project["draft"] = None
            _reset_manual_after_source_change(project, slot)

        with project_job_gate:
            current_project = store.load(project_id)
            validate_sequence_version(current_project)
            validate_layer_tracks(current_project)
            require_tracks_unlocked(current_project)
            if slot == "A":
                require_layer_tracks_unlocked(current_project)
            for active_job in jobs.active(project_id=project_id, kind="prepare_source"):
                if str(active_job.dedupe_key).split(":", 1)[0] == slot:
                    jobs.cancel(active_job.id)
            app.extensions["cutroom_cancel_edit_proxies"](project_id, slot)
            try:
                project = store.update(project_id, remove)
            except SourceAlreadyMissing:
                project = store.load(project_id)
            else:
                try:
                    _cleanup_old_source(store.project_dir(project_id), slot, previous_source)
                except OSError as exc:
                    app.logger.warning("Could not remove source assets: %s", exc)
            for transaction_key, transaction in list(upload_transactions.items()):
                if transaction_key[:2] != (project_id, slot):
                    continue
                transaction["superseded"] = True
                discard_upload_rollback(transaction)
        return jsonify({"project": _public_project(project)})

    @app.post("/api/projects/<project_id>/sources/<slot>/prepare")
    def retry_source_preparation(project_id: str, slot: str):
        slot = slot.upper()
        if slot not in {"A", "B"}:
            raise APIInputError("invalid_slot", "Slot must be A or B.")
        project = store.load(project_id)
        source = project.get("sources", {}).get(slot)
        if not source:
            raise APIInputError("source_required", f"Source {slot} is missing.", 404)
        generation = str(source.get("generation") or "")
        if not generation:
            raise APIInputError("invalid_source", "The source cannot be prepared because its generation is missing.", 409)
        dedupe_key = f"{slot}:{generation}"
        active = [
            job for job in jobs.active(project_id=project_id, kind="prepare_source")
            if job.dedupe_key == dedupe_key
        ]
        if active:
            return jsonify({"project": _public_project(project), "job": active[0].public()}), 200

        def mark_queued(latest: dict[str, Any]) -> None:
            current = latest.get("sources", {}).get(slot)
            if not current or str(current.get("generation") or "") != generation:
                raise RuntimeError("project_changed_during_analysis")
            current["preparation"] = "queued"

        with project_job_gate:
            # Reload and validate inside the same admission gate used by source
            # replacement/deletion, otherwise a retry can enqueue stale work.
            project = store.update(project_id, mark_queued)
            try:
                job = copy_safe_submit(
                    "prepare_source",
                    project_id,
                    _prepare_source,
                    project_id,
                    slot,
                    generation,
                    store,
                    settings,
                    dedupe_key=dedupe_key,
                )
            except JobAdmissionError as exc:
                _mark_source_preparation(
                    store,
                    project_id,
                    slot,
                    generation,
                    "failed",
                    f"Preparation queue unavailable: {exc}",
                )
                raise
        return jsonify({"project": _public_project(project), "job": job.public()}), 202

    @app.post("/api/projects/<project_id>/retained-edit/resume")
    def retained_edit_resume(project_id: str):
        payload = _json_object()
        _reject_unknown_fields(payload, {"expected_revision"})
        revision = payload.get("expected_revision")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise APIInputError("invalid_revision", "Refresh the project before resuming its edit.")
        with project_job_gate:
            if jobs.active(project_id=project_id) or project_import_active(project_id):
                raise APIInputError("project_busy", "Wait for current processing before resuming the edit.", 409)
            try:
                project = store.update(project_id, lambda current: resume_retained_edit(current, store.project_dir(project_id)), expected_revision=revision)
            except (ValueError, TypeError, KeyError) as error:
                raise APIInputError("invalid_retained_edit", public_retained_edit_issue(error)) from error
        return jsonify({"project": _public_project(project)})

    @app.post("/api/projects/<project_id>/manual-draft")
    def manual_draft(project_id: str):
        payload = _json_object()
        _reject_unknown_fields(payload, {"expected_revision"})
        revision = payload.get("expected_revision")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
            raise APIInputError("invalid_revision", "Refresh the project before starting your timeline.")
        with project_job_gate:
            if jobs.active(project_id=project_id) or project_import_active(project_id):
                raise APIInputError("project_busy", "Wait for your recordings to finish preparing.", 409)
            try:
                project = store.update(project_id, start_manual_draft, expected_revision=revision)
            except ManualEditError as error:
                raise APIInputError("invalid_manual_edit", str(error)) from error
        return jsonify({"project": _public_project(project)})

    @app.post("/api/projects/<project_id>/director/request-review")
    def review_director_request(project_id: str):
        from cutroom.instruction_contract import build_instruction_contract, effective_duration_bounds
        payload = _json_object()
        _validate_settings_payload(payload)
        project = store.load(project_id)
        effective = {**project.get("settings", {}), **payload}
        contract = build_instruction_contract(effective)
        source_duration = (project.get("sources", {}).get("A") or {}).get("duration")
        bounds = effective_duration_bounds(effective, source_duration) if not contract["issues"] and effective.get("goal", "short") == "short" else None
        return jsonify({"project_id": project_id, "revision": project["revision"],
                        "contract": contract, "duration_bounds": bounds,
                        "source_duration": source_duration,
                        "ready": not bool(contract["issues"]),
                        "scope": "deterministic_request_check_only_not_semantic_approval"})

    @app.post("/api/projects/<project_id>/director")
    def run_director(project_id: str):
        find_header = request.headers.get("X-Cutroom-Find-Clips")
        if find_header not in (None, "1"):
            raise APIInputError("invalid_field", "Find clips must be 1 when supplied.")
        find_clips = find_header == "1"
        payload = _json_object()
        _validate_settings_payload(payload)
        preserve_header = request.headers.get("X-Cutroom-Preserve-Edit")
        if preserve_header is not None and preserve_header != "1":
            raise APIInputError("invalid_field", "Preserve edit must be 1 when supplied.")
        preserve_current_edit = preserve_header == "1"
        reviewed_header = request.headers.get("X-Cutroom-Reviewed-Revision")
        if preserve_current_edit and reviewed_header is None:
            raise APIInputError("invalid_field", "Preserving the current edit requires its reviewed revision.")
        reviewed_revision = None
        if reviewed_header is not None:
            if not re.fullmatch(r"[1-9][0-9]{0,15}", reviewed_header) or int(reviewed_header) > 9_007_199_254_740_991:
                raise APIInputError("invalid_field", "Reviewed revision must be a positive safe integer.")
            reviewed_revision = int(reviewed_header)

        def require_reviewed_revision(current: dict[str, Any]) -> None:
            if reviewed_revision is not None and current.get("revision") != reviewed_revision:
                raise APIInputError("request_review_stale", "The project changed after request review. Review again; the current edit was kept.", 409)

        project = store.load(project_id)
        validate_layer_tracks(project)
        require_retained_edit_resumed(project)
        require_reviewed_revision(project)
        require_tracks_unlocked(project)
        if not project.get("sources", {}).get("A"):
            return jsonify({"error": "source_required", "message": "Add source A before generating an edit."}), 400
        effective = dict(project.get("settings", {}))
        effective.update(payload)
        from cutroom.instruction_contract import assert_instruction_contract
        from cutroom.story_budget import StoryBudgetError
        try:
            assert_instruction_contract(effective)
        except StoryBudgetError as error:
            raise APIInputError("instruction_contract", str(error), **error.diagnostic) from error
        goal = str(effective.get("goal") or "short")
        # Snapshot consent and admit the job under the same gate as connection
        # changes. A successful switch to Local can never race an older cloud job.
        with project_job_gate:
            selected_settings = connections.job_settings(settings)
            from cutroom.transcription_adapter import require_transcription_connection
            if find_clips:
                from cutroom.transcription_adapter import engine as speech_engine
                if (reviewed_revision is None or goal != "short" or project.get("draft") or preserve_current_edit
                        or project["sources"].get("B") or cloud_enabled(selected_settings)
                        or speech_engine(selected_settings) not in {"local", "legacy"}):
                    raise APIInputError("invalid_field", "Find clips needs a new single-source Short with local AI and speech.")
            require_transcription_connection(selected_settings)
            if cloud_enabled(selected_settings):
                require_connection(selected_settings)
            if not find_clips and goal in {"short", "podcast"}:
                status = story_ai_status(selected_settings, effective)
                if not status["ready"]:
                    return jsonify({
                        "error": "story_ai_required",
                        "message": (
                            "Story AI is disabled in CUTROOM configuration."
                            if status["reason"] == "ai_disabled"
                            else "Local Story AI is not ready. Use Retry AI to prepare the engine, then retry this edit."
                            if status["reason"] == "ollama_unavailable"
                            else f"Story AI model {status['recommended_model']} must be installed before this edit can be created."
                        ),
                        "story_ai": status,
                        "runtime": ai_runtime.snapshot(),
                        "recommended_model": status["recommended_model"],
                    }), 409
            def require_source(latest: dict[str, Any]) -> None:
                require_reviewed_revision(latest)
                require_tracks_unlocked(latest)
                if not latest.get("sources", {}).get("A"):
                    raise APIInputError("source_required", "Add source A before generating an edit.")

            job = submit_project_job(
                "director",
                project_id,
                analyze_project,
                project_id,
                store,
                selected_settings,
                payload,
                validate_project=require_source,
                job_identity=({**payload, "find_clips": True, "reviewed_revision": reviewed_revision} if find_clips else
                              {**payload, "preserve_current_edit": True, "reviewed_revision": reviewed_revision} if preserve_current_edit else payload),
                **({"find_clips": True} if find_clips else {}),
                **({"preserve_current_edit": True} if preserve_current_edit else {}),
                **({"expected_project_revision": reviewed_revision} if reviewed_revision is not None else {}),
            )
            return jsonify({"job": job.public()}), 202

    @app.post("/api/projects/<project_id>/director/refine")
    def refine(project_id: str):
        preserve_header = request.headers.get("X-Cutroom-Preserve-Edit")
        if preserve_header is not None and preserve_header != "1":
            raise APIInputError("invalid_field", "Preserve edit must be 1 when supplied.")
        preserve_current_edit = preserve_header == "1"
        reviewed_header = request.headers.get("X-Cutroom-Reviewed-Revision")
        if preserve_current_edit and reviewed_header is None:
            raise APIInputError("invalid_field", "Preserving the current edit requires its reviewed revision.")
        reviewed_revision = None
        if reviewed_header is not None:
            if not re.fullmatch(r"[1-9][0-9]{0,15}", reviewed_header) or int(reviewed_header) > 9_007_199_254_740_991:
                raise APIInputError("invalid_field", "Reviewed revision must be a positive safe integer.")
            reviewed_revision = int(reviewed_header)
        payload = _json_object()
        _reject_unknown_fields(payload, {"command"})
        _require_optional_string(payload, "command", max_length=32)
        command = payload.get("command") or ""
        if command not in {"shorter", "keep_more", "more_energy", "fewer_switches", "focus_speaker", "new_variation"}:
            raise APIInputError("invalid_command", "Unknown refinement command.")
        def require_draft(latest: dict[str, Any]) -> None:
            if reviewed_revision is not None and latest.get("revision") != reviewed_revision:
                raise APIInputError("request_review_stale", "The project changed after review. Review again; the current edit was kept.", 409)
            require_tracks_unlocked(latest)
            if not latest.get("sources", {}).get("A") or not latest.get("draft"):
                raise APIInputError("draft_required", "Generate a draft before refining it.")
            if command == "new_variation" and (
                latest["draft"].get("goal") != "short"
                or latest.get("settings", {}).get("goal") != "short"
            ):
                raise APIInputError(
                    "invalid_variation", "Build a Short draft before requesting another cut.",
                )

        latest = store.load(project_id)
        validate_layer_tracks(latest)
        require_retained_edit_resumed(latest)
        with project_job_gate:
            job = submit_project_job(
                "refine",
                project_id,
                refine_project,
                project_id,
                store,
                connections.job_settings(settings),
                command,
                validate_project=require_draft,
                job_identity={"command": command, **({"preserve_current_edit": True} if preserve_current_edit else {}), **({"reviewed_revision": reviewed_revision} if reviewed_revision is not None else {})},
                **({"preserve_current_edit": True} if preserve_current_edit else {}),
                **({"expected_project_revision": reviewed_revision} if reviewed_revision is not None else {}),
            )
            return jsonify({"job": job.public()}), 202

    @app.post("/api/projects/<project_id>/render")
    def render(project_id: str):
        payload = _json_object()
        _reject_unknown_fields(payload, {"quality", "fps", "resolution", "range", "clip"})
        if "resolution" in payload:
            try:
                validate_export_resolution(payload["resolution"])
            except ValueError as exc:
                raise APIInputError("invalid_field", str(exc)) from exc
        if "fps" in payload:
            try:
                validate_export_fps(payload["fps"])
            except ValueError as exc:
                raise APIInputError("invalid_field", str(exc)) from exc
        _require_optional_string(payload, "quality", max_length=24)
        if "quality" in payload and payload["quality"] not in {"fast", "balanced", "quality"}:
            raise APIInputError("invalid_field", "quality must be fast, balanced or quality.")
        project = store.load(project_id)
        if not project.get("draft"):
            return jsonify({"error": "draft_required", "message": "Generate or create a draft before rendering."}), 400
        validate_sequence_version(project)
        validate_layer_tracks(project)
        def require_export_range(value):
            try:
                resolve_export_range(value, payload)
            except RangeExportError as error:
                raise APIInputError("range_changed" if error.stale else "invalid_export_range", str(error),
                                    409 if error.stale else 400) from error
            except ValueError as error:
                raise APIInputError("invalid_export_range", str(error), 400) from error

        require_export_range(project)
        clip_id = payload.pop("clip", None)
        if clip_id is not None and "range" not in payload:
            raise APIInputError("invalid_export_range", "A saved clip exports only its own marked range.", 400)
        def require_saved_clip(value):
            if clip_id is None:
                return None
            try:
                return require_exportable_clip(value, clip_id, payload.get("range"))
            except ManualClipError as error:
                raise APIInputError("clip_changed" if error.status == 409 else "invalid_clip", str(error), error.status) from error
        saved_clip = require_saved_clip(project)
        if saved_clip:
            payload["_export_name"] = f"{project.get('name') or 'cutroom-edit'} - {saved_clip['name']}".replace("/", "-").replace("\\", "-")
        try:
            layout_fallback = require_layout_coverage(project, payload)
        except LayoutCoverageError as error:
            return jsonify(error.public()), 409
        try:
            storage_estimate = ensure_render_storage(project, settings, store.project_dir(project_id), payload)
        except InsufficientStorageError as error:
            return jsonify(error.as_dict()), error.status_code
        def require_renderable(latest: dict[str, Any]) -> None:
            nonlocal layout_fallback
            validate_sequence_version(latest)
            validate_layer_tracks(latest)
            require_export_range(latest)
            require_saved_clip(latest)
            if not latest.get("sources", {}).get("A") or not latest.get("draft"):
                raise APIInputError("draft_required", "Generate or create a draft before rendering.")
            try:
                layout_fallback = require_layout_coverage(latest, payload)
            except LayoutCoverageError as error:
                raise APIInputError("layout_coverage_incomplete", str(error), 409, layout_coverage=error.coverage) from error

        job = submit_project_job(
            "render",
            project_id,
            render_project,
            project_id,
            store,
            settings,
            {**payload, "_require_layout_coverage": True},
            validate_project=require_renderable,
            job_identity=payload,
        )
        return jsonify({"job": job.public(), "storage_estimate": storage_estimate,
                        "layout_fallback": layout_fallback}), 202

    @app.get("/api/jobs/<job_id>")
    def get_job(job_id: str):
        job = jobs.get(job_id)
        if not job:
            return jsonify({"error": "not_found", "message": "Job not found."}), 404
        return jsonify({"job": job.public()})

    @app.get("/api/jobs")
    def list_jobs():
        project_id = request.args.get("project_id")
        if project_id:
            store.load(project_id)
        return jsonify({"jobs": jobs.recovery_snapshot(project_id)})

    @app.get("/api/projects/<project_id>/jobs/active")
    def active_project_jobs(project_id: str):
        store.load(project_id)
        return jsonify({
            "jobs": [job.public() for job in jobs.active(project_id=project_id)],
            "recent": jobs.recovery_snapshot(project_id, limit=20),
        })

    @app.post("/api/jobs/<job_id>/cancel")
    def cancel_job(job_id: str):
        payload = _json_object()
        _reject_unknown_fields(payload, set())
        job = jobs.get(job_id)
        if not job:
            return jsonify({"error": "not_found", "message": "Job not found."}), 404

        # Cancellation is deliberately idempotent. A late/repeated request still
        # returns the authoritative terminal record instead of looking like a
        # network failure to a polling client.
        if job.kind == "project_copy":
            operation = copies.cancel(job.dedupe_key)
            accepted = bool(operation.get("cancel_requested"))
        else:
            accepted = jobs.cancel(job_id)
        latest = jobs.get(job_id) or job
        if (accepted and latest.status == "cancelled" and latest.kind == "prepare_asset"
                and ASSET_ID_RE.fullmatch(latest.dedupe_key)):
            def mark_asset_cancelled(project):
                asset = (project.get("assets") or {}).get(latest.dedupe_key)
                if asset and asset.get("status") != "ready":
                    asset["status"] = "cancelled"
            try:
                store.update(latest.project_id, mark_asset_cancelled)
            except FileNotFoundError:
                pass
        response = {
            "ok": True,
            "accepted": bool(accepted),
            "status": latest.status,
            "job": latest.public(),
        }
        return jsonify(response), (202 if accepted and latest.status in {"queued", "running"} else 200)

    def edit_proxy_jobs(project_id: str, slot: str | None = None) -> list[Any]:
        # Proxy jobs are global (project_id=None) so an optional playback cache
        # never counts as "active work" that blocks editing, export or copying.
        prefix = f"{project_id}:" + (f"{slot}:" if slot else "")
        return [job for job in jobs.active(kind="edit_proxy", limit=64) if str(job.dedupe_key).startswith(prefix)]

    def cancel_edit_proxies(project_id: str, slot: str | None = None, wait_seconds: float = 6.0) -> None:
        active = edit_proxy_jobs(project_id, slot)
        for job in active:
            jobs.cancel(job.id)
        deadline = time.monotonic() + wait_seconds
        while active and time.monotonic() < deadline:
            time.sleep(0.1)
            active = [job for job in active if jobs.get(job.id) and jobs.get(job.id).status in {"queued", "running"}]

    app.extensions["cutroom_cancel_edit_proxies"] = cancel_edit_proxies

    def edit_proxy_view(project: dict[str, Any]) -> dict[str, Any]:
        from cutroom.edit_proxy import status as proxy_status
        result = {}
        for slot in ("A", "B"):
            source = (project.get("sources") or {}).get(slot)
            generation = str((source or {}).get("generation") or "")
            job = next((item for item in edit_proxy_jobs(project["id"], slot) if str(item.dedupe_key).endswith(f":{generation}")), None)
            result[slot] = proxy_status(store.project_dir(project["id"]), slot, source, settings,
                                        building=job is not None, progress=job.progress if job else None)
            if job is not None:
                result[slot]["job_id"] = job.id
        return result

    @app.get("/api/projects/<project_id>/edit-proxies")
    def get_edit_proxies(project_id: str):
        project = store.load(project_id)
        return jsonify({"sources": edit_proxy_view(project)})

    @app.post("/api/projects/<project_id>/edit-proxies/<slot>")
    def start_edit_proxy(project_id: str, slot: str):
        slot = slot.upper()
        if slot not in {"A", "B"}:
            raise APIInputError("invalid_slot", "Slot must be A or B.", 400)
        payload = _json_object()
        _reject_unknown_fields(payload, {"generation"})
        project = store.load(project_id)
        source = (project.get("sources") or {}).get(slot)
        if not isinstance(source, dict) or source.get("preparation") not in {None, "ready"}:
            raise APIInputError("source_not_ready", "Wait until the source is ready before creating a proxy.", 409)
        generation = str(source.get("generation") or "")
        if payload.get("generation") not in (None, generation):
            raise APIInputError("source_changed", "The source changed. Refresh the project.", 409)
        if not source.get("browser_ready"):
            raise APIInputError("proxy_not_needed", "This source already plays from a light preview copy.", 409)
        current = edit_proxy_view(project)[slot]
        if current.get("status") in {"ready", "building"}:
            return jsonify({"sources": edit_proxy_view(project)})
        from cutroom.edit_proxy import proxy_paths
        proxy_paths(store.project_dir(project_id), slot, generation)  # validates the generation
        with project_job_gate:
            copies.require_idle()
            jobs.submit("edit_proxy", None, _build_edit_proxy, project_id, slot, generation, store, settings,
                        dedupe_key=f"{project_id}:{slot}:{generation}")
        return jsonify({"sources": edit_proxy_view(store.load(project_id))}), 202

    @app.get("/api/projects/<project_id>/media/<slot>")
    def project_media(project_id: str, slot: str):
        project = store.load(project_id)
        source = project.get("sources", {}).get(slot.upper())
        if not source:
            return jsonify({"error": "not_found", "message": "Source not found."}), 404
        relative = source.get("preview_relative_path") or source.get("relative_path")
        path = _safe_project_child(store.project_dir(project_id), relative)
        if request.args.get("playback") == "proxy" and source.get("generation"):
            # Optional editing proxy: a disposable, seek-friendly playback copy.
            # A missing proxy silently falls back to the normal preview file.
            from cutroom.edit_proxy import proxy_paths
            try:
                proxy, _failed = proxy_paths(store.project_dir(project_id), slot.upper(), str(source["generation"]))
            except ValueError:
                proxy = None
            if proxy is not None and proxy.is_file():
                return send_file(proxy, conditional=True, download_name=f"proxy-{slot.upper()}.mp4")
        if (path is None or not path.is_file()) and source.get("browser_ready"):
            # Proxies are disposable caches; a missing one must not hide a
            # compatible original. Do not fall back to unsupported codecs.
            path = _safe_project_child(store.project_dir(project_id), source.get("relative_path"))
        if path is None or not path.is_file():
            return jsonify({"error": "not_found", "message": "Source file not found."}), 404
        return send_file(path, conditional=True, download_name=source.get("name") or path.name)

    @app.get("/api/projects/<project_id>/cache/<path:relative>")
    def project_cache(project_id: str, relative: str):
        cache_dir = (store.project_dir(project_id) / "cache").resolve()
        path = (cache_dir / relative).resolve()
        if cache_dir not in path.parents or not path.is_file():
            return jsonify({"error": "not_found", "message": "Cache item not found."}), 404
        return send_file(path, conditional=True)

    @app.get("/api/exports/<path:filename>")
    def download_export(filename: str):
        safe = Path(filename).name
        if not safe or filename != safe:
            return jsonify({"error": "not_found", "message": "Export not found."}), 404
        export_root = settings.exports_dir.resolve()
        path = (export_root / safe).resolve()
        if path.parent != export_root or not path.is_file():
            return jsonify({"error": "not_found", "message": "Export not found."}), 404
        return send_file(path, conditional=True, as_attachment=True, download_name=safe)

    @app.get("/api/models/local")
    def local_models():
        # Disk/cached status only: opening the setup panel must not download,
        # launch a daemon, contact model hosts, or load inference libraries.
        result = local_model_catalog(settings, ai_runtime.snapshot(), engine_installed=bool(resolve_ollama_executable()))
        result["jobs"] = [job.public() for job in jobs.list(kind="model_install", limit=30)]
        return jsonify(result)

    @app.post("/api/models/install")
    def install_model():
        payload = _json_object()
        _reject_unknown_fields(payload, {"kind", "model"})
        _require_optional_string(payload, "kind", max_length=24)
        _require_optional_string(payload, "model", max_length=120)
        kind = payload.get("kind") or "editor"
        default_model = settings.ai.get("whisper_model", "base") if kind == "transcription" else settings.ai.get("editor_model", "qwen3.5:4b")
        model = str(payload.get("model") or default_model)
        if kind not in {"editor", "transcription"}:
            return jsonify({"error": "unsupported_kind", "message": "Choose Story AI or speech transcription from Local models."}), 400
        if not re_safe_model(model):
            return jsonify({"error": "invalid_model", "message": "Invalid model name."}), 400
        if not supported_install(kind, model):
            return jsonify({"error": "unsupported_model", "message": "Choose a supported model from Local models. Custom model downloads are not accepted here."}), 400
        dedupe_key = model if kind == "editor" else f"transcription:{model}"

        def check_download_admission():
            active_processing = next((job for job in jobs.active() if job.kind in FOREGROUND_JOB_KINDS), None)
            if active_processing:
                raise JobAdmissionError("Finish or cancel active AI processing or export before downloading models.",
                                        code="job_conflict", active_job_id=active_processing.id)
            active_downloads = jobs.active(kind="model_install")
            conflicting = next((job for job in active_downloads if job.dedupe_key != dedupe_key), None)
            if conflicting:
                raise JobAdmissionError("One model is already downloading. Finish or cancel it before starting another.",
                                        code="job_conflict", active_job_id=conflicting.id)
            return next((job for job in active_downloads if job.dedupe_key == dedupe_key), None)

        with project_job_gate:
            existing_download = check_download_admission()
            if existing_download:
                return jsonify({"job": existing_download.public()}), 202
        if kind == "editor":
            # A slow daemon start must not lock the manual editor. Recheck
            # admission after the probe so competing requests cannot overlap.
            runtime = ai_runtime.ensure_ready(timeout=30, retry=True)
            if not runtime["available"]:
                return jsonify({
                    "error": "ai_runtime_unavailable", "message": runtime["message"], "runtime": runtime,
                    "install_url": OLLAMA_INSTALL_URL,
                }), 409
        with project_job_gate:
            check_download_admission()
            job = copy_safe_submit(
                "model_install", None,
                _install_ollama_model if kind == "editor" else install_transcription,
                model, settings, dedupe_key=dedupe_key,
            )
        return jsonify({"job": job.public()}), 202

    return app


def _command_ok(command: list[str]) -> bool:
    try:
        return subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _reserve_server_sockets(host: str, port: int) -> list[socket.socket]:
    """Bind and retain every resolved local socket until Waitress takes ownership."""
    candidates: list[socket.socket] = []
    seen: set[tuple[int, tuple[Any, ...]]] = set()
    try:
        try:
            addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ServerStartupError(f"CUTROOM could not resolve its local host {host!r}: {exc}") from exc
        for family, socktype, protocol, _canonical_name, address in addresses:
            identity = (family, tuple(address))
            if identity in seen:
                continue
            seen.add(identity)
            candidate = socket.socket(family, socktype, protocol)
            try:
                if family == socket.AF_INET6 and hasattr(socket, "IPV6_V6ONLY"):
                    candidate.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    candidate.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                candidate.bind(address)
            except OSError as exc:
                candidate.close()
                raise ServerStartupError(
                    f"CUTROOM cannot start because {host}:{port} is already in use or unavailable. "
                    "Close the other program or choose another CUTROOM_PORT."
                ) from exc
            candidates.append(candidate)
        if not candidates:
            raise ServerStartupError(f"CUTROOM could not find a local address for {host!r}.")
        return candidates
    except Exception:
        for candidate in candidates:
            candidate.close()
        raise


def _assert_server_port_available(host: str, port: int) -> None:
    """Compatibility check for callers that do not need to retain the reservation."""
    candidates = _reserve_server_sockets(host, port)
    for candidate in candidates:
        candidate.close()


def _cutroom_instance_id(settings: Settings) -> str:
    """Return a stable, non-secret identity for one local CUTROOM data store."""
    return hashlib.sha256(str(settings.data_dir.resolve()).encode("utf-8")).hexdigest()[:16]


def _read_local_json(
    host: str,
    port: int,
    path: str,
    *,
    timeout: float,
    max_bytes: int,
) -> tuple[int | None, dict[str, Any] | None]:
    """Read one bounded loopback JSON response without proxies or redirects."""
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        connection.request(
            "GET",
            path,
            headers={"Accept": "application/json", "Connection": "close", "User-Agent": f"CUTROOM/{__version__}"},
        )
        response = connection.getresponse()
        status = int(response.status)
        raw = response.read(max_bytes + 1)
    except (OSError, TimeoutError, ValueError, http.client.HTTPException):
        return None, None
    finally:
        connection.close()
    if len(raw) > max_bytes:
        return status, None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return status, None
    if not isinstance(payload, dict):
        return status, None
    return status, payload


def _probe_existing_cutroom_server(
    host: str,
    port: int,
    expected_instance_id: str,
    *,
    timeout: float = 0.8,
) -> str:
    """Classify an occupied port without constructing a second CUTROOM app."""
    status, payload = _read_local_json(
        host,
        port,
        "/api/instance",
        timeout=timeout,
        max_bytes=INSTANCE_RESPONSE_LIMIT,
    )
    legacy = status == 404
    if legacy:
        status, payload = _read_local_json(
            host,
            port,
            "/api/system",
            timeout=max(timeout, 2.5),
            max_bytes=LEGACY_SYSTEM_RESPONSE_LIMIT,
        )
    if status != 200 or not payload:
        return "unknown"
    if legacy:
        if payload.get("product") not in (None, "CUTROOM"):
            return "unknown"
    elif payload.get("service") != "cutroom" or payload.get("protocol") != INSTANCE_PROTOCOL_VERSION:
        return "unknown"
    if payload.get("instance_id") != expected_instance_id:
        return "different_instance"
    if payload.get("version") != __version__:
        return "different_version"
    return "match"


def _http_server_url(host: str, port: int) -> str:
    """Build a browser-safe local URL, including bracketed IPv6 literals."""
    display_host = str(host).strip()
    if ":" in display_host and not display_host.startswith("["):
        display_host = f"[{display_host}]"
    return f"http://{display_host}:{int(port)}"


def _ollama_status(settings: Settings) -> dict[str, Any]:
    endpoint = str(settings.ai.get("ollama_url", "http://127.0.0.1:11434")).rstrip("/") + "/api/tags"
    try:
        with open_ollama(endpoint, timeout=2) as response:
            payload = read_ollama_json(response, 2 * 1024 * 1024)
        return {"available": True, "models": [model.get("name") for model in payload.get("models", [])]}
    except Exception:
        return {"available": False, "models": []}


def _model_status(settings: Settings) -> dict[str, Any]:
    try:
        import faster_whisper  # noqa: F401
        whisper_installed = True
    except ImportError:
        whisper_installed = False
    ollama = {"available": False, "models": []} if cloud_enabled(settings) else _ollama_status(settings)
    configured = str(settings.ai.get("editor_model", "qwen3.5:4b"))
    story = story_ai_status(settings, {})
    return {
        "whisper_installed": whisper_installed,
        "whisper_model": settings.ai.get("whisper_model", "base"),
        "hebrew_whisper_model": settings.ai.get("hebrew_whisper_model"),
        "ollama": ollama,
        "editor_model": configured,
        "editor_quality_model": settings.ai.get("editor_quality_model", "qwen3.5:9b"),
        "editor_lite_model": settings.ai.get("editor_lite_model", "qwen3.5:2b"),
        "editor_model_installed": any(str(name).replace(":latest", "") == configured.replace(":latest", "") for name in ollama.get("models", [])),
        "story_ai_ready": bool(story.get("ready")),
        "selected_story_model": story.get("selected_model"),
        "recommended_story_model": story.get("recommended_model"),
        "story_ai_selection": story,
    }


def re_safe_model(value: str) -> bool:
    import re
    if not isinstance(value, str) or not value or len(value) > 120:
        return False
    if value.startswith(("-", "/")) or "//" in value or any(part in {"", ".", ".."} for part in value.split("/")):
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*(?::[A-Za-z0-9][A-Za-z0-9._-]*)?", value))


def re_safe_language(value: str) -> bool:
    import re
    return value == "auto" or bool(re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})?", value))


def _install_ollama_model(context: JobContext, model: str, settings: Settings) -> dict[str, Any]:
    context.check_cancelled()
    executable = resolve_ollama_executable()
    if not executable:
        raise RuntimeError("Ollama is not installed. Install the local engine once, then use Retry AI.")
    context.update(0.02, f"Installing {model}")
    process = subprocess.Popen(
        [executable, "pull", model],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace", env=ollama_environment(settings),
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    output: list[str] = []
    lines: queue.Queue[str] = queue.Queue(maxsize=256)
    reader_done = threading.Event()
    stop_reader = threading.Event()

    def read_output() -> None:
        try:
            if process.stdout is None:
                return
            for line in process.stdout:
                while not stop_reader.is_set():
                    try:
                        lines.put(line, timeout=0.1)
                        break
                    except queue.Full:
                        continue
        finally:
            reader_done.set()

    reader = threading.Thread(target=read_output, name=f"cutroom-ollama-{context.job.id}", daemon=True)
    reader.start()
    try:
        while True:
            context.check_cancelled()
            try:
                line = lines.get(timeout=0.1)
            except queue.Empty:
                if process.poll() is not None and reader_done.is_set():
                    break
                continue
            output.append(line.rstrip())
            if len(output) > 40:
                del output[:20]
            clean_line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line).strip()
            percent = re.search(r"(?:^|\s)(\d{1,3})%", clean_line)
            # Ollama reports each layer separately; this is current-layer
            # progress, never a fabricated overall download percentage.
            progress = min(0.94, max(0.02, int(percent.group(1)) / 100 * 0.94)) if percent else context.job.progress
            context.update(progress, (f"Current layer: {clean_line}" if percent else clean_line)[-160:] or f"Installing {model}")
        context.checkpoint()
        if process.wait() != 0:
            raise RuntimeError("Ollama could not download the selected model. Check your internet connection, free disk space, and Ollama version, then retry.")
        context.update(1.0, f"{model} is ready")
        return {"model": model, "installed": True, "log": output[-20:]}
    finally:
        stop_reader.set()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        reader.join(timeout=1)


def _mark_source_preparation(
    store: ProjectStore,
    project_id: str,
    slot: str,
    generation: str,
    status: str,
    error: str | None = None,
) -> None:
    class StaleSource(RuntimeError):
        pass

    def mark(latest: dict[str, Any]) -> None:
        current = latest.get("sources", {}).get(slot)
        if not current or str(current.get("generation") or "") != generation:
            raise StaleSource()
        current["preparation"] = status
        if error:
            current["preparation_error"] = error[:500]
        else:
            current.pop("preparation_error", None)

    try:
        store.update(project_id, mark)
    except (FileNotFoundError, StaleSource):
        # The source/project was intentionally replaced or removed. Its newer
        # state must never be overwritten by the stale worker finishing.
        return


def _build_edit_proxy(
    context: JobContext,
    project_id: str,
    slot: str,
    generation: str,
    store: ProjectStore,
    settings: Settings,
) -> dict[str, Any]:
    """Create one optional editing proxy without touching project.json."""
    from cutroom.edit_proxy import build as build_proxy, proxy_paths

    project_dir = store.project_dir(project_id)
    last_check = [0.0]

    def source_still_current() -> dict[str, Any]:
        try:
            latest = store.load(project_id)
        except (FileNotFoundError, OSError, ValueError):
            raise JobCancelled("Project was removed")
        current = (latest.get("sources") or {}).get(slot)
        if not isinstance(current, dict) or str(current.get("generation") or "") != generation:
            raise JobCancelled("Source was replaced")
        return current

    def cancel_check() -> None:
        context.check_cancelled()
        now = time.monotonic()
        if now - last_check[0] >= 2.0:
            last_check[0] = now
            source_still_current()

    source = source_still_current()
    path = _safe_project_child(project_dir, source.get("relative_path"))
    if path is None or not path.is_file():
        raise RuntimeError("The original source file is missing.")
    proxy, failed = proxy_paths(project_dir, slot, generation)
    duration = float(source.get("duration") or 0)
    context.update(0.02, "Creating editing proxy")
    result = build_proxy(
        path, proxy, failed, settings, fps=float(source.get("fps") or 0), duration=duration,
        cancel_check=cancel_check, progress=lambda value, message: context.update(value, message),
    )
    try:
        source_still_current()
    except JobCancelled:
        proxy.unlink(missing_ok=True)
        raise
    context.update(1.0, "Editing proxy ready")
    return {"slot": slot, **result}


def _prepare_source(
    context: JobContext,
    project_id: str,
    slot: str,
    generation: str,
    store: ProjectStore,
    settings: Settings,
) -> dict[str, Any]:
    try:
        return _prepare_source_impl(context, project_id, slot, generation, store, settings)
    except JobCancelled:
        _mark_source_preparation(store, project_id, slot, generation, "cancelled")
        raise
    except Exception as exc:
        _mark_source_preparation(
            store,
            project_id,
            slot,
            generation,
            "failed",
            f"{type(exc).__name__}: {exc}",
        )
        raise


def _prepare_source_impl(
    context: JobContext,
    project_id: str,
    slot: str,
    generation: str,
    store: ProjectStore,
    settings: Settings,
) -> dict[str, Any]:
    project = store.load(project_id)
    source = project.get("sources", {}).get(slot)
    if not source or source.get("generation") != generation:
        raise JobCancelled("Source was replaced before preparation started")
    path = _safe_project_child(store.project_dir(project_id), source.get("relative_path"))
    if path is None or not path.is_file():
        raise RuntimeError("Source media path is missing or outside the project")

    # Originals were transferred atomically already. Admit only NEW derived
    # files on their real project-cache volume, before audio scans/transcoding.
    from cutroom.working_storage import preparation_bytes, require_working_space
    preview_cache = _safe_project_child(store.project_dir(project_id), source.get("preview_relative_path"))
    needs_proxy = not source.get("browser_ready") and not (preview_cache is not None and preview_cache.is_file())
    preparation_metadata = {**source, "kind": "video"}
    working_bytes = preparation_bytes(preparation_metadata, transcode=needs_proxy,
        height=int(settings.raw.get("proxy_height", 720)), crf=int(settings.raw.get("proxy_crf", 27)))
    require_working_space([("source preview / thumbnails", store.project_dir(project_id) / "cache", working_bytes)],
                          operation="source preparation")

    # Embedded-camera discovery samples only a handful of frames and is much
    # cheaper than scanning a multi-hour audio track. Run it first for source A so
    # the user can confirm a baked-in camera within seconds while the rest of the
    # background preparation continues.
    vision_profile: dict[str, Any] | None = None
    if slot == "A":
        context.update(0.03, "Looking for a camera inside the recording")
        sample_map = settings.raw.get("vision_samples", {}) if isinstance(settings.raw.get("vision_samples"), dict) else {}
        preparation_samples = normalized_vision_sample_count(sample_map.get("lite", 12), 12)
        try:
            vision_profile = analyze_faces_and_embedded_camera(
                path,
                float(source.get("duration", 0)),
                progress=lambda value, message: context.update(0.03 + value * 0.04, message),
                samples=preparation_samples,
                cancel_check=context.check_cancelled,
            )
            vision_profile = {
                **vision_profile,
                "source_generation": generation,
                "sample_count": preparation_samples,
                "profile": "lite",
            }
        except JobCancelled:
            raise
        except Exception as exc:
            vision_profile = {
                "version": VISION_ANALYSIS_VERSION,
                "available": False,
                "reason": "preparation_error",
                "warning": f"{type(exc).__name__}: {exc}",
                "embedded_camera": None,
                "source_generation": generation,
                "sample_count": preparation_samples,
                "profile": "lite",
            }
        context.checkpoint("Saving camera detection result")
        vision_available = vision_profile.get("available") is True
        embedded_camera_detected = bool(vision_profile.get("embedded_camera")) if vision_available else None

        def save_vision_profile(latest: dict[str, Any]) -> None:
            current = latest.get("sources", {}).get(slot)
            if not current or current.get("generation") != generation:
                raise JobCancelled("Source was replaced during camera detection")
            latest.setdefault("pre_analysis", {}).setdefault("vision", {})[slot] = vision_profile
            # None means the detector could not search; False is a real negative.
            current["embedded_camera_detected"] = embedded_camera_detected

        store.update(project_id, save_vision_profile)
        # This explicit post-save boundary lets the UI refresh without racing the
        # project write or waiting for the full audio scan/proxy.
        camera_message = (
            "Camera area found; review the suggestion" if embedded_camera_detected
            else "Camera detection finished; no camera area found" if vision_available
            else "Automatic camera detection unavailable; mark the camera area manually"
        )
        context.update(0.075, camera_message)

    # Measure audio before building a proxy. This gives the user a real dB waveform
    # and recommended silence line without waiting for browser transcoding.
    audio_start = 0.08 if slot == "A" else 0.03
    audio_span = 0.21 if slot == "A" else 0.26
    context.update(audio_start, "Measuring audio levels")
    if source.get("has_audio"):
        try:
            audio_profile = analyze_audio(
                path,
                settings,
                float(source.get("duration", 0)),
                progress=lambda value, message: context.update(audio_start + value * audio_span, message),
                cancel_check=context.check_cancelled,
            )
        except JobCancelled:
            raise
        except Exception as exc:
            audio_profile = {"available": False, "ranges": {}, "waveform": [], "summary": {}, "warning": f"{type(exc).__name__}: {exc}"}
    else:
        audio_profile = {"available": False, "ranges": {}, "waveform": [], "summary": {}, "warning": "Source has no audio track"}
    context.checkpoint("Saving audio analysis")

    def save_audio_profile(latest: dict[str, Any]) -> None:
        current = latest.get("sources", {}).get(slot)
        if not current or current.get("generation") != generation:
            raise JobCancelled("Source was replaced during preparation")
        latest.setdefault("pre_analysis", {}).setdefault("audio", {})[slot] = audio_profile
        current["audio_profile_ready"] = bool(audio_profile.get("available"))

    store.update(project_id, save_audio_profile)
    # Publish only after the profile is durable; polling at this progress cannot
    # consume its one refresh on a state that has not been saved yet.
    context.update(0.295, "Source analysis ready")

    context.update(0.30, "Checking browser compatibility")
    preview_relative = None
    if not source.get("browser_ready"):
        cached_preview = _safe_project_child(store.project_dir(project_id), source.get("preview_relative_path"))
        if cached_preview is not None and cached_preview.is_file():
            preview_relative = cached_preview.relative_to(store.project_dir(project_id)).as_posix()
            context.update(0.85, "Reusing browser preview")
        else:
            preview = store.project_dir(project_id) / "cache" / f"proxy-{slot}.mp4"
            try:
                require_working_space([("source preview / thumbnails", preview.parent, working_bytes)],
                                      operation="source preview")
                create_proxy(
                    path,
                    preview,
                    settings,
                    progress=lambda value, message: context.update(0.30 + value * 0.55, message),
                    cancel_check=context.check_cancelled,
                )
                context.checkpoint()
            except JobCancelled:
                preview.unlink(missing_ok=True)
                raise
            preview_relative = preview.relative_to(store.project_dir(project_id)).as_posix()
    context.update(0.88, "Preparing timeline frames")
    thumbnails: list[str] = []
    try:
        thumb_dir = store.project_dir(project_id) / "cache" / f"thumbnails-{slot}"
        thumb_source = (store.project_dir(project_id) / preview_relative) if preview_relative else path
        context.checkpoint()
        cached_names = [
            Path(str(name)).name
            for name in (source.get("thumbnail_names") or [])[:12]
            if str(name).strip()
        ]
        cached_thumbnails_are_complete = bool(
            len(cached_names) == 12
            and all((thumb_dir / name).is_file() for name in cached_names)
        )
        if cached_thumbnails_are_complete:
            thumbnails = cached_names
            context.update(0.98, "Reusing timeline frames")
        else:
            thumbnails = extract_thumbnails(
                thumb_source,
                thumb_dir,
                float(source.get("duration", 0)),
                settings,
                count=12,
                cancel_check=context.check_cancelled,
            )
        context.checkpoint()
    except JobCancelled:
        raise
    except Exception:
        thumbnails = []

    def finish_preparation(latest: dict[str, Any]) -> None:
        current = latest.get("sources", {}).get(slot)
        if not current or current.get("generation") != generation:
            raise JobCancelled("Source was replaced during preparation")
        current["preview_relative_path"] = preview_relative
        current["thumbnail_names"] = thumbnails
        current["preparation"] = "ready"
        current.pop("preparation_error", None)
    context.checkpoint("Saving prepared source")
    context.commit()
    store.update(project_id, finish_preparation)
    camera_unavailable = vision_profile is not None and vision_profile.get("available") is not True
    context.update(1.0, "Source ready; automatic camera detection unavailable" if camera_unavailable else "Source ready")
    return {
        "slot": slot,
        "preview": preview_relative,
        "thumbnails": thumbnails,
        "audio_profile_ready": bool(audio_profile.get("available")),
        "embedded_camera_detected": (
            bool(vision_profile.get("embedded_camera")) if vision_profile and vision_profile.get("available") is True else None
        ),
        "camera_detection_available": vision_profile.get("available") is True if vision_profile is not None else None,
        "camera_detection_reason": vision_profile.get("reason") if camera_unavailable else None,
    }


def _public_captions(project: dict[str, Any], public: dict[str, Any]) -> None:
    """Show corrected speech, and the automatic captions as editable timeline items.

    Items come from the saved project (its transcript is the uncorrected one the
    corrections refer to); the editor sees the transcript with corrections applied.
    """
    public["caption_preview"] = caption_preview_scene(project)
    try:
        validate_sequence_version(project)
        items = project_caption_items(project, aligned=False)
    except (ValueError, TypeError, KeyError):
        items = []
    # Times are on the editor timeline the user sees, plays and edits.
    public["editor_captions"] = [
        {
            **{key: item[key] for key in (
                "id", "segment_id", "start", "end", "natural_start", "natural_end", "source_start", "source_end",
                "text", "source_text", "language", "direction", "hidden", "corrected", "local_text", "timing_changed",
                "style", "position", "scale",
            )},
            # Compact [start, end, word] rows keep long transcripts light.
            "words": [[round(word["start"], 3), round(word["end"], 3), word["word"]] for word in item["words"]],
            "estimated_words": any(word.get("estimated") for word in item["words"]),
        }
        for item in items
    ]
    analysis = public.get("analysis")
    if caption_alternative_status(project)["active_id"] != "original":
        return  # The recorded-speech list remains the original, not alternate caption text.
    fixes = corrections(project)
    if not isinstance(analysis, dict) or not fixes:
        return
    if isinstance(analysis.get("transcript"), dict):
        analysis["transcript"], stale = apply_corrections(analysis["transcript"], fixes)
        if stale:
            public["caption_corrections_stale"] = stale
    if isinstance(analysis.get("segments"), list):
        analysis["segments"] = apply_corrections({"segments": analysis["segments"]}, fixes)[0]["segments"]


def _strip_private_caption_provenance(public: dict[str, Any]) -> None:
    """Keep caption ownership on disk, outside the editor's public projection."""
    manual = public.get("manual")
    if not isinstance(manual, dict):
        return
    manual.pop("caption_override_anchors", None)
    manual.pop("caption_dormant_overrides", None)
    sequence = manual.get("sequence")
    base_tracks = sequence.get("base_source_tracks") if isinstance(sequence, dict) else None
    for tracks in (manual.get("source_tracks"), base_tracks):
        if not isinstance(tracks, dict):
            continue
        for clips in tracks.values():
            if isinstance(clips, list):
                for clip in clips:
                    if isinstance(clip, dict):
                        clip.pop("caption_origin", None)


def _public_project(project: dict[str, Any]) -> dict[str, Any]:
    public = json.loads(json.dumps(project))
    copy_coordinator = current_app.extensions.get("cutroom_project_copies") if has_app_context() else None
    public["project_copy"] = copy_coordinator.for_project(project["id"]) if copy_coordinator else None
    public.pop("_ai_draft_proposal", None)
    public["ai_draft_review"] = ai_draft_review_status(project)
    retained_root = current_app.extensions["cutroom_store"].project_dir(project["id"]) if has_app_context() and "cutroom_store" in current_app.extensions else None
    public["retained_edit"] = retained_edit_status(project, retained_root)
    registry = public.pop("caption_alternatives", {}) or {}
    public["caption_alternatives"] = [{"id": key, "label": value.get("label", "Saved alternative"),
                                        "source_interval": value.get("source_interval"), "unverified": True}
                                       for key, value in registry.items() if isinstance(value, dict)]
    public["caption_alternative_status"] = caption_alternative_status(project)
    public["display_name"] = display_name(public)
    _strip_private_caption_provenance(public)
    strip_private_edit_history(public)
    try:
        validate_sequence_version(public)
        public["editor_sequence"] = editor_sequence_snapshot(public)
    except SourceTrackError:
        # A malformed old draft must remain openable; report the editor issue
        # without silently replacing its footage with a different sequence.
        public["editor_sequence"] = {"error": "The saved timeline is invalid. Review your clips or restore an earlier edit."}
    try:
        if isinstance(public["editor_sequence"], dict) and "error" in public["editor_sequence"]:
            raise TimelineBindingError("The editor timeline is unavailable")
        public["timeline_bindings"] = build_timeline_bindings(public, editor_sequence=public["editor_sequence"])
    except TimelineBindingError:
        public["timeline_bindings"] = {"error": PUBLIC_BINDING_ERROR, "id_actions": []}
    _public_captions(project, public)
    public["manual_clips"] = manual_clip_view(project)
    project_id = public["id"]
    asset_fields = {"id", "name", "kind", "duration", "width", "height", "has_audio", "status", "waveform", "stabilized"}
    for asset_id, asset in public.setdefault("assets", {}).items():
        from cutroom.preview_repair import preview_version
        version = preview_version(asset)
        thumbnail = bool(asset.get("thumbnail_path"))
        asset = {key: value for key, value in asset.items() if key in asset_fields}
        public["assets"][asset_id] = asset
        asset["url"] = f"/api/projects/{project_id}/assets/{asset_id}/media"
        if version:
            asset["preview_version"] = version
            asset["url"] += f"?v={version}"
        if asset.get("status") == "ready":
            asset["download_url"] = f"/api/projects/{project_id}/assets/{asset_id}/download"
        if thumbnail:
            asset["thumbnail_url"] = f"/api/projects/{project_id}/assets/{asset_id}/thumbnail"
            if version:
                asset["thumbnail_url"] += f"?v={version}"
    for slot, source in public.get("sources", {}).items():
        if source:
            source.pop("relative_path", None)
            source.pop("preview_relative_path", None)
            source["url"] = f"/api/projects/{project_id}/media/{slot}"
            names = list(source.get("thumbnail_names") or [])
            source["thumbnail_urls"] = [f"/api/projects/{project_id}/cache/thumbnails-{slot}/{Path(name).name}" for name in names]
    analysis = public.get("analysis")
    if analysis and analysis.get("waveform"):
        waveform_name = Path(analysis["waveform"]).name
        analysis["waveform_url"] = f"/api/projects/{project_id}/cache/{waveform_name}"
    if analysis:
        thumbs = analysis.get("thumbnails", {}).get("A", [])
        analysis.setdefault("thumbnail_urls", {})["A"] = [f"/api/projects/{project_id}/cache/thumbnails-A/{name}" for name in thumbs]
    for export in public.get("exports", []):
        export.pop("relative_path", None)
        export["url"] = f"/api/exports/{export['name']}"
    return public


def main() -> None:
    settings = load_settings()
    host = str(settings.raw.get("host", "127.0.0.1"))
    port = int(settings.raw.get("port", 8765))
    url = _http_server_url(host, port)
    instance_id = _cutroom_instance_id(settings)
    try:
        reserved_sockets = _reserve_server_sockets(host, port)
    except ServerStartupError as error:
        owner = _probe_existing_cutroom_server(host, port, instance_id)
        if owner == "match":
            print(f"CUTROOM AI {__version_label__} is already running at {url}")
            if settings.raw.get("open_browser", True) and os.environ.get("CUTROOM_NO_BROWSER") != "1":
                try:
                    webbrowser.open(url)
                except Exception:
                    print(f"Open CUTROOM in your browser: {url}")
            return
        if owner == "different_instance":
            raise ServerStartupError(
                f"{host}:{port} is used by another CUTROOM data folder. "
                "Close that CUTROOM window or choose another CUTROOM_PORT."
            ) from error
        if owner == "different_version":
            raise ServerStartupError(
                f"{host}:{port} is used by a different CUTROOM version. "
                "Close it before starting this version, or choose another CUTROOM_PORT."
            ) from error
        raise

    app = None
    jobs = None
    try:
        app = create_app(settings)
        jobs = app.extensions["cutroom_jobs"]
        # Start only after owning the CUTROOM port; re-opening the launcher must
        # reuse an existing instance instead of creating another AI supervisor.
        if app.extensions["cutroom_connections"].public()["mode"] == "local":
            app.extensions["cutroom_ai_runtime"].start_background()
        if settings.raw.get("open_browser", True) and os.environ.get("CUTROOM_NO_BROWSER") != "1":
            threading.Timer(1.2, lambda: webbrowser.open(url)).start()
        try:
            from waitress import serve
            from cutroom.upload_transport import create_upload_server
            request_body_limit = int(app.config.get("MAX_CONTENT_LENGTH") or (float(settings.raw.get("max_upload_gb", 40)) * 1024**3 + 32 * 1024**2))
            print(f"CUTROOM AI {__version_label__} â€” {url}")
            print(f"Upload transport limit: {request_body_limit / 1024**3:.1f} GiB")
            serve(
                app,
                _server=create_upload_server,
                sockets=reserved_sockets,
                threads=8,
                channel_timeout=3600,
                max_request_body_size=request_body_limit,
            )
        except ImportError:
            for candidate in reserved_sockets:
                candidate.close()
            reserved_sockets = []
            app.run(host=host, port=port, debug=False, threaded=True)
    finally:
        for candidate in reserved_sockets:
            candidate.close()
        if app is not None:
            storage = app.extensions.get("cutroom_upload_storage")
            if storage is not None:
                storage.close()
        if jobs is not None:
            jobs.shutdown(wait=False, cancel_pending=True)


if __name__ == "__main__":
    try:
        main()
    except ServerStartupError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
