import pytest

from paper_splitter.services.formula_preview import (
    _detect_batch_size,
    _detect_concurrency,
    _read_mem_total_gb,
)


def test_read_mem_total_gb_returns_positive_on_supported_platform():
    """跨平台 smoke：psutil 或 /proc/meminfo 至少一个能给出 >0 的内存值。"""
    gb = _read_mem_total_gb()
    assert gb is not None
    assert gb > 0.5  # 任何能跑 pytest 的机器都不止 500MB


def test_detect_concurrency_env_override_wins(monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_CONCURRENCY", "6")
    assert _detect_concurrency(total_gb=4.0) == 6


def test_detect_concurrency_env_override_clamps_to_at_least_one(monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_CONCURRENCY", "0")
    assert _detect_concurrency(total_gb=32.0) == 1


def test_detect_concurrency_env_override_bad_falls_back_to_memory(monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_CONCURRENCY", "not-a-number")
    assert _detect_concurrency(total_gb=32.0) == 4


def test_detect_concurrency_unknown_memory_returns_fallback(monkeypatch):
    monkeypatch.delenv("PAPER_SPLITTER_CONCURRENCY", raising=False)
    monkeypatch.setattr(
        "paper_splitter.services.formula_preview._read_mem_total_gb",
        lambda: None,
    )
    assert _detect_concurrency(total_gb=None) == 2


@pytest.mark.parametrize(
    "total_gb, expected",
    [
        (3.5, 1),
        (8.0, 1),
        (15.9, 1),
        (16.0, 2),
        (31.5, 3),
        (32.0, 4),
        (64.0, 8),
        (256.0, 8),
    ],
)
def test_detect_concurrency_memory_tiers(monkeypatch, total_gb, expected):
    monkeypatch.delenv("PAPER_SPLITTER_CONCURRENCY", raising=False)
    assert _detect_concurrency(total_gb=total_gb) == expected


@pytest.mark.parametrize(
    "concurrency, expected",
    [(1, 64), (2, 128), (3, 256), (4, 256), (8, 256)],
)
def test_detect_batch_size(concurrency, expected):
    assert _detect_batch_size(concurrency) == expected
