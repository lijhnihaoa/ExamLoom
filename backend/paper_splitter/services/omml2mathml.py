"""OMML → MathML 转换。

用 Microsoft 官方 OMML2MML.XSL（来自 plurimath/omml2mathml，CC-BY-SA / BSD 双重许可）
+ lxml.etree.XSLT 实现。XSLT 实例在模块级别缓存（解析一次，重复用）。
"""
from functools import lru_cache
from pathlib import Path
from lxml import etree

_XSL_PATH = Path(__file__).parent / "xsl" / "omml2mml.xsl"
_MATHML_NS = 'http://www.w3.org/1998/Math/MathML'


@lru_cache(maxsize=1)
def _transformer() -> etree.XSLT:
    if not _XSL_PATH.exists():
        raise FileNotFoundError(f"XSL 不存在: {_XSL_PATH}")
    xsl_doc = etree.parse(str(_XSL_PATH))
    return etree.XSLT(xsl_doc)


def omml_to_mathml(omml_xml: str) -> str | None:
    """把 OMML XML 转成 <math> 包装的 MathML。

    输出用缺省命名空间 (xmlns="…/MathML")，浏览器 HTML5 解析器才会把它当
    inline MathML 渲染。失败返回 None（让上层把 mathml=None 存进 metadata）。
    """
    try:
        omml = etree.fromstring(
            omml_xml.encode('utf-8') if isinstance(omml_xml, str) else omml_xml
        )
        result_tree = _transformer()(omml)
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
                math.append(_rebuild_default_ns(child))
        else:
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
        new.append(_rebuild_default_ns(c))
    return new
