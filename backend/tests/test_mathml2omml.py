"""MathML→OMML 转换器单测。覆盖 run/分数/上下标/空 base 借位/根式/方程组，
以及未支持构造回退 None。"""
from lxml import etree

from paper_splitter.services.mathml2omml import mathml_to_omml

_M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _q(tag: str) -> str:
    return f"{{{_M}}}{tag}"


def _texts(om: etree._Element) -> list[str]:
    return [t.text for t in om.iter(_q("t"))]


def test_simple_runs():
    om = mathml_to_omml("<math><mi>x</mi><mo>=</mo><mn>1</mn></math>")
    assert om is not None
    assert etree.QName(om).localname == "oMath"
    assert _texts(om) == ["x", "=", "1"]


def test_fraction():
    om = mathml_to_omml("<math><mfrac><mn>1</mn><mn>2</mn></mfrac></math>")
    assert om is not None
    f = om.find(_q("f"))
    assert f is not None
    assert f.find(_q("num")).find(_q("r")).find(_q("t")).text == "1"
    assert f.find(_q("den")).find(_q("r")).find(_q("t")).text == "2"


def test_superscript():
    om = mathml_to_omml("<math><msup><mi>x</mi><mn>2</mn></msup></math>")
    ssup = om.find(_q("sSup"))
    assert ssup is not None
    assert ssup.find(_q("e")).find(_q("r")).find(_q("t")).text == "x"
    assert ssup.find(_q("sup")).find(_q("r")).find(_q("t")).text == "2"


def test_empty_base_superscript_borrows_previous():
    """MathType 把 )⁴ 编码成 ) + msup(空base,4)；空 base 应借前一个 ) 作 base,
    不得留空 <m:e/>（会渲成 ❑ 空槽）。"""
    om = mathml_to_omml(
        "<math><mo>)</mo><msup><mrow/><mn>4</mn></msup></math>"
    )
    assert om is not None
    # 顶层不应再有裸 ')' run（被 sSup 的 base 吸收）
    ssup = om.find(_q("sSup"))
    assert ssup is not None
    base = ssup.find(_q("e"))
    assert len(base) > 0, "base 不应为空"
    assert base.find(_q("r")).find(_q("t")).text == ")"
    # 全文档无空 m:e
    assert all(len(e) > 0 for e in om.iter(_q("e")))


def test_sqrt():
    om = mathml_to_omml("<math><msqrt><mn>2</mn></msqrt></math>")
    rad = om.find(_q("rad"))
    assert rad is not None
    assert rad.find(_q("e")).find(_q("r")).find(_q("t")).text == "2"


def test_mtable_system_with_brace():
    """{ + mtable → 左花括号定界 + 方程组（每 mtr 一行）。"""
    om = mathml_to_omml(
        "<math><mo>{</mo><mtable>"
        "<mtr><mtd><mn>1</mn></mtd></mtr>"
        "<mtr><mtd><mn>2</mn></mtd></mtr>"
        "</mtable></math>"
    )
    assert om is not None
    d = om.find(_q("d"))
    assert d is not None, "应有定界符 m:d"
    assert d.find(_q("dPr")).find(_q("begChr")).get(_q("val")) == "{"
    eqarr = d.find(_q("e")).find(_q("eqArr"))
    assert eqarr is not None
    rows = eqarr.findall(_q("e"))
    assert len(rows) == 2
    # 前置 '{' run 已被吸收,顶层无裸花括号 run
    assert "{" not in _texts(om) or _texts(om).count("{") == 0


def test_mtext_normal():
    om = mathml_to_omml("<math><mtext>abc</mtext></math>")
    r = om.find(_q("r"))
    assert r.find(_q("rPr")).find(_q("nor")) is not None
    assert r.find(_q("t")).text == "abc"


def test_unsupported_returns_none():
    # munderover 未覆盖 → 回退 None（上层用 OLE）
    om = mathml_to_omml(
        "<math><munderover><mo>&#x2211;</mo><mn>0</mn><mn>9</mn></munderover></math>"
    )
    assert om is None


def test_non_math_root_returns_none():
    assert mathml_to_omml("<mrow><mn>1</mn></mrow>") is None


def test_namespaced_mathml():
    """带 MathML 命名空间的输入也能转（按 localname 处理）。"""
    om = mathml_to_omml(
        '<math xmlns="http://www.w3.org/1998/Math/MathML"><mn>5</mn></math>'
    )
    assert om is not None
    assert _texts(om) == ["5"]
