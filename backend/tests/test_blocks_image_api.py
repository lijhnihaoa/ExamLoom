from pathlib import Path
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def test_get_block_image_ok(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    # 写一个假 PNG
    img_path = tmp_path / "fake.png"
    img_path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)

    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    bid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x", file_path="x",
                    file_type="pdf_scan", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="question",
                    type="image", order_in_region=1,
                    image_path=str(img_path)))

    c = TestClient(create_app())
    r = c.get(f"/api/blocks/{bid}/image")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_get_block_image_404(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    r = c.get("/api/blocks/nonexistent/image")
    assert r.status_code == 404


def test_get_block_image_multi_returns_first(tmp_path, monkeypatch):
    """image_path 以 ; 分隔多张时,旧端点应回第 1 张(向后兼容)。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    img1 = tmp_path / "a.png"; img1.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x01" * 30)
    img2 = tmp_path / "b.png"; img2.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x02" * 30)

    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID()); bid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x", file_path="x", file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="question",
                    type="structured", order_in_region=1,
                    image_path=f"{img1};{img2}"))

    c = TestClient(create_app())
    r = c.get(f"/api/blocks/{bid}/image")
    assert r.status_code == 200
    assert r.content == img1.read_bytes()
