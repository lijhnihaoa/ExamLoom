"""粘贴新题加工管线。

输入：剪贴板 HTML / text / 图片 / 或 docx 文件
输出：草稿 blocks（不落库），暂存图片落到 scratch_tmp/<preview_id>/

调用方：routers/paste.py 的 preview endpoint。
"""
import copy
import shutil
from dataclasses import dataclass
from pathlib import Path
from ulid import ULID

from paper_splitter.parsers.word import parse_word
from paper_splitter.services.paste_html_to_docx import html_to_docx, HtmlToDocxError
from paper_splitter.services.paste_text_split import (
    split_pasted_text,
    _infer_type,
    _strip_number_prefix,
)
from paper_splitter.services.scratch_tmp import create_tmp_dir
from paper_splitter.services.paths import data_home


@dataclass
class PasteInput:
    mode: str                      # 'paste' | 'docx_upload'
    html: str | None
    text: str | None
    images: list[bytes]
    docx_file: bytes | None


@dataclass
class PasteResult:
    preview_id: str
    blocks: list[dict]
    multi_detected: bool
    failed: bool
    failure_reason: str | None = None


_MIN_CONTENT_LEN = 5


def _clear_dir_contents(tmp_dir: Path) -> None:
    """清理暂存目录内的半成品子文件与子目录，但保留空目录本身以支持后续强行入库或取消。"""
    if not tmp_dir.is_dir():
        return
    for child in tmp_dir.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)


def process_paste(inp: PasteInput) -> PasteResult:
    preview_id = str(ULID())
    tmp_dir = create_tmp_dir(preview_id)

    try:
        if inp.mode == "docx_upload":
            drafts = _process_docx(inp.docx_file, tmp_dir)
        else:
            drafts = _process_paste_mode(inp, tmp_dir)
    except Exception as e:
        _clear_dir_contents(tmp_dir)
        return PasteResult(
            preview_id=preview_id, blocks=[], multi_detected=False,
            failed=True, failure_reason=f"加工失败: {e}",
        )

    if not drafts:
        _clear_dir_contents(tmp_dir)
        return PasteResult(
            preview_id=preview_id, blocks=[], multi_detected=False,
            failed=True, failure_reason="未识别到完整题目",
        )

    only = drafts[0] if len(drafts) == 1 else None
    if (
        only is not None
        and len(only.get("content_text", "")) < _MIN_CONTENT_LEN
        and not only.get("image_paths")
        and not only.get("formulas")
    ):
        _clear_dir_contents(tmp_dir)
        return PasteResult(
            preview_id=preview_id, blocks=[], multi_detected=False,
            failed=True, failure_reason="内容过短，无法识别为题目",
        )

    return PasteResult(
        preview_id=preview_id, blocks=drafts,
        multi_detected=len(drafts) > 1, failed=False,
    )


def _parse_tmp_docx(tmp_docx: Path, tmp_dir: Path) -> list:
    extracted_dir = tmp_dir / "extracted"
    extracted_dir.mkdir(parents=True, exist_ok=True)
    return parse_word(tmp_docx, out_dir=extracted_dir)


def _process_paste_mode(inp: PasteInput, tmp_dir: Path) -> list[dict]:
    has_html = bool(inp.html and inp.html.strip())
    has_text = bool(inp.text and inp.text.strip())

    # 仅图片
    if not has_html and not has_text and inp.images:
        return _image_only_drafts(inp.images, tmp_dir)

    # HTML 优先路径
    if has_html:
        try:
            tmp_docx = tmp_dir / "_paste.docx"
            html_to_docx(inp.html, inp.images, tmp_docx)
            parsed = _parse_tmp_docx(tmp_docx, tmp_dir)
            drafts = _parsed_to_drafts(parsed, tmp_dir)
            if drafts:
                return drafts
        except HtmlToDocxError:
            pass
        except Exception:
            pass

    # 纯文本兜底
    if has_text:
        return _text_drafts(inp.text or "", inp.images, tmp_dir)

    return []


def _process_docx(blob: bytes | None, tmp_dir: Path) -> list[dict]:
    if not blob:
        return []
    tmp_docx = tmp_dir / "_paste.docx"
    tmp_docx.write_bytes(blob)
    parsed = _parse_tmp_docx(tmp_docx, tmp_dir)
    return _parsed_to_drafts(parsed, tmp_dir)


def _rel_to_home(p: Path) -> str:
    """把 scratch_tmp/<preview_id>/... 路径转成相对 data_home() 的 str。

    返回的字符串形如 'scratch_tmp/<preview_id>/img_0.png'，
    前端拼 /media/<rel> 即可访问（main.py 把 scratch_tmp 挂到 /media/scratch_tmp）。
    """
    return str(p.resolve().relative_to(data_home().resolve()))


def _stage_file(src: Path, target_dir: Path, tmp_resolved: Path,
                *, force_copy: bool = False) -> Path:
    """确保文件位于当前 preview 的暂存目录内；已在目录内且不强制拷贝时直接复用。"""
    src_resolved = src.resolve()
    if not force_copy and src_resolved.is_relative_to(tmp_resolved):
        return src_resolved
    target_dir.mkdir(parents=True, exist_ok=True)
    dst = target_dir / src.name
    if dst.exists() and dst.resolve() != src_resolved:
        dst = target_dir / f"{ULID()}_{src.name}"
    if not dst.exists() or dst.resolve() != src_resolved:
        shutil.copy2(src, dst)
    return dst


def _normalize_formulas(formulas: list[dict], tmp_dir: Path,
                        tmp_resolved: Path) -> list[dict]:
    """把公式关联的预览图和媒体文件收敛到 tmp_dir 内并转成相对 data_home() 路径。"""
    stage_dir = tmp_dir / "formulas"
    out: list[dict] = []
    for raw_meta in formulas or []:
        if not isinstance(raw_meta, dict):
            continue
        meta = copy.deepcopy(raw_meta)

        pp = meta.get("preview_png_path")
        if pp:
            src = Path(str(pp))
            if src.exists():
                try:
                    dst = _stage_file(src, stage_dir, tmp_resolved)
                    meta["preview_png_path"] = _rel_to_home(dst)
                except (OSError, ValueError):
                    meta["preview_png_path"] = None
            else:
                meta["preview_png_path"] = None

        media_out: list[dict] = []
        for raw_m in meta.get("media") or []:
            if not isinstance(raw_m, dict):
                continue
            m = dict(raw_m)
            mp = m.get("path")
            if mp:
                src = Path(str(mp))
                if src.exists():
                    try:
                        dst = _stage_file(src, stage_dir, tmp_resolved)
                        m["path"] = _rel_to_home(dst)
                        # 同步复制 WMF 对应的预览 PNG，避免后续看图/导出丢失
                        preview_src = src.parent / "preview" / f"{src.stem}.png"
                        if preview_src.exists():
                            preview_dst = dst.parent / "preview" / f"{dst.stem}.png"
                            if preview_src.resolve() != preview_dst.resolve():
                                preview_dst.parent.mkdir(parents=True, exist_ok=True)
                                shutil.copy2(preview_src, preview_dst)
                    except (OSError, ValueError):
                        m.pop("path", None)
                else:
                    m.pop("path", None)
            media_out.append(m)
        if "media" in meta or media_out:
            meta["media"] = media_out

        out.append(meta)
    return out


def _image_only_drafts(images: list[bytes], tmp_dir: Path) -> list[dict]:
    paths: list[str] = []
    for i, blob in enumerate(images):
        p = tmp_dir / f"img_{i}.png"
        p.write_bytes(blob)
        paths.append(_rel_to_home(p))
    return [{
        "type": "unknown",
        "content_text": "",
        "image_paths": paths,
        "stripped_number": None,
        "formulas": [],
        "tables": [],
    }]


def _text_drafts(text: str, images: list[bytes], tmp_dir: Path) -> list[dict]:
    drafts = split_pasted_text(text)
    img_paths: list[str] = []
    for i, blob in enumerate(images):
        p = tmp_dir / f"img_{i}.png"
        p.write_bytes(blob)
        img_paths.append(_rel_to_home(p))
    out: list[dict] = []
    for idx, d in enumerate(drafts):
        out.append({
            "type": d["type"],
            "content_text": d["content_text"],
            "image_paths": img_paths if idx == 0 else [],
            "stripped_number": d["stripped_number"],
            "formulas": [],
            "tables": [],
        })
    return out


def _parsed_to_drafts(parsed_blocks: list, tmp_dir: Path) -> list[dict]:
    """parse_word 返回的 ParsedBlock 列表 → 草稿 dict。

    保留 region=='question' 的 block，拆解多图 (;分隔)，并收敛 formulas/tables 元数据。
    """
    tmp_resolved = tmp_dir.resolve()
    out: list[dict] = []
    for pb in parsed_blocks:
        if pb.region != "question":
            continue
        raw_text = pb.content_text or ""
        stripped_number = None
        text = raw_text
        if pb.original_number is not None and raw_text:
            body, num = _strip_number_prefix(raw_text)
            if num is not None:
                text = body.strip()
                stripped_number = num

        t = _infer_type(text) if text else "unknown"
        image_paths: list[str] = []
        if pb.image_path:
            for raw_img in pb.image_path.split(";"):
                raw_img = raw_img.strip()
                if not raw_img:
                    continue
                src = Path(raw_img)
                if not src.exists():
                    continue
                try:
                    dst = _stage_file(src, tmp_dir, tmp_resolved, force_copy=True)
                    image_paths.append(_rel_to_home(dst))
                except (OSError, ValueError):
                    continue

        formulas = _normalize_formulas(pb.formulas or [], tmp_dir, tmp_resolved)
        tables = copy.deepcopy(pb.tables or [])

        out.append({
            "type": t,
            "content_text": text,
            "image_paths": image_paths,
            "stripped_number": stripped_number,
            "formulas": formulas,
            "tables": tables,
        })
    return out

