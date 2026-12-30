import asyncio
import json
import logging
import shutil
import time
from pathlib import Path
from typing import Callable
from ulid import ULID
from paper_splitter.db import session_scope
from paper_splitter.models.paper import Paper
from paper_splitter.models.block import Block
from paper_splitter.parsers.sniffer import sniff
from paper_splitter.parsers.word import parse_word
from paper_splitter.parsers.pdf_text import parse_pdf_text
from paper_splitter.parsers.pdf_scan import parse_pdf_scan
from paper_splitter.parsers.scoring import score_block, verdict
from paper_splitter.services.progress import bus
from paper_splitter.services.paths import UnsafePathError, paper_dir_path
from paper_splitter.services.formula_preview import (
    ensure_previews_for_paper,
    ensure_previews_for_wmfs,
)
from paper_splitter.services.block_image_display import build_image_display_meta
from paper_splitter.services.media_status import (
    compute_media_status,
    first_usable_displayable,
)


_timing_log = logging.getLogger("paper_splitter.pipeline.timing")


async def parse_and_store(
    engine,
    paper_id: str,
    src: Path,
    should_cancel: Callable[[], bool] | None = None,
) -> None:
    """串联 sniffer → 解析器 → 打分 → 分阶段入库/预览；发布 progress/SSE 事件。

    设计要点：
    - 同步 IO / 解析 / 入库 / 公式预览全部通过 asyncio.to_thread 跑，不阻塞 event loop
    - 每个阶段严格先写 DB 状态（_set_stage）再 _publish SSE 事件，保证客户端收到事件
      立即回查 API 时读到的永远是已落盘的新状态
    - 关键阶段边界检查取消标记或 Paper 是否已删，防止删卷后继续写出孤儿目录
    """
    t_pipeline = time.perf_counter()
    t_structure = t_pipeline
    media_convert_errors = 0
    structure_parse_ms = 0
    store_blocks_ms = 0
    structure_ready_ms = 0
    first_preview_ms = 0
    first_usable_blocks_ms = 0
    all_media_ready_ms = 0

    if await _check_aborted(engine, paper_id, should_cancel):
        _cleanup_paper_dir(paper_id)
        return

    await _set_stage(engine, paper_id, "extracting", 5)
    await _publish(paper_id, "progress", stage="extracting", progress=5)
    try:
        ftype = await asyncio.to_thread(sniff, src)
    except Exception as e:
        await _fail(engine, paper_id, f"sniff_failed:{e}")
        return

    if await _check_aborted(engine, paper_id, should_cancel):
        _cleanup_paper_dir(paper_id)
        return

    out_dir = paper_dir_path(paper_id) / "blocks"
    out_dir.mkdir(parents=True, exist_ok=True)

    await _set_stage(engine, paper_id, "splitting", 30)
    await _publish(paper_id, "progress", stage="splitting", progress=30)
    try:
        if ftype == "docx":
            parsed = await asyncio.to_thread(parse_word, src, out_dir=out_dir)
        elif ftype == "pdf_text":
            parsed = await asyncio.to_thread(parse_pdf_text, src)
        else:
            parsed = await asyncio.to_thread(parse_pdf_scan, src, out_dir)
    except Exception as e:
        if await _check_aborted(engine, paper_id, should_cancel):
            _cleanup_paper_dir(paper_id)
            return
        await _fail(engine, paper_id, str(e))
        return

    if await _check_aborted(engine, paper_id, should_cancel):
        _cleanup_paper_dir(paper_id)
        return

    # 打分 + 裁决：低置信度降级为 image
    for pb in parsed:
        s = score_block(pb)
        v = verdict(s)
        pb.confidence = s
        if v == "image":
            pb.type = "image"
            pb.fallback_reason = pb.fallback_reason or f"low_confidence_{s:.2f}"

    structure_parse_ms = _elapsed_ms(t_structure)

    await _set_stage(engine, paper_id, "scoring", 70)
    await _publish(paper_id, "progress", stage="scoring", progress=70)

    t_store = time.perf_counter()
    stored, struct_displayable = await asyncio.to_thread(
        _store_blocks_sync,
        engine,
        paper_id,
        ftype,
        parsed,
        should_cancel,
    )
    if not stored:
        _cleanup_paper_dir(paper_id)
        await _publish(paper_id, "failed", stage="store", error="paper_missing")
        return
    store_blocks_ms = _elapsed_ms(t_store)

    structure_ready_ms = _elapsed_ms(t_pipeline)
    await _publish(
        paper_id,
        "structure_ready",
        stage="structure_ready",
        progress=78,
        displayable=struct_displayable,
    )

    if await _check_aborted(engine, paper_id, should_cancel):
        _cleanup_paper_dir(paper_id)
        return

    formulas_dir = paper_dir_path(paper_id) / "formulas"
    first_wmfs = _collect_first_batch_wmfs(parsed, limit=8)
    first_batch_failed = False
    t_first_preview = time.perf_counter()
    if first_wmfs:
        try:
            await asyncio.to_thread(
                ensure_previews_for_wmfs,
                formulas_dir,
                first_wmfs,
            )
        except Exception as e:
            first_batch_failed = True
            media_convert_errors += 1
            await _publish(
                paper_id,
                "progress",
                stage="preview_first",
                progress=78,
                warning=f"first_batch_failed:{e}",
            )
    first_preview_ms = _elapsed_ms(t_first_preview)

    if await _check_aborted(engine, paper_id, should_cancel):
        _cleanup_paper_dir(paper_id)
        return

    await asyncio.to_thread(
        _recompute_media_status,
        engine,
        paper_id,
        limit=8,
        batch_failed=first_batch_failed,
        failed_error="first_batch_soffice_failed" if first_batch_failed else None,
    )
    first_usable_blocks_ms = _elapsed_ms(t_pipeline)

    displayable, has_failed = await asyncio.to_thread(
        _displayable_and_failed, engine, paper_id, limit=8,
    )
    if displayable:
        new_status = "partial_ready" if has_failed else "preview_ready"
        warning = "media_failure" if has_failed else None
        await _set_stage(engine, paper_id, new_status, 88)
        ready_block_ids = await asyncio.to_thread(_first_n_question_block_ids, engine, paper_id, 8)
        await _publish(
            paper_id,
            "preview_ready",
            stage=new_status,
            progress=88,
            warning=warning,
            ready_block_ids=ready_block_ids,
        )

    if await _check_aborted(engine, paper_id, should_cancel):
        _cleanup_paper_dir(paper_id)
        return

    finalize_errors, all_media_ready_ms = await _finalize_rest_media_and_complete(
        engine,
        paper_id,
        block_count=len(parsed),
        t_pipeline=t_pipeline,
        should_cancel=should_cancel,
    )
    if finalize_errors is None:
        return
    media_convert_errors += finalize_errors

    _timing_log.info(
        "paper_id=%s structure_parse_ms=%d store_blocks_ms=%d structure_ready_ms=%d "
        "first_preview_ms=%d first_usable_blocks_ms=%d all_media_ready_ms=%d "
        "media_convert_errors=%d",
        paper_id,
        structure_parse_ms,
        store_blocks_ms,
        structure_ready_ms,
        first_preview_ms,
        first_usable_blocks_ms,
        all_media_ready_ms,
        media_convert_errors,
    )


def _count_blocks(engine, paper_id: str) -> int:
    with session_scope(engine) as ses:
        return ses.query(Block).filter_by(paper_id=paper_id).count()


async def _finalize_rest_media_and_complete(
    engine,
    paper_id: str,
    *,
    block_count: int,
    t_pipeline: float,
    should_cancel: Callable[[], bool] | None = None,
) -> tuple[int | None, int]:
    """共享的媒体预览补全、状态最终结算与 done 落盘/广播逻辑。

    返回 (media_convert_errors, all_media_ready_ms)；若中途取消/删卷则返回 (None, 0)。
    """
    formulas_dir = paper_dir_path(paper_id) / "formulas"
    media_convert_errors = 0
    rest_batch_failed = False
    try:
        await asyncio.to_thread(ensure_previews_for_paper, formulas_dir)
    except Exception as e:
        rest_batch_failed = True
        media_convert_errors += 1
        await _publish(
            paper_id,
            "progress",
            stage="media_rest",
            progress=95,
            warning=f"rest_failed:{e}",
        )

    if await _check_aborted(engine, paper_id, should_cancel):
        _cleanup_paper_dir(paper_id)
        return None, 0

    await asyncio.to_thread(
        _recompute_media_status,
        engine,
        paper_id,
        limit=None,
        batch_failed=rest_batch_failed,
        mark_remaining_partial_failed=True,
        failed_error=(
            "rest_batch_soffice_failed"
            if rest_batch_failed
            else "media_preview_missing_after_convert"
        ),
    )

    if await _check_aborted(engine, paper_id, should_cancel):
        _cleanup_paper_dir(paper_id)
        return None, 0

    all_media_ready_ms = _elapsed_ms(t_pipeline)
    await _set_stage(engine, paper_id, "media_ready", 98)
    await _publish(paper_id, "media_ready", stage="media_ready", progress=98)

    await _set_stage(engine, paper_id, "done", 100)
    await _publish(paper_id, "done", block_count=block_count)
    return media_convert_errors, all_media_ready_ms


async def resume_media_and_finalize(
    engine,
    paper_id: str,
    should_cancel: Callable[[], bool] | None = None,
) -> None:
    """对已入库结构态（structure_ready/preview_ready/partial_ready/media_ready）的试卷
    仅补跑媒体预览与最终状态结算，绝不删除或重建既有 Block 及 ProjectBlock 引用。
    """
    if await _check_aborted(engine, paper_id, should_cancel):
        _cleanup_paper_dir(paper_id)
        return
    block_count = await asyncio.to_thread(_count_blocks, engine, paper_id)
    await _finalize_rest_media_and_complete(
        engine,
        paper_id,
        block_count=block_count,
        t_pipeline=time.perf_counter(),
        should_cancel=should_cancel,
    )


def _cleanup_paper_dir(paper_id: str) -> None:
    try:
        d = paper_dir_path(paper_id)
    except UnsafePathError:
        return
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


def _paper_exists(engine, paper_id: str) -> bool:
    with session_scope(engine) as ses:
        return ses.get(Paper, paper_id) is not None


async def _check_aborted(
    engine,
    paper_id: str,
    should_cancel: Callable[[], bool] | None,
) -> bool:
    if should_cancel is not None and should_cancel():
        return True
    return not await asyncio.to_thread(_paper_exists, engine, paper_id)


def _store_blocks_sync(
    engine,
    paper_id: str,
    ftype: str,
    parsed: list,
    should_cancel: Callable[[], bool] | None = None,
) -> tuple[bool, bool]:
    """在工作线程内完成整卷入库事务（含 Pillow 读图元数据与媒体状态计算）。"""
    if should_cancel is not None and should_cancel():
        return False, False
    with session_scope(engine) as ses:
        p = ses.get(Paper, paper_id)
        if p is None:
            return False, False
        p.file_type = ftype
        created: list[Block] = []
        for pb in parsed:
            formulas_json = json.dumps(getattr(pb, 'formulas', []) or [], ensure_ascii=False) \
                if getattr(pb, 'formulas', None) else None
            tables_json = json.dumps(getattr(pb, 'tables', []) or [], ensure_ascii=False) \
                if getattr(pb, 'tables', None) else None
            answer_items_json = json.dumps(getattr(pb, 'answer_items', []) or [], ensure_ascii=False) \
                if getattr(pb, 'answer_items', None) else None
            image_meta = build_image_display_meta(
                pb.image_path, getattr(pb, 'image_meta', []) or [],
            )
            image_meta_json = json.dumps(image_meta, ensure_ascii=False) if image_meta else None
            media = compute_media_status(
                image_path=pb.image_path,
                formulas=getattr(pb, 'formulas', []) or [],
            )
            blk = Block(
                id=str(ULID()),
                paper_id=paper_id,
                region=pb.region,
                type=pb.type,
                original_number=pb.original_number,
                order_in_region=pb.order_in_region,
                content_json=pb.content_text,
                image_path=pb.image_path,
                image_meta=image_meta_json,
                confidence=pb.confidence,
                fallback_reason=pb.fallback_reason,
                formulas=formulas_json,
                tables=tables_json,
                answer_items=answer_items_json,
                media_status=media.media_status,
                missing_media_count=media.missing_media_count,
                media_error=media.media_error,
            )
            ses.add(blk)
            created.append(blk)
        ses.flush()  # 先把 blocks 落盘，避免 paired_block_id 双向 FK 在同一次 INSERT 中互相引用
        pair_question_answers(created)
        p.status = "structure_ready"
        p.progress = 78
        p.stage_message = "structure_ready"
        struct_displayable = first_usable_displayable(created, limit=8)
    return True, struct_displayable


def _elapsed_ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def _collect_first_batch_wmfs(parsed_blocks: list, limit: int = 8) -> list[Path]:
    candidates = [
        b for b in parsed_blocks
        if b.region == "question" and b.type != "section_header"
    ]
    out: list[Path] = []
    for b in candidates[:limit]:
        for formula in getattr(b, "formulas", None) or []:
            if not isinstance(formula, dict) or formula.get("kind") != "ole":
                continue
            for media in formula.get("media", []) or []:
                if not isinstance(media, dict):
                    continue
                path = media.get("path")
                if (
                    media.get("role") == "image"
                    and path
                    and str(path).lower().endswith(".wmf")
                ):
                    out.append(Path(path))
    return out


def _recompute_media_status(
    engine,
    paper_id: str,
    *,
    limit: int | None,
    batch_failed: bool = False,
    mark_remaining_partial_failed: bool = False,
    failed_error: str | None = None,
) -> None:
    with session_scope(engine) as ses:
        all_blocks = ses.query(Block).filter_by(paper_id=paper_id).order_by(
            Block.region, Block.order_in_region,
        ).all()
        if limit is None:
            targets = all_blocks
        else:
            qs = [
                b for b in all_blocks
                if b.region == "question" and b.type != "section_header"
            ]
            targets = qs[:limit]
        for block in targets:
            formulas = json.loads(block.formulas) if block.formulas else []
            media = compute_media_status(image_path=block.image_path, formulas=formulas)

            if block.media_status == "failed" and media.media_status != "ready":
                continue

            if (batch_failed or mark_remaining_partial_failed) and media.media_status == "partial":
                block.media_status = "failed"
                block.missing_media_count = media.missing_media_count
                block.media_error = failed_error
                continue

            block.media_status = media.media_status
            block.missing_media_count = media.missing_media_count
            block.media_error = None if media.media_status == "ready" else media.media_error


def _first_n_question_block_ids(engine, paper_id: str, limit: int) -> list[str]:
    with session_scope(engine) as ses:
        rows = ses.query(Block).filter_by(paper_id=paper_id).order_by(
            Block.region, Block.order_in_region,
        ).all()
        qs = [b for b in rows if b.region == "question" and b.type != "section_header"]
        return [b.id for b in qs[:limit]]


def _displayable_and_failed(engine, paper_id: str, *, limit: int) -> tuple[bool, bool]:
    with session_scope(engine) as ses:
        blocks = ses.query(Block).filter_by(paper_id=paper_id).order_by(
            Block.region, Block.order_in_region,
        ).all()
        qs = [
            b for b in blocks
            if b.region == "question" and b.type != "section_header"
        ]
        first = qs[:limit]
        has_failed = any(b.media_status == "failed" for b in first)
        if not has_failed:
            displayable = first_usable_displayable(blocks, limit=limit)
        else:
            displayable = bool(first) and all(_block_displayable_allow_failed(b) for b in first)
        return displayable, has_failed


def _block_displayable_allow_failed(block: Block) -> bool:
    original_status = block.media_status
    try:
        block.media_status = "partial" if original_status == "failed" else original_status
        return first_usable_displayable([block], limit=1)
    finally:
        block.media_status = original_status


def _pairable_answer(b: Block) -> bool:
    """判定 answer 块能否与单题 question 配对。

    - answer_items 为 None：解答题长文本答案 → 配对。
    - answer_items 只覆盖自己单题（所有 num == 自己的 original_number）：
      选择/填空题「逐题独立解析」→ 配对（拖动时与题目绑定）。
    - answer_items 覆盖多题（成组答案，一个块盖多题）：不配对，
      多题共享的答案不能黏给某一单题。
    """
    if b.original_number is None:
        return False
    if b.answer_items is None:
        return True
    try:
        items = json.loads(b.answer_items)
    except (TypeError, ValueError):
        return False
    if not isinstance(items, list):
        return False
    nums = {it.get("num") for it in items if isinstance(it, dict)}
    return nums <= {b.original_number}


def pair_question_answers(blocks: list[Block]) -> None:
    """按 original_number 给题目与答案双向写 paired_block_id。

    覆盖：解答题长文本答案、选择/填空题逐题独立解析（见 _pairable_answer）。
    成组答案块（一个块盖多题）由 answer_groups 渲染，不走配对路径。
    重复题号取首个。
    """
    qs: dict[int, Block] = {}
    ans: dict[int, Block] = {}
    for b in blocks:
        if b.original_number is None:
            continue
        if b.region == "question":
            qs.setdefault(b.original_number, b)
        elif b.region == "answer" and _pairable_answer(b):
            ans.setdefault(b.original_number, b)
    for num, q in qs.items():
        a = ans.get(num)
        if a is None:
            continue
        q.paired_block_id = a.id
        a.paired_block_id = q.id


async def _publish(pid: str, event: str, **kw) -> None:
    await bus.publish(pid, {"event": event, **kw})


async def _set_stage(engine, paper_id: str, stage: str, progress: int) -> None:
    """把当前 stage 写进 DB 的 Paper.status / progress / stage_message，
    供 SSE late subscribers 在连上时立即取到正确进度（papers.py SSE handler 会读）。
    用 asyncio.to_thread 把同步 SQLAlchemy 写丢线程池，不阻塞 event loop。
    """
    def _do():
        with session_scope(engine) as ses:
            p = ses.get(Paper, paper_id)
            if p is not None:
                p.status = stage
                p.progress = progress
                p.stage_message = stage
    await asyncio.to_thread(_do)


async def _fail(engine, pid: str, reason: str) -> None:
    def _do():
        with session_scope(engine) as s:
            p = s.get(Paper, pid)
            if p is not None:
                p.status = "failed"
                p.stage_message = "failed"
                p.error_message = reason

    await asyncio.to_thread(_do)
    await _publish(pid, "failed", stage="failed", error=reason)
