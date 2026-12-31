"""把剪贴板 HTML 转成临时 docx，让现有 parsers/word.py 处理。

支持范围（spec 第 4.1 节）：
- 段落 <p>/<div> 等块级容器 → 按 DOM 树递归，避免嵌套容器重复提取文本
- 行内 <img> → docx inline image（图片字节按出现顺序对应 images 列表；耗尽或损坏时跳过）
- MathML <math> / <m:*> → 段内 '[公式]' 占位，不继续递归其子孙节点
"""
import io
import re
from pathlib import Path
from docx import Document
from docx.shared import Inches
from bs4 import BeautifulSoup, Comment, NavigableString, Tag


class HtmlToDocxError(Exception):
    pass


_FORMULA_PLACEHOLDER = "[公式]"
_BLOCK_TAGS = frozenset({
    "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "section", "article",
})
_SKIP_TAGS = frozenset({"script", "style", "head", "title", "noscript"})
_WS_RE = re.compile(r"\s+")


def _is_math_tag(tag: Tag) -> bool:
    name = (tag.name or "").lower()
    prefix = (tag.prefix or "").lower()
    return name == "math" or prefix == "m" or name.startswith("m:")


def html_to_docx(html: str, images: list[bytes], dest: Path) -> None:
    if not html or not html.strip():
        raise HtmlToDocxError("empty html")

    soup = BeautifulSoup(html, "html.parser")
    body = soup.body or soup

    doc = Document()
    image_iter = iter(images)
    wrote_any = False
    cur_para = None
    cur_para_has_content = False
    pending_space = False

    def ensure_para():
        nonlocal cur_para, cur_para_has_content
        if cur_para is None:
            cur_para = doc.add_paragraph()
            cur_para_has_content = False
        return cur_para

    def flush_para() -> None:
        nonlocal cur_para, cur_para_has_content, pending_space
        cur_para = None
        cur_para_has_content = False
        pending_space = False

    def write_text(raw: str) -> None:
        nonlocal wrote_any, cur_para_has_content, pending_space
        if not raw:
            return
        collapsed = _WS_RE.sub(" ", raw)
        if collapsed == " ":
            if cur_para_has_content:
                pending_space = True
            return
        lead_space = collapsed.startswith(" ")
        trail_space = collapsed.endswith(" ")
        core = collapsed.strip()
        if not core:
            return
        para = ensure_para()
        if cur_para_has_content and (pending_space or lead_space):
            para.add_run(" ")
        para.add_run(core)
        cur_para_has_content = True
        wrote_any = True
        pending_space = trail_space

    def write_formula() -> None:
        nonlocal wrote_any, cur_para_has_content, pending_space
        para = ensure_para()
        if cur_para_has_content and pending_space:
            para.add_run(" ")
        para.add_run(_FORMULA_PLACEHOLDER)
        cur_para_has_content = True
        wrote_any = True
        pending_space = False

    def write_image() -> None:
        nonlocal wrote_any, cur_para_has_content, pending_space
        try:
            blob = next(image_iter)
        except StopIteration:
            return
        para = ensure_para()
        try:
            run = para.add_run()
            run.add_picture(io.BytesIO(blob), width=Inches(2.5))
        except Exception:
            # 损坏或不支持的图片字节优雅跳过，不中断整段 HTML 解析
            return
        cur_para_has_content = True
        wrote_any = True
        pending_space = False

    def walk(node) -> None:
        nonlocal pending_space
        if isinstance(node, Comment):
            return
        if isinstance(node, NavigableString):
            write_text(str(node))
            return
        if not isinstance(node, Tag):
            return

        tag_name = (node.name or "").lower()
        if tag_name in _SKIP_TAGS:
            return
        if _is_math_tag(node):
            write_formula()
            return
        if tag_name == "img":
            write_image()
            return
        if tag_name == "br":
            if cur_para_has_content:
                ensure_para().add_run("\n")
                pending_space = False
            return
        if tag_name in _BLOCK_TAGS:
            flush_para()
            for child in node.children:
                walk(child)
            flush_para()
            return
        if tag_name in ("td", "th") and cur_para_has_content:
            pending_space = True
        for child in node.children:
            walk(child)

    for child in body.children:
        walk(child)

    if not wrote_any:
        raise HtmlToDocxError("html produced no content")

    doc.save(str(dest))

