"""_crop_inline_img：inline_img 的 soffice 全页白底裁剪。

回归 bug（西城#20 正文“当 x 变化时”的 x）：soffice 把 WMF 渲染出的真实墨迹是
方形 x（17×18，aspect~0.94），但 WMF placeable header 自报的 bounding box 是竖长条
（aspect 0.346，那是画布尺寸不是墨迹尺寸）。旧逻辑用 header aspect 去“校正”像素扫描
结果，把方形 x 强行裁成窄竖条。像素扫描量的才是真墨迹，必须为准。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from paper_splitter.parsers.word import _crop_inline_img


def _make_png_with_square_ink(path: Path, page=(120, 120), ink=(20, 22)) -> None:
    """白底页面中央画一块近方形墨迹（模拟 soffice 渲染的 x）。"""
    Image = pytest.importorskip("PIL.Image")
    img = Image.new("RGB", page, (255, 255, 255))
    iw, ih = ink
    x0 = (page[0] - iw) // 2
    y0 = (page[1] - ih) // 2
    for x in range(x0, x0 + iw):
        for y in range(y0, y0 + ih):
            img.putpixel((x, y), (0, 0, 0))
    img.save(path)


def test_square_ink_not_distorted_by_narrow_header_aspect(tmp_path):
    """真实墨迹近方形时，畸形的 header aspect（窄竖条）不得把它压窄。"""
    from PIL import Image

    png = tmp_path / "x.png"
    _make_png_with_square_ink(png, ink=(20, 22))  # aspect ~0.91
    # header 自报竖长条（F39 实测 0.346）——这是错的画布比例
    _crop_inline_img(png, wmf_bbox={"aspect": 0.346, "height_in": 0.36})

    w, h = Image.open(png).size
    aspect = w / h
    # 修复后应保留墨迹近方形比例；修复前会被压到 ~0.35
    assert 0.7 < aspect < 1.3, (
        f"方形墨迹被 header aspect 压成 {aspect:.2f}（应保留 ~0.9 的真实比例）"
    )


def test_crop_removes_white_margin(tmp_path):
    """裁剪仍要去掉四周白边（核心功能不回归）。"""
    from PIL import Image

    png = tmp_path / "x.png"
    _make_png_with_square_ink(png, page=(200, 200), ink=(24, 24))
    _crop_inline_img(png, wmf_bbox=None)

    w, h = Image.open(png).size
    # 裁掉大片白底后远小于原页；含 pad 容差
    assert w < 60 and h < 60, f"白边未裁干净，尺寸 {w}x{h}"
