import json
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def test_add_block_with_answer_group_only_creates_question_pb(tmp_path, monkeypatch):
    """选择题对应答案组, drag_with_answer=true 时只加 question pb。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid_paper = str(ULID()); q1 = str(ULID()); ag = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid_paper, filename="x", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=q1, paper_id=pid_paper, region="question",
                    type="structured", original_number=1, order_in_region=1,
                    content_json="1. 问题"))
        s.add(Block(id=ag, paper_id=pid_paper, region="answer",
                    type="structured", order_in_region=1,
                    content_json="⟦T1⟧",
                    answer_items=json.dumps([{"num": 1, "content_text": "A"}])))

    c = TestClient(create_app())
    pid_proj = c.post("/api/projects", json={"name": "t"}).json()["id"]
    resp = c.post(f"/api/projects/{pid_proj}/blocks",
                  json={"block_id": q1, "drag_with_answer": True})
    data = resp.json()
    assert len(data) == 1
    assert data[0]["slot"] == "question"


def test_add_block_with_paired_answer_creates_two_pbs(tmp_path, monkeypatch):
    """解答题有独立 answer block + paired_block_id, 维持现有双 pb 行为。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid_paper = str(ULID()); q17 = str(ULID()); a17 = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid_paper, filename="x", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=a17, paper_id=pid_paper, region="answer",
                    type="structured", original_number=17, order_in_region=1,
                    content_json="17. 解:..."))
        s.add(Block(id=q17, paper_id=pid_paper, region="question",
                    type="structured", original_number=17, order_in_region=1,
                    content_json="17. 计算...",
                    paired_block_id=a17))

    c = TestClient(create_app())
    pid_proj = c.post("/api/projects", json={"name": "t"}).json()["id"]
    resp = c.post(f"/api/projects/{pid_proj}/blocks",
                  json={"block_id": q17, "drag_with_answer": True})
    data = resp.json()
    assert len(data) == 2
    assert {pb["slot"] for pb in data} == {"question", "answer"}
