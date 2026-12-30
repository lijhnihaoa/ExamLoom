import json
import re
import sys
from contextvars import ContextVar
from io import BytesIO
from itertools import count
from pathlib import Path

from docx import Document
from docx.enum.text import WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.shared import Inches, Mm, Pt
from paper_splitter.services.big_question import (
    AnswerGroupForCheck, is_big_question,
)
from paper_splitter.services.image_sizing import (
    BLOCK_IMG_MAX_WIDTH_IN,
    inline_img_height_in,
)
from paper_splitter.services.mathml2omml import mathml_to_omml
from paper_splitter.services.paths import UnsafePathError, resolve_media_path
from lxml import etree


def _safe_media_path(raw: object) -> Path | None:
    if raw is None or not isinstance(raw, (str, Path)):
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return resolve_media_path(text)
    except UnsafePathError:
        return None

# 高保真导出开关：True 时把 OLE 公式经 mathml→OMML 转成矢量公式插入,
# 让 LibreOffice/Word 按矢量排版(导出 PDF 不再是 OLE 位图)。转换失败回退 OLE。
# 用 ContextVar 避免逐层函数传参；render_docx 设置,_insert_formula 读取。
_PREFER_OMML: ContextVar[bool] = ContextVar("prefer_omml", default=False)

# 占位符正则:⟦F1⟧（公式）、⟦T1⟧（表格）
_PLACEHOLDER_RE = re.compile(r'⟦([FT])(\d+)⟧')


def _lookup_answer(row: dict, answer_groups: list[dict]) -> dict | None:
    block = row.get("block") or {}
    paired_id = block.get("paired_block_id")
    paper_id = block.get("paper_id")
    num = block.get("original_number")
    if paper_id is None or num is None:
        return None
    for g in answer_groups:
        if g.get("paper_id") != paper_id:
            continue
        # 已配对独立解答块的大题不得匹配其他题型的答案组，仅允许命中其自身配对块
        if paired_id and g.get("block_id") != paired_id:
            continue
        for item in g.get("answer_items", []):
            if item.get("num") == num:
                # 把所属 block 的 formulas 一起返回,供占位符切分用。
                # 字段名下划线前缀:仅 exporter 内部消费,不应被前端等其他消费方读取。
                return {**item, "_block_formulas": g.get("formulas") or []}
    return None


def _render_text_with_placeholders(p, text: str, formulas: list[dict],
                                   tables: list[dict], doc, counter,
                                   *, expand_tables: bool = True):
    """把 text 里的 ⟦F{n}⟧ / ⟦T{n}⟧ 占位符切分,公式 / 表格用真实节点插入。

    - expand_tables=True: 'T' 占位符走 _insert_table 真插表格,返回最后插入的段落
      (调用方继续往里 add_run 时用这个 cur_p)。
    - expand_tables=False: 'T' 占位符退化为 '[表格]' 文字(答案行不应插真表格)。

    无任何 formulas / tables 时仍按占位符切分:F → '[公式]'、T → '[表格]'(避免
    把 ⟦F1⟧ 字面量泄漏到导出文档)。
    """
    cur_p = p
    last_end = 0
    matched = False
    for m in _PLACEHOLDER_RE.finditer(text):
        matched = True
        if m.start() > last_end:
            cur_p.add_run(text[last_end:m.start()])
        kind, idx_str = m.group(1), m.group(2)
        idx = int(idx_str)
        if kind == 'F':
            meta = formulas[idx - 1] if 1 <= idx <= len(formulas) else None
            if meta is not None:
                try:
                    _insert_formula(cur_p, meta, doc, counter)
                except Exception as e:  # noqa: BLE001
                    print(f"[exporter] insert formula {meta.get('placeholder')!r} failed: {e}", file=sys.stderr)
                    cur_p.add_run("[公式]")
            else:
                cur_p.add_run("[公式]")
        else:  # 'T'
            meta = tables[idx - 1] if 1 <= idx <= len(tables) else None
            if expand_tables and meta is not None:
                try:
                    _insert_table(cur_p, meta, doc, counter, formulas)
                    # 表格插在当前段后,新开段落继续后续文字
                    cur_p = doc.add_paragraph()
                except Exception as e:  # noqa: BLE001
                    print(f"[exporter] insert table {meta.get('placeholder')!r} failed: {e}", file=sys.stderr)
                    cur_p.add_run("[表格]")
            else:
                cur_p.add_run("[表格]")
        last_end = m.end()
    if not matched:
        cur_p.add_run(text)
    elif last_end < len(text):
        cur_p.add_run(text[last_end:])
    return cur_p


def _write_answer_line(doc, item: dict, block_formulas: list[dict], counter) -> None:
    """渲染 '答案：xxx' 一行;xxx 内若含 ⟦F{n}⟧ 占位符,
    按 block_formulas 索引插入对应公式 run。"""
    p = doc.add_paragraph()
    head = p.add_run("答案：")
    head.bold = True
    text = item.get("content_text") or ""
    _render_text_with_placeholders(
        p, text, block_formulas, [], doc, counter, expand_tables=False,
    )

_CT_OLE_BIN = 'application/vnd.openxmlformats-officedocument.oleObject'
_CT_WMF = 'image/x-wmf'

# 统一纸张尺寸与页边距预设（mm），供 DOCX 与 PDF 导出共用。
PAPER_SIZES_MM: dict[str, tuple[float, float]] = {
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
    "B5": (176.0, 250.0),
    "B4": (250.0, 353.0),
    "Letter": (215.9, 279.4),
}
_PAPER_SIZES_LOOKUP: dict[str, tuple[float, float]] = {
    k.lower(): v for k, v in PAPER_SIZES_MM.items()
}

MARGIN_PRESETS_MM: dict[str, float] = {
    "narrow": 12.7,
    "紧凑": 12.7,
    "normal": 20.0,
    "标准": 20.0,
    "wide": 25.4,
    "宽": 25.4,
}
_MARGIN_PRESETS_LOOKUP: dict[str, float] = {
    k.lower(): v for k, v in MARGIN_PRESETS_MM.items()
}

_REL_ATTRS = (qn('r:id'), qn('r:embed'), qn('r:link'))


def resolve_page_layout(project: dict | None) -> tuple[float, float, float]:
    """根据 project 解析 (page_w_mm, page_h_mm, margin_mm)，未知值回退 A4 / 20mm。"""
    proj = project or {}
    raw_size = str(proj.get("paper_size") or "").strip().lower()
    page_w_mm, page_h_mm = _PAPER_SIZES_LOOKUP.get(raw_size, PAPER_SIZES_MM["A4"])
    raw_margin = str(proj.get("margin_preset") or "").strip().lower()
    margin_mm = _MARGIN_PRESETS_LOOKUP.get(raw_margin, 20.0)
    return page_w_mm, page_h_mm, margin_mm


def _normalize_row_spans(row: list, raw_spans: list | None) -> list[int]:
    """将某行 cell_spans 归一化为与 row 等长的正整数列表。"""
    spans: list[int] = []
    for idx in range(len(row)):
        val = raw_spans[idx] if isinstance(raw_spans, list) and idx < len(raw_spans) else 1
        try:
            span = max(1, int(val))
        except (TypeError, ValueError):
            span = 1
        spans.append(span)
    return spans


def _normalize_row_rowspans(row: list, raw_rowspans: list | None) -> list[int]:
    """将某行 cell_rowspans 归一化为与 row 等长的非负整数列表（0 表示被纵向合并吞并）。"""
    rowspans: list[int] = []
    for idx in range(len(row)):
        val = raw_rowspans[idx] if isinstance(raw_rowspans, list) and idx < len(raw_rowspans) else 1
        try:
            rspan = max(0, int(val))
        except (TypeError, ValueError):
            rspan = 1
        rowspans.append(rspan)
    return rowspans


def _apply_default_style(doc, project: dict | None = None) -> None:
    """统一字体 / 字号 / 纸张尺寸 / 页边距,让排版与组卷区行宽接近、跟 PDF 对齐。

    - 西文 Calibri / 中文 宋体 / 字号 10.5pt（五号）
    - 纸张与四边页边距读取 project["paper_size"] / project["margin_preset"],
      未知值回退 A4 (210×297mm) 与 20mm
    """
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), "宋体")

    page_w_mm, page_h_mm, margin_mm = resolve_page_layout(project)
    for section in doc.sections:
        section.page_width = Mm(page_w_mm)
        section.page_height = Mm(page_h_mm)
        section.top_margin = Mm(margin_mm)
        section.bottom_margin = Mm(margin_mm)
        section.left_margin = Mm(margin_mm)
        section.right_margin = Mm(margin_mm)


def render_docx(project: dict, rows: list[dict],
                effective_mode: str | None = None,
                answer_groups: list[dict] | None = None,
                *, prefer_omml: bool = False) -> bytes:
    """根据 project + rows 渲染为 Word (.docx) bytes。

    prefer_omml=True 时把 OLE 公式转成矢量 OMML(高保真 PDF 用),失败回退 OLE。
    """
    _tok = _PREFER_OMML.set(prefer_omml)
    try:
        return _render_docx_inner(project, rows, effective_mode, answer_groups)
    finally:
        _PREFER_OMML.reset(_tok)


def _render_docx_inner(project: dict, rows: list[dict],
                       effective_mode: str | None,
                       answer_groups: list[dict] | None) -> bytes:
    doc = Document()
    _apply_default_style(doc, project)
    counter = count(1)
    mode = effective_mode or project.get("answer_display_mode", "per_question")
    answer_groups = answer_groups or []

    if mode == "append_end":
        questions = [r for r in rows if r["slot"] == "question"]
        answers = [r for r in rows if r["slot"] == "answer"]
        for r in questions:
            _write_block(doc, r, counter)
        if answers:
            doc.add_heading("参考答案", level=2)
            for r in answers:
                _write_block(doc, r, counter)
        # 选择/填空答案组汇总
        collected = [(r, _lookup_answer(r, answer_groups)) for r in questions]
        matched = [(r, ans) for r, ans in collected if ans is not None]
        if matched:
            p = doc.add_paragraph()
            p.add_run("选择/填空答案：").bold = True
            cur_p = p
            for idx, (r, ans) in enumerate(matched):
                prefix = f"{r['display_number']}. "
                if idx > 0:
                    prefix = "   " + prefix
                cur_p.add_run(prefix)
                cur_p = _render_text_with_placeholders(
                    cur_p,
                    ans.get("content_text") or "",
                    ans.get("_block_formulas") or [],
                    [],
                    doc,
                    counter,
                    expand_tables=False,
                )
    elif mode == "hidden":
        # 收集 answer_items.num, 用于判断哪些 question 是大题
        ag_for_check = [
            AnswerGroupForCheck(
                paper_id=g.get("paper_id") or "",
                answer_item_nums=[i.get("num") for i in g.get("answer_items") or []
                                  if i.get("num") is not None],
            )
            for g in answer_groups
        ]
        student_lines = int(project.get("student_answer_lines") or 8)
        for r in rows:
            if r["slot"] != "question":
                continue
            _write_block(doc, r, counter)
            block = r.get("block") or {}
            if is_big_question(
                slot=r["slot"],
                block_type=block.get("type") or "",
                paper_id=block.get("paper_id") or "",
                original_number=block.get("original_number"),
                answer_groups=ag_for_check,
                content_text=block.get("content_text"),
                paired_block_id=block.get("paired_block_id"),
            ):
                _write_student_blank(doc, student_lines)
    else:  # per_question
        for r in rows:
            _write_block(doc, r, counter)
            if r["slot"] == "question":
                ans = _lookup_answer(r, answer_groups)
                if ans is not None:
                    _write_answer_line(doc, ans, ans.get("_block_formulas") or [], counter)

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _write_block_prefix(p, row: dict) -> None:
    """在段落 p 的开头写 '{prefix}{num}.（source_label） ' 三段。
    Prefix run 粗体；来源括号 run 非粗体；末尾留一个空格。
    source_label 为逗号分段+题号,与组卷区完全一致(如 2025,朝阳,初三,二模,5)。"""
    block = row["block"]
    prefix = "答 " if row["slot"] == "answer" else ""
    num = row["display_number"]
    head = p.add_run(f"{prefix}{num}.")
    head.bold = True
    src_label = block.get("source_label") or ""
    if src_label:
        src = p.add_run(f"（{src_label}）")
        src.bold = False
    p.add_run(" ")


def _write_block(doc, row: dict, counter) -> None:
    block = row["block"]
    image_meta = _parse_formulas(block.get("image_meta"))

    if block["type"] == "image" and block.get("image_path"):
        path = _safe_media_path(block["image_path"])
        if path is not None and path.exists():
            p = doc.add_paragraph()
            _write_block_prefix(p, row)
            doc.add_picture(str(path), width=Inches(_image_width_in(image_meta, 0)))
            return

    p = doc.add_paragraph()
    _write_block_prefix(p, row)

    text = block.get("content_text") or ""
    formulas = _parse_formulas(block.get("formulas"))
    tables = _parse_formulas(block.get("tables"))   # 同样的 JSON 解析，复用 helper
    _render_text_with_placeholders(p, text, formulas, tables, doc, counter,
                                   expand_tables=True)

    # 结构化块末尾追加图片(若 image_path 非空)
    raw = block.get("image_path") or ""
    for idx, p_str in enumerate(raw.split(";")):
        p_str = p_str.strip()
        if not p_str:
            continue
        path = _safe_media_path(p_str)
        if path is None or not path.exists():
            continue
        doc.add_picture(str(path), width=Inches(_image_width_in(image_meta, idx)))


def _parse_formulas(raw) -> list[dict]:
    if not raw:
        return []
    if isinstance(raw, list):
        return raw
    try:
        return json.loads(raw) or []
    except (TypeError, ValueError):
        return []


def _image_width_in(image_meta: list[dict], idx: int) -> float:
    if 0 <= idx < len(image_meta):
        try:
            value = float(image_meta[idx].get("display_width_in"))
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
    return BLOCK_IMG_MAX_WIDTH_IN


def _add_part(doc_part, role: str, blob: bytes, idx: int) -> str:
    """在导出 docx 里挂一个 image 或 OLE bin part，返回新 rId。"""
    if role == 'image':
        partname = PackURI(f'/word/media/formula{idx}.wmf')
        ct = _CT_WMF
        rt = RT.IMAGE
    else:  # ole_bin
        partname = PackURI(f'/word/embeddings/oleFormula{idx}.bin')
        ct = _CT_OLE_BIN
        rt = RT.OLE_OBJECT
    part = Part(partname, ct, blob, doc_part.package)
    return doc_part.relate_to(part, rt)


def _insert_formula(paragraph, meta: dict, doc, counter) -> None:
    # inline_img: 直接当 inline 小图片插入
    if meta.get('kind') == 'inline_img':
        png_path = _safe_media_path(meta.get('preview_png_path'))
        if png_path is None or not png_path.exists():
            paragraph.add_run('[图]')
            return
        run = paragraph.add_run()
        run.add_picture(str(png_path), height=Inches(inline_img_height_in(meta)))
        return

    # 高保真：OLE 公式优先转矢量 OMML 插入；转换失败则回退到下方 OLE 嵌入。
    if _PREFER_OMML.get() and meta.get('kind') == 'ole' and meta.get('mathml'):
        omath = mathml_to_omml(meta['mathml'])
        if omath is not None:
            paragraph._p.append(omath)
            return

    raw_xml = meta['xml']
    raw_bytes = raw_xml.encode("utf-8") if isinstance(raw_xml, str) else raw_xml
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    elem = etree.fromstring(raw_bytes, parser=parser)
    if elem.getroottree().docinfo.doctype or any(
        isinstance(n, etree._Entity) for n in elem.iter()
    ):
        raise ValueError("Formula XML contains unsafe DOCTYPE or entity reference")

    # 先校验媒体文件是否齐全，避免写入悬空旧 r:id 或在包内残留孤儿 part
    media_list = meta.get('media') or []
    expected_rids: set[str] = set()
    resolved_media: list[tuple[dict, Path]] = []
    missing_media = False
    for media in media_list:
        rid = media.get('rid')
        if rid:
            expected_rids.add(rid)
        path = _safe_media_path(media.get('path'))
        if not rid or path is None or not path.exists():
            missing_media = True
            continue
        resolved_media.append((media, path))

    referenced_rids: set[str] = set()
    for n in elem.iter():
        for attr in _REL_ATTRS:
            val = n.get(attr)
            if val:
                referenced_rids.add(val)

    elem_q = etree.QName(elem)
    is_omml = elem_q.localname in ('oMath', 'oMathPara')

    if not is_omml and (missing_media or (referenced_rids - expected_rids)):
        if meta.get('mathml'):
            try:
                omath = mathml_to_omml(meta['mathml'])
            except Exception as e:  # noqa: BLE001
                print(f"[exporter] fallback mathml_to_omml failed: {e}", file=sys.stderr)
                omath = None
            if omath is not None:
                paragraph._p.append(omath)
                return
        paragraph.add_run('[公式]')
        return

    # 旧 rId → 新 rId
    rid_map: dict[str, str] = {}
    for media, path in resolved_media:
        new_rid = _add_part(doc.part, media['role'], path.read_bytes(), next(counter))
        rid_map[media['rid']] = new_rid

    if rid_map:
        for n in elem.iter():
            for attr in _REL_ATTRS:
                old = n.get(attr)
                if old in rid_map:
                    n.set(attr, rid_map[old])

    # OMML 公式可以直接插到段落；OLE 需要包在 <w:r> 里并去重 shape/OLE ID
    if is_omml:
        paragraph._p.append(elem)
    else:
        shape_id_map: dict[str, str] = {}
        for n in elem.iter():
            local = etree.QName(n).localname if isinstance(n.tag, str) else ""
            if local == 'shape':
                old_id = n.get('id')
                if old_id:
                    new_id = f"_ps_shape_{next(counter)}"
                    shape_id_map[old_id] = new_id
                    n.set('id', new_id)
        for n in elem.iter():
            local = etree.QName(n).localname if isinstance(n.tag, str) else ""
            if local == 'OLEObject':
                shape_ref = n.get('ShapeID')
                if shape_ref in shape_id_map:
                    n.set('ShapeID', shape_id_map[shape_ref])
                if n.get('ObjectID') is not None:
                    n.set('ObjectID', f"_ps_ole_{next(counter)}")
        new_r = etree.SubElement(paragraph._p, qn('w:r'))
        new_r.append(elem)


def _insert_table(paragraph, meta: dict, doc, counter,
                  block_formulas: list[dict]) -> None:
    """按 meta['cells']、meta['cell_spans'] 与 meta['cell_rowspans'] 重建表格,cell 内 ⟦F⟧
    占位符走 _insert_formula 重新挂新 docx 的 rId(直接复用原 <w:tbl> XML 会让 OLE/image rId
    指向不存在的 relationship,选项 cell 显示为空或乱码)。"""
    cells_2d = meta.get('cells') or []
    rows_n = len(cells_2d)
    if rows_n == 0:
        return
    raw_cell_spans = meta.get('cell_spans') if isinstance(meta.get('cell_spans'), list) else []
    raw_cell_rowspans = meta.get('cell_rowspans') if isinstance(meta.get('cell_rowspans'), list) else []
    spans_2d = [
        _normalize_row_spans(row, raw_cell_spans[r_idx] if r_idx < len(raw_cell_spans) else None)
        for r_idx, row in enumerate(cells_2d)
    ]
    rowspans_2d = [
        _normalize_row_rowspans(row, raw_cell_rowspans[r_idx] if r_idx < len(raw_cell_rowspans) else None)
        for r_idx, row in enumerate(cells_2d)
    ]
    cols_n = max((sum(sp) for sp in spans_2d), default=0)
    if cols_n == 0:
        return
    tbl = doc.add_table(rows=rows_n, cols=cols_n)
    try:
        tbl.style = 'Table Grid'
    except KeyError:
        pass
    # add_table 把表挂在 body 末尾,搬到 paragraph 之后
    tbl_elem = tbl._element
    parent = tbl_elem.getparent()
    if parent is not None:
        parent.remove(tbl_elem)
    paragraph._p.addnext(tbl_elem)
    for r_idx, row in enumerate(cells_2d):
        row_spans = spans_2d[r_idx]
        row_rowspans = rowspans_2d[r_idx]
        col_cursor = 0
        for c_idx, cell_text in enumerate(row):
            if col_cursor >= cols_n:
                break
            span = row_spans[c_idx]
            rspan = row_rowspans[c_idx]
            if rspan == 0:
                col_cursor += span
                continue
            end_col = min(col_cursor + span - 1, cols_n - 1)
            end_row = min(r_idx + rspan - 1, rows_n - 1)
            cell = tbl.rows[r_idx].cells[col_cursor]
            if end_col > col_cursor or end_row > r_idx:
                cell = cell.merge(tbl.rows[end_row].cells[end_col])
            cell_p = cell.paragraphs[0]
            _render_text_with_placeholders(
                cell_p, str(cell_text), block_formulas, [], doc, counter,
                expand_tables=False,
            )
            col_cursor += span


def _write_student_blank(doc, lines: int) -> None:
    """学生答题空白: 插入 lines 个空段落, 行高约 8mm (22.7pt EXACTLY)。"""
    for _ in range(lines):
        p = doc.add_paragraph()
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.paragraph_format.line_spacing = Pt(22.7)
        # 加一个空 run 以防 Word 把段落渲染成 0 高
        p.add_run("")
