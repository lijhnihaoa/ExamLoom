import json
import re
from html import escape
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup
from paper_splitter.exporters.docx import (
    _lookup_answer,
    _normalize_row_rowspans,
    _normalize_row_spans,
    resolve_page_layout,
)
from paper_splitter.services.formula_preview import ensure_previews_for_paper
from paper_splitter.services.image_sizing import (
    BLOCK_IMG_MAX_WIDTH_PCT,
    INLINE_FORMULA_HEIGHT_EM,
    INLINE_IMG_HEIGHT_EM,
    inline_img_height_em,
)
from paper_splitter.services.paths import UnsafePathError, resolve_media_path

TPL_DIR = Path(__file__).parent / "templates"

_PLACEHOLDER_RE = re.compile(r'⟦([FT])(\d+)⟧')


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


def _formula_image_path(meta: dict) -> Path | None:
    """根据 formula meta 返回可嵌入到 HTML 的 PNG 路径。

    inline_img: meta.preview_png_path 直接是 PNG。
    ole/omml WMF: WMF 在 media；预览 PNG 在 formulas_dir/preview/{stem}.png。
    """
    pp = meta.get('preview_png_path')
    if pp:
        p = _safe_media_path(pp)
        if p is not None and p.exists() and p.suffix.lower() == '.png':
            return p
    for m in meta.get('media', []) or []:
        if m.get('role') != 'image':
            continue
        wmf = _safe_media_path(m.get('path'))
        if wmf is None or not wmf.exists():
            continue
        png = wmf.parent / 'preview' / f"{wmf.stem}.png"
        if not png.exists():
            try:
                ensure_previews_for_paper(wmf.parent)
            except Exception:
                continue
        if png.exists():
            return png
    return None


def _formula_img_tag(meta: dict, png: Path) -> str:
    """构建公式 <img> 标签。inline_img 按原始尺寸加 inline height（覆盖 fx-inline
    写死的高），避免单字符小图被一刀切拉大；ole/omml 仍走 fx-img（max-height）。"""
    if meta.get('kind') == 'inline_img':
        h = inline_img_height_em(meta)
        return (f'<img src="{png.as_uri()}" class="fx-inline" '
                f'style="height:{h:.3f}em" alt="[公式]">')
    return f'<img src="{png.as_uri()}" class="fx-img" alt="[公式]">'


def _render_cell_html(text: str, formulas: list[dict]) -> str:
    """渲染表格 cell 内文本：把 ⟦F{n}⟧ 替换为公式 <img>（用 block 级 formulas
    索引），⟦T{n}⟧ 在 cell 内不嵌套表格，fallback 为 '[表格]'。"""
    if not text:
        return ''
    parts: list[str] = []
    last = 0
    for m in _PLACEHOLDER_RE.finditer(text):
        if m.start() > last:
            parts.append(escape(text[last:m.start()]))
        kind, idx = m.group(1), int(m.group(2))
        if kind == 'F' and 1 <= idx <= len(formulas):
            meta = formulas[idx - 1]
            png = _formula_image_path(meta)
            if png is not None:
                parts.append(_formula_img_tag(meta, png))
            else:
                parts.append('[公式]')
        elif kind == 'T':
            parts.append('[表格]')
        else:
            parts.append('[公式]')
        last = m.end()
    if last < len(text):
        parts.append(escape(text[last:]))
    return ''.join(parts)


def _render_table_html(meta: dict, formulas: list[dict]) -> str:
    cells = meta.get('cells') or []
    if not cells:
        return ''
    raw_cell_spans = meta.get('cell_spans') if isinstance(meta.get('cell_spans'), list) else []
    raw_cell_rowspans = meta.get('cell_rowspans') if isinstance(meta.get('cell_rowspans'), list) else []
    rows_html = []
    for r_idx, row in enumerate(cells):
        spans = _normalize_row_spans(
            row, raw_cell_spans[r_idx] if r_idx < len(raw_cell_spans) else None
        )
        rowspans = _normalize_row_rowspans(
            row, raw_cell_rowspans[r_idx] if r_idx < len(raw_cell_rowspans) else None
        )
        tds = []
        for c, span, rspan in zip(row, spans, rowspans):
            if rspan == 0:
                continue
            content = _render_cell_html(str(c), formulas)
            attrs = []
            if span > 1:
                attrs.append(f'colspan="{span}"')
            if rspan > 1:
                attrs.append(f'rowspan="{rspan}"')
            if attrs:
                tds.append(f'<td {" ".join(attrs)}>{content}</td>')
            else:
                tds.append(f'<td>{content}</td>')
        rows_html.append(f'<tr>{"".join(tds)}</tr>')
    return '<table class="inline-tbl">' + ''.join(rows_html) + '</table>'


def _render_content_html(text: str | None,
                         formulas_raw: str | None,
                         tables_raw: str | None) -> str:
    """把 content_text 里的 ⟦F⟧/⟦T⟧ 占位符替换成 <img>/<table>，
    其余文本转义后保留 \\n（CSS white-space: pre-wrap 保留换行）。"""
    if not text:
        return ''
    try:
        formulas = json.loads(formulas_raw) if formulas_raw else []
    except (TypeError, ValueError):
        formulas = []
    try:
        tables = json.loads(tables_raw) if tables_raw else []
    except (TypeError, ValueError):
        tables = []

    parts: list[str] = []
    last = 0
    for m in _PLACEHOLDER_RE.finditer(text):
        if m.start() > last:
            parts.append(escape(text[last:m.start()]))
        kind, idx = m.group(1), int(m.group(2))
        if kind == 'F' and 1 <= idx <= len(formulas):
            meta = formulas[idx - 1]
            png = _formula_image_path(meta)
            if png is not None:
                parts.append(_formula_img_tag(meta, png))
            else:
                parts.append('[公式]')
        elif kind == 'T' and 1 <= idx <= len(tables):
            parts.append(_render_table_html(tables[idx - 1], formulas))
        elif kind == 'F':
            parts.append('[公式]')
        else:
            parts.append('[表格]')
        last = m.end()
    if last < len(text):
        parts.append(escape(text[last:]))
    return ''.join(parts)


def _render_html(project: dict, rows: list[dict],
                 effective_mode: str | None = None,
                 answer_groups: list[dict] | None = None) -> str:
    mode = effective_mode or project.get("answer_display_mode", "per_question")
    answer_groups = answer_groups or []

    # 为每条 row 预渲染 content_html（替换占位符）；question 还要补 answer
    enriched = []
    for r in rows:
        r = dict(r)
        b = r.get('block', {}) or {}
        r['block_image_parts'] = _block_image_parts(b)
        r['content_html'] = Markup(_render_content_html(
            b.get('content_text'), b.get('formulas'), b.get('tables')
        ))
        if r["slot"] == "question":
            ans = _lookup_answer(r, answer_groups)
            r["answer_text"] = ans.get("content_text") if ans else None
            # _block_formulas 是 _lookup_answer 注入的内部字段,含答案 block 的 formulas list
            ans_formulas = ans.get("_block_formulas") if ans else None
            r['answer_html'] = Markup(_render_content_html(
                ans.get('content_text') if ans else None,
                json.dumps(ans_formulas) if ans_formulas else None,
                None,  # answer 行罕见有 tables,先简化为 None
            )) if ans else Markup('')
        enriched.append(r)

    summary = []
    if mode == "append_end":
        for r in enriched:
            if r["slot"] == "question" and r.get("answer_text"):
                summary.append({"n": r["display_number"],
                                "html": r.get('answer_html') or Markup('')})

    env = Environment(
        loader=FileSystemLoader(str(TPL_DIR)),
        autoescape=select_autoescape(["html", "j2"]),
    )
    tpl = env.get_template("paper.html.j2")
    css_path = (TPL_DIR / "paper.css").as_uri()
    page_w_mm, page_h_mm, margin_mm = resolve_page_layout(project)
    return tpl.render(
        project=project, rows=enriched, css_path=css_path,
        effective_mode=mode, answer_summary=summary,
        student_answer_lines=project.get("student_answer_lines") or 8,
        page_w_mm=f"{page_w_mm:g}",
        page_h_mm=f"{page_h_mm:g}",
        margin_mm=f"{margin_mm:g}",
        sizing={
            'block_max_width_pct': BLOCK_IMG_MAX_WIDTH_PCT,
            'fx_img_h_em': INLINE_FORMULA_HEIGHT_EM,
            'fx_inline_h_em': INLINE_IMG_HEIGHT_EM,
        },
    )


def _block_image_parts(block: dict) -> list[dict]:
    raw = block.get("image_path") or ""
    paths = [p.strip() for p in raw.split(";") if p.strip()]
    try:
        metas = json.loads(block.get("image_meta")) if block.get("image_meta") else []
    except (TypeError, ValueError):
        metas = []
    out: list[dict] = []
    for idx, raw_path in enumerate(paths):
        resolved = _safe_media_path(raw_path)
        if resolved is None or not resolved.exists():
            continue
        try:
            uri = resolved.resolve().as_uri()
        except (OSError, ValueError):
            continue
        meta = metas[idx] if idx < len(metas) and isinstance(metas[idx], dict) else {}
        try:
            pct = int(meta.get("display_width_pct"))
        except (TypeError, ValueError):
            pct = BLOCK_IMG_MAX_WIDTH_PCT
        out.append({
            "path": str(resolved),
            "uri": uri,
            "display_width_pct": pct,
        })
    return out


def render_pdf(project: dict, rows: list[dict],
               effective_mode: str | None = None,
               answer_groups: list[dict] | None = None) -> bytes:
    from weasyprint import HTML  # 延迟导入
    html = _render_html(project, rows, effective_mode, answer_groups)
    return HTML(string=html, base_url=str(TPL_DIR)).write_pdf()
