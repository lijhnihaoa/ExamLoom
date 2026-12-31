"""OMML → MathML 转换。

用 Microsoft 官方 OMML2MML.XSL（来自 plurimath/omml2mathml，CC-BY-SA / BSD 双重许可）
+ lxml.etree.XSLT 实现。XSLT 实例在模块级别缓存，并通过线程锁保证并发安全。
"""
from pathlib import Path
import threading
from lxml import etree

_XSL_PATH = Path(__file__).parent / "xsl" / "omml2mml.xsl"
_MATHML_NS = 'http://www.w3.org/1998/Math/MathML'
_XSLT_LOCK = threading.Lock()
_XSLT_TRANSFORM: etree.XSLT | None = None


def _safe_xml_parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True)


def _get_transformer_unlocked() -> etree.XSLT:
    global _XSLT_TRANSFORM
    if _XSLT_TRANSFORM is None:
        if not _XSL_PATH.exists():
            raise FileNotFoundError(f"XSL 不存在: {_XSL_PATH}")
        xsl_doc = etree.parse(str(_XSL_PATH), parser=_safe_xml_parser())
        _XSLT_TRANSFORM = etree.XSLT(
            xsl_doc,
            access_control=etree.XSLTAccessControl.DENY_ALL,
        )
    return _XSLT_TRANSFORM


def omml_to_mathml(omml_xml: str) -> str | None:
    """把 OMML XML 转成 <math> 包装的 MathML。

    输出用缺省命名空间 (xmlns="…/MathML")，浏览器 HTML5 解析器才会把它当
    inline MathML 渲染。失败返回 None（让上层把 mathml=None 存进 metadata）。
    """
    try:
        raw = omml_xml.encode('utf-8') if isinstance(omml_xml, str) else omml_xml
        omml = etree.fromstring(raw, parser=_safe_xml_parser())
        if omml.getroottree().docinfo.doctype or any(
            isinstance(n, etree._Entity) for n in omml.iter()
        ):
            return None

        with _XSLT_LOCK:
            result_tree = _get_transformer_unlocked()(omml)
            top = result_tree.getroot() if hasattr(result_tree, 'getroot') else result_tree
            if top is None:
                return None

            math = etree.Element(
                f'{{{_MATHML_NS}}}math',
                nsmap={None: _MATHML_NS},
                attrib={'display': 'inline'},
            )
            if etree.QName(top).localname == 'math':
                for child in top:
                    if isinstance(child.tag, str):
                        math.append(_rebuild_default_ns(child))
            elif isinstance(top.tag, str):
                math.append(_rebuild_default_ns(top))

        return etree.tostring(math, encoding='unicode')
    except Exception:  # noqa: BLE001
        return None


def _rebuild_default_ns(elem):
    """递归重建 elem，让所有 MathML 元素挂在缺省命名空间下（去掉 ns0: 前缀）。"""
    new = etree.Element(
        elem.tag,
        nsmap={None: _MATHML_NS},
        attrib={k: v for k, v in elem.attrib.items()},
    )
    new.text = elem.text
    new.tail = elem.tail
    for c in elem:
        if isinstance(c.tag, str):
            new.append(_rebuild_default_ns(c))
    return new
