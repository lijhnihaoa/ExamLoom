from pathlib import Path
from paper_splitter.services.paste_pipeline import process_paste, PasteInput


def test_text_only_single_question(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste",
        html=None,
        text="5. 小题文字 A. 1 B. 2 C. 3 D. 4",
        images=[],
        docx_file=None,
    ))
    assert result.failed is False
    assert result.multi_detected is False
    assert len(result.blocks) == 1
    assert result.blocks[0]["type"] == "choice"
    assert result.blocks[0]["stripped_number"] == "5."


def test_text_only_multi(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste", html=None,
        text="5. 第一题 A. x B. y C. z D. w\n6. 第二题 ____\n7. 证明题",
        images=[], docx_file=None,
    ))
    assert result.multi_detected is True
    assert len(result.blocks) == 3


def test_empty_input_failed(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste", html=None, text="   ", images=[], docx_file=None,
    ))
    assert result.failed is True
    assert result.blocks == []
    assert result.failure_reason


def test_too_short_failed(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste", html=None, text="ab", images=[], docx_file=None,
    ))
    assert result.failed is True


def test_image_only_input(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000d49444154789c63f8ffffff3f0005fe02fee20a4d640000000049454e44ae426082"
    )
    result = process_paste(PasteInput(
        mode="paste", html=None, text=None, images=[png], docx_file=None,
    ))
    assert result.failed is False
    assert len(result.blocks) == 1
    assert result.blocks[0]["type"] == "unknown"
    assert len(result.blocks[0]["image_paths"]) == 1


def test_html_fallback_to_text(tmp_path, monkeypatch):
    """HTML 解析无内容时应退化到纯文本路径，不应 raise。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    result = process_paste(PasteInput(
        mode="paste",
        html="<html><body></body></html>",
        text="5. 兜底文本 A. 1 B. 2 C. 3 D. 4",
        images=[], docx_file=None,
    ))
    assert result.failed is False
    assert len(result.blocks) == 1
