"""Block.tables 字段读写。"""
import json
from pathlib import Path
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.services.paths import data_home


def test_block_tables_field_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid = str(ULID())
    bid = str(ULID())
    payload = json.dumps([
        {"placeholder": "⟦T1⟧", "rows": 2, "cols": 2,
         "cells": [["a", "b"], ["c", "d"]],
         "xml": "<w:tbl/>"}
    ], ensure_ascii=False)

    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x", file_path="x", file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="question", type="structured",
                    order_in_region=1, tables=payload))

    with session_scope(engine) as s:
        b = s.get(Block, bid)
        loaded = json.loads(b.tables)
        assert loaded[0]["cells"][0] == ["a", "b"]
        assert loaded[0]["rows"] == 2
