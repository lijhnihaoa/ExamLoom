import json
import logging
from ulid import ULID

from paper_splitter.db import session_scope
from paper_splitter.models.block import Block
from paper_splitter.models.project_block import ProjectBlock
from paper_splitter.parsers.sniffer import sniff
from paper_splitter.parsers.word import parse_word
from paper_splitter.parsers.pdf_text import parse_pdf_text
from paper_splitter.parsers.pdf_scan import parse_pdf_scan
from paper_splitter.parsers.scoring import score_block, verdict
from paper_splitter.parsers.pipeline import pair_question_answers
from paper_splitter.services.paths import paper_dir
from paper_splitter.services.block_image_display import build_image_display_meta
from paper_splitter.services.formula_preview import ensure_previews_for_paper

log = logging.getLogger(__name__)


def reparse_paper(engine, paper_id: str) -> dict:
    """重解析单个 paper。

    - 从 `papers/{id}/original.{docx,pdf}` 读源文件，跑现有解析流水线
    - 旧 blocks 按 (region, original_number, order_in_region) 建索引
      （original_number=None 是合法的 tuple 键，section_header 也走统一路径）
    - 新 ParsedBlock 命中旧索引 → UPDATE 同 id；未命中 → INSERT 新 id
    - 旧表里未被新 block 命中的 → DELETE（若有 project_blocks 引用记 warning）
    - 全程单事务

    Returns: dict 含 updated / inserted / deleted / orphan_refs 统计
    Raises: FileNotFoundError 若 original.* 不存在
    """
    pdir = paper_dir(paper_id)
    src = None
    for name in ('original.docx', 'original.pdf'):
        candidate = pdir / name
        if candidate.exists():
            src = candidate
            break
    if src is None:
        raise FileNotFoundError(f'no original file in {pdir}')

    out_dir = pdir / 'blocks'
    out_dir.mkdir(parents=True, exist_ok=True)

    ftype = sniff(src)
    if ftype == 'docx':
        parsed = parse_word(src, out_dir=out_dir)
    elif ftype == 'pdf_text':
        parsed = parse_pdf_text(src)
    else:
        parsed = parse_pdf_scan(src, out_dir)

    for pb in parsed:
        s = score_block(pb)
        v = verdict(s)
        pb.confidence = s
        if v == 'image':
            pb.type = 'image'
            pb.fallback_reason = pb.fallback_reason or f'low_confidence_{s:.2f}'

    stats = {'updated': 0, 'inserted': 0, 'deleted': 0, 'orphan_refs': 0}
    with session_scope(engine) as ses:
        old_blocks = ses.query(Block).filter_by(paper_id=paper_id).all()
        # 3-key index: (region, original_number, order_in_region)
        # original_number=None is a valid tuple component — section_headers included
        old_index: dict[tuple[str, int | None, int], Block] = {
            (b.region, b.original_number, b.order_in_region): b for b in old_blocks
        }
        used_old_ids: set[str] = set()
        kept_records: list[Block] = []

        for pb in parsed:
            key = (pb.region, pb.original_number, pb.order_in_region)
            formulas_json = (json.dumps(getattr(pb, 'formulas', []) or [], ensure_ascii=False)
                             if getattr(pb, 'formulas', None) else None)
            tables_json = (json.dumps(getattr(pb, 'tables', []) or [], ensure_ascii=False)
                           if getattr(pb, 'tables', None) else None)
            answer_items_json = (json.dumps(getattr(pb, 'answer_items', []) or [], ensure_ascii=False)
                                 if getattr(pb, 'answer_items', None) else None)
            image_meta = build_image_display_meta(
                pb.image_path, getattr(pb, 'image_meta', []) or [],
            )
            image_meta_json = json.dumps(image_meta, ensure_ascii=False) if image_meta else None
            old = old_index.get(key)
            if old is not None:
                # UPDATE: 保留旧 id，更新内容
                old.type = pb.type
                old.content_json = pb.content_text
                old.image_path = pb.image_path
                old.image_meta = image_meta_json
                old.confidence = pb.confidence
                old.fallback_reason = pb.fallback_reason
                old.formulas = formulas_json
                old.tables = tables_json
                old.answer_items = answer_items_json
                old.paired_block_id = None  # 后面统一重建
                used_old_ids.add(old.id)
                kept_records.append(old)
                stats['updated'] += 1
            else:
                # INSERT: 新 key，分配新 id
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
                )
                ses.add(blk)
                kept_records.append(blk)
                stats['inserted'] += 1

        # Pass 1: null out paired_block_id on orphans (avoids self-ref FK violation
        # when both ends of a pair are being deleted together)
        orphans = [b for b in old_blocks if b.id not in used_old_ids]
        for b in orphans:
            if b.paired_block_id is not None:
                b.paired_block_id = None
        ses.flush()

        # Pass 2: delete orphans (count refs, log warning, delete)
        for b in orphans:
            refs = ses.query(ProjectBlock).filter_by(block_id=b.id).count()
            if refs > 0:
                log.warning('reparse: orphan block %s has %d project_block refs (will be deleted)',
                            b.id, refs)
                stats['orphan_refs'] += refs
            ses.delete(b)
            stats['deleted'] += 1

        ses.flush()
        pair_question_answers(kept_records)

    # 预热公式预览 PNG：与正常解析流水线（pipeline.py）对齐。reparse 重新生成了
    # WMF，但 PDF 导出（weasyprint 只认 PNG）依赖 preview/*.png；不预热则首次导出
    # 要现场转全部公式，重公式卷可达数分钟。预览失败不应阻断 reparse——导出仍会
    # 懒生成兜底，故只记 warning。
    try:
        n = ensure_previews_for_paper(pdir / 'formulas')
        stats['previews_built'] = n
    except Exception as e:
        log.warning('reparse: 公式预览预热失败 paper=%s: %s', paper_id, e)
        stats['previews_built'] = -1

    return stats
