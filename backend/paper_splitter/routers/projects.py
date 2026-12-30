import json
import logging

from fastapi import APIRouter, HTTPException, Depends, Response
from fastapi.responses import Response as FastResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from ulid import ULID
from paper_splitter.db import session_scope
from paper_splitter.models.project import Project
from paper_splitter.models.paper import Paper
from paper_splitter.routers.papers import get_engine
from paper_splitter.services.snapshot_naming import paper_short_label, paper_source_parts
from paper_splitter.services.strip_number import (
    strip_leading_number,
    strip_line_leading_ws,
)
from paper_splitter.services.display_numbers import (
    DisplayNumberRow, compute_display_numbers,
)
from paper_splitter.services.big_question import (
    AnswerGroupForCheck, is_big_question,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/projects")


class ProjectCreate(BaseModel):
    name: str


class ProjectPatch(BaseModel):
    name: str | None = None
    drag_with_answer: int | None = None
    answer_display_mode: str | None = None
    paper_size: str | None = None
    margin_preset: str | None = None
    student_answer_lines: int | None = Field(default=None, ge=1, le=30)


def _to_dict(p: Project) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "drag_with_answer": p.drag_with_answer,
        "answer_display_mode": p.answer_display_mode,
        "paper_size": p.paper_size,
        "margin_preset": p.margin_preset,
        "student_answer_lines": p.student_answer_lines,
        "archived": bool(p.archived),
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


@router.post("", status_code=201)
def create(payload: ProjectCreate, engine=Depends(get_engine)):
    with session_scope(engine) as s:
        p = Project(id=str(ULID()), name=payload.name)
        s.add(p)
        s.flush()
        return _to_dict(p)


@router.get("")
def list_projects(archived: bool = False, engine=Depends(get_engine)):
    """默认只返回活跃组卷(project);?archived=true 返回已归档。两者均 created_at desc。"""
    flag = 1 if archived else 0
    with session_scope(engine) as s:
        rows = s.execute(
            select(Project).where(Project.archived == flag)
            .order_by(Project.created_at.desc())
        ).scalars().all()
        return [_to_dict(p) for p in rows]


@router.get("/{pid}")
def get_project(pid: str, engine=Depends(get_engine)):
    with session_scope(engine) as s:
        p = s.get(Project, pid)
        if not p:
            raise HTTPException(404)
        return _to_dict(p)


@router.patch("/{pid}")
def patch(pid: str, payload: ProjectPatch, engine=Depends(get_engine)):
    import time
    with session_scope(engine) as s:
        p = s.get(Project, pid)
        if not p:
            raise HTTPException(404)
        for k, v in payload.model_dump(exclude_unset=True).items():
            setattr(p, k, v)
        p.updated_at = int(time.time())
        return _to_dict(p)


class ArchiveBody(BaseModel):
    archived: bool


@router.patch("/{pid}/archive")
def set_archived(pid: str, body: ArchiveBody, engine=Depends(get_engine)):
    """归档/恢复组卷(project)。归档只从下拉收起,不删拼装关系,归档组卷仍可导出。"""
    import time
    with session_scope(engine) as s:
        p = s.get(Project, pid)
        if not p:
            raise HTTPException(404)
        p.archived = 1 if body.archived else 0
        p.updated_at = int(time.time())
        return _to_dict(p)


@router.delete("/{pid}", status_code=204)
def delete(pid: str, engine=Depends(get_engine)):
    with session_scope(engine) as s:
        p = s.get(Project, pid)
        if not p:
            raise HTTPException(404)
        s.delete(p)
    return Response(status_code=204)


# ── ProjectBlock endpoints (T4) ─────────────────────────────────────────────

from paper_splitter.models.block import Block
from paper_splitter.models.project_block import ProjectBlock


class AddBlockReq(BaseModel):
    block_id: str
    drag_with_answer: bool | None = None  # None 表示用项目默认值


class AddBlocksBatchReq(BaseModel):
    block_ids: list[str]
    drag_with_answer: bool | None = None  # None 表示用项目默认值


class OrderReq(BaseModel):
    order: list[str]   # ProjectBlock id 顺序


def _canvas_content_text(block: Block) -> str | None:
    """组卷区/导出渲染用的 content_text：
    先剥首行题号（与 header 重复），再剥每行行首空白。"""
    return strip_line_leading_ws(
        strip_leading_number(block.content_json, block.original_number)
    )


def _pb_to_dict(pb: ProjectBlock, block: Block | None = None) -> dict:
    from paper_splitter.routers.papers import _formulas_meta, _tables_meta, _answer_items, _image_meta
    out = {
        "id": pb.id, "project_id": pb.project_id, "block_id": pb.block_id,
        "slot": pb.slot, "sort_order": pb.sort_order,
    }
    if block is not None:
        out["block"] = {
            "id": block.id, "paper_id": block.paper_id,
            "region": block.region, "type": block.type,
            "original_number": block.original_number,
            "paired_block_id": block.paired_block_id,
            "content_text": _canvas_content_text(block),
            "image_path": block.image_path,
            "image_meta": _image_meta(block.image_meta),
            "formulas_meta": _formulas_meta(block.formulas),
            "tables_meta": _tables_meta(block.tables),
            "answer_items": _answer_items(block.answer_items),
        }
    return out


def _attach_paper_labels(items: list[dict], s) -> None:
    """给 items[i]['block']['paper_label'] 注入 paper 短标签。
    add_block / list_project_blocks 都用,确保拖入即显示而无需刷新。"""
    from paper_splitter.models.paper import Paper
    paper_ids = {it["block"]["paper_id"] for it in items
                 if it.get("block") and it["block"].get("paper_id")}
    if not paper_ids:
        return
    paper_rows = s.execute(select(Paper).where(Paper.id.in_(paper_ids))).scalars().all()
    label_map = {p.id: paper_short_label(p.filename) for p in paper_rows}
    parts_map = {p.id: paper_source_parts(p.filename) for p in paper_rows}
    for it in items:
        blk = it.get("block")
        if blk:
            blk["paper_label"] = label_map.get(blk["paper_id"], "")
            blk["paper_source_parts"] = parts_map.get(blk["paper_id"], [])


def _next_order(s, project_id: str) -> int:
    rows = s.execute(
        select(ProjectBlock.sort_order).where(ProjectBlock.project_id == project_id)
    ).scalars().all()
    return (max(rows) + 100) if rows else 100


def _insert_block_with_answer(
    s, pid: str, block: Block, with_answer: bool, order: int,
) -> list[tuple[ProjectBlock, Block]]:
    """把一个题块（含可选配对答案）插入项目画布,返回 (pb, block) 列表。
    add_block / add_blocks_batch 共用,确保单块与批量插入语义一致。"""
    inserted: list[tuple[ProjectBlock, Block]] = []

    # 主块。散题集 block 的 region="pasted"，进画布统一当题块 slot。
    main_slot = "question" if block.paper_id == "scratchpad" else block.region
    pb = ProjectBlock(
        id=str(ULID()), project_id=pid, block_id=block.id,
        slot=main_slot, sort_order=order,
    )
    s.add(pb)
    inserted.append((pb, block))

    # 配对答案:
    # - 有 paired_block_id (解答题 17-23) → 新建独立 answer pb
    # - 无 paired_block_id (选择/填空,答案在 answer_items 组里) → 不建 pb,
    #   渲染时从 /projects/{pid}/blocks 的 answer_groups 按题号查
    if with_answer and block.region == "question" and block.paired_block_id:
        ans = s.get(Block, block.paired_block_id)
        if ans is not None:
            pb_ans = ProjectBlock(
                id=str(ULID()), project_id=pid, block_id=ans.id,
                slot="answer", sort_order=order + 1,
            )
            s.add(pb_ans)
            inserted.append((pb_ans, ans))

    return inserted


@router.post("/{pid}/blocks", status_code=201)
def add_block(pid: str, req: AddBlockReq, engine=Depends(get_engine)):
    with session_scope(engine) as s:
        proj = s.get(Project, pid)
        if not proj:
            raise HTTPException(404, "project not found")
        block = s.get(Block, req.block_id)
        if not block:
            raise HTTPException(404, "block not found")
        if block.type == "section_header":
            raise HTTPException(400, "分节标题不能加入画布")

        with_answer = (req.drag_with_answer
                       if req.drag_with_answer is not None
                       else bool(proj.drag_with_answer))

        inserted = _insert_block_with_answer(
            s, pid, block, with_answer, _next_order(s, pid))

        s.flush()
        items = [_pb_to_dict(pb, blk) for pb, blk in inserted]
        _attach_paper_labels(items, s)
        return items


@router.post("/{pid}/blocks/batch", status_code=201)
def add_blocks_batch(pid: str, req: AddBlocksBatchReq, engine=Depends(get_engine)):
    """批量把多个题块一次性加入项目画布（题库多选 → 加入当前项目）。
    block_ids 顺序即画布追加顺序；section_header 跳过；任一 id 不存在则整体 404。"""
    if not req.block_ids:
        raise HTTPException(400, "block_ids is empty")
    with session_scope(engine) as s:
        proj = s.get(Project, pid)
        if not proj:
            raise HTTPException(404, "project not found")

        with_answer = (req.drag_with_answer
                       if req.drag_with_answer is not None
                       else bool(proj.drag_with_answer))

        base = _next_order(s, pid)
        all_inserted: list[tuple[ProjectBlock, Block]] = []
        for i, bid in enumerate(req.block_ids):
            block = s.get(Block, bid)
            if block is None:
                raise HTTPException(404, f"block not found: {bid}")
            # 分节标题不是题,不该进画布(前端多选已排除,此处兜底)
            if block.type == "section_header":
                continue
            all_inserted.extend(
                _insert_block_with_answer(s, pid, block, with_answer, base + i * 100))

        s.flush()
        items = [_pb_to_dict(pb, blk) for pb, blk in all_inserted]
        _attach_paper_labels(items, s)
        return items


@router.get("/{pid}/blocks")
def list_project_blocks(pid: str, engine=Depends(get_engine)):
    from paper_splitter.routers.papers import _answer_items, _formulas_meta
    with session_scope(engine) as s:
        rows = s.execute(
            select(ProjectBlock).where(ProjectBlock.project_id == pid)
            .order_by(ProjectBlock.sort_order)
        ).scalars().all()
        items: list[dict] = []
        paper_ids: set[str] = set()
        for pb in rows:
            block = s.get(Block, pb.block_id)
            if block is None:
                continue
            items.append(_pb_to_dict(pb, block))
            paper_ids.add(block.paper_id)

        _attach_paper_labels(items, s)

        if paper_ids:
            ag_rows = s.execute(
                select(Block).where(
                    Block.paper_id.in_(paper_ids),
                    Block.answer_items.is_not(None),
                ).order_by(Block.paper_id, Block.order_in_region)
            ).scalars().all()
        else:
            ag_rows = []
        # formulas_meta 给前端组卷区 answer-line 渲染 ⟦F{n}⟧ 占位符用
        # (item.content_text 里的占位符索引指向 answer block 自己的 formulas)
        answer_groups = [
            {"block_id": b.id, "paper_id": b.paper_id,
             "answer_items": _answer_items(b.answer_items),
             "formulas_meta": _formulas_meta(b.formulas)}
            for b in ag_rows
        ]
        answer_groups = _merge_manual_answers(s, paper_ids, answer_groups)
        return {"items": items, "answer_groups": answer_groups}


@router.patch("/{pid}/blocks/order")
def reorder(pid: str, req: OrderReq, engine=Depends(get_engine)):
    with session_scope(engine) as s:
        rows = s.execute(
            select(ProjectBlock).where(ProjectBlock.project_id == pid)
        ).scalars().all()
        index = {pb.id: pb for pb in rows}
        for i, pb_id in enumerate(req.order):
            if pb_id in index:
                index[pb_id].sort_order = (i + 1) * 100
    return {"ok": True}


@router.delete("/{pid}/blocks/{pb_id}", status_code=204)
def delete_pb(pid: str, pb_id: str, engine=Depends(get_engine)):
    with session_scope(engine) as s:
        pb = s.get(ProjectBlock, pb_id)
        if not pb or pb.project_id != pid:
            raise HTTPException(404)
        s.delete(pb)
    return Response(status_code=204)


def _merge_manual_answers(
    session,
    paper_ids: list[str] | set[str],
    parsed_groups: list[dict],
) -> list[dict]:
    """合并解析答案 + 手动答案。

    输入 `parsed_groups` shape:
        [{"block_id": str, "paper_id": str, "answer_items": [...], "formulas_meta": [...]}, ...]
        （exporter 路径可能多带 formulas 字段,该字段会被原样保留）

    返回同 shape 的新列表,但 answer_items 内每项加 `manual: bool` 字段:
      - 手动覆盖了的 num: content_text 取手动,manual=True
      - 没被覆盖的 num: manual=False
      - 仅手动有的 num: 追加进去,manual=True
    注意:answer_items 中 num=None 的项原样透传,不附加 manual 字段。

    对于没有任何 answer Block 但有手动答案的 paper,
    造一个虚拟 group: block_id="__manual__:{paper_id}"。
    """
    from paper_splitter.models.paper_manual_answer import PaperManualAnswer
    if not paper_ids:
        return list(parsed_groups)

    rows = session.execute(
        select(PaperManualAnswer).where(PaperManualAnswer.paper_id.in_(paper_ids))
    ).scalars().all()
    by_paper: dict[str, dict[int, str]] = {}
    for r in rows:
        by_paper.setdefault(r.paper_id, {})[r.num] = r.content_text

    out: list[dict] = []
    seen_papers_with_group: set[str] = set()
    first_group_idx_by_paper: dict[str, int] = {}
    existing_nums_by_paper: dict[str, set[int]] = {}

    # 第一阶段：在每个既有 group 内原地精准覆盖同题号手动答案，绝不把跨组题号塞进第一组
    for g in parsed_groups:
        pid = g["paper_id"]
        seen_papers_with_group.add(pid)
        first_group_idx_by_paper.setdefault(pid, len(out))
        manual_for_paper = by_paper.get(pid, {})
        existing_nums = existing_nums_by_paper.setdefault(pid, set())
        items: list[dict] = []
        for it in g["answer_items"]:
            num = it.get("num")
            if num is None:
                items.append(it)
                continue
            existing_nums.add(num)
            if num in manual_for_paper:
                items.append({**it,
                              "content_text": manual_for_paper[num],
                              "manual": True})
            else:
                items.append({**it, "manual": False})
        items.sort(key=lambda i: (i.get("num") if i.get("num") is not None else float("inf")))
        out.append({**g, "answer_items": items})

    # 第二阶段：仅将未出现在该卷任何 parsed_groups 的纯新增题号追加到首个 group
    for pid, first_idx in first_group_idx_by_paper.items():
        manual_for_paper = by_paper.get(pid)
        if not manual_for_paper:
            continue
        existing_nums = existing_nums_by_paper.get(pid, set())
        unmatched = [
            {"num": num, "content_text": text, "manual": True}
            for num, text in manual_for_paper.items()
            if num not in existing_nums
        ]
        if unmatched:
            merged_items = out[first_idx]["answer_items"] + unmatched
            merged_items.sort(
                key=lambda i: (i.get("num") if i.get("num") is not None else float("inf"))
            )
            out[first_idx]["answer_items"] = merged_items

    # 没有任何 answer Block 但有手动答案的 paper —— 造虚拟 group
    for pid in paper_ids:
        if pid in seen_papers_with_group:
            continue
        manual_for_paper = by_paper.get(pid)
        if not manual_for_paper:
            continue
        items = sorted(
            ({"num": num, "content_text": text, "manual": True}
             for num, text in manual_for_paper.items()),
            key=lambda i: i["num"],
        )
        out.append({
            "block_id": f"__manual__:{pid}",
            "paper_id": pid,
            "answer_items": items,
            "formulas_meta": [],
        })
    return out


def _num_label(block) -> str:
    """与前端 CanvasBlock.vue blockNumLabel 一致：
    有 original_number 用之；否则取 answer_items 的 num min-max；都没有返回 '—'。"""
    if block.original_number is not None:
        return str(block.original_number)
    raw = block.answer_items
    items = []
    if raw:
        try:
            items = json.loads(raw) or []
        except (TypeError, ValueError):
            items = []
    nums = [it["num"] for it in items
            if isinstance(it, dict) and isinstance(it.get("num"), int)]
    if not nums:
        return "—"
    mn, mx = min(nums), max(nums)
    return str(mn) if mn == mx else f"{mn}-{mx}"


def _formulas_full(raw: str | None) -> list[dict]:
    """保留完整字段的 formulas 反序列化(含 xml / media / mathml / kind / preview_png_path)。
    与 papers 路由的 _formulas_meta 不同——后者只取 {kind, mathml} 给前端展示;
    docx / PDF exporter 需要 xml + media,所以另给完整版。"""
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return items if isinstance(items, list) else []


@router.post("/{pid}/export")
def export(
    pid: str,
    format: str = "pdf",
    hide_answers: bool | None = None,
    engine=Depends(get_engine),
):
    if format not in ("pdf", "docx"):
        raise HTTPException(400, "format must be pdf or docx")
    with session_scope(engine) as s:
        proj = s.get(Project, pid)
        if not proj:
            raise HTTPException(404)
        pbs = s.execute(
            select(ProjectBlock).where(ProjectBlock.project_id == pid)
            .order_by(ProjectBlock.sort_order)
        ).scalars().all()

        # 用与前端 utils/displayNumbers.ts 一致的算法计算每行展示号:
        # question 按位置赋号; answer 按 paired_block_id 取对应 question 号
        # (同 paired 多次出现时按顺序对应); 孤儿 answer 走 fallback 计数。
        # 单纯按 block_id 做 Map key 会让"同一题块加 2 次"的两行重号。
        valid_pbs: list[ProjectBlock] = []
        blocks_by_pb_id: dict[str, "Block"] = {}
        dn_rows: list[DisplayNumberRow] = []
        for pb in pbs:
            block = s.get(Block, pb.block_id)
            if block is None:
                continue
            valid_pbs.append(pb)
            blocks_by_pb_id[pb.id] = block
            dn_rows.append(DisplayNumberRow(
                slot=pb.slot,
                block_id=pb.block_id,
                paired_block_id=block.paired_block_id,
            ))
        display_numbers = compute_display_numbers(dn_rows)

        # 先收集 paper_ids 和 answer_groups, 才能给每行算 is_big_question
        paper_ids: set[str] = {blocks_by_pb_id[pb.id].paper_id for pb in valid_pbs}

        from paper_splitter.exporters.modes import compute_effective_mode
        from paper_splitter.routers.papers import _answer_items
        if paper_ids:
            ag_rows = s.execute(
                select(Block).where(
                    Block.paper_id.in_(paper_ids),
                    Block.answer_items.is_not(None),
                ).order_by(Block.paper_id, Block.order_in_region)
            ).scalars().all()
        else:
            ag_rows = []
        # 注意:此处的 answer_groups 是 exporter-internal,与 list_project_blocks 返回给前端的
        # answer_groups (line ~222) shape 不同 —— 这里多带 formulas 字段供 docx/PDF 切公式
        # 占位符,前端那个不需要这层信息。两个 dict 同名但内容不同。
        answer_groups = [
            {
                "block_id": b.id,
                "paper_id": b.paper_id,
                "answer_items": _answer_items(b.answer_items),
                "formulas": _formulas_full(b.formulas),
            }
            for b in ag_rows
        ]
        answer_groups = _merge_manual_answers(s, paper_ids, answer_groups)
        # 虚拟 group(纯手动答案)由 _merge_manual_answers 合成时不带 formulas,
        # 补默认 [] 避免 exporter 崩。
        for g in answer_groups:
            g.setdefault("formulas", [])
        ag_for_check = [
            AnswerGroupForCheck(
                paper_id=g["paper_id"],
                answer_item_nums=[i["num"] for i in g["answer_items"]
                                  if i.get("num") is not None],
            )
            for g in answer_groups
        ]

        rows = []
        for pb, disp in zip(valid_pbs, display_numbers):
            block = blocks_by_pb_id[pb.id]
            paper = s.get(Paper, block.paper_id)
            num_label = _num_label(block)
            rows.append({
                "id": pb.id, "slot": pb.slot, "sort_order": pb.sort_order,
                "display_number": disp,
                "is_big_question": is_big_question(
                    slot=pb.slot,
                    block_type=block.type,
                    paper_id=block.paper_id,
                    original_number=block.original_number,
                    answer_groups=ag_for_check,
                    content_text=block.content_json,
                    paired_block_id=block.paired_block_id,
                ),
                "block": {
                    "id": block.id,
                    "type": block.type,
                    "content_text": _canvas_content_text(block),
                    "image_path": block.image_path,
                    "image_meta": block.image_meta,
                    "paper_id": block.paper_id,
                    "paper_filename": paper.filename if paper else "",
                    "paper_label": paper_short_label(paper.filename) if paper else "",
                    "original_number": block.original_number,
                    "paired_block_id": block.paired_block_id,
                    "num_label": num_label,
                    # 导出来源标签:与组卷区完全一致的逗号分段+题号(散题集/无来源为空)。
                    "source_label": (
                        ",".join(paper_source_parts(paper.filename) + [num_label])
                        if paper and block.paper_id != "scratchpad" else ""
                    ),
                    "formulas": block.formulas,   # JSON string；exporter 自行 loads
                    "tables": block.tables,       # 同上
                },
            })
        proj_dict = _to_dict(proj)
        effective_mode = compute_effective_mode(
            proj_dict["answer_display_mode"], hide_answers
        )

    if format == "pdf":
        # 优先 LibreOffice 高保真（OMML 矢量公式，排版同「Word 另存为 PDF」）；
        # soffice 不可用 / 转换失败时回退 WeasyPrint（公式为位图，但无需 LibreOffice）。
        from paper_splitter.exporters.docx import render_docx
        from paper_splitter.services.docx_to_pdf import docx_to_pdf, DocxToPdfError
        try:
            docx_body = render_docx(proj_dict, rows,
                                    effective_mode=effective_mode,
                                    answer_groups=answer_groups,
                                    prefer_omml=True)
            body = docx_to_pdf(docx_body)
        except DocxToPdfError as e:
            log.warning("高保真 PDF 不可用，回退 WeasyPrint：%s", e)
            from paper_splitter.exporters.pdf import render_pdf  # 延迟导入避免系统库问题
            try:
                body = render_pdf(proj_dict, rows,
                                  effective_mode=effective_mode,
                                  answer_groups=answer_groups)
            except OSError as e2:
                raise HTTPException(
                    503,
                    f"PDF 导出不可用：LibreOffice 缺失（{e}），"
                    f"WeasyPrint 也缺系统库 libpango/libcairo（{e2}）。"
                    f"请装其一，或先用 Word 格式导出。",
                )
        media = "application/pdf"
        ext = "pdf"
    else:
        from paper_splitter.exporters.docx import render_docx
        body = render_docx(proj_dict, rows,
                           effective_mode=effective_mode,
                           answer_groups=answer_groups)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ext = "docx"

    from urllib.parse import quote
    encoded_name = quote(f"{proj.name}.{ext}", safe="")
    disposition = f"attachment; filename*=UTF-8''{encoded_name}"
    return FastResponse(
        content=body,
        media_type=media,
        headers={"Content-Disposition": disposition},
    )
