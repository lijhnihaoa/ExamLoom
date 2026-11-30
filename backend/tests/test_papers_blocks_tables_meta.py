"""GET /api/papers/{pid}/blocks 返回 tables_meta。"""
import json
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def test_blocks_response_includes_tables_meta(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid = str(ULID()); bid = str(ULID())
    payload = json.dumps([
        {"placeholder": "⟦T1⟧", "rows": 2, "cols": 2,
         "cells": [["a", "b"], ["c", "d"]],
         "cell_spans": [[1, 1], [1, 1]],
         "xml": "<w:tbl/>"}
    ], ensure_ascii=False)
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x", file_path="x", file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="question", type="structured",
                    order_in_region=1, tables=payload))

    c = TestClient(create_app())
    r = c.get(f"/api/papers/{pid}/blocks")
    assert r.status_code == 200
    blocks = r.json()
    assert len(blocks) == 1
    meta = blocks[0]["tables_meta"]
    assert len(meta) == 1
    assert meta[0]["rows"] == 2
    assert meta[0]["cols"] == 2
    assert meta[0]["cells"] == [["a", "b"], ["c", "d"]]
    assert meta[0]["cell_spans"] == [[1, 1], [1, 1]]
    # xml 不应暴露(节省载荷)
    assert "xml" not in meta[0]


def test_blocks_response_tables_meta_empty_when_null(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID()); bid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x", file_path="x", file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="question", type="structured",
                    order_in_region=1, tables=None))
    c = TestClient(create_app())
    blocks = c.get(f"/api/papers/{pid}/blocks").json()
    assert blocks[0]["tables_meta"] == []
