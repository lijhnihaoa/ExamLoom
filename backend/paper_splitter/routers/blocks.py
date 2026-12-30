import json
import shutil
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from paper_splitter.db import session_scope
from paper_splitter.models.block import Block
from paper_splitter.routers.papers import get_engine
from paper_splitter.services.paths import (
    UnsafePathError,
    paper_dir,
    resolve_media_path,
    safe_subpath,
    validate_safe_id,
)

router = APIRouter(prefix="/api/blocks")


def _safe_media_path(raw: object) -> Path | None:
    if not raw or not isinstance(raw, (str, Path)):
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return resolve_media_path(text)
    except UnsafePathError:
        return None


def _split_image_paths(raw: str | None) -> list[Path | None]:
    """把 block.image_path (;分隔) 解析为 Path 列表，保留索引位置；非法路径置 None。"""
    if not raw:
        return []
    return [_safe_media_path(p) for p in raw.split(";") if p.strip()]


@router.get("/{bid}/image")
def get_block_image(bid: str, engine=Depends(get_engine)):
    """向后兼容:返回 image_path 的第 1 张。多图场景用 /images/{idx}。"""
    with session_scope(engine) as s:
        b = s.get(Block, bid)
        if not b:
            raise HTTPException(404, "block not found")
        if not b.image_path:
            raise HTTPException(404, "no image for this block")
        raw = b.image_path
    paths = _split_image_paths(raw)
    if not paths:
        raise HTTPException(404, "no image for this block")
    path = paths[0]
    if path is None or not path.exists():
        raise HTTPException(404, "image file missing on disk")
    return FileResponse(path, media_type="image/png")


@router.get("/{bid}/formulas/{idx}/preview")
def get_formula_preview(bid: str, idx: int, engine=Depends(get_engine)):
    """按占位符序号返回公式预览 PNG。

    预览 PNG 由 LibreOffice 批量生成(parse 时预转,lazy fallback 兜底)。
    libwmf 对 MathType Symbol 字体渲染不完整,已废弃。
    """
    with session_scope(engine) as s:
        b = s.get(Block, bid)
        if not b or not b.formulas:
            raise HTTPException(404, "block 或 formulas 不存在")
        try:
            formulas = json.loads(b.formulas)
        except (TypeError, ValueError):
            raise HTTPException(500, "formulas 字段无法解析")

    if not (1 <= idx <= len(formulas)):
        raise HTTPException(404, f"formula index 越界: {idx}/{len(formulas)}")
    meta = formulas[idx - 1]

    # inline_img: PNG 已在解析时保存，直接返回
    if meta.get('kind') == 'inline_img':
        png_path = _safe_media_path(meta.get('preview_png_path'))
        if png_path is None or not png_path.exists():
            raise HTTPException(404, "inline image file not found")
        return FileResponse(png_path, media_type="image/png")

    wmf_path = next(
        (_safe_media_path(m.get("path")) for m in meta.get("media", []) if m.get("role") == "image"),
        None,
    )
    if wmf_path is None or not wmf_path.exists():
        raise HTTPException(404, "wmf 源文件不存在")

    png_path = wmf_path.parent / "preview" / f"{wmf_path.stem}.png"
    if not png_path.exists():
        raise HTTPException(404, "preview not ready")

    return FileResponse(png_path, media_type="image/png")


@router.delete("/{bid}", status_code=204)
def delete_block(bid: str, engine=Depends(get_engine)):
    """删除散题集里的题块。

    出于安全：只允许删 paper_id='scratchpad' 的 block；其他卷的题块是
    解析结果，不该单独删，要删整卷走 papers 路由。
    级联：project_blocks 表的 FK 已设 ondelete=CASCADE，画布上的引用会一同消失。
    """
    try:
        validate_safe_id(bid)
    except UnsafePathError:
        raise HTTPException(400, "非法 block_id")
    with session_scope(engine) as s:
        b = s.get(Block, bid)
        if not b:
            raise HTTPException(404, "block not found")
        if b.paper_id != "scratchpad":
            raise HTTPException(400, "只能删除散题集里的题块")
        block_files_dir = safe_subpath(paper_dir("scratchpad") / "blocks", bid)
        s.delete(b)
    if block_files_dir.exists():
        shutil.rmtree(block_files_dir, ignore_errors=True)
    return Response(status_code=204)


@router.get("/{bid}/images/{idx}")
def get_block_image_at(bid: str, idx: int, engine=Depends(get_engine)):
    """按 1-based 索引返回 block.image_path (;分隔) 里的第 idx 张图。"""
    with session_scope(engine) as s:
        b = s.get(Block, bid)
        if not b:
            raise HTTPException(404, "block not found")
        if not b.image_path:
            raise HTTPException(404, "no image for this block")
        raw = b.image_path
    paths = _split_image_paths(raw)
    if not (1 <= idx <= len(paths)):
        raise HTTPException(404, f"image index 越界: {idx}/{len(paths)}")
    path = paths[idx - 1]
    if path is None or not path.exists():
        raise HTTPException(404, "image file missing on disk")
    return FileResponse(path, media_type="image/png")
