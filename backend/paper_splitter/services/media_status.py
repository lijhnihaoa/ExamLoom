import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class MediaStatus:
    media_status: str
    missing_media_count: int
    media_error: str | None = None


def compute_media_status(
    *,
    image_path: str | None,
    formulas: list[dict[str, Any]],
) -> MediaStatus:
    missing = 0

    for raw in (image_path or "").split(";"):
        if raw and not Path(raw).exists():
            missing += 1

    for formula in formulas:
        if not isinstance(formula, dict):
            continue
        kind = formula.get("kind")
        if kind == "omml":
            continue
        if kind == "inline_img":
            preview = formula.get("preview_png_path")
            if not preview or not Path(str(preview)).exists():
                missing += 1
            continue
        if kind == "ole":
            wmfs = [
                Path(m["path"])
                for m in formula.get("media", []) or []
                if isinstance(m, dict)
                and m.get("role") == "image"
                and m.get("path")
                and str(m["path"]).lower().endswith(".wmf")
            ]
            if not wmfs:
                missing += 1
                continue
            for wmf in wmfs:
                preview = wmf.parent / "preview" / f"{wmf.stem}.png"
                if not preview.exists():
                    missing += 1

    return MediaStatus(
        media_status="ready" if missing == 0 else "partial",
        missing_media_count=missing,
    )


def _load_formulas(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, str):
        try:
            loaded = json.loads(raw)
        except (TypeError, ValueError):
            return []
    else:
        loaded = raw
    if not isinstance(loaded, list):
        return []
    return [item for item in loaded if isinstance(item, dict)]


def _is_displayable(block: Any) -> bool:
    if getattr(block, "media_status", None) == "failed":
        return False

    for raw in (getattr(block, "image_path", None) or "").split(";"):
        if raw and not Path(raw).exists():
            return False

    for formula in _load_formulas(getattr(block, "formulas", None)):
        if formula.get("kind") == "inline_img":
            preview = formula.get("preview_png_path")
            if not preview or not Path(str(preview)).exists():
                return False

    return True


def first_usable_displayable(blocks: list[Any], limit: int = 8) -> bool:
    candidates = [
        b for b in blocks
        if getattr(b, "region", None) == "question"
        and getattr(b, "type", None) != "section_header"
    ]
    first = candidates[:limit]
    if not first:
        return False
    return all(_is_displayable(b) for b in first)
