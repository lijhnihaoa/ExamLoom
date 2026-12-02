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
