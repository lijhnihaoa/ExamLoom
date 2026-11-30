"""运行一次：python tests/fixtures/make_fixtures.py → 生成所有黄金样本。"""
from pathlib import Path
from docx import Document
import fitz

OUT = Path(__file__).parent / "papers"
OUT.mkdir(exist_ok=True)


def make_word():
    d = Document()
    d.add_heading("数学测验", 0)
    d.add_paragraph("一、选择题（共3分）")
    d.add_paragraph("1. 求 f(x) = x² 的最小值。")
    d.add_paragraph("2. 下列说法正确的是")
    d.add_paragraph("A. sin(0)=1  B. cos(0)=1  C. tan(0)=1  D. sec(0)=0")
    d.add_paragraph("二、解答题（共6分）")
    d.add_paragraph("3. 计算 1+1 的值。")
    d.add_paragraph("参考答案")
    d.add_paragraph("1. 最小值为 0")
    d.add_paragraph("2. B")
    d.add_paragraph("3. 2")
    d.save(OUT / "sample.docx")


def make_pdf_text():
    doc = fitz.open()
    p = doc.new_page()
    p.insert_text(
        (72, 72),
        (
            "Math Quiz Paper\n\n"
            "1. Find the minimum value of f(x)=x^2 on the real line.\n\n"
            "2. Which of the following statements is correct?\n"
            "   A. sin(0)=1   B. cos(0)=1   C. tan(0)=1   D. sec(0)=0\n\n"
            "3. Evaluate the integral from 0 to 1 of x dx.\n\n"
            "Answers\n\n"
            "1. The minimum value is 0.\n"
            "2. B\n"
            "3. 1/2\n"
        ),
        fontsize=11,
    )
    doc.save(OUT / "sample_text.pdf")


def make_pdf_scan():
    """生成一份“扫描版”PDF：纯空白图片页面，无文本层。"""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4 at 72 DPI
    # 做一个 100x100 的纯白 pixmap，再嵌入页面
    pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 100, 100))
    pm.set_rect(fitz.IRect(0, 0, 100, 100), (255, 255, 255))
    page.insert_image(page.rect, pixmap=pm)
    doc.save(OUT / "sample_scan.pdf")


if __name__ == "__main__":
    make_word()
    make_pdf_text()
    make_pdf_scan()
    print("fixtures written to", OUT)
