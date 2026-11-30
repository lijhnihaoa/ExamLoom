from fastapi.testclient import TestClient

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.main import create_app
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper
from paper_splitter.services.paths import data_home


def test_blocks_api_includes_media_status(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home() / 'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    with session_scope(engine) as s:
        s.add(Paper(
            id="p1",
            filename="a.docx",
            file_path="a.docx",
            file_type="docx",
            status="preview_ready",
        ))
        s.add(Block(
            id="b1",
            paper_id="p1",
            region="question",
            type="structured",
            original_number=1,
            order_in_region=1,
            content_json="1. test",
            media_status="partial",
            missing_media_count=2,
            media_error="preview_failed",
        ))

    client = TestClient(create_app())
    with client:
        resp = client.get("/api/papers/p1/blocks?region=question")

    assert resp.status_code == 200
    body = resp.json()
    assert body[0]["media_status"] == "partial"
    assert body[0]["missing_media_count"] == 2
    assert body[0]["media_error"] == "preview_failed"
