# Ported from jure/mathtype lib/mathtype.rb @80413caa
"""XSLT 转换单例：启动时解析一次 transform.xsl，后续 transform() 调用 < 1ms。

使用方式：
    from paper_splitter.services.mtef_to_mathml.xslt import transform
    mathml_str = transform(ast_element)
"""
from __future__ import annotations

from pathlib import Path

import lxml.etree as ET

# XSL 目录路径（transform.xsl 中用 href="xsl/..." include 其他文件，
# 所以需要将工作目录切换到 xsl/ 的父目录，或调整 transform.xsl 的 href 路径）
_XSL_DIR = Path(__file__).parent / "xsl"
_TRANSFORM_XSL = _XSL_DIR / "transform.xsl"

# transform.xsl 中有 <xsl:include href="xsl/int.xsl" ... />
# 即 href 相对于 transform.xsl 自身所在目录是 "xsl/int.xsl"，
# 但 transform.xsl 本身就在 xsl/ 下，所以实际路径是 xsl/xsl/int.xsl
# 这需要修正 base URI 或者以 xsl/ 的父目录作为 base 解析。
# 实际上 lxml 解析 XSL 时 href 解析相对于 XSL 文件所在目录，
# 即 xsl/int.xsl -> <parent>/xsl/xsl/int.xsl
# 但文件实际在 <parent>/xsl/int.xsl
# 因此需要用 <parent> 作为 base_url 解析 transform.xsl

_XSL_BASE_DIR = Path(__file__).parent  # 包含 xsl/ 的目录

# 单例：模块级变量，只在第一次 import 时解析
_XSLT_TRANSFORM: ET.XSLT | None = None


def _get_transform() -> ET.XSLT:
    """懒加载并缓存 XSLT transform 对象。"""
    global _XSLT_TRANSFORM
    if _XSLT_TRANSFORM is None:
        # transform.xsl 中有 <xsl:include href="xsl/int.xsl" />，
        # 这些 href 相对于 transform.xsl 所在的 xsl/ 目录会找 xsl/xsl/int.xsl，
        # 实际文件在 xsl/ 目录下（即相对于 xsl/ 的父目录）。
        # 解决方案：用 xsl/ 的父目录作为 base_url 解析 transform.xsl。
        base_url = _XSL_BASE_DIR.resolve().as_uri() + "/"
        xsl_doc = ET.parse(str(_TRANSFORM_XSL), base_url=base_url)
        xslt = ET.XSLT(xsl_doc)
        _XSLT_TRANSFORM = xslt
    return _XSLT_TRANSFORM


def transform(ast_element: ET._Element) -> str:
    """对 lxml Element（AST 根节点）执行 XSLT 转换，返回 MathML 字符串。

    Args:
        ast_element: ast_to_xml.ast_to_xml() 返回的 lxml Element。

    Returns:
        转换后的 MathML 字符串（UTF-8 编码的 XML 片段）。

    Raises:
        lxml.etree.XSLTError: XSLT 转换失败时。
    """
    xslt = _get_transform()
    result_tree = xslt(ast_element)
    return str(result_tree)
