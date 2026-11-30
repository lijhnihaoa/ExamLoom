import json
import time
from fastapi.testclient import TestClient
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.models.paper_manual_answer import PaperManualAnswer
from paper_splitter.main import create_app
from paper_splitter.services.paths import data_home


def _seed_paper(engine, pid: str, filename: str = "x.docx") -> None:
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename=filename, file_path="x",
                    file_type="docx", status="done"))


def test_model_creates_table(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    _seed_paper(engine, pid)
    now = int(time.time())
    with session_scope(engine) as s:
        s.add(PaperManualAnswer(
            paper_id=pid, num=1, content_text="A",
            created_at=now, updated_at=now,
        ))
    with session_scope(engine) as s:
        rows = s.query(PaperManualAnswer).all()
        assert len(rows) == 1
        assert rows[0].num == 1
        assert rows[0].content_text == "A"


def test_cascade_on_paper_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    _seed_paper(engine, pid)
    now = int(time.time())
    with session_scope(engine) as s:
        s.add(PaperManualAnswer(
            paper_id=pid, num=1, content_text="A",
            created_at=now, updated_at=now,
        ))
    with session_scope(engine) as s:
        s.delete(s.get(Paper, pid))
    with session_scope(engine) as s:
        rows = s.query(PaperManualAnswer).filter_by(paper_id=pid).all()
        assert rows == []


def test_put_creates_row(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    _seed_paper(engine, pid)

    c = TestClient(create_app())
    r = c.put(f"/api/papers/{pid}/manual_answers/3",
              json={"content_text": "B"})
    assert r.status_code == 204

    with session_scope(engine) as s:
        row = s.get(PaperManualAnswer, (pid, 3))
        assert row is not None
        assert row.content_text == "B"
        assert row.created_at > 0
        assert row.updated_at == row.created_at


def test_put_upserts_existing(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    _seed_paper(engine, pid)

    c = TestClient(create_app())
    c.put(f"/api/papers/{pid}/manual_answers/3", json={"content_text": "B"})
    import time as _t
    _t.sleep(1.1)  # 让 updated_at 单调
    r = c.put(f"/api/papers/{pid}/manual_answers/3", json={"content_text": "C"})
    assert r.status_code == 204

    with session_scope(engine) as s:
        row = s.get(PaperManualAnswer, (pid, 3))
        assert row.content_text == "C"
        assert row.updated_at > row.created_at


def test_put_404_unknown_paper(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    c = TestClient(create_app())
    r = c.put("/api/papers/nonexistent/manual_answers/1",
              json={"content_text": "X"})
    assert r.status_code == 404


def test_delete_removes_row(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    _seed_paper(engine, pid)

    c = TestClient(create_app())
    c.put(f"/api/papers/{pid}/manual_answers/3", json={"content_text": "B"})

    r = c.delete(f"/api/papers/{pid}/manual_answers/3")
    assert r.status_code == 204

    with session_scope(engine) as s:
        assert s.get(PaperManualAnswer, (pid, 3)) is None


def test_delete_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    _seed_paper(engine, pid)
    c = TestClient(create_app())
    r = c.delete(f"/api/papers/{pid}/manual_answers/99")
    assert r.status_code == 204  # 不存在也返回 204 (DELETE 幂等)


def test_merge_overrides_parsed(tmp_path, monkeypatch):
    """手动 num=1 覆盖解析 num=1 的内容,manual=True"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid, bid = str(ULID()), str(ULID())
    parsed = [{"num": 1, "content_text": "B"}, {"num": 2, "content_text": "C"}]
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="answer", type="structured",
                    order_in_region=1, answer_items=json.dumps(parsed)))
        now = int(time.time())
        s.add(PaperManualAnswer(paper_id=pid, num=1, content_text="X",
                                created_at=now, updated_at=now))

    from paper_splitter.routers.projects import _merge_manual_answers
    parsed_groups = [{
        "block_id": bid, "paper_id": pid,
        "answer_items": parsed,
        "formulas_meta": [],
    }]
    with session_scope(engine) as s:
        merged = _merge_manual_answers(s, [pid], parsed_groups)

    assert len(merged) == 1
    items = {i["num"]: i for i in merged[0]["answer_items"]}
    assert items[1]["content_text"] == "X"
    assert items[1]["manual"] is True
    assert items[2]["content_text"] == "C"
    assert items[2].get("manual") is False


def test_merge_adds_missing(tmp_path, monkeypatch):
    """解析没有 num=5,手动加 num=5 应出现在 merged 里"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid, bid = str(ULID()), str(ULID())
    parsed = [{"num": 1, "content_text": "B"}]
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="answer", type="structured",
                    order_in_region=1, answer_items=json.dumps(parsed)))
        now = int(time.time())
        s.add(PaperManualAnswer(paper_id=pid, num=5, content_text="A",
                                created_at=now, updated_at=now))

    from paper_splitter.routers.projects import _merge_manual_answers
    parsed_groups = [{
        "block_id": bid, "paper_id": pid,
        "answer_items": parsed,
        "formulas_meta": [],
    }]
    with session_scope(engine) as s:
        merged = _merge_manual_answers(s, [pid], parsed_groups)

    items = sorted(merged[0]["answer_items"], key=lambda i: i["num"])
    assert [i["num"] for i in items] == [1, 5]
    assert items[1]["content_text"] == "A"
    assert items[1]["manual"] is True


def test_merge_no_answer_block_paper(tmp_path, monkeypatch):
    """paper 完全没 answer Block,手动答案要造虚拟 group"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        now = int(time.time())
        s.add(PaperManualAnswer(paper_id=pid, num=1, content_text="Y",
                                created_at=now, updated_at=now))

    from paper_splitter.routers.projects import _merge_manual_answers
    with session_scope(engine) as s:
        merged = _merge_manual_answers(s, [pid], [])

    assert len(merged) == 1
    assert merged[0]["paper_id"] == pid
    assert merged[0]["block_id"].startswith("__manual__:")
    assert merged[0]["answer_items"] == [
        {"num": 1, "content_text": "Y", "manual": True}
    ]


def test_merge_attaches_manual_to_first_group_only(tmp_path, monkeypatch):
    """同 paper 多 answer Block 时,manual-only 答案只挂第一个 group"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    pid, bid1, bid2 = str(ULID()), str(ULID()), str(ULID())
    g1_items = [{"num": 1, "content_text": "B"}]
    g2_items = [{"num": 2, "content_text": "C"}]
    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=bid1, paper_id=pid, region="answer", type="structured",
                    order_in_region=1, answer_items=json.dumps(g1_items)))
        s.add(Block(id=bid2, paper_id=pid, region="answer", type="structured",
                    order_in_region=2, answer_items=json.dumps(g2_items)))
        now = int(time.time())
        # 手动答案 num=99 不在任何解析 group 里
        s.add(PaperManualAnswer(paper_id=pid, num=99, content_text="Z",
                                created_at=now, updated_at=now))

    from paper_splitter.routers.projects import _merge_manual_answers
    parsed_groups = [
        {"block_id": bid1, "paper_id": pid, "answer_items": g1_items, "formulas_meta": []},
        {"block_id": bid2, "paper_id": pid, "answer_items": g2_items, "formulas_meta": []},
    ]
    with session_scope(engine) as s:
        merged = _merge_manual_answers(s, [pid], parsed_groups)

    assert len(merged) == 2
    g1_nums = {i["num"]: i for i in merged[0]["answer_items"]}
    g2_nums = {i["num"]: i for i in merged[1]["answer_items"]}
    # group 1: 原 num=1 manual=False, manual num=99 追加 manual=True
    assert g1_nums[1]["manual"] is False
    assert 99 in g1_nums
    assert g1_nums[99]["content_text"] == "Z"
    assert g1_nums[99]["manual"] is True
    # group 2: 仅原 num=2, manual=False; 不应包含 num=99
    assert list(g2_nums.keys()) == [2]
    assert g2_nums[2]["manual"] is False


def test_blocks_api_includes_manual(tmp_path, monkeypatch):
    """GET /projects/{pid}/blocks 返回的 answer_groups 含合并后的 manual 字段"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)
    from paper_splitter.models.project import Project
    from paper_splitter.models.project_block import ProjectBlock

    pid_paper, bid_q, bid_a = str(ULID()), str(ULID()), str(ULID())
    proj_id = str(ULID())
    parsed = [{"num": 1, "content_text": "B"}]
    with session_scope(engine) as s:
        s.add(Paper(id=pid_paper, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=bid_q, paper_id=pid_paper, region="question",
                    type="structured", order_in_region=1, original_number=1))
        s.add(Block(id=bid_a, paper_id=pid_paper, region="answer",
                    type="structured", order_in_region=1,
                    answer_items=json.dumps(parsed)))
        s.add(Project(id=proj_id, name="t",
                      created_at=int(time.time()), updated_at=int(time.time())))
        s.add(ProjectBlock(id=str(ULID()), project_id=proj_id, block_id=bid_q,
                           slot="question", sort_order=100))
        now = int(time.time())
        s.add(PaperManualAnswer(paper_id=pid_paper, num=1, content_text="X",
                                created_at=now, updated_at=now))

    c = TestClient(create_app())
    r = c.get(f"/api/projects/{proj_id}/blocks")
    assert r.status_code == 200
    groups = r.json()["answer_groups"]
    assert len(groups) == 1
    items = groups[0]["answer_items"]
    assert items == [{"num": 1, "content_text": "X", "manual": True}]
