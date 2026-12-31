"""粘贴新题 API：preview / confirm / delete preview。"""
import asyncio
import copy
import json
import os
import re
import shutil
import threading
from contextlib import contextmanager
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends, Response
from pydantic import BaseModel
from sqlalchemy import select, func
from ulid import ULID

from paper_splitter import config as app_config
from paper_splitter.db import session_scope
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper
from paper_splitter.routers.papers import get_engine
from paper_splitter.services.block_image_display import build_image_display_meta
from paper_splitter.services.media_status import compute_media_status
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

_PLACEHOLDER_RE = re.compile(r"⟦([FT])(\d+)⟧")
_confirm_locks_guard = threading.Lock()
_confirm_locks: dict[str, tuple[threading.Lock, int]] = {}


@contextmanager
def _preview_confirm_lock(key: str):
    """按 preview 暂存目录粒度串行化 confirm，并自动回收空闲锁条目。"""
    with _confirm_locks_guard:
        lock, refs = _confirm_locks.get(key, (threading.Lock(), 0))
        _confirm_locks[key] = (lock, refs + 1)
    lock.acquire()
    try:
        yield
    finally:
        lock.release()
        with _confirm_locks_guard:
            cur_lock, cur_refs = _confirm_locks[key]
            if cur_refs <= 1:
                _confirm_locks.pop(key, None)
            else:
                _confirm_locks[key] = (cur_lock, cur_refs - 1)


_UPLOAD_CHUNK = 1 << 20


async def _read_upload_limited(
    upload: UploadFile,
    max_bytes: int,
    label: str,
) -> bytes:
    """分块读取上传内容，超过 max_bytes 立即中止并返回 HTTP 413。"""
    buf = bytearray()
    while True:
        chunk = await upload.read(_UPLOAD_CHUNK)
        if not chunk:
            break
        if len(buf) + len(chunk) > max_bytes:
            raise HTTPException(413, f"{label}超过大小上限")
        buf.extend(chunk)
    return bytes(buf)


@router.post("/preview")
async def preview(
    mode: str = Form(...),
    html: str | None = Form(None),
    text: str | None = Form(None),
    images: list[UploadFile] = File(default=[]),
    file: UploadFile | None = File(None),
):
    max_file_mb = app_config.load_config().parser.max_file_mb
    max_bytes = max_file_mb * 1024 * 1024

    image_blobs: list[bytes] = []
    img_total = 0
    for img in images:
        remaining = max_bytes - img_total
        blob = await _read_upload_limited(img, remaining, f"图片总量（上限 {max_file_mb} MB）")
        img_total += len(blob)
        image_blobs.append(blob)

    docx_blob = (
        await _read_upload_limited(file, max_bytes, f"上传文件（上限 {max_file_mb} MB）")
        if file is not None
        else None
    )

    result = await asyncio.to_thread(
        process_paste,
        PasteInput(
            mode=mode, html=html, text=text,
            images=image_blobs, docx_file=docx_blob,
        ),
    )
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


_KNOWN_FORMULA_KINDS = {
    "omml": "omml",
    "inline_img": "inline_img",
    "ole": "ole",
    "drawing": "drawing",
}
_KNOWN_MEDIA_ROLES = {
    "image": "image",
    "ole_bin": "ole_bin",
}


def _with_sep(directory: Path) -> str:
    raw = os.path.realpath(os.fspath(directory))
    return raw if raw.endswith(os.sep) else raw + os.sep


def _resolve_draft_image(home_resolved: Path, tmp_resolved: Path, src_rel: object) -> Path:
    """校验草稿媒体路径必须位于当前 preview 的 scratch_tmp/<preview_id>/ 目录内。"""
    if not isinstance(src_rel, str):
        raise HTTPException(400, "非法图片路径")
    try:
        src = safe_subpath(home_resolved, src_rel, allow_symlinks=False)
    except UnsafePathError:
        raise HTTPException(400, "非法图片路径")
    tmp_prefix = _with_sep(tmp_resolved)
    if not os.fspath(src).startswith(tmp_prefix):
        raise HTTPException(400, "非法图片路径")
    return src


def _sanitize_orphan_placeholders(text: str, formula_count: int, table_count: int) -> str:
    """将超出有效 formulas/tables 范围的孤立占位符降级为可读标记，避免裸字面量入库。"""
    def _replace(match: re.Match[str]) -> str:
        kind, idx_str = match.group(1), match.group(2)
        idx = int(idx_str)
        if kind == "F":
            return match.group(0) if 1 <= idx <= formula_count else "[公式]"
        return match.group(0) if 1 <= idx <= table_count else "[表格]"

    return _PLACEHOLDER_RE.sub(_replace, text or "")


def _copy_unique(src: Path, target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    dst = safe_subpath(target_dir, src.name)
    if dst.exists():
        dst = safe_subpath(target_dir, f"{ULID()}_{src.name}")
    shutil.copy2(os.fspath(src), os.fspath(dst))
    return dst


def _remap_claimed(src: Path, tmp_resolved: Path, claimed_dir: Path) -> Path:
    rel_part = os.path.relpath(os.fspath(src), os.fspath(tmp_resolved))
    return safe_subpath(claimed_dir, rel_part, allow_symlinks=False)


def _validate_draft_formulas(home: Path, tmp_resolved: Path, raw_formulas: object) -> list[dict]:
    if raw_formulas is None:
        return []
    if not isinstance(raw_formulas, list):
        raise HTTPException(400, "非法公式元数据")
    validated: list[dict] = []
    for raw_meta in raw_formulas:
        if not isinstance(raw_meta, dict):
            raise HTTPException(400, "非法公式元数据")
        meta = copy.deepcopy(raw_meta)
        pp = meta.get("preview_png_path")
        if pp is not None and pp != "":
            meta["_resolved_preview"] = _resolve_draft_image(home, tmp_resolved, pp)
        raw_media = meta.get("media")
        if raw_media is not None:
            if not isinstance(raw_media, list):
                raise HTTPException(400, "非法公式媒体路径")
            resolved_media: list[dict] = []
            for m in raw_media:
                if not isinstance(m, dict):
                    raise HTTPException(400, "非法公式媒体路径")
                m_copy = dict(m)
                mp = m_copy.get("path")
                if mp is not None and mp != "":
                    m_copy["_resolved_path"] = _resolve_draft_image(home, tmp_resolved, mp)
                resolved_media.append(m_copy)
            meta["media"] = resolved_media
        validated.append(meta)
    return validated


def _validate_draft_tables(raw_tables: object) -> list[dict]:
    if raw_tables is None:
        return []
    if not isinstance(raw_tables, list) or not all(isinstance(t, dict) for t in raw_tables):
        raise HTTPException(400, "非法表格元数据")
    return copy.deepcopy(raw_tables)


def _migrate_formulas(
    formulas: list[dict],
    tmp_resolved: Path,
    claimed_dir: Path,
    formulas_dir: Path,
    home: Path,
) -> tuple[list[dict], list[dict]]:
    migrated: list[dict] = []
    media_descriptors: list[dict] = []
    claimed_prefix = _with_sep(claimed_dir)

    for raw_meta in formulas:
        meta = copy.deepcopy(raw_meta)
        clean_kind = _KNOWN_FORMULA_KINDS.get(str(meta.get("kind") or ""), "other")
        resolved_preview: Path | None = meta.pop("_resolved_preview", None)
        server_preview_rel: str | None = None
        if resolved_preview is not None:
            claimed_preview = _remap_claimed(resolved_preview, tmp_resolved, claimed_dir)
            if claimed_preview.exists():
                dst = _copy_unique(claimed_preview, formulas_dir)
                server_preview_rel = str(dst.relative_to(home))
        meta["preview_png_path"] = server_preview_rel

        clean_media_for_status: list[dict] = []
        if "media" in meta and isinstance(meta["media"], list):
            new_media: list[dict] = []
            for m in meta["media"]:
                m_copy = dict(m)
                resolved_mp: Path | None = m_copy.pop("_resolved_path", None)
                server_mp_rel: str | None = None
                if resolved_mp is not None:
                    claimed_mp = _remap_claimed(resolved_mp, tmp_resolved, claimed_dir)
                    if claimed_mp.exists():
                        dst = _copy_unique(claimed_mp, formulas_dir)
                        server_mp_rel = str(dst.relative_to(home))
                        m_copy["path"] = server_mp_rel
                        # 同步迁移 WMF 同级 preview/{stem}.png
                        try:
                            preview_src = safe_subpath(
                                claimed_mp.parent,
                                f"preview/{claimed_mp.stem}.png",
                                allow_symlinks=False,
                            )
                        except UnsafePathError:
                            preview_src = None
                        if (
                            preview_src is not None
                            and os.fspath(preview_src).startswith(claimed_prefix)
                            and preview_src.exists()
                        ):
                            preview_dst = safe_subpath(dst.parent, f"preview/{dst.stem}.png")
                            preview_dst.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(os.fspath(preview_src), os.fspath(preview_dst))
                    else:
                        m_copy.pop("path", None)
                else:
                    m_copy.pop("path", None)
                new_media.append(m_copy)
                clean_role = _KNOWN_MEDIA_ROLES.get(str(m_copy.get("role") or ""), "other")
                if server_mp_rel is not None:
                    clean_media_for_status.append({
                        "role": clean_role,
                        "path": server_mp_rel,
                    })
            meta["media"] = new_media
        migrated.append(meta)
        media_descriptors.append({
            "kind": clean_kind,
            "preview_png_path": server_preview_rel,
            "media": clean_media_for_status,
        })
    return migrated, media_descriptors


@router.post("/confirm")
def confirm(body: ConfirmBody, engine=Depends(get_engine)):
    try:
        tmp_dir = tmp_dir_path(body.preview_id)
    except UnsafePathError:
        raise HTTPException(400, "非法路径或 preview_id")

    home = Path(os.path.realpath(os.fspath(data_home())))
    scratch_prefix = _with_sep(tmp_dir.parent)
    if not os.fspath(tmp_dir).startswith(scratch_prefix):
        raise HTTPException(400, "非法路径或 preview_id")
    tmp_resolved = tmp_dir

    with _preview_confirm_lock(os.fspath(tmp_resolved)):
        if not tmp_dir.exists():
            raise HTTPException(400, "preview_id 无效或已过期")

        # 预校验所有待处理图片、公式媒体与表格结构，防止半途越界导致脏数据
        resolved_plan: list[tuple[ConfirmBlock, list[Path], list[dict], list[dict]]] = []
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
            formulas_plan = _validate_draft_formulas(home, tmp_resolved, draft.get("formulas"))
            tables_plan = _validate_draft_tables(draft.get("tables"))
            resolved_plan.append((cb, kept_srcs, formulas_plan, tables_plan))

        # 原子抢占暂存目录（使用纯服务端生成目录名，不拼入用户输入 preview_id）
        claimed_dir = safe_subpath(tmp_dir.parent, f".confirming.{ULID()}")
        try:
            tmp_dir.rename(claimed_dir)
        except FileNotFoundError:
            raise HTTPException(400, "preview_id 无效或已过期")

        created_ids: list[str] = []
        created_dirs: list[Path] = []
        try:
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

                for cb, kept_srcs, formulas_plan, tables_plan in resolved_plan:
                    block_id = str(ULID())
                    block_d = blocks_root / block_id
                    block_d.mkdir(parents=True, exist_ok=True)
                    created_dirs.append(block_d)

                    image_paths_kept: list[str] = []
                    for src in kept_srcs:
                        claimed_src = _remap_claimed(src, tmp_resolved, claimed_dir)
                        if not claimed_src.exists():
                            continue
                        dst = _copy_unique(claimed_src, block_d)
                        image_paths_kept.append(str(dst.relative_to(home)))

                    migrated_formulas, media_descriptors = _migrate_formulas(
                        formulas_plan, tmp_resolved, claimed_dir, block_d / "formulas", home
                    )
                    image_path_joined = ";".join(image_paths_kept) if image_paths_kept else None
                    image_meta_list = build_image_display_meta(image_path_joined)
                    ms = compute_media_status(
                        image_path=image_path_joined,
                        formulas=media_descriptors,
                    )
                    sanitized_text = _sanitize_orphan_placeholders(
                        cb.content_text, len(migrated_formulas), len(tables_plan)
                    )
                    block_type = "unknown" if cb.force_unknown else cb.type

                    max_order += 1
                    s.add(Block(
                        id=block_id,
                        paper_id="scratchpad",
                        region="pasted",
                        type=block_type,
                        original_number=None,
                        order_in_region=max_order,
                        content_json=sanitized_text,
                        image_path=image_path_joined,
                        image_meta=json.dumps(image_meta_list) if image_meta_list else None,
                        formulas=json.dumps(migrated_formulas) if migrated_formulas else None,
                        tables=json.dumps(tables_plan) if tables_plan else None,
                        editable=0,
                        media_status=ms.media_status,
                        missing_media_count=ms.missing_media_count,
                        source="pasted",
                    ))
                    created_ids.append(block_id)
        except Exception:
            for d in created_dirs:
                shutil.rmtree(d, ignore_errors=True)
            if claimed_dir.exists() and not tmp_dir.exists():
                try:
                    claimed_dir.rename(tmp_dir)
                except OSError:
                    pass
            raise

        shutil.rmtree(claimed_dir, ignore_errors=True)
        return {"created_block_ids": created_ids}


@router.delete("/preview/{preview_id}", status_code=204)
def delete_preview(preview_id: str):
    try:
        cleanup_tmp_dir(preview_id)
    except UnsafePathError:
        raise HTTPException(400, "非法路径或 preview_id")
    return Response(status_code=204)

