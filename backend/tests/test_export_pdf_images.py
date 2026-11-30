import json
from pathlib import Path

from paper_splitter.exporters.pdf import _render_html


def test_pdf_html_uses_image_meta_width(tmp_path):
    img = tmp_path / "q.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    rows = [{
        "slot": "question",
        "display_number": 1,
        "is_big_question": False,
        "content_html": "题目",
        "block": {
            "type": "structured",
            "image_path": str(img),
            "image_meta": json.dumps([{"display_width_pct": 48}]),
            "paper_label": "",
            "num_label": "",
        },
    }]

    html = _render_html({"name": "p"}, rows, effective_mode="per_question")

    assert 'style="max-width: 48%"' in html


def test_pdf_html_falls_back_to_default_image_width(tmp_path):
    img = tmp_path / "q.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    rows = [{
        "slot": "question",
        "display_number": 1,
        "is_big_question": False,
        "content_html": "题目",
        "block": {
            "type": "structured",
            "image_path": str(img),
            "paper_label": "",
            "num_label": "",
        },
    }]

    html = _render_html({"name": "p"}, rows, effective_mode="per_question")

    assert 'style="max-width: 40%"' in html
