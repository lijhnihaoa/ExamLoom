"""单份卷公式转码并行化测试。

设计：docs/design/question-import.md
意图：单卷的 WMF→PNG 转码应把 chunk 并行铺满 soffice 槽位,而非串行。
"""
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import paper_splitter.services.formula_preview as fp
from paper_splitter.services.formula_preview import (
    _chunk_count,
    _chunk_size,
    ensure_previews_for_wmfs,
)


# ── chunk 切分纯函数 ──

@pytest.mark.parametrize("concurrency,n,expected_count", [
    (3, 8, 1),      # 小卷(首屏 batch)不拆,串行
    (3, 60, 2),     # ceil(60/32)=2
    (3, 540, 3),    # ceil(540/32)=17 → 封顶 CONCURRENCY=3
    (3, 1, 1),
    (1, 540, 1),    # concurrency=1 机器恒 1 chunk,行为=现状
    (8, 540, 8),    # ceil(540/32)=17 → 封顶 8
])
def test_chunk_count_fills_slots_without_oversplitting(monkeypatch, concurrency, n, expected_count):
    monkeypatch.setattr(fp, "CONCURRENCY", concurrency)
    assert _chunk_count(n) == expected_count


@pytest.mark.parametrize("concurrency,n,expected_size", [
    (3, 540, 180),   # 540/3
    (3, 60, 30),     # 60/2
    (3, 8, 8),       # 8/1
    (1, 540, 256),   # 1 chunk 但受 BATCH_SIZE=256 封顶守内存
])
def test_chunk_size_caps_at_batch_size(monkeypatch, concurrency, n, expected_size):
    monkeypatch.setattr(fp, "CONCURRENCY", concurrency)
    monkeypatch.setattr(fp, "_SOFFICE_BATCH_SIZE", 256)
    assert _chunk_size(n) == expected_size


# ── 并行意图（核心）──

def test_single_paper_chunks_run_concurrently(tmp_path, monkeypatch):
    """单卷的多个 chunk 必须真并发跑 soffice,而非串行。

    用 Barrier(expected) 卡点：只有所有 chunk 同时在飞,barrier 才会放行。
    若仍串行,第一个 chunk 在 barrier 上等到超时 → BrokenBarrierError → 测试失败。
    """
    concurrency = 3
    monkeypatch.setattr(fp, "CONCURRENCY", concurrency)
    monkeypatch.setattr(fp, "soffice_global_lock", threading.BoundedSemaphore(concurrency))
    monkeypatch.setattr(fp, "_SOFFICE_BATCH_SIZE", 256)
    monkeypatch.setattr(fp, "_SOFFICE", "soffice")

    formulas_dir = tmp_path / "formulas"
    formulas_dir.mkdir()
    # N=96 → ceil(96/32)=3 → 3 chunk,期望 3 并发
    wmfs = []
    for i in range(96):
        w = formulas_dir / f"f{i:03d}.wmf"
        w.write_bytes(b"wmf")
        wmfs.append(w)

    barrier = threading.Barrier(concurrency, timeout=8)
    lock = threading.Lock()
    in_flight = {"now": 0, "max": 0}

    def fake_convert_batch(batch, preview_dir, timeout):
        with lock:
            in_flight["now"] += 1
            in_flight["max"] = max(in_flight["max"], in_flight["now"])
        barrier.wait()  # 串行则在此超时 → BrokenBarrierError
        n = 0
        for w in batch:
            dst = preview_dir / f"{w.stem}.png"
            if not dst.exists():
                dst.write_bytes(b"png")
                n += 1
        with lock:
            in_flight["now"] -= 1
        return n

    with patch.object(fp, "_convert_batch", side_effect=fake_convert_batch):
        converted = ensure_previews_for_wmfs(formulas_dir, wmfs)

    assert converted == 96
    assert in_flight["max"] == concurrency  # 3 个 chunk 同时在飞
    assert len(list((formulas_dir / "preview").glob("*.png"))) == 96


def test_concurrency_one_machine_stays_serial(tmp_path, monkeypatch):
    """CONCURRENCY=1 的机器:单 chunk 串行,行为与现状一致,零并行副作用。"""
    monkeypatch.setattr(fp, "CONCURRENCY", 1)
    monkeypatch.setattr(fp, "soffice_global_lock", threading.BoundedSemaphore(1))
    monkeypatch.setattr(fp, "_SOFFICE_BATCH_SIZE", 256)
    monkeypatch.setattr(fp, "_SOFFICE", "soffice")

    formulas_dir = tmp_path / "formulas"
    formulas_dir.mkdir()
    wmfs = []
    for i in range(100):
        w = formulas_dir / f"f{i:03d}.wmf"
        w.write_bytes(b"wmf")
        wmfs.append(w)

    calls: list[int] = []

    def fake_convert_batch(batch, preview_dir, timeout):
        calls.append(len(batch))
        for w in batch:
            (preview_dir / f"{w.stem}.png").write_bytes(b"png")
        return len(batch)

    with patch.object(fp, "_convert_batch", side_effect=fake_convert_batch):
        converted = ensure_previews_for_wmfs(formulas_dir, wmfs)

    assert converted == 100
    assert len(calls) == 1  # 单 chunk
    assert calls[0] == 100


def test_one_chunk_failure_does_not_lose_other_chunks(tmp_path, monkeypatch):
    """某个 chunk 硬失败时,其余 chunk 已转好的 PNG 不丢,且异常向上抛(对齐现状)。"""
    concurrency = 3
    monkeypatch.setattr(fp, "CONCURRENCY", concurrency)
    monkeypatch.setattr(fp, "soffice_global_lock", threading.BoundedSemaphore(concurrency))
    monkeypatch.setattr(fp, "_SOFFICE_BATCH_SIZE", 256)
    monkeypatch.setattr(fp, "_SOFFICE", "soffice")

    formulas_dir = tmp_path / "formulas"
    formulas_dir.mkdir()
    wmfs = []
    for i in range(96):
        w = formulas_dir / f"f{i:03d}.wmf"
        w.write_bytes(b"wmf")
        wmfs.append(w)

    def fake_convert_batch(batch, preview_dir, timeout):
        # 含 f000 的那个 chunk 整体失败(单张重转也失败)
        if any(w.stem == "f000" for w in batch):
            raise RuntimeError("soffice crashed")
        for w in batch:
            (preview_dir / f"{w.stem}.png").write_bytes(b"png")
        return len(batch)

    with patch.object(fp, "_convert_batch", side_effect=fake_convert_batch):
        with pytest.raises(RuntimeError):
            ensure_previews_for_wmfs(formulas_dir, wmfs)

    # 其余 2 个 chunk(各 32 张)已落盘,未因一个 chunk 失败而回滚
    produced = len(list((formulas_dir / "preview").glob("*.png")))
    assert produced == 64
