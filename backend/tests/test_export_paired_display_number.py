"""导出题号配对：answer 取 paired question 的题号，没配对回退独立计数。

跟前端 CanvasArea.vue::displayNumbers 行为一致。
"""
from io import BytesIO

from docx import Document
from fastapi.testclient import TestClient
from ulid import ULID

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.main import create_app
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper
from paper_splitter.services.paths import data_home


def _setup(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home() / 'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    return engine


def _add_paired_pair(engine, paper_id: str, q_orig: int) -> tuple[str, str]:
    """造一对 question + paired answer。返回 (qid, aid)。"""
    qid = str(ULID())
    aid = str(ULID())
    with session_scope(engine) as s:
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=q_orig,
                    original_number=q_orig, content_json=f"题{q_orig}"))
        s.add(Block(id=aid, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=q_orig,
                    original_number=q_orig, content_json=f"答{q_orig}"))
    with session_scope(engine) as s:
        s.get(Block, qid).paired_block_id = aid
        s.get(Block, aid).paired_block_id = qid
    return qid, aid


def _add_orphan_answer(engine, paper_id: str, orig: int) -> str:
    """造一个没 paired_block_id 的答案块。"""
    aid = str(ULID())
    with session_scope(engine) as s:
        s.add(Block(id=aid, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=orig,
                    original_number=orig, content_json=f"孤儿答{orig}"))
    return aid


def _seed_paper(engine) -> str:
    paper_id = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="src.docx", file_path="src.docx",
                    file_type="docx", status="done"))
    return paper_id


def _docx_text(content: bytes) -> str:
    return "\n".join(p.text for p in Document(BytesIO(content)).paragraphs)


def test_paired_answer_takes_question_display_number(tmp_path, monkeypatch):
    """画布顺序: 题1 题2 答1 答2 → 答的 disp 取自配对 question。"""
    engine = _setup(monkeypatch, tmp_path)
    paper_id = _seed_paper(engine)
    q1, a1 = _add_paired_pair(engine, paper_id, q_orig=10)
    q2, a2 = _add_paired_pair(engine, paper_id, q_orig=20)

    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    # 顺序：q1, q2, a1, a2（不带 with_answer，避免 paired 自动黏附）
    for bid in (q1, q2, a1, a2):
        c.post(f"/api/projects/{pid}/blocks", json={"block_id": bid, "drag_with_answer": False})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    text = _docx_text(r.content)
    # q1 → 题1, q2 → 题2
    assert "1.（src,10）" in text
    assert "2.（src,20）" in text
    # a1 配 q1 → "答 1.", a2 配 q2 → "答 2."
    assert "答 1.（src,10）" in text
    assert "答 2.（src,20）" in text
    # 不应出现独立计数的 "答 1." 跟在 "题 2." 之后那种错位
    # 通过原文本顺序粗筛：q2 之后应是 a1（disp=1, src=10）
    assert text.find("2.（src,20）") < text.find("答 1.（src,10）")


def test_orphan_answer_falls_back_to_independent_count(tmp_path, monkeypatch):
    """画布顺序: 孤儿答, 题1, 孤儿答 → 孤儿答各自取独立 fallback 1, 2。"""
    engine = _setup(monkeypatch, tmp_path)
    paper_id = _seed_paper(engine)
    orphan_a = _add_orphan_answer(engine, paper_id, orig=99)
    q1, _ = _add_paired_pair(engine, paper_id, q_orig=5)
    orphan_b = _add_orphan_answer(engine, paper_id, orig=88)

    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    for bid in (orphan_a, q1, orphan_b):
        c.post(f"/api/projects/{pid}/blocks", json={"block_id": bid, "drag_with_answer": False})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    text = _docx_text(r.content)
    # orphan_a fallback=1（content "孤儿答99"）
    assert "答 1.（src,99）" in text
    # q1 → 题1
    assert "1.（src,5）" in text
    # orphan_b fallback=2
    assert "答 2.（src,88）" in text


def test_paired_answer_without_question_in_canvas_falls_back(tmp_path, monkeypatch):
    """answer 有 paired_block_id 但 paired question 不在画布 → fallback。"""
    engine = _setup(monkeypatch, tmp_path)
    paper_id = _seed_paper(engine)
    q_extern, a1 = _add_paired_pair(engine, paper_id, q_orig=7)
    # 只把 answer 拖进画布,不拖 question

    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={"block_id": a1})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    text = _docx_text(r.content)
    # answer 落 fallback=1（虽然 paired_block_id 指向 q_extern,但它不在画布）
    assert "答 1.（src,7）" in text


def test_interleaved_pairs_preserve_question_numbers(tmp_path, monkeypatch):
    """画布顺序: 答1 题1 答2 题2 → 答的 disp 仍按它配的题来,不受位置影响。"""
    engine = _setup(monkeypatch, tmp_path)
    paper_id = _seed_paper(engine)
    q1, a1 = _add_paired_pair(engine, paper_id, q_orig=10)
    q2, a2 = _add_paired_pair(engine, paper_id, q_orig=20)

    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    # 故意打乱：答 a1, 题 q1, 答 a2, 题 q2
    for bid in (a1, q1, a2, q2):
        c.post(f"/api/projects/{pid}/blocks", json={"block_id": bid, "drag_with_answer": False})

    r = c.post(f"/api/projects/{pid}/export?format=docx")
    text = _docx_text(r.content)
    # q1 出现在画布顺序第 2 位 → disp=1（第一遍扫只数 question）
    # q2 出现在第 4 位 → disp=2
    assert "1.（src,10）" in text
    assert "2.（src,20）" in text
    # a1 paired q1 → 答 1; a2 paired q2 → 答 2
    assert "答 1.（src,10）" in text
    assert "答 2.（src,20）" in text
    # 关键：a1 在画布最前,但仍显示 "答 1"（不是独立计数下的 "答 1" 巧合 —— 是配对 q1）
    # 通过 ordering 印证：text 第一行（去掉 placeholder）应该含 "答 1.（src,10）"
    first_block_line = next(line for line in text.splitlines() if line.strip())
    assert "答 1.（src,10）" in first_block_line
