"""选择题选项段内嵌图（A. B. C. D. + 多张 0.5-1 inch 小图）的解析行为测试。

root cause:_extract_paragraph_images 与 _build_inline_img_meta 用
"wp:extent/cy > 0.5 inch"判定 inline vs block。丰台第 1 题选项 A/B/C 高
0.55-0.70 inch、D 高 0.48 inch → A/B/C 被错放到块图区放大显示，D 留在
选项行内。修复后:段落识别为选项段时,所有 wp:inline 图都按 inline 处理。
"""

import struct
import zlib
from pathlib import Path
from docx import Document
from docx.shared import Inches
from paper_splitter.parsers.word import parse_word


def _make_png(path: Path):
    sig = b"\x89PNG\r\n\x1a\n"

    def chunk(name: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(name + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", crc)

    ihdr_data = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat_raw = zlib.compress(b"\x00\xff\xff\xff")
    path.write_bytes(
        sig
        + chunk(b"IHDR", ihdr_data)
        + chunk(b"IDAT", idat_raw)
        + chunk(b"IEND", b"")
    )


def _make_mcq_docx(path: Path, img: Path, opt_width_in: float):
    """构造一份含选择题选项段的 docx：
    - 第 1 题题干段
    - 选项段：A. <img> B. <img> C. <img> D. <img>，4 张图同尺寸
    - 第 2 题选项段：纯文本，无图
    - 第 3 题题干段（无图）凑过答案区阈值
    - 答案区
    """
    d = Document()
    d.add_paragraph("1. 下列图形中，既是轴对称图形又是中心对称图形的是（    ）")
    # 选项段：单段含 A./B./C./D. + 4 张图
    p = d.add_paragraph()
    for letter in ("A.", "B.", "C.", "D."):
        p.add_run(letter + " ")
        p.add_run().add_picture(str(img), width=Inches(opt_width_in))
        p.add_run("    ")
    # 第 2 题（纯文本选项）
    d.add_paragraph("2. 下列说法正确的是（  ）")
    d.add_paragraph("A. xxx  B. yyy  C. zzz  D. www")
    # 第 3 题凑数
    d.add_paragraph("3. 一道凑数的解答题")
    # 答案区
    d.add_paragraph("参考答案")
    d.add_paragraph("1. B")
    d.add_paragraph("2. A")
    d.add_paragraph("3. 略")
    d.save(path)


def test_mcq_option_images_stay_inline_when_above_half_inch(tmp_path):
    """选项段内嵌图即使高度>0.5in，也应当作 inline 小图，不进 image_path 块图区。"""
    img = tmp_path / "fig.png"
    _make_png(img)
    docx = tmp_path / "paper.docx"
    # 0.6 inch >  0.5 inch 阈值 → 旧实现会错放到块图区
    _make_mcq_docx(docx, img, opt_width_in=0.6)

    out_dir = tmp_path / "blocks"
    out_dir.mkdir()
    blocks = parse_word(docx, out_dir=out_dir)

    q1 = next(b for b in blocks if b.region == "question" and b.original_number == 1)
    # 选项段的图应全部以 inline_img 公式形态出现在 content_text 中，不进 image_path
    assert not q1.image_path, (
        f"选项段图被错放块图区: image_path={q1.image_path!r}"
    )
    inline_imgs = [f for f in q1.formulas if f.get("kind") == "inline_img"]
    assert len(inline_imgs) == 4, (
        f"期望 4 张 inline_img,实际 {len(inline_imgs)},"
        f"formulas kinds={[f.get('kind') for f in q1.formulas]}"
    )


def test_non_option_paragraph_keeps_block_image_behavior(tmp_path):
    """非选项段的 inline 图(cy>0.5in)继续走块图路径,确保未误伤。"""
    img = tmp_path / "fig.png"
    _make_png(img)
    docx = tmp_path / "paper.docx"

    d = Document()
    d.add_paragraph("1. 如图所示,求三角形面积。")
    # 几何题段落:不是 A/B/C/D 选项段,大图应走块图区
    p = d.paragraphs[-1]
    p.add_run().add_picture(str(img), width=Inches(1.2))
    d.add_paragraph("2. 第二道凑数题")
    d.add_paragraph("3. 第三道凑数题")
    d.add_paragraph("参考答案")
    d.add_paragraph("1. 6")
    d.add_paragraph("2. A")
    d.add_paragraph("3. B")
    d.save(docx)

    out_dir = tmp_path / "blocks"
    out_dir.mkdir()
    blocks = parse_word(docx, out_dir=out_dir)

    q1 = next(b for b in blocks if b.region == "question" and b.original_number == 1)
    assert q1.image_path, "非选项段大图应作为块图保留"
