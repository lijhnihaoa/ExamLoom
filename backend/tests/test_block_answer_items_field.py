import json
from ulid import ULID
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.services.paths import data_home


def test_block_answer_items_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{data_home()/'paper_splitter.db'}")
    Base.metadata.create_all(engine)

    pid, bid = str(ULID()), str(ULID())
    items = [{"num": 1, "content_text": "A"}, {"num": 2, "content_text": "C"}]

    with session_scope(engine) as s:
        s.add(Paper(id=pid, filename="x.docx", file_path="x",
                    file_type="docx", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="answer", type="structured",
                    order_in_region=1, answer_items=json.dumps(items)))

    with session_scope(engine) as s:
        b = s.get(Block, bid)
        assert json.loads(b.answer_items) == items
