from pathlib import Path
from paper_splitter.parsers.pdf_scan import parse_pdf_scan

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_parse_scan(tmp_path):
    out_dir = tmp_path / "blocks"
    out_dir.mkdir()
    blocks = parse_pdf_scan(FIX / "sample_scan.pdf", out_dir)
    assert len(blocks) >= 1
    for b in blocks:
        assert b.type == "image"
        assert b.image_path and Path(b.image_path).exists()


def test_parse_pdf_scan_closes_handle(tmp_path, monkeypatch):
    import fitz
    from paper_splitter.parsers import pdf_scan

    opened = []
    real_open = fitz.open

    def tracking_open(*args, **kwargs):
        doc = real_open(*args, **kwargs)
        opened.append(doc)
        return doc

    monkeypatch.setattr(pdf_scan.fitz, "open", tracking_open)
    out_dir = tmp_path / "blocks"
    out_dir.mkdir()
    parse_pdf_scan(FIX / "sample_scan.pdf", out_dir)
    assert len(opened) == 1
    assert opened[0].is_closed
