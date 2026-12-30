from pathlib import Path
import fitz


def sniff(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".docx":
        return "docx"
    if ext != ".pdf":
        raise ValueError(f"unsupported: {ext}")
    with fitz.open(path) as doc:
        sample = list(doc)[:5]
        char_count = sum(len(p.get_text("text").strip()) for p in sample)
    avg = char_count / max(len(sample), 1)
    return "pdf_text" if avg >= 50 else "pdf_scan"
