import json

from paper_splitter.services.media_status import (
    compute_media_status,
    first_usable_displayable,
)


def test_no_media_block_is_ready():
    status = compute_media_status(image_path=None, formulas=[])
    assert status.media_status == "ready"
    assert status.missing_media_count == 0


def test_mathml_only_formula_is_ready():
    status = compute_media_status(
        image_path=None,
        formulas=[{"kind": "omml", "mathml": "<math></math>", "media": []}],
    )
    assert status.media_status == "ready"
    assert status.missing_media_count == 0


def test_inline_img_with_existing_preview_is_ready(tmp_path):
    png = tmp_path / "i.png"
    png.write_bytes(b"png")
    status = compute_media_status(
        image_path=None,
        formulas=[{"kind": "inline_img", "preview_png_path": str(png)}],
    )
    assert status.media_status == "ready"


def test_inline_img_missing_preview_is_partial(tmp_path):
    status = compute_media_status(
        image_path=None,
        formulas=[{"kind": "inline_img", "preview_png_path": str(tmp_path / "missing.png")}],
    )
    assert status.media_status == "partial"
    assert status.missing_media_count == 1


def test_ole_without_preview_is_partial(tmp_path):
    wmf = tmp_path / "f.wmf"
    wmf.write_bytes(b"wmf")
    status = compute_media_status(
        image_path=None,
        formulas=[{"kind": "ole", "media": [{"role": "image", "path": str(wmf)}]}],
    )
    assert status.media_status == "partial"
    assert status.missing_media_count == 1


def test_ole_with_preview_is_ready(tmp_path):
    wmf = tmp_path / "f.wmf"
    wmf.write_bytes(b"wmf")
    (tmp_path / "preview").mkdir()
    (tmp_path / "preview" / "f.png").write_bytes(b"png")
    status = compute_media_status(
        image_path=None,
        formulas=[{"kind": "ole", "media": [{"role": "image", "path": str(wmf)}]}],
    )
    assert status.media_status == "ready"


def test_ole_multiple_wmfs_partially_missing(tmp_path):
    w1 = tmp_path / "a.wmf"
    w2 = tmp_path / "b.wmf"
    w1.write_bytes(b"wmf")
    w2.write_bytes(b"wmf")
    (tmp_path / "preview").mkdir()
    (tmp_path / "preview" / "a.png").write_bytes(b"png")

    status = compute_media_status(
        image_path=None,
        formulas=[{"kind": "ole", "media": [
            {"role": "image", "path": str(w1)},
            {"role": "image", "path": str(w2)},
        ]}],
    )
    assert status.media_status == "partial"
    assert status.missing_media_count == 1


def test_block_image_present_is_ready(tmp_path):
    img = tmp_path / "q.png"
    img.write_bytes(b"png")
    status = compute_media_status(image_path=str(img), formulas=[])
    assert status.media_status == "ready"


def test_block_image_missing_is_partial(tmp_path):
    status = compute_media_status(image_path=str(tmp_path / "missing.png"), formulas=[])
    assert status.media_status == "partial"
    assert status.missing_media_count == 1


def _block(**kw):
    formulas = kw.get("formulas")
    return type("MockBlock", (), {
        "region": kw.get("region", "question"),
        "type": kw.get("type", "structured"),
        "image_path": kw.get("image_path"),
        "formulas": json.dumps(formulas) if isinstance(formulas, list) else formulas,
        "media_status": kw.get("media_status", "ready"),
    })()


def test_first_usable_displayable_with_all_ready():
    blocks = [
        _block(type="section_header"),
        _block(type="structured"),
        _block(type="structured"),
    ]
    assert first_usable_displayable(blocks, limit=2) is True


def test_first_usable_displayable_with_ole_only_partial(tmp_path):
    wmf = tmp_path / "f.wmf"
    wmf.write_bytes(b"wmf")
    blocks = [_block(
        formulas=[{"kind": "ole", "media": [{"role": "image", "path": str(wmf)}]}],
        media_status="partial",
    )]
    assert first_usable_displayable(blocks, limit=1) is True


def test_first_usable_not_displayable_when_inline_img_missing(tmp_path):
    blocks = [_block(
        formulas=[{"kind": "inline_img", "preview_png_path": str(tmp_path / "missing.png")}],
        media_status="partial",
    )]
    assert first_usable_displayable(blocks, limit=1) is False


def test_first_usable_not_displayable_when_block_image_missing(tmp_path):
    blocks = [_block(image_path=str(tmp_path / "missing.png"), media_status="partial")]
    assert first_usable_displayable(blocks, limit=1) is False


def test_first_usable_not_displayable_when_marked_failed(tmp_path):
    wmf = tmp_path / "f.wmf"
    wmf.write_bytes(b"wmf")
    blocks = [_block(
        formulas=[{"kind": "ole", "media": [{"role": "image", "path": str(wmf)}]}],
        media_status="failed",
    )]
    assert first_usable_displayable(blocks, limit=1) is False


def test_first_usable_displayable_skips_section_header():
    blocks = [
        _block(type="section_header"),
        _block(type="structured"),
    ]
    assert first_usable_displayable(blocks, limit=1) is True


def test_first_usable_displayable_returns_false_for_empty():
    assert first_usable_displayable([], limit=8) is False
