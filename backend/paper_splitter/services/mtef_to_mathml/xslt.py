# Ported from jure/mathtype lib/mathtype.rb @80413caa
"""XSLT 转换单例：启动时解析一次 transform.xsl，后续 transform() 调用 < 1ms。

使用方式：
    from paper_splitter.services.mtef_to_mathml.xslt import transform
    mathml_str = transform(ast_element)
"""
from __future__ import annotations

from pathlib import Path
import threading

import lxml.etree as ET

_XSL_DIR = Path(__file__).parent / "xsl"
_TRANSFORM_XSL = _XSL_DIR / "transform.xsl"
_XSL_BASE_DIR = Path(__file__).parent  # 包含 xsl/ 的目录

_XSLT_LOCK = threading.Lock()
_XSLT_TRANSFORM: ET.XSLT | None = None


def _get_transform_unlocked() -> ET.XSLT:
    """懒加载并缓存 XSLT transform 对象（调用方需持有 _XSLT_LOCK）。"""
    global _XSLT_TRANSFORM
    if _XSLT_TRANSFORM is None:
        base_url = _XSL_BASE_DIR.resolve().as_uri() + "/"
        parser = ET.XMLParser(resolve_entities=False, no_network=True)
        xsl_doc = ET.parse(str(_TRANSFORM_XSL), parser=parser, base_url=base_url)
        xslt = ET.XSLT(xsl_doc, access_control=ET.XSLTAccessControl.DENY_ALL)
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
    with _XSLT_LOCK:
        xslt = _get_transform_unlocked()
        result_tree = xslt(ast_element)
        return str(result_tree)
