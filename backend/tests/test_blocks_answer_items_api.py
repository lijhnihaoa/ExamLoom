import json
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def test_papers_blocks_exposes_answer_items(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid, bid = str(ULID()), str(ULID())
    items = [{"num": 1, "content_text": "A"}, {"num": 2, "content_text": "B"}]
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="answer", type="structured",
                    order_in_region=1, answer_items=json.dumps(items)))

    c = TestClient(create_app())
    r = c.get(f"/api/papers/{pid}/blocks")
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 1
    assert data[0]["answer_items"] == items
