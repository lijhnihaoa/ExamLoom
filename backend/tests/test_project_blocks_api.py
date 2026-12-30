from fastapi.testclient import TestClient
from sqlalchemy import select
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _seed_block_pair(monkeypatch, tmp_path) -> tuple[str, str, str]:
    """构造一份带 1 题 + 1 配对答案的 paper。
    返回 (paper_id, question_block_id, answer_block_id)。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    aid = str(ULID())
    # 先不带 paired_block_id 插入（避免循环 FK 约束），再更新
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="x", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    content_json="题目正文"))
        s.add(Block(id=aid, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=1,
                    content_json="答案正文"))
    with session_scope(engine) as s:
        s.get(Block, qid).paired_block_id = aid
        s.get(Block, aid).paired_block_id = qid
    return paper_id, qid, aid


def test_add_block_solo(tmp_path, monkeypatch):
    paper_id, qid, _ = _seed_block_pair(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": False,
    })
    assert r.status_code == 201
    inserted = r.json()
    assert len(inserted) == 1
    assert inserted[0]["block_id"] == qid
    assert inserted[0]["slot"] == "question"


def test_add_block_with_answer(tmp_path, monkeypatch):
    paper_id, qid, aid = _seed_block_pair(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": True,
    })
    assert r.status_code == 201
    inserted = r.json()
    assert len(inserted) == 2
    slots = {x["slot"] for x in inserted}
    assert slots == {"question", "answer"}


def test_list_project_blocks_orders(tmp_path, monkeypatch):
    paper_id, qid, aid = _seed_block_pair(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid})
    rows = c.get(f"/api/projects/{pid}/blocks").json()["items"]
    assert len(rows) >= 1
    # 每行带题块的预览字段
    assert "block" in rows[0]
    assert rows[0]["block"]["content_text"] == "题目正文"


def test_list_project_blocks_exposes_paired_block_id(tmp_path, monkeypatch):
    """前端按 paired_block_id 把答案行对齐到 question 题号 —— 字段必须返回。"""
    paper_id, qid, aid = _seed_block_pair(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": True})
    rows = c.get(f"/api/projects/{pid}/blocks").json()["items"]
    by_slot = {r["slot"]: r for r in rows}
    assert by_slot["question"]["block"]["paired_block_id"] == aid
    assert by_slot["answer"]["block"]["paired_block_id"] == qid


def test_add_block_response_includes_paper_label(tmp_path, monkeypatch):
    """拖入即显示,不需刷新 —— add_block 返回值就要带 paper_label。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(
            id=paper_id,
            filename="2026北京朝阳初三一模数学（教师版）.docx",
            file_path="x", file_type="docx", status="done",
        ))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", original_number=1, order_in_region=1,
                    content_json="题目"))
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    inserted = c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid}).json()
    assert inserted[0]["block"]["paper_label"] == "2026朝阳一模"


def test_list_project_blocks_exposes_paper_label(tmp_path, monkeypatch):
    """每个 block dict 带 paper_label, 组卷区"原 X" 标签靠它。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(
            id=paper_id,
            filename="2026北京朝阳初三一模数学（教师版）.docx",
            file_path="x", file_type="docx", status="done",
        ))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", original_number=1, order_in_region=1,
                    content_json="题目"))
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid})
    rows = c.get(f"/api/projects/{pid}/blocks").json()["items"]
    assert rows[0]["block"]["paper_label"] == "2026朝阳一模"


def test_reorder(tmp_path, monkeypatch):
    paper_id, qid, aid = _seed_block_pair(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    pb1 = c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": False}).json()[0]
    pb2 = c.post(f"/api/projects/{pid}/blocks", json={"block_id": aid, "drag_with_answer": False}).json()[0]
    # 把 pb2 排到第一
    r = c.patch(f"/api/projects/{pid}/blocks/order", json={
        "order": [pb2["id"], pb1["id"]],
    })
    assert r.status_code == 200
    rows = c.get(f"/api/projects/{pid}/blocks").json()["items"]
    assert [x["id"] for x in rows] == [pb2["id"], pb1["id"]]


def test_delete_project_block(tmp_path, monkeypatch):
    paper_id, qid, _ = _seed_block_pair(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    pb = c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid}).json()[0]
    r = c.delete(f"/api/projects/{pid}/blocks/{pb['id']}")
    assert r.status_code == 204
    rows = c.get(f"/api/projects/{pid}/blocks").json()["items"]
    assert all(x["id"] != pb["id"] for x in rows)


def _seed_named_paper(monkeypatch, tmp_path, filename: str) -> str:
    """构造一份指定 filename 的 paper + 1 题块,返回 question_block_id。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename=filename, file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    original_number=5, content_json="题目正文"))
    return qid


def test_blocks_inject_paper_source_parts(tmp_path, monkeypatch):
    """/blocks 应注入逗号分段来源 [年份,地区,学段,轮次],供组卷区标签用。"""
    qid = _seed_named_paper(
        monkeypatch, tmp_path, "2025北京朝阳初三二模数学（教师版）.docx")
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid})
    rows = c.get(f"/api/projects/{pid}/blocks").json()["items"]
    blk = rows[0]["block"]
    assert blk["paper_source_parts"] == ["2025", "朝阳", "初三", "二模"]


def test_add_block_response_has_paper_source_parts(tmp_path, monkeypatch):
    """add_block 的即时返回也带 paper_source_parts,拖入即显示无需刷新。"""
    qid = _seed_named_paper(
        monkeypatch, tmp_path, "2026北京密云高三一模数学（教师版）.docx")
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    inserted = c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid}).json()
    assert inserted[0]["block"]["paper_source_parts"] == ["2026", "密云", "高三", "一模"]


def test_add_block_rejects_section_header(tmp_path, monkeypatch):
    """单块添加 POST /api/projects/{pid}/blocks 不允许把 section_header 加入画布。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    sh_id = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=sh_id, paper_id=paper_id, region="question",
                    type="section_header", order_in_region=1,
                    content_json="一、选择题"))
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/blocks", json={"block_id": sh_id})
    assert r.status_code == 400
    assert "分节标题" in r.json()["detail"]


def test_list_and_export_skip_orphan_project_block(tmp_path, monkeypatch):
    """历史孤儿 ProjectBlock (block 已不存在) 在列表与导出时应安全跳过。"""
    import sqlite3
    import time

    paper_id, qid, _ = _seed_block_pair(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": qid, "drag_with_answer": False})

    # 关闭当前连接的外键检查，模拟外键开启前遗留的历史孤儿 project_blocks 行
    db_path = data_home() / "paper_splitter.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            "INSERT INTO project_blocks (id, project_id, block_id, slot, sort_order, options_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (str(ULID()), pid, "nonexistent-block-id", "question", 50, None, int(time.time())),
        )
        conn.commit()
    finally:
        conn.close()

    r_list = c.get(f"/api/projects/{pid}/blocks")
    assert r_list.status_code == 200
    items = r_list.json()["items"]
    assert len(items) == 1
    assert items[0]["block_id"] == qid
    assert "block" in items[0] and items[0]["block"] is not None

    r_exp = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r_exp.status_code == 200
    assert len(r_exp.content) > 0
