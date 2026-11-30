import asyncio
import logging
from pathlib import Path

from ulid import ULID

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_pipeline_logs_stage_timings(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(
            id=pid,
            filename="sample.docx",
            file_path=str(FIX / "sample.docx"),
            file_type="docx",
            status="queued",
        ))

    from paper_splitter.parsers.pipeline import parse_and_store

    with caplog.at_level(logging.INFO, logger="paper_splitter.pipeline.timing"):
        asyncio.run(parse_and_store(engine, pid, FIX / "sample.docx"))

    msg = "\n".join(r.message for r in caplog.records)
    for key in (
        "structure_parse_ms",
        "store_blocks_ms",
        "structure_ready_ms",
        "first_preview_ms",
        "first_usable_blocks_ms",
        "all_media_ready_ms",
        "media_convert_errors",
    ):
        assert key in msg, f"missing timing key: {key}"


def test_pipeline_logs_structure_ready_ms(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    pid = str(ULID())
    with session_scope(engine) as s:
        s.add(Paper(
            id=pid,
            filename="sample.docx",
            file_path=str(FIX / "sample.docx"),
            file_type="docx",
            status="queued",
        ))

    from paper_splitter.parsers.pipeline import parse_and_store
    with caplog.at_level(logging.INFO, logger="paper_splitter.pipeline.timing"):
        asyncio.run(parse_and_store(engine, pid, FIX / "sample.docx"))

    msg = "\n".join(r.message for r in caplog.records)
    assert "structure_ready_ms" in msg
