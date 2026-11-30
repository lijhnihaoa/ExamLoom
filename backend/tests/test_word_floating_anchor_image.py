# backend/tests/test_word_floating_anchor_image.py
import pytest
from pathlib import Path
from paper_splitter.parsers.word import parse_word

REPO_ROOT = Path(__file__).resolve().parents[2]
HAIDIAN = REPO_ROOT / "test_paper" / "2025北京海淀初三二模数学（教师版）.docx"

pytestmark = pytest.mark.skipif(
    not HAIDIAN.exists(),
    reason="海淀 docx 不在 test_paper/，跳过",
)


def test_q1_floating_anchor_image_attached(tmp_path):
    """海淀第1题的三视图是浮动图（wp:anchor），锚定在第1题前的说明段
    「第1-8题均有四个选项…」上。该说明段不构成题块（current is None），
    历史实现会整张丢弃。修复后浮动图应归到紧随其后的第1题块。"""
    blocks = parse_word(HAIDIAN, out_dir=tmp_path)
    q1 = next((b for b in blocks
               if b.region == "question" and b.original_number == 1), None)
    assert q1 is not None, "找不到第1题块"
    assert q1.image_path, "第1题缺少 image_path（浮动三视图被丢弃）"
