from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _seed_block_with_images(tmp_path, monkeypatch, image_paths: list[bytes | None]) -> str:
    """落盘若干 PNG,把路径以 ; 拼接写到 block.image_path,返回 block id。

    image_paths 每项若为 bytes = PNG 内容,为 None = 路径存在但实际文件不写(模拟 on-disk 缺失)。
    """
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    paths = []
    for i, blob in enumerate(image_paths):
        p = tmp_path / f"img{i}.png"
        if blob is not None:
            p.write_bytes(blob)
        paths.append(str(p))

    pid = str(ULID()); bid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x", file_path="x", file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="question",
                    type="structured", order_in_region=1,
                    image_path=";".join(paths)))
    return bid


def test_images_at_returns_indexed_png(tmp_path, monkeypatch):
    png1 = b"\x89PNG\r\n\x1a\n" + b"\x01" * 50
    png2 = b"\x89PNG\r\n\x1a\n" + b"\x02" * 50
    bid = _seed_block_with_images(tmp_path, monkeypatch, [png1, png2])
    c = TestClient(create_app())

    r1 = c.get(f"/api/blocks/{bid}/images/1")
    assert r1.status_code == 200
    assert r1.content == png1

    r2 = c.get(f"/api/blocks/{bid}/images/2")
    assert r2.status_code == 200
    assert r2.content == png2


def test_images_at_index_out_of_range_404(tmp_path, monkeypatch):
    bid = _seed_block_with_images(tmp_path, monkeypatch, [b"\x89PNG\r\n\x1a\nfake"])
    c = TestClient(create_app())
    assert c.get(f"/api/blocks/{bid}/images/0").status_code == 404
    assert c.get(f"/api/blocks/{bid}/images/2").status_code == 404


def test_images_at_no_image_path_404(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID()); bid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x", file_path="x", file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="question",
                    type="structured", order_in_region=1, image_path=None))
    c = TestClient(create_app())
    r = c.get(f"/api/blocks/{bid}/images/1")
    assert r.status_code == 404


def test_images_at_file_missing_on_disk_404(tmp_path, monkeypatch):
    # image_path 里有路径,但文件没落盘
    bid = _seed_block_with_images(tmp_path, monkeypatch, [None])
    c = TestClient(create_app())
    r = c.get(f"/api/blocks/{bid}/images/1")
    assert r.status_code == 404
