"""粘贴新题 API：preview / confirm / delete preview。"""
import shutil
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends, Response
from pydantic import BaseModel
from sqlalchemy import select, func
from ulid import ULID

from paper_splitter.db import session_scope
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper
from paper_splitter.routers.papers import get_engine
from paper_splitter.services.paste_pipeline import process_paste, PasteInput
from paper_splitter.services.scratch_tmp import (
    tmp_dir_path, cleanup_tmp_dir,
)
from paper_splitter.services.paths import (
    UnsafePathError,
    data_home,
    paper_dir,
    safe_subpath,
)


router = APIRouter(prefix="/api/papers/scratchpad/paste")


@router.post("/preview")
async def preview(
    mode: str = Form(...),
    html: str | None = Form(None),
    text: str | None = Form(None),
    images: list[UploadFile] = File(default=[]),
    file: UploadFile | None = File(None),
):
    image_blobs = [await img.read() for img in images]
    docx_blob = await file.read() if file is not None else None

    result = process_paste(PasteInput(
        mode=mode, html=html, text=text,
        images=image_blobs, docx_file=docx_blob,
    ))
    return {
        "preview_id": result.preview_id,
        "blocks": [
            {"draft_index": i, **b} for i, b in enumerate(result.blocks)
        ],
        "multi_detected": result.multi_detected,
        "failed": result.failed,
        "failure_reason": result.failure_reason,
    }


class ConfirmBlock(BaseModel):
    draft_index: int
    type: str
    content_text: str
    keep_image_indices: list[int] = []
    force_unknown: bool = False


class ConfirmBody(BaseModel):
    preview_id: str
    drafts: list[dict]
    selected_blocks: list[ConfirmBlock]


def _resolve_draft_image(home_resolved: Path, tmp_resolved: Path, src_rel: object) -> Path:
    """校验草稿图片路径必须位于当前 preview 的 scratch_tmp/<preview_id>/ 目录内。"""
    if not isinstance(src_rel, str):
        raise HTTPException(400, "非法图片路径")
    try:
        src = safe_subpath(home_resolved, src_rel)
    except UnsafePathError:
        raise HTTPException(400, "非法图片路径")
    if src == tmp_resolved or not src.is_relative_to(tmp_resolved):
        raise HTTPException(400, "非法图片路径")
    raw_candidate = home_resolved / src_rel
    if raw_candidate.is_symlink():
        raise HTTPException(400, "非法图片路径")
    return src


@router.post("/confirm")
def confirm(body: ConfirmBody, engine=Depends(get_engine)):
    try:
        tmp_dir = tmp_dir_path(body.preview_id)
    except UnsafePathError:
        raise HTTPException(400, "非法路径或 preview_id")
    if not tmp_dir.exists():
        raise HTTPException(400, "preview_id 无效或已过期")

    home = data_home().resolve()
    tmp_resolved = tmp_dir.resolve()

    # 预校验所有待处理图片路径，防止半途越界导致部分文件被移动或写入脏数据
    resolved_plan: list[tuple[ConfirmBlock, list[Path]]] = []
    for cb in body.selected_blocks:
        if cb.draft_index < 0 or cb.draft_index >= len(body.drafts):
            continue
        draft = body.drafts[cb.draft_index]
        if not isinstance(draft, dict):
            raise HTTPException(400, "非法草稿结构")
        draft_images = draft.get("image_paths", []) or []
        if not isinstance(draft_images, list):
            raise HTTPException(400, "非法图片路径")
        for raw_img in draft_images:
            _resolve_draft_image(home, tmp_resolved, raw_img)
        kept_srcs: list[Path] = []
        for idx in cb.keep_image_indices:
            if idx < 0 or idx >= len(draft_images):
                continue
            kept_srcs.append(_resolve_draft_image(home, tmp_resolved, draft_images[idx]))
        resolved_plan.append((cb, kept_srcs))

    created_ids: list[str] = []

    with session_scope(engine) as s:
        if s.get(Paper, "scratchpad") is None:
            raise HTTPException(500, "散题集未初始化")

        max_order = s.execute(
            select(func.max(Block.order_in_region))
            .where(Block.paper_id == "scratchpad", Block.region == "pasted")
        ).scalar_one_or_none() or 0

        scratch_paper_dir = paper_dir("scratchpad")
        blocks_root = scratch_paper_dir / "blocks"
        blocks_root.mkdir(parents=True, exist_ok=True)

        for cb, kept_srcs in resolved_plan:
            block_id = str(ULID())
            block_d = blocks_root / block_id
            block_d.mkdir(parents=True, exist_ok=True)

            image_paths_kept: list[str] = []
            for src in kept_srcs:
                if not src.exists():
                    continue
                dst = block_d / Path(src.name).name
                shutil.move(str(src), str(dst))
                image_paths_kept.append(str(dst.relative_to(home)))

            block_type = "unknown" if cb.force_unknown else cb.type

            max_order += 1
            s.add(Block(
                id=block_id,
                paper_id="scratchpad",
                region="pasted",
                type=block_type,
                original_number=None,
                order_in_region=max_order,
                content_json=cb.content_text,
                image_path=";".join(image_paths_kept) if image_paths_kept else None,
                editable=0,
                media_status="ready",
                source="pasted",
            ))
            created_ids.append(block_id)

    try:
        cleanup_tmp_dir(body.preview_id)
    except UnsafePathError:
        raise HTTPException(400, "非法路径或 preview_id")
    return {"created_block_ids": created_ids}


@router.delete("/preview/{preview_id}", status_code=204)
def delete_preview(preview_id: str):
    try:
        cleanup_tmp_dir(preview_id)
    except UnsafePathError:
        raise HTTPException(400, "非法路径或 preview_id")
    return Response(status_code=204)
