"""统一图片显示尺寸（Phase 1：常量集中，前后端各端引用）。

PDF/Word/前端 三处显示规则的单一来源。前端 CSS 不能直接 import Python，
但本模块的值通过 PDF 模板的 Jinja 上下文注入，并由前端 .vue 注释手动同步。

调整建议：
- 改这里的常量后，需要同步检查 frontend/src/components/{FormulaImg,BlockGrid,
  CanvasBlock}.vue 里对应的 height/max-width 是否还匹配。
"""

# 块级图（structured 块附带的几何图、图表等；image_path 引用）
BLOCK_IMG_MAX_WIDTH_PCT = 40       # 占 PDF 正文宽度比例（%）
BLOCK_IMG_MAX_WIDTH_IN  = 2.51     # ≈ A4 正文 6.27 inch × 40% （Word 用）

# 行内公式图
INLINE_FORMULA_HEIGHT_EM = 2.2     # OLE / OMML 公式
# inline_img 行内安全上限：兼作「无尺寸信息」回退 + CSS .fx-inline 默认值。
# 这类 wp:inline 小图的 extent 普遍不可靠（同一个 x：表格里 0.14in、正文里却 0.36in），
# 高于一行就会戳进相邻行（看着像被截断），故封顶到 ~一行高，与 paper.css 一致。
INLINE_IMG_HEIGHT_EM     = 1.4
# inline_img 显示高度下限：单字符小图按原始尺寸约 0.9em，0.7em 仅防异常小图消失
INLINE_IMG_MIN_EM        = 0.7

# Word 用 inch（无 em 概念）；以 11pt 正文字号换算：1em ≈ 11pt ≈ 0.153 inch
_PT_PER_EM = 11.0
_INCH_PER_PT = 1.0 / 72.0
_EMU_PER_INCH = 914400.0
INLINE_FORMULA_HEIGHT_IN = INLINE_FORMULA_HEIGHT_EM * _PT_PER_EM * _INCH_PER_PT
INLINE_IMG_HEIGHT_IN     = INLINE_IMG_HEIGHT_EM     * _PT_PER_EM * _INCH_PER_PT


def _inline_img_intrinsic_height_in(meta: dict) -> float | None:
    """从 inline_img meta 取文档内原始高度（inch）。

    优先 wmf_bbox.height_in（解析 wmf placeable header 得到的真实绘制尺寸），
    回退 extent_emu.cy（docx drawing 的 a:ext，EMU）。都没有返回 None。
    """
    bbox = meta.get("wmf_bbox") or {}
    h_in = bbox.get("height_in")
    if h_in:
        return float(h_in)
    ext = meta.get("extent_emu") or {}
    cy = ext.get("cy")
    if cy:
        return float(cy) / _EMU_PER_INCH
    return None


def inline_img_height_em(meta: dict) -> float:
    """inline_img 的显示高度（em），按文档内原始尺寸夹逼到 [MIN, 旧固定值]。

    单字符小图（x / + / 0 / − 等）回到 ~1em，与周围文字/公式齐平；
    多行粘贴图按原始高度，超上限则夹到 INLINE_IMG_HEIGHT_EM。
    无尺寸信息时回退到旧固定值（显性，不静默给 0）。

    前端 FormulaImg、pdf/docx 导出共用此策略，保证三处一致。
    """
    h_in = _inline_img_intrinsic_height_in(meta)
    if h_in is None:
        return INLINE_IMG_HEIGHT_EM
    em = h_in * 72.0 / _PT_PER_EM
    return max(INLINE_IMG_MIN_EM, min(em, INLINE_IMG_HEIGHT_EM))


def inline_img_height_in(meta: dict) -> float:
    """inline_img 显示高度（inch），供 docx 导出 add_picture 用；与 em 版按 11pt 一致。"""
    return inline_img_height_em(meta) * _PT_PER_EM * _INCH_PER_PT
