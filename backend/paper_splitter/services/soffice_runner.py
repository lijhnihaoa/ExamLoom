"""统一的 LibreOffice (soffice) 无头执行器。

集中管理可执行文件探测、无头隔离环境变量、全局并发锁、系统临时目录容错清理
以及超时后的进程树强制回收，避免残留孤儿 soffice.bin 进程或触发 Windows 文件锁异常。
"""
from contextlib import contextmanager
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, ContextManager, Iterable


_REAL_SUBPROCESS_RUN = subprocess.run


def resolve_soffice() -> str | None:
    """探测 soffice 可执行文件路径。

    环境变量 PAPER_SPLITTER_SOFFICE 优先（捆绑 LibreOffice），否则回落 PATH。
    """
    return os.environ.get("PAPER_SPLITTER_SOFFICE") or shutil.which("soffice")


def soffice_env(runtime_dir: Path) -> dict[str, str]:
    """构建 headless 模式所需的隔离环境变量，避免依赖图形界面或污染用户目录。"""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = str(runtime_dir)
    env["HOME"] = str(runtime_dir)
    env["XDG_CONFIG_HOME"] = str(runtime_dir / ".config")
    env["XDG_CACHE_HOME"] = str(runtime_dir / ".cache")
    env["SAL_USE_VCLPLUGIN"] = "svp"
    env.pop("DISPLAY", None)
    return env


def cleanup_temp_dir(path: Path) -> None:
    """容错删除临时目录，吞掉 Windows 文件锁延迟释放引发的 OSError。"""
    try:
        shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass


@contextmanager
def temp_soffice_dir(prefix: str = "examl_soffice_"):
    """在系统临时目录下创建独占工作目录，退出时容错清理。"""
    d = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        yield d
    finally:
        cleanup_temp_dir(d)


def _is_windows() -> bool:
    return os.name == "nt"


def kill_process_tree(proc: subprocess.Popen) -> None:
    """强制终止 soffice 及其可能派生的子进程树（如 soffice.bin）。"""
    if _is_windows():
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            proc.kill()
        except OSError:
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, OSError):
            try:
                proc.kill()
            except OSError:
                pass


def run_soffice(
    soffice: str,
    convert_to: str,
    inputs: Iterable[Path],
    *,
    outdir: Path,
    timeout: int = 300,
    lock: ContextManager | None = None,
    profile_dir: Path | None = None,
    runtime_dir: Path | None = None,
    run_fn: Callable | None = None,
    popen_fn: Callable | None = None,
) -> subprocess.CompletedProcess:
    """统一执行 soffice --headless --convert-to。

    - 若未显式传入 profile_dir/runtime_dir，则创建在系统临时目录并在 finally 容错清理。
    - 生产路径使用 Popen + 独立会话/进程组，超时后终止整个进程树。
    - 兼容现有单测对 subprocess.run 的 monkeypatch 或显式传入 run_fn。
    """
    owns_work = profile_dir is None or runtime_dir is None
    work_dir: Path | None = None
    if owns_work:
        work_dir = Path(tempfile.mkdtemp(prefix="examl_lo_"))
        if profile_dir is None:
            profile_dir = work_dir / "profile"
        if runtime_dir is None:
            runtime_dir = work_dir / "runtime"
    assert profile_dir is not None and runtime_dir is not None
    profile_dir.mkdir(parents=True, exist_ok=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        soffice,
        f"-env:UserInstallation={profile_dir.resolve().as_uri()}",
        "--headless",
        "--convert-to",
        convert_to,
        "--outdir",
        str(outdir),
        *[str(p) for p in inputs],
    ]
    env = soffice_env(runtime_dir)

    def _execute() -> subprocess.CompletedProcess:
        use_run = (
            popen_fn is None
            and (
                run_fn is not None
                or subprocess.run is not _REAL_SUBPROCESS_RUN
            )
        )
        if use_run:
            active_run = run_fn if run_fn is not None else subprocess.run
            return active_run(
                cmd,
                check=True,
                capture_output=True,
                timeout=timeout,
                env=env,
            )

        popen = popen_fn or subprocess.Popen
        popen_kwargs: dict = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "env": env,
        }
        if _is_windows():
            cflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            if cflags:
                popen_kwargs["creationflags"] = cflags
        else:
            popen_kwargs["start_new_session"] = True

        proc = popen(cmd, **popen_kwargs)
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_process_tree(proc)
            try:
                stdout, stderr = proc.communicate(timeout=5)
            except (subprocess.SubprocessError, OSError):
                stdout, stderr = b"", b""
            raise subprocess.TimeoutExpired(
                cmd, timeout, output=stdout, stderr=stderr,
            )
        except BaseException:
            if proc.poll() is None:
                kill_process_tree(proc)
            raise

        if proc.returncode != 0:
            raise subprocess.CalledProcessError(
                proc.returncode, cmd, output=stdout, stderr=stderr,
            )
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)

    try:
        if lock is not None:
            with lock:
                return _execute()
        return _execute()
    finally:
        if work_dir is not None:
            cleanup_temp_dir(work_dir)
