import json

from fastapi.testclient import TestClient

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.main import create_app
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper
from paper_splitter.services.paths import data_home


def test_formula_preview_404_when_png_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home() / 'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    formulas_dir = tmp_path / "papers" / "p1" / "formulas"
    formulas_dir.mkdir(parents=True)
    wmf = formulas_dir / "f.wmf"
    wmf.write_bytes(b"wmf")

    with session_scope(engine) as s:
        s.add(Paper(
            id="p1",
            filename="a.docx",
            file_path="a.docx",
            file_type="docx",
            status="preview_ready",
        ))
        s.add(Block(
            id="b1",
            paper_id="p1",
            region="question",
            type="structured",
            original_number=1,
            order_in_region=1,
            content_json="1. test",
            formulas=json.dumps([
                {"kind": "ole", "media": [{"role": "image", "path": str(wmf)}]},
            ], ensure_ascii=False),
        ))

    assert not (formulas_dir / "preview" / "f.png").exists()

    client = TestClient(create_app())
    with client:
        resp = client.get("/api/blocks/b1/formulas/1/preview")

    assert resp.status_code == 404
    assert not (formulas_dir / "preview" / "f.png").exists()
