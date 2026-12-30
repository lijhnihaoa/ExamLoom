import pytest
from pathlib import Path
from docx import Document

from paper_splitter.db import Base, make_engine, session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.models.project import Project
from paper_splitter.models.project_block import ProjectBlock


def _setup_engine(tmp_path: Path):
    """用 SQLite 文件引擎，跑全套 metadata.create_all"""
    # 触发 model 注册
    from paper_splitter.models import paper, block, project, project_block  # noqa: F401
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    return engine


def _seed_paper_with_old_blocks(engine, paper_id: str, original_docx: Path,
                                old_blocks: list[dict]) -> None:
    """把 paper + 旧版 blocks 写进 DB。original_docx 已经存好。"""
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="test.docx", file_path=str(original_docx),
                    file_type="docx", status="done"))
        for ob in old_blocks:
            s.add(Block(**{**ob, 'paper_id': paper_id}))


def _make_docx_with_superscript(path: Path) -> None:
    """生成含 m² 的最小 docx。
    三个分节标题把 q_order 推到 3，使"参考答案"能触发答案区切换。
    """
    d = Document()
    d.add_paragraph("一、选择题")
    d.add_paragraph("二、填空题")
    d.add_paragraph("三、解答题")
    p = d.add_paragraph()
    p.add_run("21. 面积为 100 m")
    sup = p.add_run("2")
    sup.font.superscript = True
    p.add_run("，求半径。")
    d.add_paragraph("参考答案")
    p2 = d.add_paragraph()
    p2.add_run("21. 答：S = 100 m")
    sup2 = p2.add_run("2")
    sup2.font.superscript = True
    p2.add_run("。")
    d.save(path)


def test_reparse_preserves_block_id(tmp_path, monkeypatch):
    """重解析按 (region, original_number, order_in_region) 匹配旧 block，复用 id。

    Parser 产出:
      question region: 3 section_headers (order=1,2,3) + Q21 (num=21, order=4)
      answer  region: A21 (num=21, order=1)
    Seed 2 旧块对应 Q21/A21 的精确 3-key 位置 → 匹配后 updated=2，
    3 个 section_header 无旧块对应 → inserted=3，deleted=0。
    """
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    paper_id = "01TESTPAPERVERTALIGN0001"
    pdir = tmp_path / "papers" / paper_id
    pdir.mkdir(parents=True)
    docx_path = pdir / "original.docx"
    _make_docx_with_superscript(docx_path)

    engine = _setup_engine(tmp_path)
    _seed_paper_with_old_blocks(engine, paper_id, docx_path, old_blocks=[
        # 旧解析损坏数据：m² 变成 m2
        # Q21 在 question 区是第 4 个 block（前 3 个是 section_header）
        {"id": "OLD_Q21", "region": "question", "type": "structured",
         "original_number": 21, "order_in_region": 4,
         "content_json": "21. 面积为 100 m2，求半径。",
         "confidence": 1.0},
        # A21 在 answer 区是第 1 个 block
        {"id": "OLD_A21", "region": "answer", "type": "structured",
         "original_number": 21, "order_in_region": 1,
         "content_json": "21. 答：S = 100 m2。",
         "confidence": 1.0},
    ])

    from paper_splitter.services.reparse import reparse_paper
    stats = reparse_paper(engine, paper_id)

    # 2 旧块被 3-key 精确匹配 → updated
    assert stats['updated'] == 2
    # 3 个 section_header 无旧块 → inserted
    assert stats['inserted'] == 3
    assert stats['deleted'] == 0

    with session_scope(engine) as s:
        q = s.query(Block).filter_by(id="OLD_Q21").one()
        assert "m²" in (q.content_json or "")
        assert "m2" not in (q.content_json or "")
        a = s.query(Block).filter_by(id="OLD_A21").one()
        assert "m²" in (a.content_json or "")


def test_reparse_deletes_orphan_old_block(tmp_path, monkeypatch):
    """旧 block 未被新解析 3-key 匹配到 → 删除。

    Seed 3 旧块：Q21 (order=4) 和 A21 (order=1) 匹配新解析；
    Q99 (order=99) 无匹配 → deleted=1。
    3 个 section_header 无旧块 → inserted=3，updated=2。
    """
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    paper_id = "01TESTPAPERVERTALIGN0002"
    pdir = tmp_path / "papers" / paper_id
    pdir.mkdir(parents=True)
    docx_path = pdir / "original.docx"
    _make_docx_with_superscript(docx_path)
    engine = _setup_engine(tmp_path)
    _seed_paper_with_old_blocks(engine, paper_id, docx_path, old_blocks=[
        # 与新解析精确 3-key 匹配的两个
        {"id": "Q21_KEEP", "region": "question", "type": "structured",
         "original_number": 21, "order_in_region": 4,
         "content_json": "old", "confidence": 1.0},
        {"id": "A21_KEEP", "region": "answer", "type": "structured",
         "original_number": 21, "order_in_region": 1,
         "content_json": "old", "confidence": 1.0},
        # 孤儿：新解析不产生 num=99 order=99 的 block
        {"id": "Q99_ORPHAN", "region": "question", "type": "structured",
         "original_number": 99, "order_in_region": 99,
         "content_json": "old orphan", "confidence": 1.0},
    ])

    from paper_splitter.services.reparse import reparse_paper
    stats = reparse_paper(engine, paper_id)

    assert stats['updated'] == 2
    assert stats['inserted'] == 3
    assert stats['deleted'] == 1
    with session_scope(engine) as s:
        assert s.query(Block).filter_by(id="Q99_ORPHAN").first() is None
        assert s.query(Block).filter_by(id="Q21_KEEP").first() is not None


def test_reparse_missing_original_raises(tmp_path, monkeypatch):
    """原文件不存在 → FileNotFoundError"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    paper_id = "01TESTPAPERVERTALIGN0003"
    (tmp_path / "papers" / paper_id).mkdir(parents=True)
    engine = _setup_engine(tmp_path)
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="test.docx",
                    file_path="/nonexistent", file_type="docx", status="done"))

    from paper_splitter.services.reparse import reparse_paper
    with pytest.raises(FileNotFoundError):
        reparse_paper(engine, paper_id)


def test_reparse_deletes_mutually_paired_orphans(tmp_path, monkeypatch):
    """两个旧 block 互相 paired_block_id 引用，都是 orphan 时也应能被一起删除（不触发 FK）"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    paper_id = "01TESTPAPERVERTALIGN0004"
    pdir = tmp_path / "papers" / paper_id
    pdir.mkdir(parents=True)
    docx_path = pdir / "original.docx"
    _make_docx_with_superscript(docx_path)
    engine = _setup_engine(tmp_path)

    # Seed 两个 orphan 互相 paired，不与新解析任何位置匹配
    # 先插入不带 paired_block_id，flush 后再 UPDATE 建立互引（避免插入时 FK 报错）
    with session_scope(engine) as s:
        s.add(Paper(id=paper_id, filename="test.docx", file_path=str(docx_path),
                    file_type="docx", status="done"))
        s.add(Block(id="ORPHAN_Q", paper_id=paper_id, region="question",
                    type="structured", original_number=99, order_in_region=99,
                    content_json="orphan q", confidence=1.0))
        s.add(Block(id="ORPHAN_A", paper_id=paper_id, region="answer",
                    type="structured", original_number=99, order_in_region=99,
                    content_json="orphan a", confidence=1.0))
        s.flush()
        s.query(Block).filter_by(id="ORPHAN_Q").update({"paired_block_id": "ORPHAN_A"})
        s.query(Block).filter_by(id="ORPHAN_A").update({"paired_block_id": "ORPHAN_Q"})

    from paper_splitter.services.reparse import reparse_paper
    stats = reparse_paper(engine, paper_id)
    assert stats['deleted'] == 2
    with session_scope(engine) as s:
        assert s.query(Block).filter_by(id="ORPHAN_Q").first() is None
        assert s.query(Block).filter_by(id="ORPHAN_A").first() is None


def test_reparse_recomputes_media_status_and_cleans_orphan_media(tmp_path, monkeypatch):
    """重解析后：media_status 从 pending/failed 重算为 ready，且旧无引用媒体文件被清理。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    paper_id = "01TESTREPARSEMEDIA0001"
    pdir = tmp_path / "papers" / paper_id
    blocks_dir = pdir / "blocks"
    formulas_dir = pdir / "formulas"
    preview_dir = formulas_dir / "preview"
    blocks_dir.mkdir(parents=True)
    preview_dir.mkdir(parents=True)
    docx_path = pdir / "original.docx"
    _make_docx_with_superscript(docx_path)

    stale_block_img = blocks_dir / "stale_block.png"
    stale_block_img.write_bytes(b"old-block-img")
    stale_wmf = formulas_dir / "stale_formula.wmf"
    stale_wmf.write_bytes(b"old-wmf")
    stale_preview = preview_dir / "stale_formula.png"
    stale_preview.write_bytes(b"old-preview")

    engine = _setup_engine(tmp_path)
    _seed_paper_with_old_blocks(engine, paper_id, docx_path, old_blocks=[
        {
            "id": "OLD_Q21_PENDING",
            "region": "question",
            "type": "structured",
            "original_number": 21,
            "order_in_region": 4,
            "content_json": "old",
            "image_path": str(stale_block_img),
            "confidence": 1.0,
            "media_status": "pending",
            "missing_media_count": 1,
            "media_error": "pending_before",
        },
        {
            "id": "OLD_A21_FAILED",
            "region": "answer",
            "type": "structured",
            "original_number": 21,
            "order_in_region": 1,
            "content_json": "old",
            "confidence": 1.0,
            "media_status": "failed",
            "missing_media_count": 2,
            "media_error": "old_failure",
        },
    ])

    from paper_splitter.services.reparse import reparse_paper
    reparse_paper(engine, paper_id)

    with session_scope(engine) as s:
        q = s.query(Block).filter_by(id="OLD_Q21_PENDING").one()
        a = s.query(Block).filter_by(id="OLD_A21_FAILED").one()
        assert q.media_status == "ready"
        assert q.missing_media_count == 0
        assert q.media_error is None
        assert a.media_status == "ready"
        assert a.missing_media_count == 0
        assert a.media_error is None

    assert not stale_block_img.exists()
    assert not stale_wmf.exists()
    assert not stale_preview.exists()
