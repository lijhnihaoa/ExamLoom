"""inline_img 按文档内原始尺寸定显示高度的单元测试。

回归 bug：单字符 inline_img（如表格表头的 x / + / 0 / −）被一刀切 height=2.6em，
比周围 ~1em 文字/公式大近 3 倍。修复：按 meta 里已存的 wmf_bbox/extent_emu
算出文档内真实高度（夹逼到合理区间），单字符回到 ~1em，多行粘贴图仍有上限。
"""
from __future__ import annotations

from paper_splitter.services.image_sizing import (
    INLINE_IMG_HEIGHT_EM,
    INLINE_IMG_MIN_EM,
    inline_img_height_em,
    inline_img_height_in,
)


def test_single_glyph_uses_intrinsic_height_not_fixed():
    """单字符小图(x, 高 0.1386in ≈ 0.9em)应按原始高度,而非固定 2.6em。"""
    meta = {"kind": "inline_img", "wmf_bbox": {"height_in": 0.1386, "aspect": 0.9}}
    em = inline_img_height_em(meta)
    # 0.1386in × 72 / 11 ≈ 0.907em
    assert 0.8 < em < 1.05, f"应 ~0.9em,实际 {em}"
    assert em < INLINE_IMG_HEIGHT_EM, "必须明显小于旧固定值 2.6em"


def test_falls_back_to_extent_emu_when_no_bbox():
    """无 wmf_bbox 时用 extent_emu.cy(EMU, 914400/inch)换算。"""
    meta = {"kind": "inline_img", "extent_emu": {"cx": 114300, "cy": 129540}}
    em = inline_img_height_em(meta)
    # 129540 / 914400 = 0.1417in × 72/11 ≈ 0.927em
    assert 0.85 < em < 1.05, f"应 ~0.93em,实际 {em}"


def test_tall_image_clamped_to_upper_bound():
    """异常高的粘贴图夹到行内安全上限,不无限放大。"""
    meta = {"kind": "inline_img", "wmf_bbox": {"height_in": 1.0}}
    assert inline_img_height_em(meta) == INLINE_IMG_HEIGHT_EM


def test_anomalous_tall_glyph_capped_to_line_safe():
    """回归 F39（西城#20 正文“当 x 变化时”的 x）：extent 异常 0.36in（同一 x 在表格
    里仅 0.14in），裸算 2.36em 会戳进上一行被当成“截断”。必须封顶到 ≤ 一行高。"""
    meta = {"kind": "inline_img",
            "wmf_bbox": {"height_in": 0.36095, "aspect": 0.346},
            "extent_emu": {"cx": 114300, "cy": 327660}}
    em = inline_img_height_em(meta)
    assert em == INLINE_IMG_HEIGHT_EM, f"异常高图应封顶到上限,实际 {em}"
    assert em <= 1.5, "封顶值必须 ≤ 约一行高,否则仍会戳进相邻行"


def test_tiny_image_clamped_to_lower_bound():
    """异常小的图夹到下限,不至于看不见。"""
    meta = {"kind": "inline_img", "wmf_bbox": {"height_in": 0.01}}
    assert inline_img_height_em(meta) == INLINE_IMG_MIN_EM


def test_no_size_info_falls_back_to_legacy_fixed():
    """完全无尺寸信息时回退到旧固定值,显性不丢(不静默给 0)。"""
    meta = {"kind": "inline_img"}
    assert inline_img_height_em(meta) == INLINE_IMG_HEIGHT_EM


def test_height_in_consistent_with_em():
    """inch 版与 em 版按 11pt 基准互相一致(供 docx 导出用)。"""
    meta = {"kind": "inline_img", "wmf_bbox": {"height_in": 0.1386}}
    em = inline_img_height_em(meta)
    inch = inline_img_height_in(meta)
    assert abs(inch - em * 11.0 / 72.0) < 1e-6
