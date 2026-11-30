# Ported from jure/mathtype_to_mathml lib/mathtype_to_mathml/mover.rb @db2030b1
"""mover：把 MTEF AST 里 SUP/SUB/SUBSUP 模板的 base 从「模板前/后的 sibling」挪进模板内。

MathType 把 sub/sup 当作独立对象（base 在外、sup 在内 slot），
但 MathML <msup>/<msub>/<msubsup> 把 base 嵌进元素子节点。

XSL `subsup.xsl` 期望 SUP 模板有 3 个 slot（slot[1]=base, slot[2]=sub-placeholder NULL, slot[3]=sup），
但 parser 直译 MTEF v5 后 SUP 模板只有 2 个 slot（NULL + 真 sup 内容）。
Mover 在 XSL 之前把 base 挪到 tmpl 第一个 slot 之前作为新 slot，对齐 XSL 的索引。

参考 jure/mathtype_to_mathml 的实现，调用顺序：parser → ast_to_xml → mover → XSLT。
"""
from __future__ import annotations

from copy import deepcopy

from lxml import etree

_SUBSUP_SELECTORS = ("tmSUP", "tmSUB", "tmSUBSUP")
_PARENS_SELECTORS = (
    "tmPARENS", "tmBRACK", "tmBRACE",
    "tmOBRACK", "tmOBRACE", "tmHBRACK", "tmHBRACE",
)

# fence 字符（MTEF mt_code_value 十六进制字符串形式）
_OPEN_PAREN_CODES = ("0x0028", "0x005B", "0x007B")
_CLOSE_PAREN_CODES = ("0x0029", "0x005D", "0x007D")
_OPEN_TO_CLOSE = {
    "0x0028": "0x0029",
    "0x005B": "0x005D",
    "0x007B": "0x007D",
}


def _selector_of(tmpl: etree._Element) -> str | None:
    sel = tmpl.find("selector")
    return sel.text if sel is not None else None


def _variation_texts(tmpl: etree._Element) -> set[str]:
    return {v.text for v in tmpl.findall("variation") if v.text}


def _mt_code_of(elem: etree._Element) -> str | None:
    """char 节点的 mt_code_value 文本，非 char 返回 None。"""
    if elem.tag != "char":
        return None
    mc = elem.find("mt_code_value")
    return mc.text if mc is not None else None


def _is_paren_tmpl(elem: etree._Element) -> bool:
    return elem.tag == "tmpl" and _selector_of(elem) in _PARENS_SELECTORS


def _move_until_mt_code(elements: list[etree._Element], close_code: str,
                        new_parent: etree._Element) -> None:
    """按顺序把 elements 挪进 new_parent，直到遇到 mt_code_value == close_code 的 char（含该 char）。

    参考 jure mover.rb `move_until_mt_code`。
    """
    for el in elements:
        new_parent.append(el)  # lxml: append 自动从原 parent 拆下
        if _mt_code_of(el) == close_code:
            break


def _move_paren(siblings: list[etree._Element], new_parent: etree._Element) -> None:
    """siblings[0] 是开括号 char，把开括号到对应闭括号区间全挪进 new_parent。

    参考 jure mover.rb `move_paren`。
    """
    if not siblings:
        return
    open_code = _mt_code_of(siblings[0])
    close_code = _OPEN_TO_CLOSE.get(open_code or "")
    if close_code:
        _move_until_mt_code(siblings, close_code, new_parent)


class Mover:
    """把 MTEF AST 里 SUP/SUB/SUBSUP 的 base 挪进模板。

    用法：Mover(tree_elem).move()，直接修改 tree_elem 树形结构。

    参考 jure/mathtype_to_mathml mover.rb：本实现保留 `last_preceding_siblings`
    状态，保证连续多个 sub/sup 模板不会重复挪同一批 sibling。
    """

    def __init__(self, tree: etree._Element) -> None:
        self._tree = tree
        # 已被前一次挪过的 preceding siblings：set 存 element 身份
        self._last_preceding: set[int] = set()

    def move(self) -> None:
        self._move_following_subsup()
        self._move_preceding_subsup()
        self._invert_char_embell()

    # ── following：普通 SUP/SUB/SUBSUP（base 在模板前）──

    def _new_preceding_siblings(self, el: etree._Element) -> list[etree._Element]:
        all_sibs = el.xpath("preceding-sibling::tmpl | preceding-sibling::char")
        new = [s for s in all_sibs if id(s) not in self._last_preceding]
        self._last_preceding = {id(s) for s in all_sibs}
        return new

    def _move_following_subsup(self) -> None:
        targets = []
        for tmpl in self._tree.iter("tmpl"):
            if _selector_of(tmpl) not in _SUBSUP_SELECTORS:
                continue
            if "tvSU_PRECEDES" in _variation_texts(tmpl):
                continue
            targets.append(tmpl)

        for tmpl in targets:
            siblings = self._new_preceding_siblings(tmpl)
            if not siblings:
                continue

            new_slot = etree.Element("slot")

            last = siblings[-1]
            if _mt_code_of(last) in _CLOSE_PAREN_CODES:
                # 反向 take_while: 从后往前收,直到下一个 sibling(更接近 tmpl 的)是开括号为止
                taken = []
                for sib in reversed(siblings):
                    taken.append(sib)
                    nxt = sib.getnext()
                    if nxt is not None and _mt_code_of(nxt) in _OPEN_PAREN_CODES:
                        break
                seg = list(reversed(taken))
                _move_paren(seg, new_slot)
            elif _is_paren_tmpl(last):
                new_slot.append(last)  # 整个 fence tmpl 挪进去
            else:
                new_slot.append(last)

            # 插入到 tmpl 第一个 slot 之前
            first_slot = tmpl.find("slot")
            if first_slot is not None:
                first_slot.addprevious(new_slot)
            else:
                tmpl.append(new_slot)

    # ── preceding：tvSU_PRECEDES variation 的 SUP/SUB/SUBSUP（base 在模板后）──

    def _new_following_siblings(self, el: etree._Element) -> list[etree._Element]:
        return el.xpath("following-sibling::tmpl | following-sibling::char")

    def _move_preceding_subsup(self) -> None:
        targets = []
        for tmpl in self._tree.iter("tmpl"):
            if _selector_of(tmpl) not in _SUBSUP_SELECTORS:
                continue
            if "tvSU_PRECEDES" not in _variation_texts(tmpl):
                continue
            targets.append(tmpl)

        for tmpl in targets:
            siblings = self._new_following_siblings(tmpl)
            if not siblings:
                continue

            new_slot = etree.Element("slot")

            first = siblings[0]
            if _mt_code_of(first) in _OPEN_PAREN_CODES:
                # 取从开括号开始,直到下一个是闭括号为止的连续段
                taken = []
                for sib in reversed(siblings):
                    taken.append(sib)
                    nxt = sib.getnext()
                    if nxt is not None and _mt_code_of(nxt) in _CLOSE_PAREN_CODES:
                        break
                seg = list(reversed(taken))
                _move_paren(seg, new_slot)
            elif _is_paren_tmpl(first):
                new_slot.append(first)
            else:
                new_slot.append(first)

            first_slot = tmpl.find("slot")
            if first_slot is not None:
                first_slot.addprevious(new_slot)
            else:
                tmpl.append(new_slot)

    # ── embell 反转：<char><embellishment_list>…</embellishment_list></char>
    #    → <embell><char>(clone w/o embell)</char><embell>名称</embell></embell>
    #
    # parser 把 char 的修饰符放进 `<embellishment_list>`，内含 0+ 个 <embell>名称</embell>
    # 子节点（parser.py embell 分支）。反转后包装标签必须叫 `embell`，才能命中
    # xsl/embellishment.xsl 里 `embell[embell='embXXX']` 模板（XSLT 移植自 jure，
    # 用的就是 `embell`）。renamed → <embell><char>base</char><embell>名称</embell></embell>。

    def _invert_char_embell(self) -> None:
        for ch in list(self._tree.iter("char")):
            embell_list = ch.find("embellishment_list")
            if embell_list is None:
                continue
            parent = ch.getparent()
            if parent is None:
                continue

            # 守卫：list 里没有真正的 <embell> 类型子节点（仅 end，即未知/未解析的
            # 修饰符）时不反转——直接摘掉空 list，保留 base char，避免被吞字。
            if embell_list.find("embell") is None:
                ch.remove(embell_list)
                continue

            idx = parent.index(ch)

            # 克隆 char 但去掉 embellishment_list 子节点
            char_clone = deepcopy(ch)
            for el in char_clone.findall("embellishment_list"):
                char_clone.remove(el)

            # embell_list 从原 char 拆下,把克隆 char 放它里面作为第一个子,
            # 并把包装标签改名 embellishment_list → embell 以对齐 XSLT 模板。
            ch.remove(embell_list)
            embell_list.tag = "embell"
            embell_list.insert(0, char_clone)

            # 用反转后的 <embell> 替换原 char 的位置
            parent.remove(ch)
            parent.insert(idx, embell_list)
