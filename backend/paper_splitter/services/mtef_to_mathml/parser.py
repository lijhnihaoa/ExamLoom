# Ported from jure/mathtype lib/records5/mtef.rb @80413caa
"""MTEF v5 二进制流解析器：从 bytes 解析到 Python AST 字典树。"""
from __future__ import annotations

import math
import struct
from typing import Any


class _MtefUnsupported(Exception):
    """内部 sentinel：遇到白名单外 record / 字段越界 / 已知不支持结构时抛出。"""


# ---------------------------------------------------------------------------
# 二进制读取辅助
# ---------------------------------------------------------------------------

class BinaryReader:
    """逐字节从 bytes 流中读取基本类型，越界时 raise _MtefUnsupported。

    也支持 bit-stream 读取（read_bit4），用于 eqn_prefs Entry 的位连续解析。

    Args:
        data: 待解析的字节序列。
    """

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0
        self._bit_buf = 0      # 当前缓冲的位数据
        self._bit_count = 0    # 缓冲里有几位 bit 未消费

    @property
    def pos(self) -> int:
        """当前读取位置。"""
        return self._pos

    def remaining(self) -> int:
        """剩余可读字节数。"""
        return len(self._data) - self._pos

    def read_byte(self) -> int:
        """读取 1 字节无符号整数 (0-255)。"""
        if self._pos >= len(self._data):
            raise _MtefUnsupported(f"read_byte: EOF at pos={self._pos}")
        val = self._data[self._pos]
        self._pos += 1
        return val

    def read_int8(self) -> int:
        """读取 1 字节有符号整数 (-128..127)。"""
        b = self.read_byte()
        return b if b < 128 else b - 256

    def read_uint16le(self) -> int:
        """读取 2 字节小端无符号 16-bit 整数。"""
        if self._pos + 2 > len(self._data):
            raise _MtefUnsupported(f"read_uint16le: EOF at pos={self._pos}")
        val = struct.unpack_from("<H", self._data, self._pos)[0]
        self._pos += 2
        return val

    def read_int16le(self) -> int:
        """读取 2 字节小端有符号 16-bit 整数。"""
        if self._pos + 2 > len(self._data):
            raise _MtefUnsupported(f"read_int16le: EOF at pos={self._pos}")
        val = struct.unpack_from("<h", self._data, self._pos)[0]
        self._pos += 2
        return val

    def read_stringz(self) -> str:
        """读取 null-terminated ASCII 字符串。"""
        end = self._data.find(b"\x00", self._pos)
        if end == -1:
            raise _MtefUnsupported(f"read_stringz: no null terminator at pos={self._pos}")
        s = self._data[self._pos:end].decode("ascii", errors="replace")
        self._pos = end + 1
        return s

    def read_bytes(self, n: int) -> bytes:
        """读取 n 字节。"""
        if self._pos + n > len(self._data):
            raise _MtefUnsupported(f"read_bytes({n}): EOF at pos={self._pos}")
        val = self._data[self._pos : self._pos + n]
        self._pos += n
        return val

    def read_bit4(self) -> int:
        """从位流读 4 bit（MSB first，与 BinData bit4 语义一致）。

        多次调用 read_bit4 之间不会自动字节对齐，实现 jure BinData bit4 的
        位连续语义：多个 Entry 在整个 eqn_prefs record 中位连续，
        只有 record 末尾调用 resume_byte_alignment 才对齐。
        """
        if self._bit_count < 4:
            # 取下一个字节，高位先用
            b = self.read_byte()
            self._bit_buf = (self._bit_buf << 8) | b
            self._bit_count += 8
        # 取最高的 4 bit
        shift = self._bit_count - 4
        val = (self._bit_buf >> shift) & 0x0F
        # 清掉这 4 bit
        self._bit_buf &= (1 << shift) - 1
        self._bit_count -= 4
        return val

    def resume_byte_alignment(self) -> None:
        """丢弃当前 bit 缓冲，确保下次读取从字节边界开始。

        对应 jure BinData 的 resume_byte_alignment 语义：整个 eqn_prefs
        record 末尾才字节对齐，中间的 int8 字段读取前需先对齐。
        """
        self._bit_buf = 0
        self._bit_count = 0

    def read_mtuint(self) -> int:
        """读取 mt_uint：1 字节，若为 0xFF 则再读 2 字节组成 16-bit 值。

        参考 records5/mtuint.rb：
          _first < 0xFF => _first
          else           => _third << 8 | _second
        """
        first = self.read_byte()
        if first < 0xFF:
            return first
        second = self.read_byte()
        third = self.read_byte()
        return (third << 8) | second

    def read_mtef16(self) -> int:
        """读取 mtef16：与 uint16le 相同（参考 mtuint.rb 中 Mt_uint 子类 mtef16 行为）。"""
        return self.read_uint16le()


# ---------------------------------------------------------------------------
# MTEF v5 常量
# ---------------------------------------------------------------------------

# record_type 值 → 名称映射（参考 records5/mtef.rb RECORD_NAMES）
RECORD_NAMES: dict[int, str] = {
    0: "end",
    1: "slot",
    2: "char",
    3: "tmpl",
    4: "pile",
    5: "matrix",
    6: "embell",
    7: "ruler",
    8: "font_style_def",
    9: "size",
    10: "full",
    11: "sub",
    12: "sub2",
    13: "sym",
    14: "subsym",
    15: "color",
    16: "color_def",
    17: "font_def",
    18: "eqn_prefs",
    19: "encoding_def",
    100: "future",
    102: "mt_comment",
}

# 支持的 record type：0=end, 1=slot/line, 2=char, 3=tmpl, 4=pile, 5=matrix（核心），
# 6=embell（跳过），7=ruler（跳过），8=font_style_def（跳过），9=size（输出节点），
# 10=full, 11=sub, 12=sub2, 13=sym, 14=subsym（空 payload 输出），
# 15=color（跳过），16=color_def（跳过），17=font_def（输出节点），
# 18=eqn_prefs（完整解析），19=encoding_def（输出节点），
# 100/102=future/mt_comment（输出节点），>=100 其他=future 格式跳过。
# 完全未知 record type 抛出 _MtefUnsupported。

# OPTIONS 位掩码（参考 records5/mtef.rb OPTIONS）
_OPT_NUDGE = 0x08
_OPT_CHAR_EMBELL = 0x01
_OPT_CHAR_FUNC_START = 0x02
_OPT_CHAR_ENC_CHAR_8 = 0x04
_OPT_CHAR_ENC_CHAR_16 = 0x10
_OPT_CHAR_ENC_NO_MTCODE = 0x20
_OPT_LINE_NULL = 0x01
_OPT_LINE_LSPACE = 0x04
_OPT_LP_RULER = 0x02

# embell 值 → 名称（参考 records5/embell.rb，与 xsl/embellishment.xsl 的
# `embell[embell='embXXX']` 模板一一对应）。char 带 _OPT_CHAR_EMBELL 时，
# embell record 的值经此映射输出为 <embell>名称</embell>，供 mover 反转 + XSLT 渲染。
_EMBELL_NAMES: dict[int, str] = {
    2: "emb1DOT", 3: "emb2DOT", 4: "emb3DOT", 24: "emb4DOT",
    25: "embU_1DOT", 26: "embU_2DOT", 27: "embU_3DOT", 28: "embU_4DOT",
    5: "emb1PRIME", 6: "emb2PRIME", 7: "embBPRIME", 18: "emb3PRIME",
    8: "embTILDE", 30: "embU_TILDE", 9: "embHAT",
    11: "embRARROW", 12: "embLARROW", 13: "embBARROW",
    14: "embR1ARROW", 15: "embL1ARROW",
    33: "embU_RARROW", 34: "embU_LARROW", 35: "embU_BARROW",
    36: "embU_R1ARROW", 37: "embU_L1ARROW",
    17: "embOBAR", 29: "embU_BAR",
    19: "embFROWN", 20: "embSMILE", 31: "embU_FROWN", 32: "embU_SMILE",
    10: "embNOT", 21: "embX_BARS", 16: "embMBAR", 22: "embUP_BAR", 23: "embDOWN_BAR",
}

# HALIGN / VALIGN（参考 records/mtef.rb）
HALIGN: dict[int, str] = {
    1: "left",
    2: "center",
    3: "right",
    4: "al",
    5: "dec",
}
VALIGN: dict[int, str] = {
    0: "top_baseline",
    1: "center_baseline",
    2: "bottom_baseline",
    3: "center",
    4: "axis",
}

# Template SELECTORS（参考 records5/tmpl.rb SELECTORS）
TMPL_SELECTORS: dict[int, str] = {
    0: "tmANGLE",
    1: "tmPAREN",
    2: "tmBRACE",
    3: "tmBRACK",
    4: "tmBAR",
    5: "tmDBAR",
    6: "tmFLOOR",
    7: "tmCEILING",
    8: "tmOBRACK",
    9: "tmINTERVAL",
    10: "tmROOT",
    11: "tmFRACT",
    12: "tmUBAR",
    13: "tmOBAR",
    14: "tmARROW",
    15: "tmINTEG",
    16: "tmSUM",
    17: "tmPROD",
    18: "tmCOPROD",
    19: "tmUNION",
    20: "tmINTER",
    21: "tmINTOP",
    22: "tmSUMOP",
    23: "tmLIM",
    24: "tmHBRACE",
    25: "tmHBRACK",
    26: "tmLDIV",
    27: "tmSUB",
    28: "tmSUP",
    29: "tmSUBSUP",
    30: "tmDIRAC",
    31: "tmVEC",
    32: "tmTILDE",
    33: "tmHAT",
    34: "tmARC",
    35: "tmJSTATUS",
    36: "tmSTRIKE",
    37: "tmBOX",
}

# Tmpl variation rules（参考 records5/tmpl.rb VARIATIONS）
# 使用 selector 整数或 range 作为 key，检查 variation bits
# 格式：{ selector_or_range: { bit: name_or_subdict, ... }, ... }
_TMPL_VARIATIONS: list[tuple[Any, dict]] = [
    # Fences 0..8
    (range(0, 9), {0x0001: "tvFENCE_L", 0x0002: "tvFENCE_R"}),
    # Root
    (10, {0: "tvROOT_SQ", 1: "tvROOT_NTH"}),
    # Fractions
    (11, {0x0001: "tvFR_SMALL", 0x0002: "tvFR_SLASH", 0x0004: "tvFR_BASE"}),
    # Over/Under bars
    (range(12, 14), {0x0001: "tvBAR_DOUBLE"}),
    # Arrows
    (14, {
        0x0000: "tvAR_SINGLE",
        0x0001: "tvAR_DOUBLE",
        0x0002: "tvAR_HARPOON",
        0x0004: {0x0008: "tvAR_TOPBOTTOM", 0x0004: "tvAR_TOP"},
        0x0008: {0x0004: "tvAR_TOPBOTTOM", 0x0008: "tvAR_BOTTOM"},
        0x0010: {0x0001: "tvAR_LOS", 0x0002: "tvAR_LOS", 0x0010: "tvAR_LEFT"},
        0x0020: {0x0001: "tvAR_SOL", 0x0002: "tvAR_SOL", 0x0020: "tvAR_RIGHT"},
    }),
    # Integrals specific
    (15, {
        0x0001: "tvINT_1",
        0x0002: "tvINT_2",
        0x0003: "tvINT_3",
        0x0004: "tvINT_LOOP",
        0x0008: "tvINT_CW_LOOP",
        0x000C: "tvINT_CCW_LOOP",
        0x0100: "tvINT_EXPAND",
    }),
    # Limit variations for 15..23
    (range(15, 24), {
        0x0010: "tvBO_LOWER",
        0x0020: "tvBO_UPPER",
        0x0040: "tvBO_SUM",
        -0x0040: "tvBO_INT",
    }),
    # tmLIM
    (23, {0: "tvSUBAR", 1: "tvDUBAR"}),
    # Horizontal braces/brackets
    (range(24, 26), {0x0001: "tvHB_TOP"}),
    # Long division
    (26, {0x0001: "tvLD_UPPER"}),
    # Sub/Sup
    (range(27, 30), {0x0001: "tvSU_PRECEDES"}),
    # Dirac
    (30, {0x0001: "tvDI_LEFT", 0x0002: "tvDI_RIGHT"}),
    # Vectors
    (31, {0x0001: "tvVE_LEFT", 0x0002: "tvVE_RIGHT", 0x0004: "tvVE_UNDER", 0x0008: "tvVE_HARPOON"}),
    # Hats/arcs/tilde
    (range(32, 36), {}),
    # Overstrikes
    (36, {0x0001: "tvST_HORIZ", 0x0002: "tvST_UP", 0x0004: "tvST_DOWN"}),
    # Boxes
    (37, {0x0001: "tvBX_ROUND", 0x0002: "tvBX_LEFT", 0x0004: "tvBX_RIGHT",
          0x0008: "tvBX_TOP", 0x0010: "tvBX_BOTTOM"}),
    # Interval (digit mode, selector 9)
    (9, {
        0x0002: {0x0020: "tvINTV_LBLB", 0x0010: "tvINTV_LBRP"},
        0x0003: {0x0030: "tvINTV_RBRB", 0x0020: "tvINTV_RBLB"},
        0x0000: {0x0030: "tvINTV_LPRB"},
    }),
]

# selector == 9 使用 digit mode（参考 tmpl.rb DIGIT_MODE_VARIATIONS）
_DIGIT_MODE_SELECTORS = frozenset({9})


def _compute_tmpl_variations(selector: int, variation: int) -> list[str]:
    """根据 selector 和 variation 整数，计算适用的 variation 字符串列表。

    Args:
        selector: tmpl selector 整数。
        variation: variation 整数（已解码）。

    Returns:
        适用的 variation 名称列表（可能为空）。
    """
    result: list[str] = []
    is_digit_mode = selector in _DIGIT_MODE_SELECTORS

    # 收集匹配 selector 的所有 variation 规则
    merged: dict = {}
    for sel_key, bits_dict in _TMPL_VARIATIONS:
        matches = False
        if isinstance(sel_key, range):
            matches = selector in sel_key
        else:
            matches = sel_key == selector
        if matches:
            merged.update(bits_dict)

    seen: set[str] = set()
    for flag, value in merged.items():
        if is_digit_mode:
            active = _check_digit_flag(variation, flag)
        else:
            if flag < 0:
                active = not _check_bitmask_flag(variation, -flag)
            else:
                active = _check_bitmask_flag(variation, flag)

        if not active:
            continue

        if isinstance(value, dict):
            # 条件性二级查找
            for cond_flag, cond_name in value.items():
                if _check_bitmask_flag(variation, cond_flag):
                    if cond_name not in seen:
                        result.append(cond_name)
                        seen.add(cond_name)
                    break
        elif isinstance(value, str):
            if value not in seen:
                result.append(value)
                seen.add(value)

    return result


def _check_bitmask_flag(variation: int, flag: int) -> bool:
    if flag == 0:
        return (variation & 0xF) == 0
    return (variation & flag) == flag


def _check_digit_flag(variation: int, flag: int) -> bool:
    """digit mode 检查（参考 tmpl.rb check_digit）。"""
    if flag == 0:
        digits = 1
    else:
        digits = math.ceil(math.log(flag + 1, 16))
    mask = 15 << (4 * digits - 4)
    variation_digit = (variation & mask) >> (digits * 4 - 4)
    flag_digit = (flag & mask) >> (digits * 4 - 4)
    return variation_digit == flag_digit


# ---------------------------------------------------------------------------
# AST 节点类型（使用简单 dict 以保持与 jure 的结构对齐）
# ---------------------------------------------------------------------------

# AST 节点是嵌套 dict，结构：
# { "tag": str, "attrs": dict[str, Any], "children": list[dict] }
# 特殊 text 节点：{ "tag": "#text", "value": str }

def _node(tag: str, children: list | None = None, **attrs: Any) -> dict[str, Any]:
    return {"tag": tag, "attrs": attrs, "children": children or []}


def _text(value: str) -> dict[str, Any]:
    return {"tag": "#text", "value": value}


# ---------------------------------------------------------------------------
# MTEF v5 解析器主入口
# ---------------------------------------------------------------------------

def parse_mtef(data: bytes) -> dict[str, Any]:
    """解析 MTEF v5 二进制流（data[28:] 后的部分），返回 AST dict。

    Args:
        data: 从 OLE Equation Native 流中提取的字节（已跳过 28 字节 OLE header）。

    Returns:
        AST dict，根节点 tag 为 "root"，包含 "mtef" 子节点。

    Raises:
        _MtefUnsupported: 遇到白名单外 record 或解析失败时。
    """
    reader = BinaryReader(data)

    # 读取 5 字节 MTEF 头
    mtef_version = reader.read_byte()
    platform = reader.read_byte()
    product = reader.read_byte()
    product_version = reader.read_byte()
    product_subversion = reader.read_byte()

    if mtef_version != 5:
        raise _MtefUnsupported(f"Only MTEF v5 supported, got v{mtef_version}")

    # 读取 application_key（null-terminated string）和 equation_options
    application_key = reader.read_stringz()
    eq_options_raw = reader.read_byte()
    equation_options = "inline" if eq_options_raw == 1 else "block"

    # 构建 mtef 节点
    mtef_node = _node("mtef")
    mtef_node["children"].append(_node("mtef_version", [_text(str(mtef_version))]))
    mtef_node["children"].append(_node("platform", [_text(str(platform))]))
    mtef_node["children"].append(_node("product", [_text(str(product))]))
    mtef_node["children"].append(_node("product_version", [_text(str(product_version))]))
    mtef_node["children"].append(_node("product_subversion", [_text(str(product_subversion))]))
    mtef_node["children"].append(_node("application_key", [_text(application_key)]))
    mtef_node["children"].append(_node("equation_options", [_text(equation_options)]))

    # 解析 record 数组
    _parse_record_array(reader, mtef_node["children"])

    root_node = _node("roots", [mtef_node])
    return root_node


def _read_nudge(reader: BinaryReader) -> dict[str, Any]:
    """读取 nudge 结构。

    参考 records/nudge.rb RecordNudge：
    - 先读 2 个 int8（_small_dx, _small_dy），各值加 128 存储
    - 若 _small_dx == -128 AND _small_dy == -128，说明是"大偏移"：
      继续读 2 个 mtef16（_large_dx, _large_dy）
      dx = _large_dx, dy = _large_dy
    - 否则：dx = _small_dx - 128, dy = _small_dy - 128
    """
    small_dx = reader.read_int8()
    small_dy = reader.read_int8()
    if small_dx == -128 and small_dy == -128:
        dx = reader.read_mtef16()
        dy = reader.read_mtef16()
    else:
        dx = small_dx - 128
        dy = small_dy - 128
    return _node("nudge", [
        _node("dx", [_text(str(dx))]),
        _node("dy", [_text(str(dy))]),
    ])


def _skip_ruler(reader: BinaryReader) -> None:
    """跳过 RULER record payload（不输出到 AST）。

    参考 jure records/ruler.rb RecordRuler：
      int8  :n_stops
      array :tab_stops, initial_length: :n_stops do
        int8   :tab_stop_type    # 1 byte
        mtef16 :tab_stop         # 2 bytes little-endian uint16
      end

    每个 tab stop = 1 (tab_stop_type) + 2 (mtef16) = 3 bytes。
    Audit fix: implementer 之前用 read_uint16le 读 n_stops (多消耗 1B) 且每个
    tab stop 按 4B 算（应为 3B）。
    """
    tab_count = reader.read_int8()
    # 每个 tab stop：1B tab_stop_type + 2B mtef16 = 3B
    reader.read_bytes(tab_count * 3)


def _parse_record_array(
    reader: BinaryReader,
    out: list[dict[str, Any]],
    until_end: bool = True,
) -> None:
    """解析 record 数组直到遇到 END record（record_type == 0）。

    Args:
        reader: 二进制读取器。
        out: 输出节点列表（in-place append）。
        until_end: 若 True，遇到 END 就停止（消耗掉 END byte）；若 False 则只读一个 record。
    """
    while True:
        record_type = reader.read_byte()

        if record_type == 0:
            # END record：追加 end 节点，停止
            out.append(_node("end"))
            return

        tag = RECORD_NAMES.get(record_type)

        # 核心白名单：slot/line(1), char(2), tmpl(3), pile(4), matrix(5)
        if record_type == 1:
            _parse_line_record(reader, out)
        elif record_type == 2:
            _parse_char_record(reader, out)
        elif record_type == 3:
            _parse_tmpl_record(reader, out)
        elif record_type == 4:
            _parse_pile_record(reader, out)
        elif record_type == 5:
            _parse_matrix_record(reader, out)

        # 可跳过 records（输出为轻量节点或完全跳过）
        elif record_type == 6:
            # embell：读取 options + optional nudge + embell byte
            options = reader.read_int8()
            if options & _OPT_NUDGE:
                _read_nudge(reader)
            embell_val = reader.read_int8()
            # 输出 <embell>名称</embell> 节点（mover 反转进 <embell> 包装，XSLT 渲染）。
            # 未知值不输出 → embellishment_list 仅含 end，mover 守卫会保留 base 不丢字。
            name = _EMBELL_NAMES.get(embell_val)
            if name:
                out.append(_node("embell", [_text(name)]))
        elif record_type == 7:
            # ruler：跳过
            _skip_ruler(reader)
        elif record_type == 8:
            # font_style_def：mt_uint + int8
            reader.read_mtuint()
            reader.read_int8()
        elif record_type == 9:
            # size：解析并输出（XSL 中不处理 size，但需要跳过正确字节）
            _parse_size_record(reader, out)
        elif record_type == 10:
            # full：空 payload，输出节点
            out.append(_node("full"))
        elif record_type == 11:
            # sub：空 payload，输出节点
            out.append(_node("sub"))
        elif record_type == 12:
            # sub2：空 payload
            out.append(_node("sub2"))
        elif record_type == 13:
            # sym：空 payload，输出节点
            out.append(_node("sym"))
        elif record_type == 14:
            # subsym：空 payload
            out.append(_node("subsym"))
        elif record_type == 15:
            # color：mt_uint
            reader.read_mtuint()
        elif record_type == 16:
            # color_def: int8 options + RGB (3 mtef16) 或 CMYK (4 mtef16) + 可选 stringz name
            # 参考 jure records5/color_def.rb + bintypes.rb（mtef16 = 2 byte little-endian uint16）
            # mtefCOLOR_CMYK=0x01, mtefCOLOR_NAME=0x04（参考 records5/mtef.rb OPTIONS）
            options = reader.read_byte()
            if options & 0x01:  # CMYK
                # Audit fix: jure 规定 mtef16 (2B)，implementer 之前错读 1B
                reader.read_uint16le()  # cyan
                reader.read_uint16le()  # magenta
                reader.read_uint16le()  # yellow
                reader.read_uint16le()  # black
            else:  # RGB
                # Audit fix: jure 规定 mtef16 (2B)，implementer 之前错读 1B
                reader.read_uint16le()  # red
                reader.read_uint16le()  # green
                reader.read_uint16le()  # blue
            if options & 0x04:  # has name (mtefCOLOR_NAME)
                reader.read_stringz()
        elif record_type == 17:
            # font_def：mt_uint + stringz
            _enc_idx = reader.read_mtuint()
            _font_name = reader.read_stringz()
            out.append(_node("font_def", [
                _node("enc_def_index", [_text(str(_enc_idx))]),
                _node("font_name", [_text(_font_name)]),
            ]))
        elif record_type == 18:
            # eqn_prefs：复杂结构，需要完整解析才能跳过
            _parse_eqn_prefs(reader, out)
        elif record_type == 19:
            # encoding_def：stringz
            name = reader.read_stringz()
            out.append(_node("encoding_def", [
                _node("name", [_text(name)]),
            ]))
        elif record_type == 102:
            # mt_comment：mt_uint comment_length + stringz comment_type + stringz comment_data
            # 参考 records5/comment.rb RecordMtComment
            comment_length = reader.read_mtuint()
            comment_type = reader.read_stringz()
            comment_data = reader.read_stringz()
            out.append(_node("mt_comment", [
                _node("comment_length", [_text(str(comment_length))]),
                _node("comment_type", [_text(comment_type)]),
                _node("comment_data", [_text(comment_data)]),
            ]))
        elif record_type >= 100:
            # future record：uint8 skip + skip bytes
            # 参考 records5/future.rb RecordFuture
            skip_n = reader.read_byte()
            reader.read_bytes(skip_n)
            out.append(_node("future", [
                _node("skip", [_text(str(skip_n))]),
            ]))
        else:
            # 完全未知 record type → 触发兜底
            raise _MtefUnsupported(
                f"Unknown record_type={record_type} not in whitelist"
            )


def _parse_line_record(reader: BinaryReader, out: list[dict]) -> None:
    """解析 LINE (slot) record，添加 slot 节点。

    参考 records5/line.rb RecordLine。
    """
    options = reader.read_int8()
    node = _node("slot")
    node["children"].append(_node("options", [_text(str(options))]))

    if options & _OPT_NUDGE:
        node["children"].append(_read_nudge(reader))

    if options & _OPT_LINE_LSPACE:
        _lspace = reader.read_mtef16()

    if options & _OPT_LP_RULER:
        _skip_ruler(reader)

    if not (options & _OPT_LINE_NULL):
        # 读取 object_list 直到 END
        _parse_record_array(reader, node["children"])
    else:
        # NULL line：不读 object list，但 jure 里会输出 slot 节点（options=1）
        pass  # 空 slot

    out.append(node)


def _parse_char_record(reader: BinaryReader, out: list[dict]) -> None:
    """解析 CHAR record，添加 char 节点。

    参考 records5/char.rb RecordChar。
    """
    options = reader.read_int8()
    node = _node("char")

    nudge_node: dict[str, Any] | None = None
    if options & _OPT_NUDGE:
        nudge_node = _read_nudge(reader)

    typeface_raw = reader.read_int8()
    typeface = typeface_raw + 128  # 参考 char.rb typeface() 方法

    mt_code_value_raw: int | None = None
    if not (options & _OPT_CHAR_ENC_NO_MTCODE):
        mt_code_value_raw = reader.read_mtef16()

    font_position: int | None = None
    if options & _OPT_CHAR_ENC_CHAR_8:
        font_position = reader.read_byte()
    elif options & _OPT_CHAR_ENC_CHAR_16:
        font_position = reader.read_mtef16()

    # 读取可选的 embellishment list
    embellishment_children: list[dict] = []
    if options & _OPT_CHAR_EMBELL:
        _parse_record_array(reader, embellishment_children)

    # 计算 variation（参考 char.rb）
    variation: str
    if typeface in (1, 9, 10):
        variation = "textmode"
    else:
        variation = "mathmode"

    # 构建节点子元素（对照 jure expected XML）
    if nudge_node:
        node["children"].append(nudge_node)
    node["children"].append(_node("typeface", [_text(str(typeface))]))
    if mt_code_value_raw is not None:
        node["children"].append(
            _node("mt_code_value", [_text(f"0x{mt_code_value_raw:04X}")])
        )
    node["children"].append(_node("options", [_text(str(options))]))
    if font_position is not None:
        node["children"].append(_node("font_position", [_text(str(font_position))]))
    node["children"].append(_node("variation", [_text(variation)]))
    if embellishment_children:
        embell_list_node = _node("embellishment_list", embellishment_children)
        node["children"].append(embell_list_node)

    out.append(node)


def _parse_tmpl_record(reader: BinaryReader, out: list[dict]) -> None:
    """解析 TMPL record，添加 tmpl 节点。

    参考 records5/tmpl.rb RecordTmpl。
    """
    options = reader.read_int8()
    node = _node("tmpl")

    if options & _OPT_NUDGE:
        node["children"].append(_read_nudge(reader))

    selector_raw = reader.read_int8()
    # 注意 _selector 是 int8，可能为负数（Ruby BinData int8）
    # 但 SELECTORS 用的是 0..37，所以如果是负数可能是有符号读取问题
    # 实际上 Ruby 里 int8 读取后 SELECTORS 查找，0..37 都是正数范围
    selector_str = TMPL_SELECTORS.get(selector_raw, f"unknown_{selector_raw}")

    # 读取 variation（1 or 2 bytes）
    var_first = reader.read_int8()
    var_second = 0
    if var_first & 0x80:
        var_second = reader.read_int8()
    variation_int = (var_first & 0x7F) | (var_second << 8)

    # 计算 variation 字符串列表
    variation_strs = _compute_tmpl_variations(selector_raw, variation_int)

    # 读取 template_specific_options
    tmpl_specific_opts = reader.read_int8()

    # 构建 tmpl 节点
    node["children"].append(_node("selector", [_text(selector_str)]))
    for v in variation_strs:
        node["children"].append(_node("variation", [_text(v)]))
    node["children"].append(_node("template_specific_options", [_text(str(tmpl_specific_opts))]))

    # 读取 subobject_list 直到 END
    _parse_record_array(reader, node["children"])

    out.append(node)


def _parse_pile_record(reader: BinaryReader, out: list[dict]) -> None:
    """解析 PILE record，添加 pile 节点。

    参考 records5/pile.rb RecordPile。
    """
    options = reader.read_int8()
    node = _node("pile")
    node["children"].append(_node("options", [_text(str(options))]))

    if options & _OPT_NUDGE:
        node["children"].append(_read_nudge(reader))

    halign_raw = reader.read_int8()
    valign_raw = reader.read_int8()
    halign_str = HALIGN.get(halign_raw, str(halign_raw))
    valign_str = VALIGN.get(valign_raw, str(valign_raw))
    node["children"].append(_node("halign", [_text(halign_str)]))
    node["children"].append(_node("valign", [_text(valign_str)]))

    if options & _OPT_LP_RULER:
        _skip_ruler(reader)

    _parse_record_array(reader, node["children"])

    out.append(node)


def _parse_matrix_record(reader: BinaryReader, out: list[dict]) -> None:
    """解析 MATRIX record，添加 matrix 节点。

    参考 records5/matrix.rb RecordMatrix。
    """
    options = reader.read_int8()
    node = _node("matrix")
    node["children"].append(_node("options", [_text(str(options))]))

    if options & _OPT_NUDGE:
        node["children"].append(_read_nudge(reader))

    valign_raw = reader.read_int8()
    h_just_raw = reader.read_int8()
    v_just_raw = reader.read_int8()
    rows = reader.read_int8()
    cols = reader.read_int8()

    valign_str = VALIGN.get(valign_raw, str(valign_raw))
    h_just_str = HALIGN.get(h_just_raw, str(h_just_raw))
    v_just_str = VALIGN.get(v_just_raw, str(v_just_raw))

    node["children"].append(_node("valign", [_text(valign_str)]))
    node["children"].append(_node("h_just", [_text(h_just_str)]))
    node["children"].append(_node("v_just", [_text(v_just_str)]))
    node["children"].append(_node("rows", [_text(str(rows))]))
    node["children"].append(_node("cols", [_text(str(cols))]))

    # 读取 row_parts: ceil((rows+4)/4) 字节（参考 matrix.rb _row_parts initial_length）
    # NOTE: matrix.rb 写的是 (rows + 4) / 4（整除），即 ceil 向上
    row_parts_bytes = (rows + 4) // 4
    col_parts_bytes = (cols + 4) // 4

    raw_row_parts = reader.read_bytes(row_parts_bytes)
    raw_col_parts = reader.read_bytes(col_parts_bytes)

    # 展开 row_parts：每字节存 4 个 2-bit 值
    row_parts = _expand_partition_bits(raw_row_parts, rows)
    col_parts = _expand_partition_bits(raw_col_parts, cols)

    for val in row_parts:
        node["children"].append(_node("row_parts", [_text(str(val))]))
    for val in col_parts:
        node["children"].append(_node("col_parts", [_text(str(val))]))

    _parse_record_array(reader, node["children"])

    out.append(node)


def _expand_partition_bits(raw: bytes, count: int) -> list[int]:
    """将 matrix row/col_parts bytes 展开为整数列表。

    每字节存 4 个 2-bit 值（低位优先），共取 count+1 个值。
    参考 matrix.rb row_parts / truncate_parts 方法。
    """
    vals: list[int] = []
    for byte in raw:
        for shift in range(0, 8, 2):
            vals.append((byte >> shift) & 0x03)
    # truncate_parts: full_parts*4 + cnt%4 + 1 => count+1 values
    return vals[: count + 1]


def _parse_size_record(reader: BinaryReader, out: list[dict]) -> None:
    """解析 SIZE record（record_type=9），参考 records5/size.rb。"""
    size_select = reader.read_int8()

    if size_select == 101:
        # explicit point size
        point_size_raw = reader.read_mtef16()
        node = _node("size", [
            _node("lsize", [_text("None")]),
            _node("dsize", [_text(str(-point_size_raw // 32 if point_size_raw else 0))]),
        ])
    elif size_select == 100:
        # large delta
        lsize = reader.read_byte()
        dsize_large = reader.read_mtef16()
        dsize = dsize_large // 32
        node = _node("size", [
            _node("lsize", [_text(str(lsize))]),
            _node("dsize", [_text(str(dsize))]),
        ])
    else:
        # simple: size_select = lsize, next byte = dsize+128
        dsize_raw = reader.read_byte()
        dsize = (dsize_raw - 128) // 32
        node = _node("size", [
            _node("lsize", [_text(str(size_select))]),
            _node("dsize", [_text(str(dsize))]),
        ])
    out.append(node)


def _parse_eqn_prefs(reader: BinaryReader, out: list[dict]) -> None:
    """解析 EQN_PREFS record（record_type=18），参考 records5/eqn_prefs.rb。

    这是一个复杂 record，包含 sizes / spaces / styles 数组。
    我们完整解析它以便正确跳过字节，并输出节点给 AST。

    关键：jure BinData 中 Entry 是 bit4 位连续的，多个 Entry 之间不字节对齐。
    遇到 int8 字段（sizes_count / spaces_count / styles_count）之前需要先
    resume_byte_alignment，整个 record 末尾也要对齐。
    """
    options = reader.read_int8()
    node = _node("eqn_prefs")
    node["children"].append(_node("options", [_text(str(options))]))

    # NOTE: jure Ruby 用 int8（有符号），如果 count > 127 会溢出；实测 fixture 未触发。
    sizes_count = reader.read_int8()
    node["children"].append(_node("sizes_count", [_text(str(sizes_count))]))
    for _ in range(sizes_count):
        entry_node = _parse_entry(reader)
        node["children"].append(_node("sizes", entry_node))

    # sizes 数组全部是 bit4 位连续，读完后字节对齐再读 spaces_count（int8）
    reader.resume_byte_alignment()
    spaces_count = reader.read_int8()
    node["children"].append(_node("spaces_count", [_text(str(spaces_count))]))
    for _ in range(spaces_count):
        entry_node = _parse_entry(reader)
        node["children"].append(_node("spaces", entry_node))

    # spaces 数组全部是 bit4 位连续，读完后字节对齐再读 styles_count（int8）
    reader.resume_byte_alignment()
    styles_count = reader.read_int8()
    node["children"].append(_node("styles_count", [_text(str(styles_count))]))
    for _ in range(styles_count):
        font_def_idx = reader.read_int8()
        style_node = _node("styles")
        style_node["children"].append(_node("font_def", [_text(str(font_def_idx))]))
        if font_def_idx != 0:
            font_style = reader.read_int8()
            style_node["children"].append(_node("font_style", [_text(str(font_style))]))
        node["children"].append(style_node)

    # record 末尾再次字节对齐（对应 jure eqn_prefs.rb 末尾的 resume_byte_alignment）
    reader.resume_byte_alignment()

    out.append(node)


def _parse_entry(reader: BinaryReader) -> list[dict]:
    """解析 EQN_PREFS 中的 Entry 结构（bit4 unit + bit4 nibbles until 0xF）。

    参考 eqn_prefs.rb Entry：
      bit4 :unit
      array :nibbles, read_until: lambda { element == 0xF } do bit4 end

    重要：不要 byte-align！多个 Entry 之间在 BinData 里是位连续的，
    byte alignment 只发生在整个 eqn_prefs record 末尾（resume_byte_alignment）。
    使用 reader.read_bit4() 维持跨 Entry 的位流连续性。
    """
    children: list[dict] = []

    unit = reader.read_bit4()
    children.append(_node("unit", [_text(str(unit))]))

    nibbles: list[int] = []
    while True:
        n = reader.read_bit4()
        nibbles.append(n)
        if n == 0xF:
            break

    for n in nibbles:
        children.append(_node("nibbles", [_text(str(n))]))

    return children
