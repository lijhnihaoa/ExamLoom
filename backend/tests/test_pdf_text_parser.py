import fitz
from pathlib import Path
from paper_splitter.parsers.pdf_text import parse_pdf_text

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_parse_sample_pdf_text():
    result = parse_pdf_text(FIX / "sample_text.pdf")
    qs = [b for b in result if b.region == "question"]
    ans = [b for b in result if b.region == "answer"]
    assert len(qs) >= 2 and len(ans) >= 2
    assert qs[0].original_number == 1


def test_pdf_text_recognizes_section_header(tmp_path):
    """fitz 默认字体不含中文 glyph,需要 TextWriter + CJK font 才能让
    get_text('text') 抽出可识别的中文。整个 PDF 仅在测试时生成,不进 git。"""
    doc = fitz.open()
    page = doc.new_page()
    tw = fitz.TextWriter(page.rect)
    cjk = fitz.Font("china-s")
    tw.append((72, 72), "一、选择题", font=cjk, fontsize=11)
    tw.append((72, 90), "1. 求 f(x) 最小值。", font=cjk, fontsize=11)
    tw.append((72, 110), "2. 第二题。", font=cjk, fontsize=11)
    tw.append((72, 130), "3. 第三题。", font=cjk, fontsize=11)
    tw.write_text(page)
    pdf_path = tmp_path / "section_test.pdf"
    doc.save(str(pdf_path))

    result = parse_pdf_text(pdf_path)
    sh = [b for b in result if b.type == "section_header"]
    assert len(sh) == 1
    assert sh[0].region == "question"
    assert "选择题" in (sh[0].content_text or "")


def test_parse_pdf_text_closes_handle(monkeypatch):
    import fitz
    from paper_splitter.parsers import pdf_text

    opened = []
    real_open = fitz.open

    def tracking_open(*args, **kwargs):
        doc = real_open(*args, **kwargs)
        opened.append(doc)
        return doc

    monkeypatch.setattr(pdf_text.fitz, "open", tracking_open)
    parse_pdf_text(FIX / "sample_text.pdf")
    assert len(opened) == 1
    assert opened[0].is_closed
