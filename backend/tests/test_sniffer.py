from pathlib import Path
from paper_splitter.parsers.sniffer import sniff

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_docx():
    assert sniff(FIX / "sample.docx") == "docx"


def test_pdf_text():
    assert sniff(FIX / "sample_text.pdf") == "pdf_text"


def test_pdf_scan():
    assert sniff(FIX / "sample_scan.pdf") == "pdf_scan"
