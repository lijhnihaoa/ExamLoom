from pathlib import Path
import fitz
from ulid import ULID
from paper_splitter.parsers.word import ParsedBlock


def parse_pdf_scan(path: Path, out_dir: Path) -> list[ParsedBlock]:
    blocks: list[ParsedBlock] = []
    with fitz.open(path) as doc:
        for i, page in enumerate(doc, 1):
            pix = page.get_pixmap(dpi=200)
            out = out_dir / f"{ULID()}.png"
            pix.save(out)
            blocks.append(ParsedBlock(
                region="question", type="image",
                original_number=None, order_in_region=i,
                image_path=str(out), confidence=0.0,
                fallback_reason="scanned_pdf_no_ocr_v1",
            ))
    return blocks
