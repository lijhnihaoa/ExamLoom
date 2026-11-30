"""粘贴新题加工管线。

输入：剪贴板 HTML / text / 图片 / 或 docx 文件
输出：草稿 blocks（不落库），暂存图片落到 scratch_tmp/<preview_id>/

调用方：routers/paste.py 的 preview endpoint。
"""
import shutil
from dataclasses import dataclass
from pathlib import Path
from ulid import ULID

from paper_splitter.parsers.word import parse_word
from paper_splitter.services.paste_html_to_docx import html_to_docx, HtmlToDocxError
from paper_splitter.services.paste_text_split import split_pasted_text, _infer_type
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


def process_paste(inp: PasteInput) -> PasteResult:
    preview_id = str(ULID())
    tmp_dir = create_tmp_dir(preview_id)

    try:
        if inp.mode == "docx_upload":
            drafts = _process_docx(inp.docx_file, tmp_dir)
        else:
            drafts = _process_paste_mode(inp, tmp_dir)
    except Exception as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return PasteResult(
            preview_id=preview_id, blocks=[], multi_detected=False,
            failed=True, failure_reason=f"加工失败: {e}",
        )

    if not drafts:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return PasteResult(
            preview_id=preview_id, blocks=[], multi_detected=False,
            failed=True, failure_reason="未识别到完整题目",
        )

    only = drafts[0] if len(drafts) == 1 else None
    if (
        only is not None
        and len(only.get("content_text", "")) < _MIN_CONTENT_LEN
        and not only.get("image_paths")
    ):
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return PasteResult(
            preview_id=preview_id, blocks=[], multi_detected=False,
            failed=True, failure_reason="内容过短，无法识别为题目",
        )

    return PasteResult(
        preview_id=preview_id, blocks=drafts,
        multi_detected=len(drafts) > 1, failed=False,
    )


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
            parsed = parse_word(tmp_docx)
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
    parsed = parse_word(tmp_docx)
    return _parsed_to_drafts(parsed, tmp_dir)


def _rel_to_home(p: Path) -> str:
    """把 scratch_tmp/<preview_id>/img_X.png 这种路径转成相对 data_home() 的 str。

    返回的字符串形如 'scratch_tmp/<preview_id>/img_0.png'，
    前端拼 /media/<rel> 即可访问（main.py 把 scratch_tmp 挂到 /media/scratch_tmp）。
    """
    return str(p.relative_to(data_home()))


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
        })
    return out


def _parsed_to_drafts(parsed_blocks: list, tmp_dir: Path) -> list[dict]:
    """parse_word 返回的 ParsedBlock 列表 → 草稿 dict。

    现阶段只保留 region=='question' 的 block；answer 不进散题集。
    parse_word 没传 out_dir 时 image_path=None，下游 image_paths 就是空。
    """
    out: list[dict] = []
    for pb in parsed_blocks:
        if pb.region != 'question':
            continue
        text = pb.content_text or ""
        t = _infer_type(text) if text else "unknown"
        image_paths: list[str] = []
        if pb.image_path:
            src = Path(pb.image_path)
            if src.exists():
                dst = tmp_dir / src.name
                try:
                    shutil.copy(src, dst)
                    image_paths.append(_rel_to_home(dst))
                except OSError:
                    pass

        out.append({
            "type": t,
            "content_text": text,
            "image_paths": image_paths,
            "stripped_number": None,
        })
    return out
