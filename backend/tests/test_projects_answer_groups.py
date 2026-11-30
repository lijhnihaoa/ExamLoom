import json
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def test_project_blocks_returns_answer_groups(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid_paper = str(ULID()); q1 = str(ULID()); ag = str(ULID())
    ag_items = [{"num": 1, "content_text": "A"}, {"num": 2, "content_text": "B"}]
    ag_formulas = [
        {"kind": "omml", "mathml": "<math><mi>x</mi></math>"},
        {"kind": "ole", "mathml": None},
    ]
    with session_scope(engine) as s:
        s.add(Paper(id=pid_paper, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=q1, paper_id=pid_paper, region="question",
                    type="structured", original_number=1, order_in_region=1,
                    content_json="1. 问题"))
        s.add(Block(id=ag, paper_id=pid_paper, region="answer",
                    type="structured", order_in_region=1,
                    content_json="⟦T1⟧",
                    answer_items=json.dumps(ag_items),
                    formulas=json.dumps(ag_formulas)))

    c = TestClient(create_app())
    pid_proj = c.post("/api/projects", json={"name": "t"}).json()["id"]
    c.post(f"/api/projects/{pid_proj}/blocks", json={"block_id": q1})

    r = c.get(f"/api/projects/{pid_proj}/blocks")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, dict)
    assert "items" in data and "answer_groups" in data
    assert len(data["items"]) == 1
    assert len(data["answer_groups"]) == 1
    ag_resp = data["answer_groups"][0]
    assert ag_resp["paper_id"] == pid_paper
    assert ag_resp["block_id"] == ag
    # 合并手动答案后,每个解析项追加 manual=False
    expected_items = [{**it, "manual": False} for it in ag_items]
    assert ag_resp["answer_items"] == expected_items
    # 前端组卷区 answer-line 用 answer block 的 formulas_meta 渲染 ⟦F{n}⟧ 占位符
    assert ag_resp["formulas_meta"] == ag_formulas
