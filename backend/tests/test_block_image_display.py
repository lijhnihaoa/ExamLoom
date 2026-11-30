from pathlib import Path

from PIL import Image

from paper_splitter.services.block_image_display import build_image_display_meta


def _png(path: Path, size: tuple[int, int]) -> None:
    Image.new("RGB", size, "white").save(path, "PNG")


def test_block_image_display_meta_empty_without_paths():
    assert build_image_display_meta(None) == []
    assert build_image_display_meta("") == []


def test_block_image_display_meta_uses_normal_width_for_sample_sized_image(tmp_path):
    img = tmp_path / "normal.png"
    _png(img, (360, 280))

    meta = build_image_display_meta(str(img))

    assert meta == [{
        "width_px": 360,
        "height_px": 280,
        "display_width_pct": 40,
        "display_width_in": 2.51,
    }]


def test_block_image_display_meta_prefers_docx_extent(tmp_path):
    img = tmp_path / "dense-small.png"
    _png(img, (850, 838))

    meta = build_image_display_meta(
        str(img),
        [{"source_width_in": 1.61, "source_height_in": 1.57}],
    )

    assert meta[0]["width_px"] == 850
    assert meta[0]["source_width_in"] == 1.61
    assert meta[0]["display_width_pct"] == 26
    assert meta[0]["display_width_in"] == 1.63


def test_block_image_display_meta_clamps_small_and_large_images(tmp_path):
    small = tmp_path / "small.png"
    large = tmp_path / "large.png"
    _png(small, (200, 180))
    _png(large, (900, 620))

    meta = build_image_display_meta(f"{small};{large}")

    assert meta[0]["display_width_pct"] == 24
    assert meta[0]["display_width_in"] == 1.51
    assert meta[1]["display_width_pct"] == 48
    assert meta[1]["display_width_in"] == 3.01


def test_block_image_display_meta_keeps_entry_for_missing_image(tmp_path):
    missing = tmp_path / "missing.png"

    meta = build_image_display_meta(str(missing))

    assert meta == [{"display_width_pct": 40, "display_width_in": 2.51}]
