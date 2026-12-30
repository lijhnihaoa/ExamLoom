from pathlib import Path
from paper_splitter.parsers.sniffer import sniff

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_docx():
    assert sniff(FIX / "sample.docx") == "docx"


def test_pdf_text():
    assert sniff(FIX / "sample_text.pdf") == "pdf_text"


def test_pdf_scan():
    assert sniff(FIX / "sample_scan.pdf") == "pdf_scan"


def test_sniff_closes_pdf_handle(monkeypatch):
    import fitz
    from paper_splitter.parsers import sniffer

    opened = []
    real_open = fitz.open

    def tracking_open(*args, **kwargs):
        doc = real_open(*args, **kwargs)
        opened.append(doc)
        return doc

    monkeypatch.setattr(sniffer.fitz, "open", tracking_open)
    assert sniff(FIX / "sample_text.pdf") == "pdf_text"
    assert len(opened) == 1
    assert opened[0].is_closed
