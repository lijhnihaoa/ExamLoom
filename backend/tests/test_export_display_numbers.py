"""集成测试: 同一 question 块加入 canvas 2 次时, 导出 DOCX 应出现 题1 和 题2,
而非两个 题1。

验证 fix(export): 同一题块重复加入时导出题号重号。
"""
import io
import zipfile
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.models.project import Project
from paper_splitter.models.project_block import ProjectBlock
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _seed_duplicate_question(monkeypatch, tmp_path) -> str:
    """构造 project, 将同一 question 块加 2 次 (两行 ProjectBlock, 不同 pb.id, 同 block_id)。
    返回 project_id。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    paper_id = str(ULID())
    block_id = str(ULID())
    project_id = str(ULID())
    pb1_id = str(ULID())
    pb2_id = str(ULID())

    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="math.docx", file_path="math.docx",
                    file_type="docx", status="done"))
        s.add(Block(id=block_id, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    content_json="重复题目内容", original_number=1))
        s.add(Project(id=project_id, name="重复题测试"))
        # 同一题块加 2 次 — 不同 pb.id, 相同 block_id
        s.add(ProjectBlock(id=pb1_id, project_id=project_id,
                           block_id=block_id, slot="question", sort_order=0))
        s.add(ProjectBlock(id=pb2_id, project_id=project_id,
                           block_id=block_id, slot="question", sort_order=1))

    return project_id


def _docx_text(blob: bytes) -> str:
    """从 .docx bytes 抽出 word/document.xml 全部文本。"""
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        return zf.read("word/document.xml").decode("utf-8")


def test_export_docx_duplicate_block_distinct_numbers(tmp_path, monkeypatch):
    """同一题块加 2 次时, 导出 DOCX 应当分配 题1 和 题2 (不重号)。"""
    project_id = _seed_duplicate_question(monkeypatch, tmp_path)
    # 使用独立 app 实例 (TestClient 自带)
    c = TestClient(create_app())

    r = c.post(f"/api/projects/{project_id}/export?format=docx")
    assert r.status_code == 200, f"export failed: {r.text}"

    xml = _docx_text(r.content)

    # _write_block_prefix 写 run text: f"{num}." (question 无 prefix)
    # 题1 → run "1.", 题2 → run "2."
    # 断言两个不同号都出现在 XML 里
    assert "1." in xml, "期望 xml 中有 '1.' 但未找到"
    assert "2." in xml, "期望 xml 中有 '2.' 但未找到，说明两个 question 都被分配了同一个题号"
