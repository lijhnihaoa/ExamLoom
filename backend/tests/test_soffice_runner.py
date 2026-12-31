"""soffice_runner 统一执行器与进程树管控测试。"""
import shutil
import signal
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest


def test_soffice_runner_timeout_kills_process_tree_posix(tmp_path, monkeypatch):
    from paper_splitter.services import soffice_runner

    outdir = tmp_path / "out"
    outdir.mkdir()
    src = tmp_path / "a.wmf"
    src.write_bytes(b"wmf")

    captured = {}
    killed_pg = []

    class FakeProc:
        pid = 43210
        returncode = -9

        def communicate(self, timeout=None):
            if captured.get("timed_out"):
                return b"", b""
            captured["timed_out"] = True
            raise subprocess.TimeoutExpired(cmd="soffice", timeout=timeout)

        def poll(self):
            return None

        def kill(self):
            captured["killed"] = True

    def fake_popen(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return FakeProc()

    monkeypatch.setattr(soffice_runner, "_is_windows", lambda: False)
    monkeypatch.setattr(soffice_runner.os, "killpg", lambda pid, sig: killed_pg.append((pid, sig)), raising=False)
    monkeypatch.setattr(soffice_runner.signal, "SIGKILL", getattr(signal, "SIGKILL", 9), raising=False)

    with pytest.raises(subprocess.TimeoutExpired):
        soffice_runner.run_soffice(
            "soffice",
            "png",
            [src],
            outdir=outdir,
            timeout=1,
            popen_fn=fake_popen,
        )

    assert captured["kwargs"].get("start_new_session") is True
    assert killed_pg == [(43210, getattr(signal, "SIGKILL", 9))]


def test_soffice_runner_timeout_kills_process_tree_windows(tmp_path, monkeypatch):
    from paper_splitter.services import soffice_runner

    outdir = tmp_path / "out"
    outdir.mkdir()
    src = tmp_path / "a.wmf"
    src.write_bytes(b"wmf")

    captured = {"taskkill": None, "killed": False, "timed_out": False}

    class FakeProc:
        pid = 9876
        returncode = 1

        def communicate(self, timeout=None):
            if captured["timed_out"]:
                return b"", b""
            captured["timed_out"] = True
            raise subprocess.TimeoutExpired(cmd="soffice", timeout=timeout)

        def poll(self):
            return None

        def kill(self):
            captured["killed"] = True

    def fake_popen(cmd, **kwargs):
        return FakeProc()

    def fake_kill_run(cmd, **kwargs):
        captured["taskkill"] = cmd
        return MagicMock(returncode=0)

    monkeypatch.setattr(soffice_runner, "_is_windows", lambda: True)
    monkeypatch.setattr(soffice_runner.subprocess, "run", fake_kill_run)

    with pytest.raises(subprocess.TimeoutExpired):
        soffice_runner.run_soffice(
            "soffice",
            "png",
            [src],
            outdir=outdir,
            timeout=1,
            popen_fn=fake_popen,
        )

    assert captured["taskkill"] == ["taskkill", "/F", "/T", "/PID", "9876"]
    assert captured["killed"] is True


def test_soffice_runner_ignores_temp_dir_permission_error_on_cleanup(tmp_path, monkeypatch):
    from paper_splitter.services import soffice_runner

    outdir = tmp_path / "out"
    outdir.mkdir()
    src = tmp_path / "a.wmf"
    src.write_bytes(b"wmf")

    def locked_rmtree(path, ignore_errors=False, **kwargs):
        raise PermissionError(13, "WinError 32 locked", str(path))

    monkeypatch.setattr(shutil, "rmtree", locked_rmtree)

    def fake_run(cmd, **kwargs):
        return MagicMock(returncode=0, stdout=b"", stderr=b"")

    # 清理时抛 PermissionError 不得向外泄漏
    res = soffice_runner.run_soffice(
        "soffice",
        "png",
        [src],
        outdir=outdir,
        timeout=5,
        run_fn=fake_run,
    )
    assert res.returncode == 0


def test_batch_wmf_to_png_uses_global_lock_headless_env_and_system_temp(tmp_path, monkeypatch):
    from PIL import Image
    from paper_splitter.parsers.word import ParsedBlock, _batch_wmf_to_png
    from paper_splitter.services import formula_preview as fp

    src_dir = tmp_path / "paper_blocks"
    src_dir.mkdir()
    src = src_dir / "fig.wmf"
    src.write_bytes(b"wmf")

    monkeypatch.setattr(fp, "_SOFFICE", "soffice")
    monkeypatch.setenv("PAPER_SPLITTER_SOFFICE", "soffice")

    lock_events = []

    class TrackingLock:
        def __enter__(self):
            lock_events.append("enter")
            return self

        def __exit__(self, *args):
            lock_events.append("exit")

    monkeypatch.setattr(fp, "soffice_global_lock", TrackingLock())
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["env"] = kwargs["env"]
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        captured["outdir"] = outdir
        Image.new("RGB", (10, 10), "black").save(outdir / "fig.png")
        return MagicMock(returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)

    blk = ParsedBlock("question", "image", 1, 1, image_path=str(src))
    _batch_wmf_to_png([blk])

    assert lock_events == ["enter", "exit"]
    assert captured["env"]["SAL_USE_VCLPLUGIN"] == "svp"
    assert captured["env"]["XDG_RUNTIME_DIR"]
    assert "DISPLAY" not in captured["env"]
    # 临时目录应创建在系统临时目录而非 src_dir 下
    assert not captured["outdir"].resolve().is_relative_to(src_dir.resolve())
    assert Path(blk.image_path) == src.with_suffix(".png")
