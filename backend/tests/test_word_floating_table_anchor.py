# backend/tests/test_word_floating_table_anchor.py
import pytest
from pathlib import Path
from paper_splitter.parsers.word import parse_word

REPO_ROOT = Path(__file__).resolve().parents[2]
DONGCHENG = REPO_ROOT / "test_paper" / "2025北京东城初三二模数学（教师版）.docx"

pytestmark = pytest.mark.skipif(
    not DONGCHENG.exists(),
    reason="东城初三 docx 不在 test_paper/，跳过",
)


def _q(blocks, num):
    return next((b for b in blocks
                 if b.region == "question" and b.original_number == num), None)


def test_q16_switch_array_table_attached_to_q16(tmp_path):
    """题16「图为一个3×3的开关阵列」的 3×3 表格是浮动表格（w:tblpPr），
    XML 流位置在题16文本之前、但渲染在其下方（锚定后段）。历史实现按流顺序
    把它挂到题15。修复后该表应归题16，且题15不再多这张表。"""
    blocks = parse_word(DONGCHENG, out_dir=tmp_path)
    q15, q16 = _q(blocks, 15), _q(blocks, 16)
    assert q15 is not None and q16 is not None
    # 题16 拿到这张 3×3 开关阵列表（单元格 A..I）
    assert q16.tables, "题16 没有任何表格（3×3 开关阵列被错挂到别处）"
    cells = q16.tables[0].get("cells") or []
    flat = [c for row in cells for c in row]
    assert flat == list("ABCDEFGHI"), f"题16 表格内容不是 3×3 开关阵列: {cells}"
    # 占位符进入题16正文
    assert "⟦T1⟧" in (q16.content_text or ""), "题16 正文缺少表格占位符"
    # 题15 本身无表格，历史 bug 下会多出这张浮动表
    assert not q15.tables, f"题15 不应含浮动表，实际 {len(q15.tables)} 张"
