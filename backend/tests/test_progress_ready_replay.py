import json

from paper_splitter.models.paper import Paper
from paper_splitter.routers.papers import ready_replay_event


def test_ready_replay_event_maps_partial_ready_to_preview_ready():
    p = Paper(
        id="p1",
        filename="a.docx",
        file_path="a.docx",
        file_type="docx",
        status="partial_ready",
        progress=88,
    )

    event = ready_replay_event(p)

    assert event is not None
    assert event["event"] == "preview_ready"
    data = json.loads(event["data"])
    assert data == {
        "event": "preview_ready",
        "stage": "partial_ready",
        "progress": 88,
        "warning": "media_failure",
    }


def test_ready_replay_event_uses_specific_ready_event_name():
    p = Paper(
        id="p1",
        filename="a.docx",
        file_path="a.docx",
        file_type="docx",
        status="media_ready",
        progress=98,
    )

    event = ready_replay_event(p)

    assert event is not None
    assert event["event"] == "media_ready"
    assert json.loads(event["data"])["stage"] == "media_ready"


def test_ready_replay_event_returns_none_for_non_ready_state():
    p = Paper(
        id="p1",
        filename="a.docx",
        file_path="a.docx",
        file_type="docx",
        status="splitting",
        progress=30,
    )

    assert ready_replay_event(p) is None
