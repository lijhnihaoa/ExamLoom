"""验证 PDF/DOCX export 路径剥掉原题号前缀。
不直接渲染 PDF（避免 weasyprint 依赖）；针对 DOCX 用纯 zip+xml 读取断言。"""
import io
import zipfile
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _seed_with_block(monkeypatch, tmp_path, text: str, num: int | None) -> str:
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    paper_id = str(ULID())
    qid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="x.docx", file_path="x.docx",
                    file_type="docx", status="done"))
        s.add(Block(id=qid, paper_id=paper_id, region="question",
                    type="structured", order_in_region=1,
                    content_json=text, original_number=num))
    return qid


def _docx_text(blob: bytes) -> str:
    """从 .docx bytes 抽出 document.xml 全部文本（足够断言关键字）。"""
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        return zf.read("word/document.xml").decode("utf-8")


def test_export_docx_strips_prefix(tmp_path, monkeypatch):
    qid = _seed_with_block(monkeypatch, tmp_path, "5．关键标记 abc", 5)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": False,
    })
    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200
    xml = _docx_text(r.content)
    # 关键标记必须存在；原题号前缀 "5．关键" 不应出现
    assert "关键标记 abc" in xml
    assert "5．关键标记" not in xml


def test_export_docx_no_strip_when_number_null(tmp_path, monkeypatch):
    qid = _seed_with_block(monkeypatch, tmp_path, "5．未识别 xyz", None)
    c = TestClient(create_app())
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    c.post(f"/api/projects/{pid}/blocks", json={
        "block_id": qid, "drag_with_answer": False,
    })
    r = c.post(f"/api/projects/{pid}/export?format=docx")
    assert r.status_code == 200
    xml = _docx_text(r.content)
    # original_number=None: 正文原样保留 "5．" 前缀
    assert "5．未识别 xyz" in xml
