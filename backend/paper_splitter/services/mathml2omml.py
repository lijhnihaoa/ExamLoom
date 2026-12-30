"""MathML → OMML 转换（自实现，无外部依赖 / 无第三方 XSL）。

用途：导出 docx 时把 OLE 公式已抽出的 MathML 转成原生 OMML（Office Math），
这样 Word/WPS/LibreOffice 都按矢量公式排版，导出 PDF 不再是 MathType OLE 的位图。

设计原则——**只处理有把握的构造，其余一律抛 UnsupportedMathML 让上层回退 OLE**：
宁可让少数复杂公式退回原 OLE（保真位图），也不静默产出错误公式。
覆盖范围依据真实语料统计（见 docs）：mn/mi/mo/mtext/mrow、msub/msup/msubsup、
mfrac/msqrt/mroot、mover(accent)。未覆盖：mtable(方程组)、munder/over/underover →
抛异常回退。

OMML 规范：ECMA-376 §22.1，命名空间
http://schemas.openxmlformats.org/officeDocument/2006/math （前缀 m）。
"""
from lxml import etree

_M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_MATHML_NS = "http://www.w3.org/1998/Math/MathML"


class UnsupportedMathML(Exception):
    """遇到未覆盖的 MathML 构造；上层据此回退到 OLE 嵌入。"""


def _make(tag: str, parent: etree._Element | None = None) -> etree._Element:
    """建一个 m: 命名空间元素。parent 为空则建根。"""
    if parent is None:
        return etree.Element(f"{{{_M}}}{tag}", nsmap={"m": _M})
    return etree.SubElement(parent, f"{{{_M}}}{tag}")


def _run(text: str, *, normal: bool = False) -> etree._Element:
    """构建 <m:r>[<m:rPr><m:nor/></m:rPr>]<m:t xml:space=preserve>text</m:t></m:r>。

    normal=True 给 mtext 用，强制正体（否则数学区默认把字母渲成斜体）。
    """
    r = _make("r")
    if normal:
        rpr = _make("rPr", r)
        _make("nor", rpr)
    t = _make("t", r)
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    return r


def _local(el: etree._Element) -> str:
    return etree.QName(el).localname


def _children(el: etree._Element) -> list[etree._Element]:
    return [c for c in el if isinstance(c.tag, str)]


_SCRIPT_TAGS = {"msup": ("sSup", ("sup",)),
                "msub": ("sSub", ("sub",)),
                "msubsup": ("sSubSup", ("sub", "sup"))}


def _is_empty(node: etree._Element) -> bool:
    """MathML 节点是否「空」（无子元素且无非空白文本）。MathType 常把 )² 编码成
    ) + msup(空base, 2)，空 base 直接转 <m:e/> 会渲成 ❑ 空槽。"""
    if _children(node):
        return False
    return not (node.text or "").strip()


def _build_script(tag: str, base_omml: list[etree._Element],
                  rest_nodes: list[etree._Element]) -> etree._Element:
    """构建 sSup/sSub/sSubSup。base_omml 是已转好的 OMML 元素列表（支持把
    前一个兄弟当 base，处理空 base 情形）。"""
    omml_tag, sub_names = _SCRIPT_TAGS[tag]
    s = _make(omml_tag)
    e = _make("e")
    for el in base_omml:
        e.append(el)
    s.append(e)
    for name, node in zip(sub_names, rest_nodes):
        s.append(_wrap(name, [node]))
    return s


def _find_mtable(node: etree._Element) -> etree._Element | None:
    """node 是 mtable，或仅包裹单个 mtable 的 mrow → 返回该 mtable，否则 None。
    用于把「{ + mtable」识别成分段/方程组。"""
    if _local(node) == "mtable":
        return node
    if _local(node) == "mrow":
        ch = _children(node)
        if len(ch) == 1:
            return _find_mtable(ch[0])
    return None


def _is_brace_run(el: etree._Element) -> bool:
    """el 是否一个内容为 '{' 的 OMML run（前置左花括号，需被定界符吸收）。"""
    if _local(el) != "r":
        return False
    ts = [c for c in el if _local(c) == "t"]
    return len(ts) == 1 and (ts[0].text or "").strip() == "{"


def _build_eqarr(mtable: etree._Element, beg_chr: str | None) -> etree._Element:
    """mtable → m:d(beg_chr 定界) 包 m:eqArr，每个 mtr 一行（mtd 内容顺序拼接）。
    beg_chr 为 None 时不加定界符，直接返回 m:eqArr。"""
    eqarr = _make("eqArr")
    for mtr in _children(mtable):
        if _local(mtr) != "mtr":
            raise UnsupportedMathML("mtable 仅支持 mtr/mtd")
        row_nodes: list[etree._Element] = []
        for mtd in _children(mtr):
            if _local(mtd) != "mtd":
                raise UnsupportedMathML("mtable 仅支持 mtr/mtd")
            row_nodes.extend(_children(mtd))
        row_e = _make("e")
        for omml in _convert_nodes(row_nodes):
            row_e.append(omml)
        eqarr.append(row_e)
    if beg_chr is None:
        return eqarr
    d = _make("d")
    dpr = _make("dPr", d)
    bc = _make("begChr", dpr); bc.set(f"{{{_M}}}val", beg_chr)
    ec = _make("endChr", dpr); ec.set(f"{{{_M}}}val", "")  # 仅左括号
    e = _make("e", d)
    e.append(eqarr)
    return d


def _convert_nodes(nodes: list[etree._Element]) -> list[etree._Element]:
    """把一串 MathML 节点转成一串 OMML 元素（mrow 在此自然摊平）。

    - 脚本（msup/msub/msubsup）：若 base 为空且前面已有输出，借前一个元素当 base
      （还原 )⁴ / )² 这类「上标挂在前一字符」）。
    - mtable（分段/方程组）：转 m:eqArr；若前一个输出是 '{' run 则吸收为左花括号定界。
    """
    out: list[etree._Element] = []
    for n in nodes:
        tag = _local(n)
        if tag in _SCRIPT_TAGS:
            ch = _children(n)
            need = 2 if tag != "msubsup" else 3
            if len(ch) != need:
                raise UnsupportedMathML(f"{tag} 需 {need} 子节点")
            if _is_empty(ch[0]) and out:
                base = [out.pop()]            # 空 base → 借前一个兄弟
            else:
                base = _convert_nodes([ch[0]])
            out.append(_build_script(tag, base, ch[1:]))
            continue

        mtable = _find_mtable(n)
        if mtable is not None:
            beg = None
            if out and _is_brace_run(out[-1]):
                out.pop()                     # 吸收前置 '{'
                beg = "{"
            out.append(_build_eqarr(mtable, beg))
            continue

        out.extend(_convert_one(n))
    return out


def _wrap(tag: str, nodes: list[etree._Element]) -> etree._Element:
    """建 m:<tag> 容器，把 nodes 转换后的 OMML 塞进去（用于 e/num/den/sup/sub/deg）。"""
    box = _make(tag)
    for omml in _convert_nodes(nodes):
        box.append(omml)
    return box


def _convert_one(el: etree._Element) -> list[etree._Element]:
    """转单个 MathML 元素 → OMML 元素列表。未知构造抛 UnsupportedMathML。"""
    tag = _local(el)

    if tag in ("mi", "mn", "mo"):
        return [_run(el.text or "")]
    if tag == "mtext":
        return [_run(el.text or "", normal=True)]

    if tag in ("mrow", "mstyle"):
        # mstyle 仅承载样式属性，结构上透明；mrow 直接摊平
        return _convert_nodes(_children(el))

    if tag == "mfrac":
        ch = _children(el)
        if len(ch) != 2:
            raise UnsupportedMathML("mfrac 需 2 子节点")
        f = _make("f")
        _make("fPr", f)  # 默认分数（bar）
        num = _wrap("num", [ch[0]]); den = _wrap("den", [ch[1]])
        f.append(num); f.append(den)
        return [f]

    # msup/msub/msubsup 在 _convert_nodes 处理（需访问前一个兄弟以修空 base）

    if tag == "msqrt":
        rad = _make("rad")
        rpr = _make("radPr", rad)
        deg_hide = _make("degHide", rpr); deg_hide.set(f"{{{_M}}}val", "1")
        _make("deg", rad)  # 空 deg
        rad.append(_wrap("e", _children(el)))
        return [rad]

    if tag == "mroot":
        ch = _children(el)
        if len(ch) != 2:
            raise UnsupportedMathML("mroot 需 2 子节点")
        rad = _make("rad")
        rad.append(_wrap("deg", [ch[1]]))
        rad.append(_wrap("e", [ch[0]]))
        return [rad]

    if tag == "mover":
        ch = _children(el)
        if len(ch) != 2:
            raise UnsupportedMathML("mover 需 2 子节点")
        if el.get("accent") not in ("true", "1"):
            raise UnsupportedMathML("mover 仅支持 accent")
        over = ch[1]
        chr_ = (over.text or "").strip()
        acc = _make("acc")
        accpr = _make("accPr", acc)
        if chr_:
            c = _make("chr", accpr); c.set(f"{{{_M}}}val", chr_)
        acc.append(_wrap("e", [ch[0]]))
        return [acc]

    raise UnsupportedMathML(f"未覆盖元素: {tag}")


def _safe_xml_parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True)


def _strip_mathml_ns(xml: str) -> etree._Element:
    """解析 MathML 字符串为根元素。库里存的 mathml 可能不带命名空间，统一按
    localname 处理，所以这里不依赖命名空间。"""
    raw = xml.encode("utf-8") if isinstance(xml, str) else xml
    root = etree.fromstring(raw, parser=_safe_xml_parser())
    if root.getroottree().docinfo.doctype or any(
        isinstance(n, etree._Entity) for n in root.iter()
    ):
        raise UnsupportedMathML("禁止 DOCTYPE 或外部/自定义实体引用")
    return root


def mathml_to_omml(mathml_xml: str) -> etree._Element | None:
    """把 MathML 转成 <m:oMath> 元素（可直接 append 进 docx 段落）。

    成功返回 m:oMath 元素；遇到未覆盖构造 / 解析异常返回 None（上层回退 OLE）。
    """
    try:
        root = _strip_mathml_ns(mathml_xml)
        if _local(root) != "math":
            return None
        omath = _make("oMath")
        for omml in _convert_nodes(_children(root)):
            omath.append(omml)
        if len(omath) == 0:
            return None
        return omath
    except UnsupportedMathML:
        return None
    except Exception:  # noqa: BLE001 — 任何意外都回退，绝不让导出崩
        return None
