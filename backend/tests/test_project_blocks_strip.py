"""验证 _pb_to_dict 调用 strip_leading_number, 让组卷区前端 API
返回的 content_text 已经剥过原题号前缀。"""
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _seed(monkeypatch, tmp_path, text: str, num: int | None) -> tuple[str, str]:
    """构造单 question 块, content_json=text, original_number=num。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="x", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    content_json=text, original_number=num))
    return paper_id, qid


def test_list_project_blocks_strips_prefix(tmp_path, monkeypatch):
    _, qid = _seed(monkeypatch, tmp_path, "5．设直线 l...", 5)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": False,
    })
    r = c.get(f"/api/projects/{pid}/blocks")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["block"]["content_text"] == "设直线 l..."


def test_add_block_response_strips_prefix(tmp_path, monkeypatch):
    _, qid = _seed(monkeypatch, tmp_path, "12、求证...", 12)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": False,
    })
    assert r.status_code == 201
    inserted = r.json()
    assert inserted[0]["block"]["content_text"] == "求证..."


def test_list_project_blocks_no_strip_when_number_null(tmp_path, monkeypatch):
    """original_number=None 的块（图像题/识别失败）题号前缀不剥；但行首空白仍剥。"""
    _, qid = _seed(monkeypatch, tmp_path, "5．未识别题号", None)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": False,
    })
    r = c.get(f"/api/projects/{pid}/blocks")
    assert r.status_code == 200
    assert r.json()["items"][0]["block"]["content_text"] == "5．未识别题号"


def test_list_project_blocks_strips_line_leading_ws(tmp_path, monkeypatch):
    """每行行首空白都要剥，行内空白保留。"""
    raw = (
        "    8. 如图，在正方形ABCD中...\n"
        "    ①AE平分∠BAF;\n"
        "    (A) ①②③      (B) ②③④"
    )
    expected = (
        "如图，在正方形ABCD中...\n"
        "①AE平分∠BAF;\n"
        "(A) ①②③      (B) ②③④"
    )
    _, qid = _seed(monkeypatch, tmp_path, raw, 8)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": False,
    })
    r = c.get(f"/api/projects/{pid}/blocks")
    assert r.status_code == 200
    assert r.json()["items"][0]["block"]["content_text"] == expected


def test_list_project_blocks_strips_ws_when_number_null(tmp_path, monkeypatch):
    """original_number=None（如 section_header）也应剥行首空白。"""
    _, qid = _seed(monkeypatch, tmp_path, "    第二部分（非选择题 共110分）", None)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": False,
    })
    r = c.get(f"/api/projects/{pid}/blocks")
    assert r.status_code == 200
    assert r.json()["items"][0]["block"]["content_text"] == "第二部分（非选择题 共110分）"


def _seed_qa_pair(monkeypatch, tmp_path, q_text: str, q_num: int,
                  a_text: str, a_num: int) -> tuple[str, str, str]:
    """构造一对 question + answer 块，answer 通过 paired_block_id 关联。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    aid = str(ULID())
    # FK 约束启用，分两步：先各自不带 paired 插入，再 update 互指。
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="x", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    content_json=q_text, original_number=q_num))
        s.add(Block(id=aid, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=1,
                    content_json=a_text, original_number=a_num))
    with session_scope(engine) as s:
        s.get(Block, qid).paired_block_id = aid
        s.get(Block, aid).paired_block_id = qid
    return paper_id, qid, aid


def test_canvas_question_and_answer_both_strip_line_ws(tmp_path, monkeypatch):
    """组卷区 question 和 answer slot 都剥每行行首空白。"""
    q_raw = "    8. 如图...\n    ①AE平分∠BAF;"
    a_raw = "    A;\n    B;"
    _, qid, _ = _seed_qa_pair(monkeypatch, tmp_path, q_raw, 8, a_raw, 8)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": True,
    })
    items = c.get(f"/api/projects/{pid}/blocks").json()["items"]
    by_slot = {it["slot"]: it["block"]["content_text"] for it in items}
    assert by_slot["question"] == "如图...\n①AE平分∠BAF;"
    assert by_slot["answer"] == "A;\nB;"
