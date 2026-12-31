import ctypes
import os
import runpy
from pathlib import Path

import pytest

COLLECT = Path(__file__).resolve().parents[2] / "packaging/windows/collect_notices.py"


def test_wheel_origin_and_pyinstaller_path_alias_match(tmp_path):
    key = runpy.run_path(str(COLLECT))["key"]
    folder = tmp_path / "directory with a long name"
    folder.mkdir()
    hook = folder / "pyi_rth_example.py"
    hook.write_text("# runtime hook\n", encoding="utf-8")
    if os.name == "nt":
        buf = ctypes.create_unicode_buffer(32768)
        assert ctypes.windll.kernel32.GetShortPathNameW(str(hook), buf, len(buf))
        alias = Path(buf.value)
        if os.path.normcase(alias) == os.path.normcase(hook):
            pytest.skip("Windows volume has 8.3 aliases disabled")
    else:
        alias = tmp_path / "venv-alias"
        alias.symlink_to(folder, target_is_directory=True)
        alias = alias / hook.name
    assert key(alias) == key(hook)


def test_find_vendored_license_exact_generic_and_prefix_fallback(tmp_path):
    find = runpy.run_path(str(COLLECT))["find_vendored_license"]
    licenses = tmp_path / "licenses"
    licenses.mkdir()
    exact = licenses / "@vue+devtools-api-6.6.4.txt"
    exact.write_text("MIT 6.6.4", encoding="utf-8")
    greenlet_psf = licenses / "greenlet-3.5.6-PSF.txt"
    greenlet_psf.write_text("PSF", encoding="utf-8")
    generic = licenses / "example.txt"
    generic.write_text("MIT generic", encoding="utf-8")

    # 精确匹配优先
    assert find("@vue+devtools-api", "6.6.4", licenses) == exact
    # 7.x 无精确文件时可按包名前缀回退匹配
    assert find("@vue+devtools-api", "7.7.9", licenses) == exact
    # 无版本号通用补丁可回退匹配
    assert find("example", "2.0.0", licenses) == generic
    # 带额外后缀（-PSF）的附属文本不应被误当作主版本补丁
    assert find("greenlet", "3.6.0", licenses) is None
