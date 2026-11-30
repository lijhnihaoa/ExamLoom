import json

from fastapi.testclient import TestClient
from ulid import ULID

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.main import create_app
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper
from paper_splitter.services.paths import data_home


def test_blocks_response_includes_image_meta(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid = str(ULID())
    bid = str(ULID())
    image_meta = [{"width_px": 360, "height_px": 280, "display_width_pct": 40}]
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x", file_path="x", file_type="docx", status="done"))
        s.add(Block(
            id=bid,
            paper_id=pid,
            region="question",
            type="structured",
            order_in_region=1,
            image_path="/tmp/fake.png",
            image_meta=json.dumps(image_meta, ensure_ascii=False),
        ))

    client = TestClient(create_app())
    blocks = client.get(f"/api/papers/{pid}/blocks").json()

    assert blocks[0]["image_meta"] == image_meta


def test_project_blocks_response_includes_image_meta(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid = str(ULID())
    bid = str(ULID())
    image_meta = [{"display_width_pct": 48, "display_width_in": 3.01}]
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x", file_path="x", file_type="docx", status="done"))
        s.add(Block(
            id=bid,
            paper_id=pid,
            region="question",
            type="structured",
            order_in_region=1,
            image_path="/tmp/fake.png",
            image_meta=json.dumps(image_meta, ensure_ascii=False),
        ))

    client = TestClient(create_app())
    project_id = client.post("/api/projects", json={"name": "p"}).json()["id"]
    rows = client.post(f"/api/projects/{project_id}/blocks", json={"block_id": bid}).json()

    assert rows[0]["block"]["image_meta"] == image_meta
