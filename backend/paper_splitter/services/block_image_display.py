from paper_splitter.services.image_sizing import (
    BLOCK_IMG_MAX_WIDTH_IN,
    BLOCK_IMG_MAX_WIDTH_PCT,
)
from paper_splitter.services.paths import UnsafePathError, resolve_media_path

BASE_IMAGE_WIDTH_PX = 360
MIN_DISPLAY_WIDTH_PCT = 24
MAX_DISPLAY_WIDTH_PCT = 48
BODY_WIDTH_IN = BLOCK_IMG_MAX_WIDTH_IN * 100 / BLOCK_IMG_MAX_WIDTH_PCT


def _display_width_pct(width_px: int | None) -> int:
    if not width_px or width_px <= 0:
        return BLOCK_IMG_MAX_WIDTH_PCT
    raw = round(BLOCK_IMG_MAX_WIDTH_PCT * width_px / BASE_IMAGE_WIDTH_PX)
    return min(MAX_DISPLAY_WIDTH_PCT, max(MIN_DISPLAY_WIDTH_PCT, raw))


def _display_width_in(display_width_pct: int) -> float:
    return round(BLOCK_IMG_MAX_WIDTH_IN * display_width_pct / BLOCK_IMG_MAX_WIDTH_PCT, 2)


def _pct_from_source_width(source_width_in: float | None) -> int | None:
    if not source_width_in or source_width_in <= 0:
        return None
    raw = round(source_width_in / BODY_WIDTH_IN * 100)
    return min(MAX_DISPLAY_WIDTH_PCT, max(MIN_DISPLAY_WIDTH_PCT, raw))


def build_image_display_meta(paths: str | None,
                             source_meta: list[dict] | None = None) -> list[dict]:
    if not paths:
        return []

    out: list[dict] = []
    source_meta = source_meta or []
    for idx, raw in enumerate(paths.split(";")):
        raw = raw.strip()
        if not raw:
            continue
        width_px: int | None = None
        height_px: int | None = None
        try:
            path = resolve_media_path(raw)
        except UnsafePathError:
            path = None
        if path is not None and path.exists():
            try:
                from PIL import Image
                with Image.open(path) as img:
                    width_px, height_px = img.size
            except Exception:
                width_px = height_px = None
        source = source_meta[idx] if idx < len(source_meta) and isinstance(source_meta[idx], dict) else {}
        try:
            source_width_in = float(source.get("source_width_in"))
        except (TypeError, ValueError):
            source_width_in = None
        try:
            source_height_in = float(source.get("source_height_in"))
        except (TypeError, ValueError):
            source_height_in = None
        pct = _pct_from_source_width(source_width_in) or _display_width_pct(width_px)
        item = {
            "display_width_pct": pct,
            "display_width_in": _display_width_in(pct),
        }
        if source_width_in:
            item["source_width_in"] = round(source_width_in, 2)
        if source_height_in:
            item["source_height_in"] = round(source_height_in, 2)
        if width_px is not None and height_px is not None:
            item["width_px"] = width_px
            item["height_px"] = height_px
        out.append(item)
    return out
