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


def test_merge_manual_answers_across_multiple_groups(tmp_path, monkeypatch):
    """同卷多答案组时,手动答案应原地覆盖对应组内的同题号,仅纯新增题号挂到首组。"""
    import time
    from paper_splitter.models.paper_manual_answer import PaperManualAnswer
    from paper_splitter.routers.projects import _merge_manual_answers

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid_paper = str(ULID())
    b1, b2 = str(ULID()), str(ULID())
    g1_items = [{"num": i, "content_text": f"A{i}"} for i in range(1, 9)]
    g2_items = [{"num": i, "content_text": f"B{i}"} for i in range(9, 17)]
    g1_formulas = [{"kind": "omml", "mathml": "<math><mi>a</mi></math>"}]
    g2_formulas = [{"kind": "omml", "mathml": "<math><mi>b</mi></math>"}]

    now = int(time.time())
    with session_scope(engine) as s:
        s.add(Paper(id=pid_paper, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        for num, text in [(2, "B_manual"), (13, "42_manual"), (20, "略")]:
            s.add(PaperManualAnswer(
                paper_id=pid_paper, num=num, content_text=text,
                created_at=now, updated_at=now,
            ))

    parsed_groups = [
        {
            "block_id": b1, "paper_id": pid_paper,
            "answer_items": g1_items, "formulas_meta": [], "formulas": g1_formulas,
        },
        {
            "block_id": b2, "paper_id": pid_paper,
            "answer_items": g2_items, "formulas_meta": [], "formulas": g2_formulas,
        },
    ]

    with session_scope(engine) as s:
        merged = _merge_manual_answers(s, [pid_paper], parsed_groups)

    assert len(merged) == 2
    g1_map = {it["num"]: it for it in merged[0]["answer_items"]}
    g2_map = {it["num"]: it for it in merged[1]["answer_items"]}

    # 第 2 题应在第一组被原地覆盖
    assert g1_map[2]["content_text"] == "B_manual"
    assert g1_map[2]["manual"] is True
    assert g1_map[1]["manual"] is False
    # 第 13 题不得被错塞入第一组，而应在第二组原地覆盖
    assert 13 not in g1_map
    assert g2_map[13]["content_text"] == "42_manual"
    assert g2_map[13]["manual"] is True
    assert g2_map[9]["manual"] is False
    # 纯新增第 20 题只出现在第一组
    assert g1_map[20] == {"num": 20, "content_text": "略", "manual": True}
    assert 20 not in g2_map
    # 同卷内所有题号无重复/无新旧矛盾副本
    all_nums = [it["num"] for g in merged for it in g["answer_items"]]
    assert len(all_nums) == len(set(all_nums))
    # 各组原有 formulas 绑定不被破坏
    assert merged[0]["formulas"] == g1_formulas
    assert merged[1]["formulas"] == g2_formulas
