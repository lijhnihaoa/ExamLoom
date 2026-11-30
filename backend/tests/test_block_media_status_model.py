from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper


def test_block_media_status_defaults_on_flush(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)

    with session_scope(engine) as s:
        s.add(Paper(
            id="p1",
            filename="a.docx",
            file_path="a.docx",
            file_type="docx",
            status="queued",
        ))
        s.add(Block(
            id="b1",
            paper_id="p1",
            region="question",
            type="structured",
            original_number=1,
            order_in_region=1,
            content_json="1. test",
        ))

    with session_scope(engine) as s:
        b = s.get(Block, "b1")
        assert b.media_status == "pending"
        assert b.missing_media_count == 0
        assert b.media_error is None
