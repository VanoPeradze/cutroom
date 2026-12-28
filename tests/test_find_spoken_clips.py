"""Exercise Find clips through real project updates without external inference."""
import json
import threading

import pytest

from cutroom import director, intelligence, review_candidates
from cutroom.jobs import Job, JobCancelled, JobContext
from test_passage_review_interruption import first_pass
from test_reel_proposals import api


@pytest.fixture
def spoken(first_pass, monkeypatch):
    client, store, pid, media, settings = first_pass
    settings.ai.update(transcription_engine="local", enabled=True)
    store.update(pid, lambda p: p["settings"].update(
        instruction="", edit_style="talking_clips", goal="short", output_count=1,
        target_duration=25, duration_mode="style", allow_extractive_rough_cut=True))
    ctx = JobContext(Job("spoken", "director", pid), threading.Lock())

    def unexpected(*_args, **_kwargs):
        pytest.fail("Find clips must not invoke a live model or the full Story or Vision planner")

    for module, name in [(director, "_resolve_visual_moments"), (director, "_plan_edit_with_cancel"),
                         (intelligence, "open_ollama"), (intelligence, "_call_ollama_story_pass")]:
        monkeypatch.setattr(module, name, unexpected)
    monkeypatch.setattr(intelligence, "_select_editor_model", lambda *_: "test:4b")
    return ctx, pid, store, settings


@pytest.mark.parametrize("mode", ["disabled", "lite", "unavailable", "malformed", "rerank"])
def test_find_clips_is_review_only_even_with_rough_cut_enabled(spoken, monkeypatch, mode):
    ctx, pid, store, settings = spoken
    calls = []

    def compare(_settings, payload, timeout, cancel):
        cancel()
        clips = json.loads(payload["messages"][-1]["content"])
        calls.append(clips)
        if mode == "unavailable":
            raise intelligence.StoryAIUnavailableError("Model offline")
        if mode == "malformed":
            return {"choice": "1", "reason": "clear_takeaway", "end": 9000}
        return {"choice": "1", "reason": "clear_takeaway"}

    if mode == "disabled":
        settings.ai.update(enabled=False, transcription_engine="legacy")
    elif mode == "lite":
        store.update(pid, lambda p: p["settings"].update(performance_mode="lite"))
    else:
        monkeypatch.setattr(intelligence, "_call_ollama_story_pass", compare)

    before = store.load(pid)
    result = director.analyze_project(*spoken, find_clips=True, expected_project_revision=before["revision"])
    current = store.load(pid)
    shelf = current["analysis"]["review_candidates"]
    items = shelf["items"]
    assert result == {"project_id": pid, "review_only": True, "applied_to_timeline": False,
                      "candidate_count": len(items), "revision": current["revision"]}
    assert current["draft"] is None and current["manual"] == before["manual"]
    assert ctx.committed and shelf["revision"] == current["revision"]
    assert len(items) > 1 and all(item["semantic_approval"] is False for item in items)
    if mode not in {"disabled", "lite"}:
        assert len(calls) == 1
        index = 1 if mode == "rerank" else 0
        segments = {s["id"]: s["text"] for s in current["analysis"]["transcript"]["segments"]}
        actual = " ".join(segments[key] for key in items[0]["segment_ids"])
        assert actual == calls[0][index]["quote"]
    assert items[0].get("model_reason") == ("clear_takeaway" if mode == "rerank" else None)


@pytest.mark.parametrize("engine,connection", [("cloud", "local"), ("auto", "local"), ("local", "cloud")])
def test_remote_processing_blocked_before_transcription(spoken, monkeypatch, engine, connection):
    _, pid, store, settings = spoken
    settings.ai.update(transcription_engine=engine, cloud_connection={"mode": connection})
    monkeypatch.setattr(director, "_transcribe_safely", lambda *_a, **_k: pytest.fail("Unexpected ASR"))
    before = store.state_path(pid).read_bytes()
    with pytest.raises(ValueError, match="local"):
        director.analyze_project(*spoken, find_clips=True)
    assert store.state_path(pid).read_bytes() == before


def test_changed_project_cannot_receive_old_proposals(spoken, monkeypatch):
    ctx, pid, store, settings = spoken

    def changed(*_args):
        store.update(pid, lambda p: p["settings"].update(instruction="A newer request"))
        return {"choice": "0", "reason": "clear_takeaway"}

    monkeypatch.setattr(intelligence, "_call_ollama_story_pass", changed)
    with pytest.raises(RuntimeError, match="revision_conflict"):
        director.analyze_project(*spoken, find_clips=True)
    current = store.load(pid)
    assert current["settings"]["instruction"] == "A newer request"
    assert "review_candidates" not in current["analysis"]
    assert current["draft"] is None and not ctx.committed


def test_cancel_before_final_review_write_keeps_transcript_without_proposals(spoken, monkeypatch):
    ctx, pid, store, settings = spoken
    settings.ai["enabled"] = False
    build = review_candidates.build_review_shelf

    def cancel(*args, **kwargs):
        result = build(*args, **kwargs)
        ctx.job.cancel_event.set()
        return result

    monkeypatch.setattr(review_candidates, "build_review_shelf", cancel)
    with pytest.raises(JobCancelled):
        director.analyze_project(*spoken, find_clips=True)
    current = store.load(pid)
    assert current["analysis"]["transcript"]["segments"]
    assert "review_candidates" not in current["analysis"]
    assert current["draft"] is None and not ctx.committed


@pytest.mark.parametrize("problem,status", [("missing", 400), ("stale", 409), ("preserve", 400)])
def test_api_rejects_invalid_find_clip_revision_or_existing_edit(first_pass, problem, status):
    client, store, pid, _, _ = first_pass
    before = store.load(pid)
    headers = {"X-Cutroom-Find-Clips": "1"}
    if problem != "missing":
        headers["X-Cutroom-Reviewed-Revision"] = str(before["revision"] + (problem == "stale"))
    if problem == "preserve":
        headers["X-Cutroom-Preserve-Edit"] = "1"
    response = client.post(f"/api/projects/{pid}/director", json={}, headers=headers)
    assert response.status_code == status, response.get_json()
    assert store.load(pid) == before


def test_restart_distinguishes_review_from_missing_draft_without_persisting_source():
    from cutroom.jobs import Job
    job = Job("job_example", "director", "project_example")
    job.status = "completed"
    job.result = {"review_only": True, "revision": 9, "transcript": "private words"}
    record = job.persistence_record()
    assert "private words" not in str(record)
    assert Job.from_persistence_record(record).result == {"review_only": True, "revision": 9}
    job.result = {"revision": 11}
    assert Job.from_persistence_record(job.persistence_record()).result is None
