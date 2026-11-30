from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _seed(monkeypatch, tmp_path):
    """构造一份 paper：3 道题（q2 带配对答案）+ 1 个分节标题。
    返回 (paper_id, [q1, q2, q3], a2, section_id)。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    q1, q2, q3 = str(ULID()), str(ULID()), str(ULID())
    a2 = str(ULID())
    sec = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="x", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=q1, paper_id=paper_id, region="question",
                    type="structured", original_number=1, order_in_region=1,
                    content_json="题1"))
        s.add(Block(id=q2, paper_id=paper_id, region="question",
                    type="structured", original_number=2, order_in_region=2,
                    content_json="题2"))
        s.add(Block(id=q3, paper_id=paper_id, region="question",
                    type="structured", original_number=3, order_in_region=3,
                    content_json="题3"))
        s.add(Block(id=a2, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=1, content_json="答2"))
        s.add(Block(id=sec, paper_id=paper_id, region="question",
                    type="section_header", order_in_region=4,
                    content_json="一、选择题"))
    with session_scope(engine) as s:
        s.get(Block, q2).paired_block_id = a2
        s.get(Block, a2).paired_block_id = q2
    return paper_id, [q1, q2, q3], a2, sec


def _new_project(c) -> str:
    return c.post("/api/projects", json={"name": "p"}).json()["id"]


def test_batch_adds_in_order(tmp_path, monkeypatch):
    _, (q1, q2, q3), _, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = _new_project(c)
    r = c.post(f"/api/projects/{pid}/blocks/batch", json={
        "block_ids": [q3, q1, q2], "drag_with_answer": False,
    })
    assert r.status_code == 201
    inserted = r.json()
    assert [x["block_id"] for x in inserted] == [q3, q1, q2]
    # 画布顺序与请求顺序一致
    rows = c.get(f"/api/projects/{pid}/blocks").json()["items"]
    assert [x["block_id"] for x in rows] == [q3, q1, q2]


def test_batch_with_answer_pairs(tmp_path, monkeypatch):
    """带答案时,配对的解答题答案块一并插入。"""
    _, (q1, q2, q3), a2, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = _new_project(c)
    inserted = c.post(f"/api/projects/{pid}/blocks/batch", json={
        "block_ids": [q1, q2, q3], "drag_with_answer": True,
    }).json()
    # q1/q3 无配对 → 各 1 块; q2 有配对 → 题 + 答 2 块
    assert len(inserted) == 4
    answers = [x for x in inserted if x["slot"] == "answer"]
    assert len(answers) == 1
    assert answers[0]["block_id"] == a2


def test_batch_skips_section_header(tmp_path, monkeypatch):
    _, (q1, _q2, _q3), _, sec = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = _new_project(c)
    inserted = c.post(f"/api/projects/{pid}/blocks/batch", json={
        "block_ids": [q1, sec], "drag_with_answer": False,
    }).json()
    assert [x["block_id"] for x in inserted] == [q1]


def test_batch_empty_list_400(tmp_path, monkeypatch):
    _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = _new_project(c)
    r = c.post(f"/api/projects/{pid}/blocks/batch", json={"block_ids": []})
    assert r.status_code == 400


def test_batch_missing_block_404(tmp_path, monkeypatch):
    _, (q1, _q2, _q3), _, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = _new_project(c)
    r = c.post(f"/api/projects/{pid}/blocks/batch", json={
        "block_ids": [q1, "nonexistent"],
    })
    assert r.status_code == 404


def test_batch_unknown_project_404(tmp_path, monkeypatch):
    _, (q1, _q2, _q3), _, _ = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    r = c.post("/api/projects/nope/blocks/batch", json={"block_ids": [q1]})
    assert r.status_code == 404
