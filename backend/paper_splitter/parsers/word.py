import re
from dataclasses import dataclass, field
from pathlib import Path
from docx import Document
from docx.oxml.ns import qn
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph
from lxml import etree
from ulid import ULID
from paper_splitter.parsers.question_numbers import detect
from paper_splitter.services.omml2mathml import omml_to_mathml
from paper_splitter.services.mtef_to_mathml import convert_to_mathml

ANSWER_REGION_RE = re.compile(
    r'^\s*(参考答案|参考解答|答\s*案|答案与解析|解答|Answer\s*Key|Answers)\s*[:：]?\s*$'
)

# 大题分节标题正则
# 形态 A: "一、选择题" / "二、填空题" / "三、解答题" / "四、计算题"
# 分隔符兼容: 中文顿号 、(U+3001) / 半角顿号 ､(U+FF64, 密云卷源文档样式) / 半角点 . / 全角点 ．
_SECTION_HEADER_A = re.compile(
    r'^[一二三四五六七八九十]\s*[、､\.．]\s*(选择|填空|解答|计算)题'
)
# 形态 B: "第一部分" / "第二部分（...）"
_SECTION_HEADER_B = re.compile(
    r'^第\s*[一二三四五六七八九十]\s*部分'
)

# 考生须知/注意事项前言标题。命中后到首个 section_header 前的内容整体跳过:
# 须知里的 `1． 2． …` 说明项形态与题号一致,会被误切成题块(丰台卷)。
_NOTICE_HEADER_RE = re.compile(r'^\s*(考生须知|注意事项)\s*[:：]?\s*$')

# 应试提示「(考生务必)将答案答在答题卡/纸上,在试卷上作答无效」。北京高三二模卷常把它
# 作为独立段落黏在末题(压轴题)正文尾,需整段丢弃,不并入题块、不产出块。短语唯一,
# 不会误伤正文(数学题正文不会出现「将答案答在答题卡…作答无效」)。
_EXAM_NOTICE_RE = re.compile(r'将答案答在答题[卡纸].*作答无效')


def _has_unclosed_paren(text: str) -> bool:
    """文本是否含未闭合的左括号(全角（/半角()。

    用于识别被 Word 断行拆成两段的 section_header:
    首段如「三、解答题（共…第」括号未闭合,续段以「…)」补全。
    """
    opens = text.count('（') + text.count('(')
    closes = text.count('）') + text.count(')')
    return opens > closes

# 选择题选项段：A. ... B. ... C. ... D. 序列。
# 用于段内强制把所有 wp:inline 图当作行内小图，
# 避免选项配图刚好高于 0.5 inch 阈值时被错放到块图区。
_MCQ_OPTIONS_RE = re.compile(
    r'(?<![A-Za-z])A[\.．].{0,200}?'
    r'(?<![A-Za-z])B[\.．].{0,200}?'
    r'(?<![A-Za-z])C[\.．].{0,200}?'
    r'(?<![A-Za-z])D[\.．]?',
    re.DOTALL,
)


def _is_mcq_options_paragraph(para_elem) -> bool:
    """段落是否为选择题"A. B. C. D."选项段。

    判定基于段落 w:t 文本（忽略公式占位、图片等）。匹配则该段所有
    wp:inline 图都按"行内选项小图"处理,不进入块图区。
    """
    if para_elem is None:
        return False
    text = ''.join(t.text or '' for t in para_elem.iter('{%s}t' % NS['w']))
    return bool(_MCQ_OPTIONS_RE.search(text))


def is_section_header(line: str) -> bool:
    s = line.lstrip()
    return bool(_SECTION_HEADER_A.match(s) or _SECTION_HEADER_B.match(s))


def _section_header_kind(line: str) -> str | None:
    """识别 section_header 的类型: '选择' / '填空' / '解答' / '计算' / None。

    路线 4·section-aware fill blanks 状态机用,
    `二、填空题` → '填空' (打开), `三、解答题` → '解答' (关闭)。
    """
    s = line.lstrip()
    m = _SECTION_HEADER_A.match(s)
    return m.group(1) if m else None


# 形态 ②:（ 1 ）A	（ 2 ）D ...
_PATTERN_PAREN = re.compile(r'（\s*(\d+)\s*）\s*([^（]+?)(?=（\s*\d+\s*）|$)')

# 路线 4·section-aware: 填空 section 内的宽松 paren 抽取
# 与 _PATTERN_PAREN 相比, content 部分用 .*? 替代 [^（]+?, 允许内嵌 paren
# (如 "（12）（答案不唯一）"中 12 的 content 是 "（答案不唯一）")
_PATTERN_PAREN_LOOSE = re.compile(
    r'（\s*(\d+)\s*）\s*(.*?)(?=（\s*\d+\s*）|$)', re.DOTALL,
)


def _parse_paren_answers(segment: str) -> list[dict]:
    """命中且题号连续递增(允许跳 1-2 个)才返回列表。"""
    matches = _PATTERN_PAREN.findall(segment)
    if len(matches) < 3:
        return []
    nums = [int(n) for n, _ in matches]
    # (\d+) 保证 n 必为数字,不再重复 isdigit 过滤
    for a, b in zip(nums, nums[1:]):
        if b - a not in (1, 2, 3):
            return []
    return [{"num": n, "content_text": t.strip()} for n, (_, t) in zip(nums, matches)]


def _parse_paren_answers_loose(segment: str, min_count: int = 1) -> list[dict]:
    """填空 section 专用: 宽松 paren 抽取, 允许 content 内含 `（...）` 文本。

    与 _parse_paren_answers 区别:
    - regex 用 .*? 替代 [^（]+?, content 可跨 paren
    - min_count 默认 1 (填空段允许只有 1 个 (N))

    仅在主循环 in_fill_blanks_section + paren_scope='sub' 时调用,
    避免误命中解答题段内的 (1)(2)(3) sub items。

    守卫: 段首必须是 `（数字）`, 否则不触发——避免海淀类
    `15．16．（1）不能；（2）4` 多题混排段被误抓成 group [1,2]。
    """
    if _PATTERN_PAREN_LOOSE.match(segment.lstrip()) is None:
        return []
    matches = _PATTERN_PAREN_LOOSE.findall(segment)
    if len(matches) < min_count:
        return []
    nums = [int(n) for n, _ in matches]
    for a, b in zip(nums, nums[1:]):
        if b - a not in (1, 2, 3):
            return []
    return [{"num": n, "content_text": t.strip()} for n, (_, t) in zip(nums, matches)]


# 解答题 main answer 首段模板
# 命中即视为 main answer block 首段, 不抓内部 (1)(2)(3) 作 group。
_MAIN_ANSWER_HEAD = re.compile(
    r'^\s*(?:'
    r'[（(]\s*(?P<paren_score>\d+)\s*[）)]\s*[（(]\s*共\s*\d+\s*分'  # （N）（共xx分）
    r'|(?P<dot_label>\d+)\s*[．.]\s*[【\[]\s*答案'                  # N.【答案】
    r'|[（(]\s*(?P<paren_label>\d+)\s*[）)]\s*[【\[]\s*答案'         # （N）【答案】
    r')'
)


def _detect_main_answer_head(text: str) -> int | None:
    """识别解答题答案首段, 返回题号 N 或 None。

    用于 region=='answer' 主循环里优先于 _parse_paren_answers,
    避免段首 main 题号被识别为 sub 后整段被吞。
    """
    m = _MAIN_ANSWER_HEAD.match(text)
    if m is None:
        return None
    for g in ('paren_score', 'dot_label', 'paren_label'):
        v = m.group(g)
        if v is not None:
            return int(v)
    return None


# 形态 ③: 9.xxx 10.yyy  11.zzz (数字起始, 非 "（数字）" 形式)
_PATTERN_DOT = re.compile(r'(?<![（\d])(\d+)\.\s*(.+?)(?=\s+\d+\.|\s*$)')

# 填空 section 专用: 接全角句点 ．/半角 .,题号间允许任意空白(\s 含 \t),
# 不强制 \s+ (允许相邻直接 `13．50\t\t14．`, 内嵌 0 个空白也行)。
_PATTERN_DOT_LOOSE = re.compile(
    r'(?<![（\d])(\d+)[．.]\s*(.*?)(?=\s*\d+[．.]|\s*$)', re.DOTALL,
)


def _parse_dot_answers(segment: str) -> list[dict]:
    """命中且题号连续递增(允许跳 1-2 个)才返回列表。"""
    matches = _PATTERN_DOT.findall(segment.strip())
    if len(matches) < 3:
        return []
    nums = [int(n) for n, _ in matches]
    # 连续递增(相邻差 ∈ {1, 2, 3})
    for a, b in zip(nums, nums[1:]):
        if b - a not in (1, 2, 3):
            return []
    return [{"num": n, "content_text": t.strip()} for n, (_, t) in zip(nums, matches)]


def _parse_dot_answers_loose(segment: str, min_count: int = 2) -> list[dict]:
    """填空 section 专用: 宽松 dot 抽取, 题号间允许任意空白, 全角/半角句点。

    与 _parse_dot_answers 区别:
    - regex 接 `[．.]` (全角 + 半角)
    - lookahead `(?=\\s*\\d+[．.]|\\s*$)`, 不强求 `\\s+` (允许 `13．50\\t\\t14．`)
    - min_count 默认 2 (填空段允许只有 2 题并排)

    仅在主循环 in_fill_blanks_section 时调用,避免误命中解答题正文里的
    "1. 步骤... 2. 结论..."。

    守卫: 段首 lstrip 后必须是 `\\d+[．.]`,否则不触发 -- 避免段中嵌套
    `... 3. ... 4. ...` 误命中。
    """
    stripped = segment.lstrip()
    if _PATTERN_DOT_LOOSE.match(stripped) is None:
        return []
    matches = _PATTERN_DOT_LOOSE.findall(stripped)
    if len(matches) < min_count:
        return []
    nums = [int(n) for n, _ in matches]
    for a, b in zip(nums, nums[1:]):
        if b - a not in (1, 2, 3):
            return []
    return [{"num": n, "content_text": t.strip()} for n, (_, t) in zip(nums, matches)]


# 命名空间（lxml 用）
NS = {
    'w':  'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'm':  'http://schemas.openxmlformats.org/officeDocument/2006/math',
    'o':  'urn:schemas-microsoft-com:office:office',
    'v':  'urn:schemas-microsoft-com:vml',
    'r':  'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'a':  'http://schemas.openxmlformats.org/drawingml/2006/main',
    'wp': 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
    'mc': 'http://schemas.openxmlformats.org/markup-compatibility/2006',
}

# Unicode 上下标映射 —— 用于把 docx <w:vertAlign> run 文本转成纯文本可视的上下标
_SUPERSCRIPT_MAP = {
    '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴',
    '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹',
    '+': '⁺', '-': '⁻', '=': '⁼', '(': '⁽', ')': '⁾',
    'a': 'ᵃ', 'b': 'ᵇ', 'c': 'ᶜ', 'd': 'ᵈ', 'e': 'ᵉ',
    'f': 'ᶠ', 'g': 'ᵍ', 'h': 'ʰ', 'i': 'ⁱ', 'j': 'ʲ',
    'k': 'ᵏ', 'l': 'ˡ', 'm': 'ᵐ', 'n': 'ⁿ', 'o': 'ᵒ',
    'p': 'ᵖ', 'r': 'ʳ', 's': 'ˢ', 't': 'ᵗ', 'u': 'ᵘ',
    'v': 'ᵛ', 'w': 'ʷ', 'x': 'ˣ', 'y': 'ʸ', 'z': 'ᶻ',
}

_SUBSCRIPT_MAP = {
    '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄',
    '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉',
    '+': '₊', '-': '₋', '=': '₌', '(': '₍', ')': '₎',
    'a': 'ₐ', 'e': 'ₑ', 'h': 'ₕ', 'i': 'ᵢ', 'j': 'ⱼ',
    'k': 'ₖ', 'l': 'ₗ', 'm': 'ₘ', 'n': 'ₙ', 'o': 'ₒ',
    'p': 'ₚ', 'r': 'ᵣ', 's': 'ₛ', 't': 'ₜ', 'u': 'ᵤ',
    'v': 'ᵥ', 'x': 'ₓ',
}


def _apply_vertalign(text: str, kind: str | None) -> str:
    """把 run 文本按 vertAlign 类型转换。

    - kind='superscript' / 'subscript' 且全部字符在映射表 → Unicode 拼接
    - 任一字符不在映射表 → 整段降级为 ^x / ^{xx} 或 _x / _{xx}
    - 其他 kind 值（None / 'baseline' 等）→ 原文返回
    """
    if kind == 'superscript':
        table = _SUPERSCRIPT_MAP
        prefix = '^'
    elif kind == 'subscript':
        table = _SUBSCRIPT_MAP
        prefix = '_'
    else:
        return text
    if all(ch in table for ch in text):
        return ''.join(table[ch] for ch in text)
    return f'{prefix}{text}' if len(text) == 1 else f'{prefix}{{{text}}}'


def _vertalign_of(t_elem: etree._Element) -> str | None:
    """读 <w:t> 父 <w:r> 的 <w:rPr>/<w:vertAlign w:val="..."/>。

    返回 'superscript' / 'subscript' / 'baseline' / 其他自定义值；
    父非 w:r、无 rPr、无 vertAlign、w:vertAlign 无 w:val 属性、或孤儿 t 元素 → None。
    """
    r = t_elem.getparent()
    if r is None:
        return None
    rqn = etree.QName(r)
    if rqn.namespace != NS['w'] or rqn.localname != 'r':
        return None
    rpr = r.find(f'{{{NS["w"]}}}rPr')
    if rpr is None:
        return None
    va = rpr.find(f'{{{NS["w"]}}}vertAlign')
    if va is None:
        return None
    return va.get(f'{{{NS["w"]}}}val')


# 段落内部公式占位的临时 marker（走完本段后会被替换成 ⟦F{i}⟧）
_MARKER = '\x00F\x00'


def _xp(elem, expr: str):
    """绕过 python-docx BaseOxmlElement.xpath（不支持 namespaces kwarg）。"""
    return etree.XPath(expr, namespaces=NS)(elem)


def is_answer_region_marker(line: str) -> bool:
    return bool(ANSWER_REGION_RE.match(line))


@dataclass
class ParsedBlock:
    region: str                        # question | answer
    type: str                          # structured | image
    original_number: int | None
    order_in_region: int
    content_text: str = ""
    content_json: str | None = None
    image_path: str | None = None
    image_meta: list[dict] = field(default_factory=list)
    confidence: float = 1.0
    fallback_reason: str | None = None
    formulas: list[dict] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    answer_items: list[dict] = field(default_factory=list)  # 新增


# ── XML 遍历 ────────────────────────────────────────────────────────────────

def _is_formula_root(elem) -> str | None:
    """判定是否公式顶层节点；返回 'ole' / 'omml' 或 None。"""
    qn_ = etree.QName(elem)
    if qn_.namespace == NS['w'] and qn_.localname in ('object', 'pict'):
        # 仅当内部有 OLEObject 才视为公式（普通 pict 可能是图片）
        if _xp(elem, './/o:OLEObject'):
            return 'ole'
    if qn_.namespace == NS['m'] and qn_.localname in ('oMath', 'oMathPara'):
        return 'omml'
    return None


class _EqParser:
    """递归解析 Word EQ 域指令，渲染为可读 unicode 文本。

    覆盖语料实际出现的 switch：\\f 分式、\\r 根号、\\b 括号(+\\lc/\\rc/\\bc)、
    \\a 数组(+\\al/\\co/\\vs 等格式修饰)。未知 switch 退化为其括号内容拼接，
    不丢字符（正确性优先于覆盖率）。EQ 域无图片，文本是唯一不丢内容的途径。
    """

    _MATCH = {'(': ')', '[': ']', '{': '}', '<': '>'}

    def __init__(self, s: str):
        self.s = s
        self.i = 0

    def _peek(self) -> str:
        return self.s[self.i] if self.i < len(self.s) else ''

    def parse_seq(self, stop: str = '') -> str:
        out: list[str] = []
        while self.i < len(self.s):
            c = self.s[self.i]
            if stop and c in stop:
                break
            if c == '\\':
                out.append(self._switch())
            elif c == '(':
                out.append(''.join(self._group()))
            else:
                out.append(c)
                self.i += 1
        return ''.join(out)

    def _name(self) -> str:
        self.i += 1  # 跳过反斜杠
        j = self.i
        while j < len(self.s) and self.s[j].isalpha():
            j += 1
        name = self.s[self.i:j]
        self.i = j
        return name

    def _skip_int(self) -> None:
        while self.i < len(self.s) and self.s[self.i].isdigit():
            self.i += 1

    def _group(self) -> list[str]:
        """当前字符为 '('，返回顶层按 ',' 切分的已渲染 arg 列表。"""
        self.i += 1  # 跳过 '('
        args: list[str] = []
        while self.i < len(self.s):
            args.append(self.parse_seq(stop=',)'))
            c = self._peek()
            if c == ',':
                self.i += 1
                continue
            if c == ')':
                self.i += 1
            break
        return args

    def _bracket_char(self) -> str:
        """读 \\lc/\\rc/\\bc 之后的括号字符：可能是 \\X 转义或裸字符。"""
        if self._peek() == '\\':
            self.i += 1
        ch = self._peek()
        if ch:
            self.i += 1
        return ch

    @staticmethod
    def _wrap(expr: str) -> str:
        """含运算符/分隔符的分式操作数加括号消歧。"""
        if any(ch in expr for ch in '＋－﹣-+*/×÷，,；; '):
            return f'({expr})'
        return expr

    def _switch(self) -> str:
        name = self._name()
        if name == '':                         # \( \) \, 等转义字符
            ch = self._peek()
            if ch:
                self.i += 1
            return ch
        if name == 'f':                        # 分式
            args = self._group() if self._peek() == '(' else []
            if len(args) >= 2:
                return f'{self._wrap(args[0])}/{self._wrap(args[1])}'
            return '/'.join(args)
        if name == 'r':                        # 根号
            args = self._group() if self._peek() == '(' else []
            if len(args) >= 2:
                return f'{args[0]}√({args[1]})'
            if args:
                return f'√({args[0]})'
            return '√'
        if name == 'b':                        # 括号 / 数组外框
            left = right = ''
            while self._peek() == '\\':
                save = self.i
                nm = self._name()
                if nm == 'lc':
                    left = self._bracket_char()
                elif nm == 'rc':
                    right = self._bracket_char()
                elif nm == 'bc':
                    left = right = self._bracket_char()
                else:
                    self.i = save
                    break
            content = ''.join(self._group()) if self._peek() == '(' else ''
            if left and not right:
                right = self._MATCH.get(left, '')
            return f'{left}{content}{right}'
        if name == 'a':                        # 数组：行用 ',' 分隔
            while self._peek() == '\\':
                save = self.i
                nm = self._name()
                if nm in ('al', 'ac', 'ar', 'co', 'vs', 'hs', 'qc', 'ql', 'qr'):
                    self._skip_int()
                else:
                    self.i = save
                    break
            rows = self._group() if self._peek() == '(' else []
            return '；'.join(r for r in rows if r != '')
        # 其它 switch（\s 上下标、\o overstrike 等）：退化为括号内容拼接
        if self._peek() == '(':
            return ''.join(self._group())
        return ''


def _render_eq_field(instr: str) -> str:
    """把 Word EQ 域代码渲染为可读 unicode 文本；非 eq 域返回空串。"""
    m = re.match(r'\s*eq\b', instr, re.I)
    if not m:
        return ''
    return _EqParser(instr[m.end():]).parse_seq().strip()


def _walk_inline(para_elem, doc, formula_dir: Path | None) -> list[tuple[str, object]]:
    """按文档顺序返回 [('text', str) | ('formula', meta_dict), ...]。

    - 遇到 w:object(含 OLEObject) 或 m:oMath / m:oMathPara 即捕获整块作为公式
    - 公式子树内部的文本/图均不再递归
    - 选择题选项段（A. B. C. D.）内的 wp:inline 图强制按小图处理
    """
    out: list[tuple[str, object]] = []
    force_inline_img = _is_mcq_options_paragraph(para_elem)
    fld_stack: list[dict] = []   # Word 域栈：{'instr': [...], 'is_eq': bool, 'in_result': bool}

    def _eq_suppressed() -> bool:
        # 处于 eq 域的缓存结果区时跳过其 w:t（用解析后的 EQ 文本替代）
        return any(f['is_eq'] and f['in_result'] for f in fld_stack)

    def walk(elem):
        kind = _is_formula_root(elem)
        if kind is not None:
            meta = _build_formula_meta(elem, kind, doc, formula_dir)
            out.append(('formula', meta))
            return
        qn_ = etree.QName(elem)
        # Word EQ 域公式（fldChar begin..instrText..end）：拼接 instr 后渲染为文本
        if qn_.namespace == NS['w'] and qn_.localname == 'fldChar':
            t = elem.get(qn('w:fldCharType'))
            if t == 'begin':
                fld_stack.append({'instr': [], 'is_eq': False, 'in_result': False})
            elif t == 'separate' and fld_stack:
                f = fld_stack[-1]
                f['is_eq'] = bool(re.match(r'eq\b', ''.join(f['instr']).strip(), re.I))
                f['in_result'] = True
            elif t == 'end' and fld_stack:
                f = fld_stack.pop()
                rendered = _render_eq_field(''.join(f['instr']).strip())
                if rendered:
                    out.append(('text', rendered))
            return
        if qn_.namespace == NS['w'] and qn_.localname == 'instrText':
            if fld_stack:
                fld_stack[-1]['instr'].append(elem.text or '')
            return
        # w:drawing 内的 wp:inline 图——捕获为 formula 占位，阻止继续递归
        if qn_.namespace == NS['w'] and qn_.localname == 'drawing':
            meta = _build_inline_img_meta(elem, doc, formula_dir,
                                          force_inline=force_inline_img)
            if meta is not None:
                out.append(('formula', meta))
            return
        # 旧式 VML 图片 <w:pict>/<v:imagedata>(非 OLE 公式,OLE 已在 walk 顶部
        # 被 _is_formula_root 捕获)。内联小图捕获为占位,块级题图返回 None 交回
        # _extract_paragraph_images。mc:Fallback 内的 VML 是 mc:Choice(DrawingML)
        # 的等价回退,跳过其图片避免重复。
        # 注意:**不能** return —— VML 的 <v:textbox> 里可能含 "第N题图" 等标签文字
        # (题图集合块识别依赖它),必须继续递归进子树把这些 w:t 收进文本。
        if qn_.namespace == NS['w'] and qn_.localname == 'pict':
            if not _xp(elem, 'ancestor::mc:Fallback'):
                meta = _build_vml_inline_img_meta(elem, doc, formula_dir,
                                                  force_inline=force_inline_img)
                if meta is not None:
                    out.append(('formula', meta))
            for child in elem:
                walk(child)
            return
        if qn_.namespace == NS['w'] and qn_.localname == 't':
            if elem.text and not _eq_suppressed():
                va_kind = _vertalign_of(elem)
                text = (_apply_vertalign(elem.text, va_kind)
                        if va_kind in ('superscript', 'subscript')
                        else elem.text)
                out.append(('text', text))
            return
        if qn_.namespace == NS['w'] and qn_.localname == 'tab':
            out.append(('text', '\t'))
            return
        if qn_.namespace == NS['w'] and qn_.localname == 'br':
            out.append(('text', '\n'))
            return
        for child in elem:
            walk(child)

    for child in para_elem:
        walk(child)
    return out


# ── 媒体文件抽取 ─────────────────────────────────────────────────────────────

def _build_formula_meta(elem, kind: str, doc, formula_dir: Path | None) -> dict:
    xml_str = etree.tostring(elem, encoding='unicode')
    media = _extract_media(elem, doc, formula_dir) if formula_dir is not None else []
    mathml = omml_to_mathml(xml_str) if kind == 'omml' else None
    return {
        'kind': kind,
        'xml': xml_str,
        'media': media,
        'preview_png_path': None,   # Phase 2 用 wmf2svg lazy 转,该字段保留兜底位置
        'mathml': mathml,           # Phase 3:OMML 公式的 MathML(<math xmlns=...>...</math>)
    }


def _parse_wmf_placeable_bbox(blob: bytes) -> dict | None:
    """从 placeable WMF (Aldus APM) 头解析真实 bounding box。

    Header 22 字节布局（little-endian）:
      0-3   magic       D7 CD C6 9A
      4-5   handle      reserved
      6-13  bbox        left/top/right/bottom (int16, twips by default)
      14-15 inch        units per inch (uint16, 通常 1440=twips)
      16-19 reserved
      20-21 checksum

    返回 {'width_in': float, 'height_in': float, 'aspect': float}，
    非 placeable WMF 返回 None。
    """
    import struct
    if len(blob) < 22 or blob[:4] != b'\xd7\xcd\xc6\x9a':
        return None
    left, top, right, bottom = struct.unpack_from('<hhhh', blob, 6)
    inch = struct.unpack_from('<H', blob, 14)[0]
    if inch <= 0:
        return None
    w_units = right - left
    h_units = bottom - top
    if w_units <= 0 or h_units <= 0:
        return None
    return {
        'width_in': w_units / inch,
        'height_in': h_units / inch,
        'aspect': w_units / h_units,
    }


def _vml_dims_in(imagedata_elem) -> tuple[float, float] | None:
    """从 <v:imagedata> 祖先 <v:shape> 的 style 解析 (width_in, height_in)。

    VML 尺寸写在 shape 的 style 里(如 `width:230.2pt;height:70.9pt`),
    单位可能是 pt/in/px/cm/mm。两者齐备才返回,否则 None(交回块级路径)。
    """
    _factor = {'pt': 1 / 72, 'in': 1.0, 'px': 1 / 96, 'cm': 1 / 2.54, 'mm': 1 / 25.4}
    # 尺寸通常在直接父 <v:shape> 的 style；少数嵌套结构(v:group 等)写在更上层，
    # 故向上查找最近一个 style 里同时含 width/height 的祖先。
    node = imagedata_elem.getparent()
    while node is not None:
        style = node.get('style')
        if style:
            vals: dict[str, float] = {}
            for seg in style.split(';'):
                if ':' not in seg:
                    continue
                k, v = seg.split(':', 1)
                k = k.strip().lower()
                if k not in ('width', 'height'):
                    continue
                m = re.match(r'\s*([\d.]+)\s*(pt|in|px|cm|mm)?', v)
                if m:
                    vals[k] = float(m.group(1)) * _factor[(m.group(2) or 'pt').lower()]
            if 'width' in vals and 'height' in vals:
                return vals['width'], vals['height']
        node = node.getparent()
    return None


def _build_vml_inline_img_meta(pict_elem, doc, formula_dir: Path | None,
                               force_inline: bool = False) -> dict | None:
    """从旧式 <w:pict>/<v:imagedata>(VML)提取**内联小图**,返回 inline_img meta。

    与 _build_inline_img_meta(DrawingML 路径)对称:块级题图(height > 0.5in 或
    尺寸未知)返回 None,交回 _extract_paragraph_images 当块级图。
    force_inline=True(选项段)忽略阈值,全部按内联处理。
    """
    if formula_dir is None:
        return None
    imagedata = pict_elem.find('.//{%s}imagedata' % NS['v'])
    if imagedata is None:
        return None
    rid = imagedata.get(qn('r:id'))
    if not rid:
        return None
    dims = _vml_dims_in(imagedata)
    EMU_PER_INCH = 914400
    if not force_inline:
        # 尺寸未知或高度 > 0.5in 视为块级题图,交回块级路径
        if dims is None or dims[1] > 0.5:
            return None
    try:
        part = doc.part.related_parts[rid]
        blob = part.blob
    except (KeyError, Exception):
        return None
    ext = Path(part.partname).suffix or '.png'
    wmf_bbox = _parse_wmf_placeable_bbox(blob) if ext.lower() == '.wmf' else None
    formula_dir.mkdir(parents=True, exist_ok=True)
    dst = formula_dir / f"{ULID()}{ext}"
    dst.write_bytes(blob)
    dst = _to_browser_png_inline(dst, ext.lower().lstrip('.'))
    cx = int(round(dims[0] * EMU_PER_INCH)) if dims else 0
    cy = int(round(dims[1] * EMU_PER_INCH)) if dims else 0
    return {
        'kind': 'inline_img',
        'xml': '',
        'media': [],
        'preview_png_path': str(dst),
        'mathml': None,
        'wmf_bbox': wmf_bbox,
        'extent_emu': {'cx': cx, 'cy': cy},
    }


def _build_inline_img_meta(draw_elem, doc, formula_dir: Path | None,
                           force_inline: bool = False) -> dict | None:
    """从 <w:drawing> 提取 wp:inline 内联图片，保存到 formula_dir，返回 formula meta。

    浮动图（wp:anchor）返回 None，由 _extract_paragraph_images 处理。
    force_inline=True 时跳过 0.5 inch 阈值（用于选择题选项段强制小图渲染）。
    """
    if formula_dir is None:
        return None
    inline = draw_elem.find('{%s}inline' % NS['wp'])
    if inline is None:
        return None

    # 用 wp:extent 的 cx/cy（EMU）判断是不是"内联小公式"：
    # 高度 < 0.5 inch (457200 EMU) 才认为是 inline 数学符号，
    # 否则交回 _extract_paragraph_images 当块级图。
    # 选项段（force_inline=True）忽略此阈值，所有 inline 图都按小图处理。
    extent = inline.find('{%s}extent' % NS['wp'])
    if extent is None:
        return None
    try:
        cx = int(extent.get('cx', '0'))
        cy = int(extent.get('cy', '0'))
    except (TypeError, ValueError):
        return None
    EMU_PER_INCH = 914400
    INLINE_MAX_HEIGHT_EMU = EMU_PER_INCH // 2  # 0.5 inch
    if cy <= 0:
        return None
    if not force_inline and cy > INLINE_MAX_HEIGHT_EMU:
        return None

    blip = draw_elem.find('.//{%s}blip' % NS['a'])
    if blip is None:
        return None
    rid = blip.get('{%s}embed' % NS['r'])
    if not rid:
        return None
    try:
        part = doc.part.related_parts[rid]
        blob = part.blob
    except (KeyError, Exception):
        return None
    ext = Path(part.partname).suffix or '.png'
    wmf_bbox = _parse_wmf_placeable_bbox(blob) if ext.lower() == '.wmf' else None
    formula_dir.mkdir(parents=True, exist_ok=True)
    dst = formula_dir / f"{ULID()}{ext}"
    dst.write_bytes(blob)
    dst = _to_browser_png_inline(dst, ext.lower().lstrip('.'))
    return {
        'kind': 'inline_img',
        'xml': '',
        'media': [],
        'preview_png_path': str(dst),
        'mathml': None,
        'wmf_bbox': wmf_bbox,
        'extent_emu': {'cx': cx, 'cy': cy},
    }


def _extract_media(formula_elem, doc, formula_dir: Path) -> list[dict]:
    """从公式子树提取 wmf 预览图 + OLE bin 等附件，落盘到 formula_dir。"""
    formula_dir.mkdir(parents=True, exist_ok=True)
    out: list[dict] = []
    # (xpath, attr, role)
    targets = [
        ('.//v:imagedata',  qn('r:id'),    'image'),
        ('.//o:OLEObject',  qn('r:id'),    'ole_bin'),
        ('.//a:blip',       qn('r:embed'), 'image'),
    ]
    for xpath_expr, attr, role in targets:
        for n in _xp(formula_elem, xpath_expr):
            rid = n.get(attr)
            if not rid:
                continue
            try:
                part = doc.part.related_parts[rid]
            except KeyError:
                continue
            try:
                blob = part.blob
            except Exception:
                continue
            ext = Path(part.partname).suffix or '.bin'
            dst = formula_dir / f"{ULID()}{ext}"
            dst.write_bytes(blob)
            out.append({
                'role': role,
                'path': str(dst),
                'orig_target': Path(part.partname).name,
                'rid': rid,
            })
    return out


# ── 段落筛选 & 图片抽取（非公式） ───────────────────────────────────────────

def _has_visual(para) -> bool:
    """段落是否含任何可视元素（drawing / object / pict / oMath）。"""
    xp = './/w:drawing | .//w:object | .//w:pict | .//m:oMath | .//m:oMathPara'
    return bool(_xp(para._element, xp))


def _finalize_cell_text(cell, doc, formula_dir: Path | None,
                        block_formulas: list[dict]) -> str:
    """按段落顺序抽 cell 文本，并保留 cell 内公式占位符。"""
    buf: list[str] = []
    pending: list[dict] = []
    for p in cell.paragraphs:
        for kind, val in _walk_inline(p._element, doc, formula_dir):
            if kind == 'text':
                buf.append(val)  # type: ignore[arg-type]
            else:
                buf.append(_MARKER)
                pending.append(val)  # type: ignore[arg-type]
        buf.append('\n')
    seg = ''.join(buf).rstrip('\n')
    return _finalize_segment(seg, block_formulas, pending)


def _build_table_meta(tbl_elem, doc=None, formula_dir: Path | None = None,
                      block_formulas: list[dict] | None = None) -> dict:
    """从 <w:tbl> 抽 cells 二维数组 + 水平/纵向合并信息 + 保留原 XML。"""
    rows: list[list[str]] = []
    cell_spans: list[list[int]] = []
    cell_rowspans: list[list[int]] = []
    active_vmerge: dict[int, tuple[int, int]] = {}
    has_vmerge = False
    for r_idx, tr in enumerate(tbl_elem.findall(f'{{{NS["w"]}}}tr')):
        row: list[str] = []
        spans: list[int] = []
        rowspans: list[int] = []
        col_cursor = 0
        for c_idx, tc in enumerate(tr.findall(f'{{{NS["w"]}}}tc')):
            cell = _Cell(tc, None)
            tc_pr = tc.find(f'{{{NS["w"]}}}tcPr')
            grid_span = tc_pr.find(f'{{{NS["w"]}}}gridSpan') if tc_pr is not None else None
            span_raw = grid_span.get(f'{{{NS["w"]}}}val') if grid_span is not None else None
            try:
                span = max(1, int(span_raw)) if span_raw is not None else 1
            except ValueError:
                span = 1

            vmerge = tc_pr.find(f'{{{NS["w"]}}}vMerge') if tc_pr is not None else None
            if vmerge is None:
                for col in range(col_cursor, col_cursor + span):
                    active_vmerge.pop(col, None)
                rowspan = 1
            else:
                has_vmerge = True
                vm_val = vmerge.get(f'{{{NS["w"]}}}val')
                if vm_val == 'restart':
                    for col in range(col_cursor + 1, col_cursor + span):
                        active_vmerge.pop(col, None)
                    active_vmerge[col_cursor] = (r_idx, c_idx)
                    rowspan = 1
                elif col_cursor in active_vmerge:
                    sr, sc = active_vmerge[col_cursor]
                    cell_rowspans[sr][sc] += 1
                    rowspan = 0
                else:
                    rowspan = 1

            if doc is None or block_formulas is None:
                text = cell.text.strip()
            else:
                text = _finalize_cell_text(cell, doc, formula_dir, block_formulas).strip()
            row.append(text)
            spans.append(span)
            rowspans.append(rowspan)
            col_cursor += span
        rows.append(row)
        cell_spans.append(spans)
        cell_rowspans.append(rowspans)
    meta = {
        'rows': len(rows),
        'cols': max((sum(r) for r in cell_spans), default=0),
        'cells': rows,
        'cell_spans': cell_spans,
        'xml': etree.tostring(tbl_elem, encoding='unicode'),
    }
    if has_vmerge:
        meta['cell_rowspans'] = cell_rowspans
    return meta


_RE_NUM_HEAD = re.compile(r'题\s*号')
_RE_ANS_HEAD = re.compile(r'答\s*案')


def _looks_like_answer_table(tbl_elem) -> bool:
    """判定是否"题号/答案"答案表。

    支持:
    - 2×N: 一行题号 + 一行答案
    - 偶数行 ≥4 (如 4×5): 题号/答案/题号/答案 交替(朝阳填空答案)
    """
    tbl = Table(tbl_elem, parent=None)
    rows = [[c.text.strip() for c in r.cells] for r in tbl.rows]
    if len(rows) < 2 or len(rows) % 2 != 0 or len(rows[0]) < 3:
        return False
    # 每对相邻行(2k, 2k+1)首列必须是 题号/答案 或 答案/题号
    for i in range(0, len(rows), 2):
        h0, h1 = rows[i][0], rows[i + 1][0]
        ok = (_RE_NUM_HEAD.fullmatch(h0) and _RE_ANS_HEAD.fullmatch(h1)) or \
             (_RE_ANS_HEAD.fullmatch(h0) and _RE_NUM_HEAD.fullmatch(h1))
        if not ok:
            return False
    return True


def _looks_like_question_table(tbl_elem, paren_scope: str) -> bool:
    """判定是否孤立的选择题大表。

    只用于 question 区且 current is None 的表格；题文内嵌表仍挂到当前题块。
    """
    rows = tbl_elem.findall(f'{{{NS["w"]}}}tr')
    if len(rows) < 3:
        return False
    main_hits = 0
    for tc in tbl_elem.iter(f'{{{NS["w"]}}}tc'):
        text = ''.join(t.text or '' for t in tc.iter(f'{{{NS["w"]}}}t')).strip()
        qn_result = detect(text, paren_scope=paren_scope)
        if qn_result is not None and qn_result.scope == 'main':
            main_hits += 1
    return main_hits >= 3


def _extract_questions_from_table(
    tbl_elem,
    doc,
    formula_dir: Path | None,
    paren_scope: str,
    q_order_start: int,
) -> tuple[list[ParsedBlock], ParsedBlock | None]:
    """从孤立选择题表中按 cell 顺序提取 question 块。"""
    produced: list[ParsedBlock] = []
    current: ParsedBlock | None = None
    q_order = q_order_start

    for tc in tbl_elem.iter(f'{{{NS["w"]}}}tc'):
        for p_elem in tc.iter(f'{{{NS["w"]}}}p'):
            inline = _walk_inline(p_elem, doc, formula_dir)
            buf: list[str] = []
            pending: list[dict] = []
            for kind, val in inline:
                if kind == 'text':
                    buf.append(val)  # type: ignore[arg-type]
                else:
                    buf.append(_MARKER)
                    pending.append(val)  # type: ignore[arg-type]
            segment_raw = ''.join(buf)
            segment_clean = segment_raw.replace(_MARKER, '□')
            if not segment_clean.strip():
                continue

            qn_result = detect(segment_clean, paren_scope=paren_scope)
            if qn_result is not None and qn_result.scope == 'main':
                if current is not None:
                    produced.append(current)
                q_order += 1
                current = ParsedBlock(
                    region='question', type='structured',
                    original_number=qn_result.number, order_in_region=q_order,
                )
                current.content_text = _finalize_segment(
                    segment_raw, current.formulas, pending,
                )
            elif current is not None and segment_raw:
                addition = _finalize_segment(segment_raw, current.formulas, pending)
                current.content_text += '\n' + addition

    if current is not None:
        produced.append(current)
    return produced, None


def _extract_items_from_answer_table(
    tbl_elem,
    doc,
    formula_dir: Path | None,
    block_formulas: list[dict],
) -> list[dict]:
    """从答案表抽 [{num, content_text}, ...]。支持 2×N 和多对行(4×N、6×N…)。

    content_text 含 ⟦F{n}⟧ 占位符；cell 内 OMML / OLE 公式 meta 合并到
    block_formulas（与 _walk_inline + _finalize_segment 同套机制）。
    """
    tbl = Table(tbl_elem, parent=None)

    def _cell_finalized(cell) -> str:
        buf: list[str] = []
        pending: list[dict] = []
        for p in cell.paragraphs:
            for kind, val in _walk_inline(p._element, doc, formula_dir):
                if kind == 'text':
                    buf.append(val)  # type: ignore[arg-type]
                else:
                    buf.append(_MARKER)
                    pending.append(val)  # type: ignore[arg-type]
            buf.append('\n')
        seg = ''.join(buf).rstrip('\n')
        return _finalize_segment(seg, block_formulas, pending)

    rows: list[list[str]] = []
    for r in tbl.rows:
        row_vals: list[str] = []
        seen_tc: dict[int, str] = {}
        for c in r.cells:
            # 同一行内 gridSpan 合并单元格会重复返回指向同一 <w:tc> 的 _Cell 对象；
            # 按 id(c._tc) 去重缓存结果，既避免公式重复落盘，又保持网格列索引对齐。
            tc_id = id(c._tc)
            if tc_id not in seen_tc:
                seen_tc[tc_id] = _cell_finalized(c)
            row_vals.append(seen_tc[tc_id])
        rows.append(row_vals)
    items: list[dict] = []
    for k in range(0, len(rows), 2):
        r0, r1 = rows[k], rows[k + 1]
        if _RE_NUM_HEAD.fullmatch(r0[0].strip()):
            num_row, ans_row = r0, r1
        else:
            num_row, ans_row = r1, r0
        for i in range(1, min(len(num_row), len(ans_row))):
            n = num_row[i].strip()
            if not n.isdigit():
                continue
            items.append({"num": int(n), "content_text": ans_row[i].strip()})
    return items


def _extract_paragraph_images(para, doc, out_dir: Path) -> list[tuple[str, dict]]:
    """提取段落里**非公式**的内嵌图（<a:blip> 在 <w:drawing> 里、且不在公式子树内）。"""
    images: list[tuple[str, dict]] = []
    # 公式子树里的图已由 _extract_media 处理；这里只找剩下的 a:blip
    # wp:inline 里的图：cy > 0.5 inch 当块级图（图形/图表），
    # 否则当公式占位由 _walk_inline 处理。
    # 选项段（A. B. C. D.）所有 wp:inline 图都已由 _walk_inline 当 inline 处理，
    # 这里完全跳过 inline,只保留 wp:anchor 浮动图。
    if _is_mcq_options_paragraph(para._element):
        xp = (
            './/a:blip'
            '[not(ancestor::w:object) and not(ancestor::w:pict) '
            'and not(ancestor::m:oMath) and not(ancestor::m:oMathPara)'
            'and not(ancestor::wp:inline)]'
        )
    else:
        xp = (
            './/a:blip'
            '[not(ancestor::w:object) and not(ancestor::w:pict) '
            'and not(ancestor::m:oMath) and not(ancestor::m:oMathPara)'
            'and (not(ancestor::wp:inline) '
            'or number(ancestor::wp:inline/wp:extent/@cy) > 457200)]'
        )
    blips = _xp(para._element, xp)
    for blip in blips:
        rid = blip.get(qn('r:embed'))
        if not rid:
            continue
        try:
            image_part = doc.part.related_parts[rid]
            blob = image_part.blob
        except Exception:
            continue
        ext = (image_part.partname.ext if hasattr(image_part.partname, 'ext') else 'png').lower()
        raw = out_dir / f"{ULID()}.{ext}"
        raw.write_bytes(blob)
        img_path = _to_browser_png_inline(raw, ext)
        if img_path.suffix.lower() in ('.png', '.jpg', '.jpeg'):
            _crop_inline_img(img_path, None)
        meta = _paragraph_image_source_meta(blip)
        images.append((str(img_path), meta))

    # 旧式 VML 块级题图（<v:imagedata> 在 <w:pict>，非 OLE 公式）。
    # 选项段的 VML 图、以及高度 ≤ 0.5in 的小图均由 _walk_inline 当内联处理，此处跳过。
    if not _is_mcq_options_paragraph(para._element):
        vml_xp = ('.//w:pict[not(.//o:OLEObject)]//v:imagedata[@r:id'
                  ' and not(ancestor::mc:Fallback)]')
        for imagedata in _xp(para._element, vml_xp):
            dims = _vml_dims_in(imagedata)
            if dims is not None and dims[1] <= 0.5:
                continue  # 内联小图，_walk_inline 已处理
            rid = imagedata.get(qn('r:id'))
            if not rid:
                continue
            try:
                image_part = doc.part.related_parts[rid]
                blob = image_part.blob
            except Exception:
                continue
            ext = (image_part.partname.ext if hasattr(image_part.partname, 'ext') else 'wmf').lower()
            raw = out_dir / f"{ULID()}.{ext}"
            raw.write_bytes(blob)
            img_path = _to_browser_png_inline(raw, ext)
            if img_path.suffix.lower() in ('.png', '.jpg', '.jpeg'):
                _crop_inline_img(img_path, None)
            meta = {}
            if dims is not None:
                meta = {'source_width_in': round(dims[0], 2),
                        'source_height_in': round(dims[1], 2)}
            images.append((str(img_path), meta))
    return images


def _attach_images(block: 'ParsedBlock', imgs: list[tuple[str, dict]]) -> None:
    """把 (path, meta) 列表并入 block 的 image_path(分号分隔)/image_meta。"""
    if not imgs:
        return
    img_paths = [path for path, _ in imgs]
    existing = block.image_path or ""
    block.image_path = (";".join([existing] + img_paths)
                        if existing else ";".join(img_paths))
    block.image_meta.extend(meta for _, meta in imgs)


def _paragraph_image_source_meta(blip) -> dict:
    extent = _xp(blip, 'ancestor::wp:inline[1]/wp:extent | ancestor::wp:anchor[1]/wp:extent')
    if not extent:
        return {}
    try:
        cx = int(extent[0].get('cx') or 0)
        cy = int(extent[0].get('cy') or 0)
    except (TypeError, ValueError):
        return {}
    emu_per_in = 914400
    return {
        'source_width_in': round(cx / emu_per_in, 2),
        'source_height_in': round(cy / emu_per_in, 2),
    }


def _to_browser_png_inline(raw: Path, ext: str) -> Path:
    """PIL 可处理的非浏览器格式转 PNG 就地替换;WMF/EMF 留给批量 soffice 步骤。"""
    if ext in ('png', 'jpg', 'jpeg', 'gif'):
        return raw
    if ext in ('tiff', 'tif', 'bmp', 'webp'):
        from PIL import Image
        dst = raw.with_suffix('.png')
        try:
            Image.open(raw).save(dst, 'PNG')
            raw.unlink(missing_ok=True)
            return dst
        except Exception:
            return raw  # PIL 打不开就保留原文件
    # 某些 docx 里的 EMF 实际可被 Pillow 读取；优先转 PNG，避免浏览器不认。
    try:
        from PIL import Image
        dst = raw.with_suffix('.png')
        Image.open(raw).save(dst, 'PNG')
        raw.unlink(missing_ok=True)
        return dst
    except Exception:
        pass
    # wmf/emf/unknown: 留给批量转换或不动
    return raw


# ── 题图集合块后处理 ─────────────────────────────────────────────────────────

_FIG_LABEL_RE = re.compile(r'第(\d+)题图')


def _is_figure_block(b: 'ParsedBlock') -> bool:
    """判断 block 是否为"题图集合块"：内容全由 `第N题图` 标签组成。"""
    txt = b.content_text or ''
    return bool(_FIG_LABEL_RE.search(txt)) and _FIG_LABEL_RE.sub('', txt).strip() == ''


def _redistribute_figure_blocks(blocks: list['ParsedBlock']) -> None:
    """检测题图集合块，将图片附到对应题目块，删除集合块，重排 order_in_region。"""
    fig_ids = {id(b) for b in blocks if _is_figure_block(b)}
    if not fig_ids:
        return

    # original_number → 第一个非集合块（按出现顺序）
    target: dict[int, 'ParsedBlock'] = {}
    for b in blocks:
        if id(b) not in fig_ids and b.original_number is not None:
            target.setdefault(b.original_number, b)

    # 将图片附着到目标块（仅在有 image_path 时才分配）
    for b in blocks:
        if id(b) not in fig_ids:
            continue
        txt = b.content_text or ''
        nums = list(dict.fromkeys(int(n) for n in _FIG_LABEL_RE.findall(txt)))
        imgs = [p for p in (b.image_path or '').split(';') if p]
        metas = b.image_meta or []
        # zip 以短者为准：标签多于图片时多余题号静默跳过（容错设计，不阻塞解析）
        for idx, (num, img) in enumerate(zip(nums, imgs)):
            tgt = target.get(num)
            if tgt is None:
                continue
            tgt.image_path = (tgt.image_path + ';' + img) if tgt.image_path else img
            tgt.image_meta.append(metas[idx] if idx < len(metas) else {})

    # 原地删除集合块
    blocks[:] = [b for b in blocks if id(b) not in fig_ids]

    # 重排 order_in_region（question / answer 分别从 1 连续编号）
    q_i = a_i = 0
    for b in blocks:
        if b.region == 'question':
            q_i += 1
            b.order_in_region = q_i
        else:
            a_i += 1
            b.order_in_region = a_i


def _crop_inline_img(png_path: Path, wmf_bbox: dict | None,
                     threshold: int = 240, pad: int = 4) -> None:
    """裁切 soffice 渲染的 WMF→PNG 全页白底，定位到真实公式区域。

    soffice 把 wp:inline WMF 渲成 A4 整页（816×1056）居中放置一小块公式，
    像素扫描非白区域即真实墨迹 bbox，裁到它（含 pad）。

    注：`wmf_bbox` 现仅保留接口（曾用其 aspect“校正”扫描结果，但 WMF placeable
    header 的 bounding box 是画布尺寸而非墨迹尺寸——F39 实测画布 288×832/aspect0.35，
    墨迹却是方形 17×18/aspect0.94——会把方形字符压成窄条。全语料 dry-run 证实像素
    扫描个个忠实、该校正从不帮忙只帮倒忙，故移除。显示尺寸由 image_sizing/CSS 控制。
    """
    try:
        from PIL import Image, ImageChops
        with Image.open(png_path) as raw:
            img = raw.convert('RGB')
        w, h = img.size
        r, g, b = img.split()
        # 与原 any(c < threshold for c in px) 严格等价：三通道最小值 < threshold 即视为非白墨迹
        min_ch = ImageChops.darker(ImageChops.darker(r, g), b)
        bbox = min_ch.point(lambda p: 255 if p < threshold else 0).getbbox()
        if bbox is None:
            return
        bx0, by0, bx1, by1 = bbox
        x0 = max(0, bx0 - pad)
        y0 = max(0, by0 - pad)
        x1 = min(w, bx1 + pad)
        y1 = min(h, by1 + pad)

        if (x1 - x0) < w or (y1 - y0) < h:
            img.crop((x0, y0, x1, y1)).save(png_path)
    except Exception:
        pass


def _batch_wmf_to_png(blocks: list[ParsedBlock]) -> None:
    """把 blocks 里 image_path 及 inline_img formula 引用的 .wmf/.emf 批量转 PNG。

    统一通过 soffice_runner 调用：遵守全局信号量、无头环境变量与进程树超时管控。
    转换失败的保留原文件不阻塞解析。
    """
    import shutil
    import subprocess
    wmf_srcs: list[Path] = []
    for b in blocks:
        if b.image_path:
            for p in b.image_path.split(';'):
                if not p:
                    continue
                src = Path(p)
                if src.suffix.lower() in ('.wmf', '.emf') and src.exists():
                    wmf_srcs.append(src)
        for f in b.formulas:
            if f.get('kind') == 'inline_img':
                pp = f.get('preview_png_path', '')
                if pp:
                    src = Path(pp)
                    if src.suffix.lower() in ('.wmf', '.emf') and src.exists():
                        wmf_srcs.append(src)
    if not wmf_srcs:
        return

    from paper_splitter.services import formula_preview
    from paper_splitter.services.soffice_runner import (
        resolve_soffice,
        run_soffice,
        temp_soffice_dir,
    )
    soffice = resolve_soffice()
    if soffice is None:
        return

    by_dir: dict[Path, list[Path]] = {}
    for s in wmf_srcs:
        by_dir.setdefault(s.parent, []).append(s)

    # inline_img 来源 → wmf_bbox 映射（裁剪时校正 aspect）
    inline_srcs: dict[Path, dict | None] = {}
    for b in blocks:
        for f in b.formulas:
            if f.get('kind') == 'inline_img':
                pp = f.get('preview_png_path', '')
                if pp:
                    inline_srcs[Path(pp)] = f.get('wmf_bbox')

    conversions: dict[Path, Path] = {}
    for _outdir, srcs in by_dir.items():
        with temp_soffice_dir(prefix="examl_word_wmf_") as tmp:
            try:
                run_soffice(
                    soffice,
                    "png",
                    srcs,
                    outdir=tmp,
                    timeout=300,
                    lock=formula_preview.soffice_global_lock,
                )
            except (subprocess.SubprocessError, OSError):
                continue
            for s in srcs:
                raw = tmp / f"{s.stem}.png"
                if raw.exists():
                    dst = s.with_suffix('.png')
                    shutil.copy2(str(raw), str(dst))
                    s.unlink(missing_ok=True)
                    if s in inline_srcs:
                        _crop_inline_img(dst, inline_srcs[s])
                    else:
                        _crop_inline_img(dst, None)
                    conversions[s] = dst

    if not conversions:
        return
    # 重写 image_path
    for b in blocks:
        if b.image_path:
            new_parts = []
            for p in b.image_path.split(';'):
                if not p:
                    continue
                src = Path(p)
                new_parts.append(str(conversions.get(src, src)))
            b.image_path = ';'.join(new_parts)
        # 重写 inline_img preview_png_path
        for f in b.formulas:
            if f.get('kind') == 'inline_img':
                pp = f.get('preview_png_path', '')
                if pp:
                    src = Path(pp)
                    f['preview_png_path'] = str(conversions.get(src, src))


# ── 辅助：把段落里的临时 marker 替换成 block 内编号 ──────────────────────

def _finalize_segment(segment: str, block_formulas: list[dict], pending: list[dict]) -> str:
    """把一个"段落拼好"的字符串里的 _MARKER 按顺序替换为 ⟦F{i}⟧，
    并把 pending 里每个公式 meta 追加到 block_formulas。

    OLE 公式的 MTEF 二进制若识别为纯数字（如"50"、"7.3"），直接把对应 marker
    替换为该文本字符串，不分配占位符也不计入 block_formulas——降级为普通文本，
    跳过 LibreOffice wmf→png 渲染。详见 services/mtef_extract.py。
    """
    from paper_splitter.services.mtef_extract import extract_simple_text

    parts = segment.split(_MARKER)
    assert len(parts) - 1 == len(pending), (
        f"marker/formula count mismatch: {len(parts)-1} vs {len(pending)}"
    )
    result = [parts[0]]
    for i, extra in enumerate(pending):
        # 尝试把纯数字 OLE 公式降级为文本
        text = None
        ole_bin = None
        if extra.get('kind') == 'ole':
            ole_bin = next(
                (m.get('path') for m in extra.get('media', []) or []
                 if isinstance(m, dict) and m.get('role') == 'ole_bin'),
                None,
            )
            if ole_bin:
                text = extract_simple_text(ole_bin)

        if text is not None:
            result.append(text)
        else:
            n = len(block_formulas) + 1
            placeholder = f"⟦F{n}⟧"
            meta = dict(extra)
            meta['placeholder'] = placeholder
            # 尝试 MTEF → MathML 转换（spec §2/§4.5：text > mathml > png 三级降级）
            if ole_bin and not meta.get('mathml'):
                mathml = convert_to_mathml(ole_bin)
                if mathml:
                    meta['mathml'] = mathml
            block_formulas.append(meta)
            result.append(placeholder)
        result.append(parts[i + 1])
    return ''.join(result)


# ── 主入口 ─────────────────────────────────────────────────────────────────

def _read_numbering(doc) -> dict[str, dict[int, int]]:
    """读 word/numbering.xml,返回 {numId: {ilvl: start}} 映射。

    海淀类卷子主题号 4/14/15/16/18/21 走 <w:pPr><w:numPr> 自动编号列表,题号 "N."
    不写在 <w:t> 里,通过 numbering.xml 的 <w:start w:val="N"/> 渲染。Parser 不读
    numbering 就看不到这些题号，导致段落被合并到上一题。
    """
    try:
        npart = doc.part.numbering_part
    except (KeyError, AttributeError):
        return {}
    if npart is None:
        return {}
    elem = npart.element

    num_to_abs: dict[str, str] = {}
    for num in elem.findall(qn('w:num')):
        nid = num.get(qn('w:numId'))
        aref = num.find(qn('w:abstractNumId'))
        if nid and aref is not None:
            aval = aref.get(qn('w:val'))
            if aval:
                num_to_abs[nid] = aval

    abs_to_starts: dict[str, dict[int, int]] = {}
    for an in elem.findall(qn('w:abstractNum')):
        aid = an.get(qn('w:abstractNumId'))
        if not aid:
            continue
        lvls: dict[int, int] = {}
        for lvl in an.findall(qn('w:lvl')):
            try:
                ilvl = int(lvl.get(qn('w:ilvl'), '0'))
            except (TypeError, ValueError):
                continue
            sv = lvl.find(qn('w:start'))
            if sv is not None:
                try:
                    lvls[ilvl] = int(sv.get(qn('w:val'), '1'))
                except (TypeError, ValueError):
                    pass
        abs_to_starts[aid] = lvls

    return {nid: abs_to_starts.get(aid, {}) for nid, aid in num_to_abs.items()}


def _maybe_synthesize_numpr_prefix(
    p_elem,
    num_map: dict[str, dict[int, int]],
    counters: dict[tuple[str, int], int],
    max_main_seen: int,
    seg_text: str,
    paren_scope: str,
) -> str | None:
    """海淀类 docx:段落主题号走 <w:numPr> 自动编号时,合成 "N. " 前缀注入 inline。

    三重门限(必须全部满足才合成):
    1. displayed_num >= 2 (排除 start=1 的章节标题/子小问首次出现)
    2. displayed_num > max_main_seen (排除 start=1 子小问的"第二次出现"被误识)
    3. 段文本不已经匹配主题号 regex (避免双重前缀)
    """
    ppr = p_elem.find(qn('w:pPr'))
    if ppr is None:
        return None
    numpr = ppr.find(qn('w:numPr'))
    if numpr is None:
        return None
    ilvl_elem = numpr.find(qn('w:ilvl'))
    numid_elem = numpr.find(qn('w:numId'))
    if numid_elem is None:
        return None
    try:
        ilvl = int(ilvl_elem.get(qn('w:val'), '0')) if ilvl_elem is not None else 0
    except (TypeError, ValueError):
        ilvl = 0
    if ilvl != 0:
        return None
    numid = numid_elem.get(qn('w:val'))
    if not numid:
        return None

    key = (numid, ilvl)
    counters[key] = counters.get(key, 0) + 1

    levels = num_map.get(numid, {})
    start = levels.get(ilvl, 1)
    displayed = start + counters[key] - 1

    if displayed < 2:
        return None
    if displayed <= max_main_seen:
        return None
    qn_pre = detect(seg_text, paren_scope=paren_scope)
    if qn_pre is not None and qn_pre.scope == 'main':
        return None

    return f'{displayed}. '


def _detect_paren_scope(doc) -> str:
    """文档级 pre-scan：找到任何一个 arabic_dot main 命中即返回 'sub'，否则 'main'。

    朝阳/密云类卷子有 `1.` 主题号 → 'sub'（`（N）` 是子小问，行为不变）；
    平谷/延庆类卷子全用 `（N）` 主题号 → 'main'（让主循环把 `（N）` 当主题切）。
    """
    in_preamble_notice = False
    for child in doc.element.body:
        if etree.QName(child).localname != 'p':
            continue
        text = Paragraph(child, doc.part).text.strip()
        if not text:
            continue
        # 与 parse_word 主循环一致：跳过《考生须知》/《注意事项》，防止须知里的 `1.` 锁死全卷 paren_scope
        if in_preamble_notice:
            if is_section_header(text):
                in_preamble_notice = False
            else:
                continue
        elif _NOTICE_HEADER_RE.match(text):
            in_preamble_notice = True
            continue
        r = detect(text)  # 默认 paren_scope='sub'，pre-scan 阶段 arabic_paren 结果不影响判断
        if r is not None and r.scope == 'main' and r.rule == 'arabic_dot':
            return 'sub'
    return 'main'


def _floating_table_anchor_is_new_main(tbl_elem, paren_scope: str,
                                       current_num: int | None) -> bool:
    """浮动表格(<w:tblpPr>)在 OOXML 里锚定到紧随其后的段落,其渲染位置由
    锚点段落决定,可能与 XML 流顺序不一致。若锚点段(下一非空段)起始为新主题号
    (forward),则该表实际属于新题,而非 XML 流中位于其前的当前块。

    典型: 东城初三题16「图为一个3×3的开关阵列」的 3×3 表,流位置在题16文本前、
    却渲染在其下方,历史实现会错挂到题15。返回 True 表示应延后挂到新题块。
    """
    if tbl_elem.find('.//{%s}tblpPr' % NS['w']) is None:
        return False
    for sib in tbl_elem.itersiblings():
        q = etree.QName(sib)
        if q.namespace != NS['w'] or q.localname != 'p':
            continue
        txt = ''.join(t.text or '' for t in sib.iter('{%s}t' % NS['w'])).strip()
        if not txt:
            continue
        r = detect(txt, paren_scope=paren_scope)
        return (r is not None and r.scope == 'main'
                and (current_num is None or r.number > current_num))
    return False


def _flush_float_tables(block: 'ParsedBlock', tbls: list, doc,
                        formula_dir: Path | None) -> None:
    """把延后的浮动表格并入新建块:渲染在题文之后,占位符独占一行追加到末尾。"""
    for tb in tbls:
        meta = _build_table_meta(tb, doc, formula_dir, block.formulas)
        n = len(block.tables) + 1
        placeholder = f"⟦T{n}⟧"
        meta['placeholder'] = placeholder
        block.tables.append(meta)
        sep = "" if block.content_text.endswith("\n") else "\n"
        block.content_text += f"{sep}{placeholder}\n"
    tbls.clear()


def parse_word(path: Path, out_dir: Path | None = None) -> list[ParsedBlock]:
    doc = Document(str(path))
    formula_dir = (out_dir.parent / "formulas") if out_dir is not None else None
    paren_scope = _detect_paren_scope(doc)

    # 海淀类卷子主题号走 Word 自动编号列表 <w:numPr> 的兜底:
    # num_map 拿 numbering.xml 的 start 值, num_counters 逐段累计算 displayed_num,
    # max_main_seen 限制只往前推进不回退。详见 _maybe_synthesize_numpr_prefix 注释。
    num_map = _read_numbering(doc)
    num_counters: dict[tuple[str, int], int] = {}
    max_main_seen = 0

    region = "question"
    q_order = a_order = 0
    blocks: list[ParsedBlock] = []
    current: ParsedBlock | None = None
    # 无归属块时(current is None)提取到的浮动/题前图暂存于此,
    # 归到紧随其后的题块。典型: 浮动 wp:anchor 三视图锚定在第1题前的
    # 说明段「第1-8题均有四个选项…」上,该段不构成块,历史实现会丢图。
    pending_images: list[tuple[str, dict]] = []
    # 浮动表格(<w:tblpPr>)锚点段是新主题号时,延后挂到该新题块(见
    # _floating_table_anchor_is_new_main)。东城初三题16的 3×3 开关阵列即此类。
    pending_float_tables: list = []
    # 路线 4·section-aware: 答案区 "二、填空题" section_header 后置 True,
    # 下一个 section_header (`三、解答题`/`一、选择题`) 关闭。配合 paren_scope='sub'
    # 让 (N)...(M) 段切成 fill-blank answer block。
    in_fill_blanks_section = False
    # 考生须知前言跳过态:命中 `考生须知`/`注意事项` 标题后置 True,
    # 到首个 section_header 时清除。期间所有段落丢弃,不产出题块。
    in_preamble_notice = False
    # 被断行拆成两段的 section_header:首段括号未闭合时挂起,
    # 下一段(非新分节/非题号/非答案标记)直接拼接补全(见 _has_unclosed_paren)。
    pending_section_header: ParsedBlock | None = None

    for child in doc.element.body:
        qname = etree.QName(child)
        if qname.namespace != NS['w']:
            continue

        # 表格:挂到当前 block,或识别为答案组
        if qname.localname == 'tbl':
            if region == 'answer' and _looks_like_answer_table(child):
                a_order += 1
                new_block = ParsedBlock(
                    region='answer', type='structured',
                    original_number=None, order_in_region=a_order,
                )
                meta = _build_table_meta(child)
                meta['placeholder'] = '⟦T1⟧'
                new_block.tables.append(meta)
                new_block.content_text = '⟦T1⟧'
                new_block.answer_items = _extract_items_from_answer_table(
                    child, doc, formula_dir, new_block.formulas,
                )
                if current:
                    blocks.append(current)
                    current = None
                blocks.append(new_block)
                continue
            if current is None:
                if region == 'question' and _looks_like_question_table(child, paren_scope):
                    produced, current = _extract_questions_from_table(
                        child, doc, formula_dir, paren_scope, q_order_start=q_order,
                    )
                    blocks.extend(produced)
                    q_order += len(produced)
                continue
            # 浮动表格锚定到其后段落;若后段起始为新主题号,延后挂到新题块,
            # 不挂当前(XML 流中位于其前的)块。
            if _floating_table_anchor_is_new_main(
                    child, paren_scope,
                    current.original_number if current else None):
                pending_float_tables.append(child)
                continue
            meta = _build_table_meta(child, doc, formula_dir, current.formulas)
            n = len(current.tables) + 1
            placeholder = f"⟦T{n}⟧"
            meta['placeholder'] = placeholder
            current.tables.append(meta)
            # 与前后段落用换行隔开,占位符独占一行
            sep = "" if current.content_text.endswith("\n") else "\n"
            current.content_text += f"{sep}{placeholder}\n"
            continue

        if qname.localname != 'p':
            continue

        p = Paragraph(child, doc.part)
        if not (p.text.strip() or _has_visual(p)):
            continue

        # ── 段落内联(text + formulas) ──
        inline = _walk_inline(p._element, doc, formula_dir)

        # numPr 自动编号合成主题号前缀 (海淀类卷子)。
        # 先 probe 段文本再决定是否注入 prefix, 注入后才正式累积 buf/pending。
        if num_map:
            _buf_probe: list[str] = []
            for _k, _v in inline:
                _buf_probe.append(_v if _k == 'text' else _MARKER)  # type: ignore[arg-type]
            _seg_probe = ''.join(_buf_probe).replace(_MARKER, '□')
            np_prefix = _maybe_synthesize_numpr_prefix(
                p._element, num_map, num_counters, max_main_seen, _seg_probe, paren_scope,
            )
            if np_prefix:
                inline = [('text', np_prefix)] + inline

        buf: list[str] = []
        pending: list[dict] = []
        for kind, val in inline:
            if kind == 'text':
                buf.append(val)  # type: ignore[arg-type]
            else:
                buf.append(_MARKER)
                pending.append(val)  # type: ignore[arg-type]
        segment_raw = ''.join(buf)
        segment_clean = segment_raw.replace(_MARKER, '□')

        # 被断行拆开的 section_header 续行合并:挂起的分节标题括号未闭合,
        # 且本段不是新分节/答案标记/主题号时,直接拼接补全(断行续接,无分隔符)。
        if pending_section_header is not None:
            sh = pending_section_header
            qn_probe = detect(segment_clean, paren_scope=paren_scope)
            is_new_main = qn_probe is not None and qn_probe.scope == 'main'
            if (not is_section_header(segment_clean)
                    and not is_answer_region_marker(segment_clean)
                    and not is_new_main
                    and _has_unclosed_paren(sh.content_text or '')):
                sh.content_text = (sh.content_text or '') + _finalize_segment(
                    segment_raw, sh.formulas, pending,
                )
                pending_section_header = None
                continue
            # 不满足续接条件(新题/新分节/括号已平):放弃挂起,本段正常处理。
            pending_section_header = None

        # 应试提示「将答案答在答题卡/纸上,在试卷上作答无效」整段丢弃:常作为独立段落
        # 黏在末题正文尾(或夹在卷首信息段),既非题号也非分节标题,不并入题块、不产出块。
        if _EXAM_NOTICE_RE.search(segment_clean):
            continue

        # 考生须知前言:从须知标题起到首个 section_header 前的内容整体跳过,
        # 不作题块解析(须知里的 `N．…` 说明项形态与题号一致会被误切)。
        if region == "question":
            if in_preamble_notice:
                if is_section_header(segment_clean):
                    in_preamble_notice = False  # 落到下方 section_header 正常处理
                else:
                    continue
            elif _NOTICE_HEADER_RE.match(segment_clean):
                in_preamble_notice = True
                continue

        if is_answer_region_marker(segment_clean):
            # 注：q_order 自 2026-04-27 起包含 section_header 块，不仅是真正的题。
            # 一般无影响——真试卷题目区都是几十块，远超阈值。
            if region == "question" and q_order >= 3:
                if current:
                    blocks.append(current)
                    current = None
                region = "answer"
            continue

        if region == 'answer' and is_section_header(segment_clean):
            kind = _section_header_kind(segment_clean)
            if kind == '填空':
                in_fill_blanks_section = True
            elif kind in ('选择', '解答', '计算'):
                in_fill_blanks_section = False
            continue

        # 答案区段落形态识别 ② ③ (仅 region == 'answer')
        if region == 'answer':
            # 段首是 main answer head ((N)（共xx分） /
            # N.【答案】 / (N)【答案】) 时强制切新 main block, 不抓内部 (1)(2)(3)
            # 作 group。否则 paren_scope='sub' 卷子的解答题首段会被当 sub 吞掉,
            # dot 风格的"N.【答案】(1)..."会被错抓内部 sub 为 group。
            main_head_n = _detect_main_answer_head(segment_clean)
            if main_head_n is not None:
                if current:
                    blocks.append(current)
                a_order += 1
                head_formulas: list[dict] = []
                current = ParsedBlock(
                    region='answer', type='structured',
                    original_number=main_head_n, order_in_region=a_order,
                )
                current.formulas = head_formulas
                current.content_text = _finalize_segment(segment_raw, head_formulas, pending)
                continue
            # 先 finalize:把 segment_raw 中的 _MARKER 替换为 ⟦F{n}⟧,
            # 公式 meta 累积到本块的 ag_formulas
            ag_formulas: list[dict] = []
            finalized = _finalize_segment(segment_raw, ag_formulas, pending)
            # 路线 4·section-aware: 填空 section 内放宽阈值切多题段
            #   - paren loose: paren_scope='sub' min_count=1 (#25 原修法);
            #     paren_scope='main' min_count=2 (避免 `（15）①④` 单 (N)
            #     段被切成 single-item group, 该段应保留 main path)
            #   - dot loose: 接全角 ．/半角 ., 阈值 2, 段首守卫(海淀初三填空段)
            items_paren: list[dict] = []
            if in_fill_blanks_section:
                loose_min = 1 if paren_scope == 'sub' else 2
                items_paren = _parse_paren_answers_loose(finalized, min_count=loose_min)
            if not items_paren:
                # 在 finalized(含 ⟦F{n}⟧)上 parse,items.content_text 自带占位符
                items_paren = _parse_paren_answers(finalized)
            items_dot: list[dict] = []
            if not items_paren:
                if in_fill_blanks_section:
                    items_dot = _parse_dot_answers_loose(finalized, min_count=2)
                if not items_dot:
                    items_dot = _parse_dot_answers(finalized)
            if items_paren or items_dot:
                if current:
                    blocks.append(current)
                a_order += 1
                qn_ag = detect(segment_clean, paren_scope=paren_scope)   # detect 仍用 clean,不在乎占位符
                ag = ParsedBlock(
                    region='answer', type='structured',
                    original_number=qn_ag.number if qn_ag and qn_ag.scope == 'main' else None,
                    order_in_region=a_order,
                )
                ag.formulas = ag_formulas
                ag.content_text = finalized
                ag.answer_items = items_paren or items_dot
                current = ag  # 不立即入 blocks，让后续【分析】【详解】段落正常附着
                continue

        # 大题分节标题（仅题目区识别，答案区里的副本不识别）
        if region == 'question' and is_section_header(segment_clean):
            if current:
                blocks.append(current)
                current = None
            q_order += 1
            sh = ParsedBlock(
                region='question', type='section_header',
                original_number=None, order_in_region=q_order,
            )
            sh.content_text = _finalize_segment(segment_raw, sh.formulas, pending)
            blocks.append(sh)
            # 首段括号未闭合 → 标题可能被断行拆开,挂起等待下一段续接补全。
            if _has_unclosed_paren(sh.content_text or ''):
                pending_section_header = sh
            continue

        qn_result = detect(segment_clean, paren_scope=paren_scope)
        # 题号倒退保护:paren_scope='main' 卷子(平谷/延庆类)里 arabic_paren 规则
        # 把段首"（N）" 当主题号切;但大题内部子小问段落开头也是"（N）",
        # 若 N ≤ 当前大题主题号,应当视为子小问延续(detect 没上下文可用).
        # 典型样本: 延庆 (21) 题第 (2) 小问"（2）分析中间的数列..." 段落,
        # 若不保护会被切成 original_number=2 的独立块,跟选择题第 2 题撞号。
        # 注意限定 rule='arabic_paren':其他规则(arabic_dot / chinese_question)
        # 的主题号 ≤ current 是合法切块场景(如朝阳"14．"在被误识别的 q15 块后),
        # 不能误合并。
        if (qn_result is not None and qn_result.scope == "main"
                and qn_result.rule == "arabic_paren"
                and current is not None
                and current.original_number is not None
                and qn_result.number <= current.original_number):
            qn_result = None
        if qn_result is not None and qn_result.scope == "main":
            if current:
                blocks.append(current)
            if region == "question":
                q_order += 1
                order = q_order
                if qn_result.number > max_main_seen:
                    max_main_seen = qn_result.number
            else:
                a_order += 1
                order = a_order
            current = ParsedBlock(
                region=region, type="structured",
                original_number=qn_result.number, order_in_region=order,
            )
            current.content_text = _finalize_segment(segment_raw, current.formulas, pending)
            # 此新题块即浮动表格的锚点归属,把延后的浮动表并入(渲染在题文后)
            if pending_float_tables:
                _flush_float_tables(current, pending_float_tables, doc, formula_dir)
        elif current:
            if segment_raw:
                addition = _finalize_segment(segment_raw, current.formulas, pending)
                current.content_text += "\n" + addition

        # 段落里的非公式嵌图
        if out_dir is not None:
            imgs = _extract_paragraph_images(p, doc, out_dir)
            if current is not None:
                # 先并入此前无归属块时暂存的浮动图(归到紧随其后的题块)
                if pending_images:
                    imgs = pending_images + imgs
                    pending_images = []
                _attach_images(current, imgs)
            elif imgs:
                # 尚无可挂载的题块,暂存待下一个块创建时并入
                pending_images.extend(imgs)

    if pending_images and current is not None:
        _attach_images(current, pending_images)
        pending_images = []
    # 防御:锚点段未能建块的极端情况下,把残留浮动表并入末块,避免丢表
    if pending_float_tables and current is not None:
        _flush_float_tables(current, pending_float_tables, doc, formula_dir)
    if current:
        blocks.append(current)

    _redistribute_figure_blocks(blocks)
    # 批量 soffice 把 WMF/EMF 转 PNG (这步在原代码末尾,保持不变)
    _batch_wmf_to_png(blocks)
    return blocks
