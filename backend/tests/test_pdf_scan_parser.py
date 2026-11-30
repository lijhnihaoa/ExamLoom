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
