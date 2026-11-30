r"""从 MathType OLE bin 中提取可降级为纯文本的简单公式内容。

设计目的：MathType 用户（数学卷出题人常用）习惯把所有数学符号——包括纯数字
"50"、"7.3"、单字母变量 "x"、几何标记 "ABCD"、函数 "f(x)"、比例 "2:3"、
百分数 "30%" 等——都写在 Equation Editor 里。Word docx 里这些都是 OLE 对象，
parser 一律捕获为公式占位 ⟦F{i}⟧，前端按公式图片渲染（要等 LibreOffice wmf→png）。
对这些简单内容而言是浪费：用户看到前要等预览生成，图片字号、字体也跟周围中文不一致。

本模块从 OLE bin 的 Equation Native stream（MTEF 二进制）中提取简单文本内容，
让 parser 在结构阶段就把这些公式占位**直接替换为纯文本**嵌入 content_text，
绕过整条 OLE→PNG 渲染路径。

实现：解析 MTEF v5 (DSMT4/5) 二进制：

- 跳过 28 字节 header + 字体表，找首个 0x0a (LINE record) 起始的 records 区。
- 若 records 区含 0x0b (PILE/SUB/SUP/MATRIX 等结构 marker)，是复杂公式，
  返回 None 保留为图片（开方、分式、上下标、根号、矩阵等）。
- 提取 typeface marker 后的 ASCII 字符：
  - 0x88 = Times Roman（数字、英文字母正体、ASCII 标点）
  - 0x82 = Symbol（小数点等）
  - 0x83 = Cambria Math Italic（数学斜体字母 / 函数名 / 变量）
- 拼成字符串，仅当满足白名单格式才返回——白名单收紧到几种结构清晰的简单模式，
  避免漏字符（如 SYM/特殊符号未被提取）导致语义错误。

覆盖率：实测 4 份真实数学卷约 50% OLE 可降级——纯数字、单字母变量、几何点名、
简单函数 f(x)、比例 N:M、百分数 N%。开方/分式/根号/上下标/希腊字母 OLE 保留为
图片，由 LibreOffice wmf→png 渲染。

视觉权衡：MathType 渲染字母用 italic（Cambria Math），降级为纯文本是 regular，
字体风格略有差异但字号与周围中文一致，比"被拉伸的 2.2em PNG"更协调。
"""
import re
from pathlib import Path

try:
    import olefile
except ImportError:
    olefile = None

# 安全降级白名单：仅这些结构清晰的简单模式才降级为文本，避免漏字符的语义损失。
# 关键约束：白名单只能含数字 + ASCII 标点。任何字母模式都禁止——
# typeface=5/6（Euclid Extra/Symbol）下的 △(0x0394) ⊥(0x22A5) 等数学符号
# 在 records 区被静默跳过（_TYPEFACE_MARKERS 不含 0x85/0x86），
# 留下相邻的字母如 "PA⊥" → "PA"、"△ABC" → "ABC"，命中 [A-Z]{2,6} 后
# 把 ⊥/△ 永久丢掉。字母 OLE 一律走 MathML 路径正确呈现。
_SAFE_PATTERNS = [
    r'[0-9]{1,3}',                          # 整数 (0-999)
    r'[0-9]{1,3}\.[0-9]{1,2}',              # 小数 ("7.3", "10.7")
    r'[0-9]{1,3}%',                         # 百分数 ("30%")
    r'[0-9]+:[0-9]+',                       # 比例 ("2:3")
]
_SAFE_RE = re.compile('^(?:' + '|'.join(_SAFE_PATTERNS) + ')$')

# typeface markers we extract from
_TYPEFACE_MARKERS = (0x82, 0x83, 0x88)

# PILE / SUB / SUP / MATRIX 等结构 record marker — 任一出现即视为复杂公式
_STRUCTURE_MARKER = 0x0b


def extract_simple_text(ole_bin_path: str | Path) -> str | None:
    """从 OLE bin 提取简单可降级文本；复杂公式（含分式/根号/上下标/特殊符号）返回 None。"""
    if olefile is None:
        return None
    p = Path(ole_bin_path)
    if not p.exists():
        return None
    try:
        ole = olefile.OleFileIO(str(p))
        data = ole.openstream(['Equation Native']).read()
        ole.close()
    except Exception:
        return None

    body = data[28:]
    line_pos = body.find(b'\x0a')
    if line_pos < 0:
        return None
    records = body[line_pos:]

    if _STRUCTURE_MARKER in records:
        return None

    chars: list[str] = []
    i = 0
    while i < len(records) - 1:
        if records[i] in _TYPEFACE_MARKERS and 32 <= records[i + 1] < 127:
            chars.append(chr(records[i + 1]))
            i += 2
            continue
        i += 1
    text = ''.join(chars)

    if _SAFE_RE.match(text):
        return text
    return None


# 旧名 alias 保持向后兼容
extract_simple_number = extract_simple_text
