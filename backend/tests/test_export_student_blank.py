"""验证学生版导出 docx: 大题题干后面有 N 个空段落, 选择/填空题没有。"""
import io
import zipfile
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _seed(monkeypatch, tmp_path):
    """构造一份 paper, 含 1 道选择题 (q1, ans 在 answer_items) +
    1 道大题 (q2, 无对应 answer_item)。返回 (paper_id, q1_id, q2_id)。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    q1 = str(ULID())   # 选择题, original_number=1
    q2 = str(ULID())   # 大题, original_number=16
    ans_block = str(ULID())  # answer block, 含 answer_items=[{num:1, ...}]
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="x.docx", file_path="x.docx",
                    file_type="docx", status="done"))
        s.add(Block(id=q1, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    content_json="选择题题干 abc", original_number=1))
        s.add(Block(id=q2, paper_id=paper_id, region="question",
                    type="structured", order_in_region=2,
                    content_json="大题题干 xyz", original_number=16))
        s.add(Block(id=ans_block, paper_id=paper_id, region="answer",
                    type="structured", order_in_region=1,
                    content_json="(1) A (2) B",
                    answer_items='[{"num": 1, "content_text": "A"}]'))
    return paper_id, q1, q2


def _add_to_canvas(c, pid, block_id):
    r = c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": block_id, "drag_with_answer": False,
    })
    assert r.status_code == 201


def _count_paragraphs_after_text(blob: bytes, marker: str) -> int:
    """在 docx XML 里, 数 marker 文本所在段落 *后面紧接* 的空段落数。
    空段落定义: <w:p>...</w:p> 内不含 <w:t> (即没有可见文本)。"""
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    import re
    paras = re.findall(r'<w:p\b.*?</w:p>', xml, flags=re.DOTALL)
    # 找到含 marker 的段落
    idx = next((i for i, p in enumerate(paras) if marker in p), -1)
    if idx == -1:
        return -1  # marker 没找到
    # 统计 idx+1 起的连续空段落
    count = 0
    for p in paras[idx + 1:]:
        if "<w:t" in p:
            break
        count += 1
    return count


def test_hidden_export_big_question_has_blank(tmp_path, monkeypatch):
    paper_id, q1, q2 = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    _add_to_canvas(c, pid, q1)
    _add_to_canvas(c, pid, q2)
    r = c.post(f"/api/projects/{pid}/export?format=docx&hide_answers=true")
    assert r.status_code == 200
    # q2 是大题, 后面应有默认 8 个空段落 (然后才是 q1 / 文档结尾)
    assert _count_paragraphs_after_text(r.content, "大题题干 xyz") == 8
    # q1 是选择题, 后面应没有空段落 (紧接下一个题或文档尾)
    assert _count_paragraphs_after_text(r.content, "选择题题干 abc") == 0


def test_hidden_export_lines_setting_takes_effect(tmp_path, monkeypatch):
    paper_id, q1, q2 = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.patch(f"/api/projects/{pid}", json={"student_answer_lines": 5})
    _add_to_canvas(c, pid, q2)
    r = c.post(f"/api/projects/{pid}/export?format=docx&hide_answers=true")
    assert _count_paragraphs_after_text(r.content, "大题题干 xyz") == 5


def test_non_hidden_export_no_blank(tmp_path, monkeypatch):
    paper_id, q1, q2 = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    _add_to_canvas(c, pid, q2)
    # 默认 per_question 模式, 不留空白
    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert _count_paragraphs_after_text(r.content, "大题题干 xyz") == 0


def test_router_export_marks_big_question_in_rows(tmp_path, monkeypatch):
    """验证 router 在 export 路径装 row 时正确填了 is_big_question 字段。
    通过监控 render_docx 接收到的 rows 验证。"""
    paper_id, q1, q2 = _seed(monkeypatch, tmp_path)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    _add_to_canvas(c, pid, q1)
    _add_to_canvas(c, pid, q2)

    captured = {}
    import paper_splitter.exporters.docx as docx_mod
    real_render = docx_mod.render_docx

    def spy_render(project, rows, effective_mode=None, answer_groups=None):
        captured["rows"] = rows
        return real_render(project, rows, effective_mode=effective_mode,
                           answer_groups=answer_groups)

    monkeypatch.setattr(docx_mod, "render_docx", spy_render)
    c.post(f"/api/projects/{pid}/export?format=docx&hide_answers=true")
    rows = captured.get("rows", [])
    # q1 选择题 -> is_big_question False; q2 大题 -> True
    by_block = {r["block"]["id"]: r for r in rows if r["slot"] == "question"}
    assert by_block[q1].get("is_big_question") is False
    assert by_block[q2].get("is_big_question") is True


def test_pdf_template_student_lines_appear_for_big_question():
    """直接对 j2 模板单测: 当 row 含 is_big_question=True 且
    effective_mode='hidden' 时, 输出含 N 个 'student-line' p 段落
    (而非单个固定高度 div, 后者会被 weasyprint 当不可分割块, 在页边界
    无法 break, 触发整页空白)。"""
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    from paper_splitter.exporters.pdf import TPL_DIR
    env = Environment(
        loader=FileSystemLoader(str(TPL_DIR)),
        autoescape=select_autoescape(["html", "j2"]),
    )
    tpl = env.get_template("paper.html.j2")
    rows = [
        {"slot": "question", "display_number": 1, "is_big_question": False,
         "content_html": "选择题", "block": {"type": "structured",
                                          "image_path": None,
                                          "paper_label": "", "num_label": ""}},
        {"slot": "question", "display_number": 2, "is_big_question": True,
         "content_html": "大题", "block": {"type": "structured",
                                        "image_path": None,
                                        "paper_label": "", "num_label": ""}},
    ]
    html = tpl.render(
        project={"name": "p"}, rows=rows, css_path="",
        effective_mode="hidden", answer_summary=[],
        student_answer_lines=8,
        sizing={"block_max_width_pct": 60, "fx_img_h_em": 1.5,
                "fx_inline_h_em": 1.0},
    )
    # 大题后应有 8 个 student-line 段落 (lines=8)
    assert html.count('class="student-line"') == 8
    # 选择题不留空, 不应有 student-line
    # (上面用一道选择 + 一道大题, 总数应等于大题对应的 lines)
    # 旧的 single-div 实现 (class="student-blank") 不应再出现
    assert "student-blank" not in html
