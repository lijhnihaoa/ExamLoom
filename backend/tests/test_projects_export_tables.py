"""组卷导出 docx 时保留 ⟦T1⟧ 占位符对应的表格。

Regression 测试:projects.py::export 的 rows 组装必须把 block.tables
透给 exporter,否则 exporter 拿不到 tables meta,占位符无法还原。
"""
import json
from io import BytesIO
from docx import Document
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


_TBL_XML = (
    '<w:tbl xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:tblPr><w:tblW w:w="5000" w:type="pct"/></w:tblPr>'
    '<w:tblGrid><w:gridCol w:w="2500"/><w:gridCol w:w="2500"/></w:tblGrid>'
    '<w:tr><w:tc><w:tcPr><w:tcW w:w="2500" w:type="dxa"/></w:tcPr>'
    '<w:p><w:r><w:t>等级</w:t></w:r></w:p></w:tc>'
    '<w:tc><w:tcPr><w:tcW w:w="2500" w:type="dxa"/></w:tcPr>'
    '<w:p><w:r><w:t>优等品</w:t></w:r></w:p></w:tc></w:tr>'
    '</w:tbl>'
)


def test_project_export_preserves_tables(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid_paper = str(ULID()); bid = str(ULID())
    tables_json = json.dumps([{
        "placeholder": "⟦T1⟧", "rows": 1, "cols": 2,
        "cells": [["等级", "优等品"]],
        "xml": _TBL_XML,
    }], ensure_ascii=False)
    with session_scope(engine) as s:
        s.add(Paper(id=pid_paper, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid_paper, region="question",
                    type="structured", order_in_region=1,
                    content_json="题面:⟦T1⟧结束。",
                    tables=tables_json))

    c = TestClient(create_app())
    pid_proj = c.post("/api/projects", json={"name": "测试卷"}).json()["id"]
    c.post(f"/api/projects/{pid_proj}/blocks", json={"block_id": bid})

    r = c.post(f"/api/projects/{pid_proj}/export?format=docx")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")

    doc = Document(BytesIO(r.content))
    assert len(doc.tables) == 1, "导出 docx 应保留表格,否则 projects.py 丢了 block.tables"
    t = doc.tables[0]
    assert t.rows[0].cells[0].text == "等级"
    assert t.rows[0].cells[1].text == "优等品"
