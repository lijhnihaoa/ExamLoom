import struct
import zlib
from pathlib import Path
from docx import Document
from docx.shared import Inches
from paper_splitter.parsers.word import parse_word


def _make_small_png(path: Path):
    """生成最小合法 1x1 白色 PNG。"""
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


def _make_docx_with_image(path: Path, img_path: Path):
    d = Document()
    # 第 1 题：几何题，段落里附图
    d.add_paragraph("1. 如图所示，求三角形面积。")
    p = d.paragraphs[-1]
    run = p.add_run()
    run.add_picture(str(img_path), width=Inches(1))
    # 第 2 题：选择题，无图
    d.add_paragraph("2. 下列说法正确的是")
    d.add_paragraph("A. xxx")
    d.add_paragraph("B. yyy")
    # 第 3 题：凑够 3 道题以触发答案区检测阈值
    d.add_paragraph("3. 下列哪个是正确答案")
    # 答案区
    d.add_paragraph("参考答案")
    d.add_paragraph("1. 面积为 6")
    d.add_paragraph("2. A")
    d.add_paragraph("3. B")
    d.save(path)


def test_parse_word_with_embedded_image(tmp_path):
    img = tmp_path / "fig.png"
    _make_small_png(img)
    docx = tmp_path / "paper.docx"
    _make_docx_with_image(docx, img)

    out_dir = tmp_path / "blocks"
    out_dir.mkdir()
    blocks = parse_word(docx, out_dir=out_dir)

    qs = [b for b in blocks if b.region == "question"]
    assert len(qs) == 3, f"期望 3 道题，实际 {len(qs)}"

    # 第 1 题（几何题）应关联了嵌入图像
    first = qs[0]
    assert first.image_path, "第 1 题应该关联了嵌入图像"
    for p in first.image_path.split(";"):
        assert Path(p).exists(), f"图片文件应存在：{p}"

    # 第 2、3 题（无图）不应有 image_path
    for other in qs[1:]:
        assert not other.image_path or other.image_path == "", f"第 {other.original_number} 题不应有 image_path"


def _make_small_tiff(path: Path):
    """用 PIL 生成 1x1 TIFF。"""
    from PIL import Image
    Image.new("RGB", (2, 2), (200, 100, 50)).save(path, "TIFF")


def _make_png_with_large_white_margin(path: Path):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (100, 100), "white")
    ImageDraw.Draw(img).rectangle((40, 40, 60, 60), fill="black")
    img.save(path, "PNG")


def test_parse_word_converts_tiff_to_png(tmp_path):
    """docx 里嵌入 TIFF 图,parser 应产出 .png 文件(PIL 转换)。"""
    tiff = tmp_path / "fig.tiff"
    _make_small_tiff(tiff)
    docx = tmp_path / "paper.docx"
    _make_docx_with_image(docx, tiff)

    out_dir = tmp_path / "blocks"
    out_dir.mkdir()
    blocks = parse_word(docx, out_dir=out_dir)

    q1 = next(b for b in blocks if b.region == "question" and b.original_number == 1)
    assert q1.image_path
    for p in q1.image_path.split(";"):
        path = Path(p)
        assert path.exists(), f"转换后路径不存在:{p}"
        assert path.suffix == ".png", f"预期 .png,实际:{path.suffix}"
        # 检查 PNG 魔数
        assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_parse_word_crops_block_image_white_margin(tmp_path):
    """块级图像四周大白边应裁掉,避免前端显示过小。"""
    img = tmp_path / "fig.png"
    _make_png_with_large_white_margin(img)
    docx = tmp_path / "paper.docx"
    _make_docx_with_image(docx, img)

    out_dir = tmp_path / "blocks"
    out_dir.mkdir()
    blocks = parse_word(docx, out_dir=out_dir)

    q1 = next(b for b in blocks if b.region == "question" and b.original_number == 1)
    path = Path(q1.image_path or "")
    assert path.exists()
    from PIL import Image
    cropped = Image.open(path)
    assert cropped.size[0] < 100
    assert cropped.size[1] < 100


def test_parse_word_records_block_image_source_extent(tmp_path):
    img = tmp_path / "fig.png"
    _make_small_png(img)
    docx = tmp_path / "paper.docx"
    _make_docx_with_image(docx, img)

    out_dir = tmp_path / "blocks"
    out_dir.mkdir()
    blocks = parse_word(docx, out_dir=out_dir)

    q1 = next(b for b in blocks if b.region == "question" and b.original_number == 1)
    assert q1.image_meta
    assert q1.image_meta[0]["source_width_in"] == 1.0


def test_parse_word_without_out_dir_still_works(tmp_path):
    """没传 out_dir 时，文本解析正常，图片忽略（向后兼容）。"""
    img = tmp_path / "fig.png"
    _make_small_png(img)
    docx = tmp_path / "paper.docx"
    _make_docx_with_image(docx, img)

    blocks = parse_word(docx)  # 不传 out_dir
    assert len(blocks) == 6, f"期望 6 个块（3题+3答），实际 {len(blocks)}"
