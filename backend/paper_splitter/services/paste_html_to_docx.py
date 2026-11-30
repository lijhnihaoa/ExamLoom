"""把剪贴板 HTML 转成临时 docx，让现有 parsers/word.py 处理。

支持范围（spec 第 4.1 节）：
- 段落 <p>/<div> → docx paragraph
- 行内 <img> → docx inline image（图片字节按出现顺序对应 images 列表）
- MathML <math> / <m:*> → 段内 '[公式]' 占位
"""
import io
from pathlib import Path
from docx import Document
from docx.shared import Inches
from bs4 import BeautifulSoup, NavigableString, Tag


class HtmlToDocxError(Exception):
    pass


_FORMULA_PLACEHOLDER = "[公式]"


def html_to_docx(html: str, images: list[bytes], dest: Path) -> None:
    if not html or not html.strip():
        raise HtmlToDocxError("empty html")

    soup = BeautifulSoup(html, "html.parser")
    body = soup.body or soup
    paragraphs = body.find_all(["p", "div"]) or [body]

    doc = Document()
    image_iter = iter(images)
    wrote_any = False

    for p_tag in paragraphs:
        para = doc.add_paragraph()
        wrote_para = False
        for node in p_tag.descendants:
            if isinstance(node, NavigableString):
                txt = str(node)
                if txt.strip():
                    para.add_run(txt)
                    wrote_para = True
            elif isinstance(node, Tag) and node.name == "img":
                try:
                    blob = next(image_iter)
                except StopIteration:
                    continue
                run = para.add_run()
                run.add_picture(io.BytesIO(blob), width=Inches(2.5))
                wrote_para = True
            elif isinstance(node, Tag) and (
                node.name in ("math",) or node.prefix == "m"
            ):
                para.add_run(_FORMULA_PLACEHOLDER)
                wrote_para = True
        if wrote_para:
            wrote_any = True

    if not wrote_any:
        raise HtmlToDocxError("html produced no content")

    doc.save(str(dest))
