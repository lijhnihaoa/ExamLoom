"""集成测试：_finalize_segment 的 OLE→MathML 三级降级（spec §2/§4.5）。

测试覆盖：
a. 复杂 OLE（equation1.bin）→ mathml 填入，placeholder 仍生成
b. 损坏 OLE 路径 → mathml 仍 None，不抛异常
c. OMML 公式（kind='omml'）→ 不触发 convert_to_mathml，mathml 字段不变
"""
from __future__ import annotations

from pathlib import Path

import pytest

from paper_splitter.parsers.word import _finalize_segment, _MARKER

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "mtef" / "jure"


class TestFinalizeSegmentOleMathml:
    """验证 _finalize_segment 对 OLE 公式的 MTEF→MathML 三级降级行为。"""

    def _make_segment(self, count: int = 1) -> str:
        """生成含 count 个 _MARKER 的段落字符串。"""
        parts = ["前缀"] + [f"后缀{i}" for i in range(count)]
        return _MARKER.join(parts)

    def test_complex_ole_equation1_mathml_filled(self):
        """equation1.bin 是复杂公式 fixture，应当填入 mathml 字段且生成 placeholder。

        验证：
        - block_formulas 有 1 条记录
        - entry['mathml'] 不为 None 且含 <math
        - result 字符串含 ⟦F1⟧（placeholder 仍生成）
        """
        bin_path = FIXTURE_DIR / "equation1.bin"
        assert bin_path.exists(), f"fixture 不存在: {bin_path}"

        pending = [
            {
                "kind": "ole",
                "mathml": None,
                "media": [{"role": "ole_bin", "path": str(bin_path)}],
            }
        ]
        block_formulas: list[dict] = []
        segment = self._make_segment(1)

        result = _finalize_segment(segment, block_formulas, pending)

        assert len(block_formulas) == 1, "应有 1 条 block_formulas 记录"
        entry = block_formulas[0]
        assert entry.get("mathml") is not None, "mathml 字段应被填入"
        assert "<math" in entry["mathml"], f"mathml 应含 <math 标签，实际: {entry['mathml'][:200]}"
        # equation1 应包含某种结构标签（msub / mfrac / mi / mn 等）
        assert any(
            tag in entry["mathml"]
            for tag in ("<mfrac", "<msub", "<mi", "<mn", "<mo")
        ), f"mathml 应含数学结构标签，实际: {entry['mathml'][:200]}"
        assert "⟦F1⟧" in result, f"result 应含 placeholder ⟦F1⟧，实际: {result!r}"

    def test_nonexistent_ole_bin_no_exception(self):
        """指向不存在路径的 OLE entry → 不抛异常，mathml 仍 None 或 absent。

        验证：
        - _finalize_segment 正常返回
        - block_formulas 有 1 条记录
        - entry.get('mathml') 为 None（或 key 不存在）
        - result 含 ⟦F1⟧
        """
        pending = [
            {
                "kind": "ole",
                "mathml": None,
                "media": [{"role": "ole_bin", "path": "/nonexistent/no_such.bin"}],
            }
        ]
        block_formulas: list[dict] = []
        segment = self._make_segment(1)

        # 不应抛出任何异常
        result = _finalize_segment(segment, block_formulas, pending)

        assert len(block_formulas) == 1
        entry = block_formulas[0]
        assert not entry.get("mathml"), "不存在路径时 mathml 应为 None 或 falsy"
        assert "⟦F1⟧" in result

    def test_omml_formula_not_affected(self):
        """kind='omml' 的公式不触发 convert_to_mathml，已有 mathml 字段不被覆盖。

        验证：
        - block_formulas 有 1 条记录
        - entry['mathml'] 保持原值（预设的 OMML 转换结果）
        - result 含 ⟦F1⟧
        """
        original_mathml = "<math><mrow><mn>42</mn></mrow></math>"
        pending = [
            {
                "kind": "omml",
                "mathml": original_mathml,
                "media": [],
            }
        ]
        block_formulas: list[dict] = []
        segment = self._make_segment(1)

        result = _finalize_segment(segment, block_formulas, pending)

        assert len(block_formulas) == 1
        entry = block_formulas[0]
        assert entry["mathml"] == original_mathml, (
            "omml 公式的 mathml 字段不应被 convert_to_mathml 覆盖"
        )
        assert "⟦F1⟧" in result

    def test_ole_with_existing_mathml_not_overwritten(self):
        """ole 公式已有 mathml 字段时，不再调用 convert_to_mathml（不覆盖）。"""
        existing_mathml = "<math><mrow><mn>99</mn></mrow></math>"
        bin_path = FIXTURE_DIR / "equation1.bin"
        assert bin_path.exists()

        pending = [
            {
                "kind": "ole",
                "mathml": existing_mathml,
                "media": [{"role": "ole_bin", "path": str(bin_path)}],
            }
        ]
        block_formulas: list[dict] = []
        segment = self._make_segment(1)

        result = _finalize_segment(segment, block_formulas, pending)

        assert len(block_formulas) == 1
        entry = block_formulas[0]
        assert entry["mathml"] == existing_mathml, "已有 mathml 时不应被覆盖"
        assert "⟦F1⟧" in result
