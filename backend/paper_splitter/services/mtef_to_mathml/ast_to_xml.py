# Ported from jure/mathtype lib/mathtype.rb @80413caa
"""将 parser.py 生成的 AST dict 树转换为 lxml XML Element 树。

AST 节点结构：
  { "tag": str, "attrs": dict, "children": list }
  特殊 text 节点：{ "tag": "#text", "value": str }

转换后的 XML Element 与 jure 生成的 expected/*.xml 结构对齐，
可直接交给 xslt.py 中的 XSLT transformer 处理。
"""
from __future__ import annotations

from typing import Any

import lxml.etree as ET

from paper_splitter.services.mtef_to_mathml.parser import _MtefUnsupported


def ast_to_xml(node: dict[str, Any]) -> ET._Element:
    """将 AST 根节点（tag=roots）转换为 lxml Element。

    Args:
        node: parse_mtef() 返回的 AST dict 根节点。

    Returns:
        lxml._Element，可直接传入 XSLT transformer。

    Raises:
        _MtefUnsupported: 若 node 结构不合法。
    """
    tag = node.get("tag")
    if tag is None:
        raise _MtefUnsupported("ast_to_xml: node has no 'tag' field")
    if tag == "#text":
        raise _MtefUnsupported("ast_to_xml: root node cannot be a text node")

    return _build_element(node, parent=None)


def _build_element(
    node: dict[str, Any],
    parent: ET._Element | None,
) -> ET._Element:
    """递归构建 lxml Element。

    Args:
        node: AST 节点 dict。
        parent: 父 Element，若为 None 则创建根节点。

    Returns:
        新建的 lxml._Element。
    """
    tag = node["tag"]

    if parent is None:
        elem = ET.Element(tag)
    else:
        elem = ET.SubElement(parent, tag)

    # 处理子节点
    last_text_child: str | None = None
    children = node.get("children", [])

    for child in children:
        child_tag = child.get("tag")
        if child_tag == "#text":
            # text 节点：附加到当前元素的 .text 或 .tail
            text_val = child.get("value", "")
            if len(elem) == 0:
                # 无子元素，直接设 .text
                elem.text = (elem.text or "") + text_val
            else:
                # 最后一个子元素的 .tail
                last_child = elem[-1]
                last_child.tail = (last_child.tail or "") + text_val
        else:
            _build_element(child, parent=elem)

    return elem
