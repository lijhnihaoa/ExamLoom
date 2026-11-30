# backend/tests/test_word_figure_redistribution.py
import pytest
from pathlib import Path
from paper_splitter.parsers.word import parse_word, _is_figure_block

REPO_ROOT = Path(__file__).resolve().parents[2]
CHAOYANG = REPO_ROOT / "test_paper" / "2025北京朝阳初三二模数学（教师版）.docx"

pytestmark = pytest.mark.skipif(
    not CHAOYANG.exists(),
    reason="朝阳 docx 不在 test_paper/，跳过",
)


def test_q15_parsed_as_single_block(tmp_path):
    """题图集合块（original_number=15）被删除后，题号 15 只剩真实题目块一个。"""
    blocks = parse_word(CHAOYANG, out_dir=tmp_path)
    q15 = [b for b in blocks if b.region == "question" and b.original_number == 15]
    assert len(q15) == 1, f"期望 1 个题号15块，实际 {len(q15)} 个"


def test_figure_images_redistributed(tmp_path):
    """提供 out_dir 时，q13/q14/q15 各有 image_path。"""
    blocks = parse_word(CHAOYANG, out_dir=tmp_path)
    q_blocks = {b.original_number: b for b in blocks if b.region == "question"}
    for num in (13, 14, 15):
        b = q_blocks.get(num)
        assert b is not None, f"找不到 original_number={num} 的块"
        assert b.image_path, f"题 {num} 没有 image_path"


def test_no_figure_collection_blocks(tmp_path):
    """解析后不存在内容全为题图标签的孤立块。"""
    blocks = parse_word(CHAOYANG, out_dir=tmp_path)
    assert not any(_is_figure_block(b) for b in blocks)


def test_no_duplicate_numbers_no_outdir():
    """out_dir=None（快照生成路径）下题目区也无重复题号。"""
    blocks = parse_word(CHAOYANG)
    q_nums = [b.original_number for b in blocks
              if b.region == "question" and b.original_number is not None]
    assert len(q_nums) == len(set(q_nums)), f"存在重复题号: {sorted(q_nums)}"
