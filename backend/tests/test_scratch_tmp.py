import os
import time
from paper_splitter.services.scratch_tmp import (
    create_tmp_dir, tmp_dir_path, cleanup_tmp_dir, cleanup_expired,
)


def test_create_and_path(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    pid = "01HX0001"
    d = create_tmp_dir(pid)
    assert d.is_dir()
    assert tmp_dir_path(pid) == d
    assert d.parent.name == "scratch_tmp"


def test_cleanup(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    pid = "01HX0002"
    d = create_tmp_dir(pid)
    (d / "x.png").write_bytes(b"x")
    cleanup_tmp_dir(pid)
    assert not d.exists()


def test_cleanup_expired(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    d_fresh = create_tmp_dir("01HX_FRESH")
    d_old = create_tmp_dir("01HX_OLD")
    old_time = time.time() - 31 * 60
    os.utime(d_old, (old_time, old_time))
    cleanup_expired(max_age_seconds=30 * 60)
    assert d_fresh.exists()
    assert not d_old.exists()
