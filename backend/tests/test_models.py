import pytest
from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from sqlalchemy import select
import ulid

@pytest.fixture
def db(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path/'test.db'}")
    Base.metadata.create_all(engine)
    return engine

def test_create_paper(db):
    pid = str(ulid.ULID())
    with session_scope(db) as s:
        s.add(Paper(id=pid, filename="x.pdf", file_path="x.pdf",
                    file_type="pdf_text", status="queued"))
    with session_scope(db) as s:
        p = s.execute(select(Paper).where(Paper.id == pid)).scalar_one()
        assert p.filename == "x.pdf"

def test_create_block_cascade(db):
    pid = str(ulid.ULID())
    bid = str(ulid.ULID())
    with session_scope(db) as s:
        s.add(Paper(id=pid, filename="x.pdf", file_path="x.pdf",
                    file_type="pdf_text", status="done"))
        s.add(Block(id=bid, paper_id=pid, region="question",
                    type="structured", order_in_region=1))
    with session_scope(db) as s:
        p = s.get(Paper, pid)
        s.delete(p)
    with session_scope(db) as s:
        assert s.get(Block, bid) is None
