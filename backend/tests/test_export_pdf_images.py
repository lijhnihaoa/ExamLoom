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


def test_pdf_html_windows_style_path_with_spaces_uses_valid_file_uri(tmp_path):
    """Windows 含空格和中文的真实路径应生成合法 file:/// 三斜杠且 URI 编码的 src。"""
    sub = tmp_path / "dir with space 中文"
    sub.mkdir()
    img = sub / "my img.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    rows = [{
        "slot": "question",
        "display_number": 1,
        "is_big_question": False,
        "block": {
            "type": "image",
            "image_path": str(img),
            "image_meta": json.dumps([{"display_width_pct": 55}]),
        },
    }]

    html = _render_html({"name": "p"}, rows, effective_mode="per_question")

    assert f'src="{img.resolve().as_uri()}"' in html
    assert "file:///" in html
    assert "file://C:\\" not in html
    assert 'style="max-width: 55%"' in html


def test_pdf_html_image_block_renders_multiple_images_with_file_uris(tmp_path):
    """type == 'image' 且 image_path 含 ';' 分隔双图时，应渲染全部图片并使用 file:/// URI。"""
    img1 = tmp_path / "first image.png"
    img2 = tmp_path / "second.png"
    img1.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    img2.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    rows = [{
        "slot": "question",
        "display_number": 1,
        "is_big_question": False,
        "block": {
            "type": "image",
            "image_path": f"{img1};{img2}",
            "image_meta": json.dumps([
                {"display_width_pct": 45},
                {"display_width_pct": 60},
            ]),
        },
    }]

    html = _render_html({"name": "p"}, rows, effective_mode="per_question")

    assert f'src="{img1.resolve().as_uri()}"' in html
    assert f'src="{img2.resolve().as_uri()}"' in html
    assert 'style="max-width: 45%"' in html
    assert 'style="max-width: 60%"' in html


def test_pdf_html_skips_missing_image_file(tmp_path):
    """磁盘不存在的图片文件应跳过，不渲染失效 <img>。"""
    img = tmp_path / "exists.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    missing = tmp_path / "gone.png"
    rows = [{
        "slot": "question",
        "display_number": 1,
        "is_big_question": False,
        "block": {
            "type": "image",
            "image_path": f"{missing};{img}",
        },
    }]

    html = _render_html({"name": "p"}, rows, effective_mode="per_question")

    assert f'src="{img.resolve().as_uri()}"' in html
    assert "gone.png" not in html
