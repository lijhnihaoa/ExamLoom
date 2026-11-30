"""公式 WMF → PNG 预览生成。

libwmf/wmf2gd 对 MathType 的 Symbol 字体渲染不完整(∈/≤/∞ 等会静默丢),
改用 LibreOffice headless 转码。单次 soffice 启动 ~3s,批量转 ~110ms/张,
所以按 paper 目录整批转、一次性开销一次。
"""
import math
import shutil
import subprocess
import tempfile
import threading
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageChops

def _resolve_soffice() -> str | None:
    """soffice 可执行文件路径。PAPER_SPLITTER_SOFFICE 优先（捆绑 LibreOffice 用），
    否则回落 PATH 探测。"""
    return os.environ.get("PAPER_SPLITTER_SOFFICE") or shutil.which("soffice")


_SOFFICE = _resolve_soffice()


def _read_mem_total_gb() -> float | None:
    """读机器总内存 (GB)。优先 psutil 跨平台；失败时回落 Linux /proc/meminfo。"""
    try:
        import psutil
        return psutil.virtual_memory().total / 1024 / 1024 / 1024
    except (ImportError, OSError):
        pass
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return kb / 1024 / 1024
    except (OSError, ValueError):
        return None
    return None


def _detect_concurrency(total_gb: float | None = None) -> int:
    """soffice 并发上限。env 优先；否则按内存 max(1, min(8, gb//8))。

    每 8GB 配 1 个 soffice headless（峰值 ~1GB / 实例 + 浏览器 + python 余量），
    上限 8 防止极端机器开太多反而 IO 抢锁。
    """
    override = os.getenv("PAPER_SPLITTER_CONCURRENCY")
    if override:
        try:
            return max(1, int(override))
        except ValueError:
            pass
    if total_gb is None:
        total_gb = _read_mem_total_gb()
    if total_gb is None:
        return 2  # 读不到内存时给个中等保守值
    return max(1, min(8, int(total_gb // 8)))


def _detect_batch_size(concurrency: int) -> int:
    """单次 soffice 调用转多少张 wmf。批越大省启动开销但峰值内存越高。

    N=1 → 64（接近现状）；N=2 → 128；N≥3 → 256（峰值 ~1.5GB 单批）。
    """
    if concurrency >= 3:
        return 256
    if concurrency == 2:
        return 128
    return 64


CONCURRENCY = _detect_concurrency()
_SOFFICE_BATCH_SIZE = _detect_batch_size(CONCURRENCY)

# 单卷内并行切分：把待转 wmf 铺满 CONCURRENCY 个 soffice 槽,但小卷不过度拆分
# (每 chunk 一次 ~3s soffice 启动)。低于 MIN_PER_CHUNK 张时不值得多开一个槽。
MIN_PER_CHUNK = 32

# 跨 paper LibreOffice 并发上限（BoundedSemaphore 比 Lock 多 permit 数）。
# 实际并发由 CONCURRENCY 决定；ParseQueue worker 数同步用这个常量。
soffice_global_lock = threading.BoundedSemaphore(CONCURRENCY)

# 按 formulas_dir 路径粒度加锁,防止同一 paper 的并发请求互相删 _raw 临时目录
_dir_locks: dict[str, threading.Lock] = {}
_dir_locks_mu = threading.Lock()


def _get_lock(key: str) -> threading.Lock:
    with _dir_locks_mu:
        lk = _dir_locks.get(key)
        if lk is None:
            lk = threading.Lock()
            _dir_locks[key] = lk
        return lk


def _chunk_count(n: int) -> int:
    """单卷切几个 chunk:铺满 CONCURRENCY 个槽,但每 chunk 至少 MIN_PER_CHUNK 张。"""
    return max(1, min(CONCURRENCY, math.ceil(n / MIN_PER_CHUNK)))


def _chunk_size(n: int) -> int:
    """每个 chunk 转多少张:均分到 _chunk_count 份,上限 _SOFFICE_BATCH_SIZE 守内存。"""
    return min(math.ceil(n / _chunk_count(n)), _SOFFICE_BATCH_SIZE)


def _convert_chunk_locked(batch: list[Path], preview_dir: Path, timeout: int) -> int:
    """转一个 chunk:取一个全局 soffice permit,批量转 + 缺图逐张重转。

    permit 限制在飞 soffice ≤ CONCURRENCY:单卷多 chunk 并行铺满槽位,
    并发多卷时第二卷的 chunk 在信号量上排队(方案 A:单卷吃满预算)。
    """
    with soffice_global_lock:
        converted = _convert_batch(batch, preview_dir, timeout)
        missing = [w for w in batch if not (preview_dir / f"{w.stem}.png").exists()]
        for w in missing:
            converted += _convert_batch([w], preview_dir, timeout)
        return converted


def ensure_previews_for_wmfs(
    formulas_dir: Path, wmfs: list[Path], timeout: int = 300,
) -> int:
    """确保指定 .wmf 子集都有 preview/{stem}.png(已裁白边)。

    返回本次新增转换的数量。幂等:已有的 PNG 不重复转。
    并行:待转清单切成多个 chunk 并发跑 soffice,铺满 CONCURRENCY 个槽。
    并发安全:per-dir 锁只护「算待转清单 + 建 preview_dir」(去重),转码阶段释放;
    清单已去重、chunk 不相交,且每次 _convert_batch 各自 mkdtemp,并行实例零冲突。
    """
    if not wmfs:
        return 0
    if _SOFFICE is None:
        raise RuntimeError("soffice 未安装,无法生成公式预览")
    if not formulas_dir.exists():
        return 0

    with _get_lock(str(formulas_dir.resolve())):
        preview_dir = formulas_dir / "preview"
        preview_dir.mkdir(exist_ok=True)
        wmfs_todo = [
            w for w in wmfs
            if w.suffix.lower() == ".wmf"
            and w.exists()
            and not (preview_dir / f"{w.stem}.png").exists()
        ]
    if not wmfs_todo:
        return 0

    chunks = _chunks(wmfs_todo, _chunk_size(len(wmfs_todo)))
    if len(chunks) == 1:
        # 单 chunk:无并行收益,直接跑,避免线程池开销(也覆盖 CONCURRENCY=1)。
        return _convert_chunk_locked(chunks[0], preview_dir, timeout)

    converted = 0
    error: BaseException | None = None
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as ex:
        futures = [
            ex.submit(_convert_chunk_locked, batch, preview_dir, timeout)
            for batch in chunks
        ]
        # 消费完所有 future 再抛:一个 chunk 失败不丢其他 chunk 已转好的 PNG。
        for f in futures:
            try:
                converted += f.result()
            except BaseException as e:  # noqa: BLE001 — 收集后重抛首个
                if error is None:
                    error = e
    if error is not None:
        raise error
    return converted


def ensure_previews_for_paper(formulas_dir: Path, timeout: int = 300) -> int:
    """确保 formulas_dir 下每个 .wmf 都有 preview/{stem}.png(已裁白边)。"""
    if not formulas_dir.exists():
        return 0
    return ensure_previews_for_wmfs(
        formulas_dir, list(formulas_dir.glob("*.wmf")), timeout=timeout,
    )


def _chunks(paths: list[Path], size: int) -> list[list[Path]]:
    return [paths[i:i + size] for i in range(0, len(paths), size)]


def _convert_batch(wmfs: list[Path], preview_dir: Path, timeout: int) -> int:
    if not wmfs:
        return 0

    # 临时 outdir 用 mkdtemp,保证每次独占路径
    raw_dir = Path(tempfile.mkdtemp(prefix="_raw_", dir=preview_dir))
    profile_dir = Path(tempfile.mkdtemp(prefix="_profile_", dir=preview_dir))
    runtime_dir = Path(tempfile.mkdtemp(prefix="_runtime_", dir=preview_dir))
    try:
        env = _soffice_env(runtime_dir)
        subprocess.run(
            [_SOFFICE, f"-env:UserInstallation={profile_dir.as_uri()}",
             "--headless", "--convert-to", "png",
             "--outdir", str(raw_dir), *[str(w) for w in wmfs]],
            check=True, capture_output=True, timeout=timeout, env=env,
        )
        converted = 0
        for w in wmfs:
            raw = raw_dir / f"{w.stem}.png"
            dst = preview_dir / f"{w.stem}.png"
            if raw.exists() and not dst.exists():
                _trim_white(raw, dst)
                converted += 1
        return converted
    finally:
        shutil.rmtree(raw_dir, ignore_errors=True)
        shutil.rmtree(profile_dir, ignore_errors=True)
        shutil.rmtree(runtime_dir, ignore_errors=True)


def _soffice_env(runtime_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = str(runtime_dir)
    env["SAL_USE_VCLPLUGIN"] = "svp"
    env.pop("DISPLAY", None)
    return env


def _trim_white(src: Path, dst: Path, margin: int = 4) -> None:
    """从 src 读 PNG,裁掉外围白色,留 margin 像素边,写到 dst。

    LibreOffice 导出默认是 A4 整页(816x1056),公式只在中间一小块,
    必须裁掉否则图片又大又不方便前端按高度内联。
    """
    im = Image.open(src).convert("RGB")
    bg = Image.new("RGB", im.size, (255, 255, 255))
    diff = ImageChops.difference(im, bg)
    bbox = diff.getbbox()
    if bbox is None:
        im.save(dst)
        return
    L, T, R, B = bbox
    W, H = im.size
    L = max(0, L - margin); T = max(0, T - margin)
    R = min(W, R + margin); B = min(H, B + margin)
    im.crop((L, T, R, B)).save(dst)
