"""Test MTEF extraction from MathType OLE bin files using real samples from
.paper_splitter data home (skip if not available)."""
from pathlib import Path
import pytest

from paper_splitter.services.mtef_extract import extract_simple_number


def test_returns_none_for_nonexistent_path(tmp_path):
    assert extract_simple_number(tmp_path / "no-such.bin") is None


def test_returns_none_for_invalid_file(tmp_path):
    bad = tmp_path / "bad.bin"
    bad.write_bytes(b"not a real OLE")
    assert extract_simple_number(bad) is None


# 以下测试依赖本地已 parse 过的样本 OLE bin 文件存在
PAPER_HOME = Path.home() / ".paper_splitter" / "papers"


def _find_ole_bins(limit: int = 10) -> list[Path]:
    if not PAPER_HOME.exists():
        return []
    out: list[Path] = []
    for paper in PAPER_HOME.iterdir():
        formulas = paper / "formulas"
        if not formulas.is_dir():
            continue
        for bin_path in formulas.glob("*.bin"):
            out.append(bin_path)
            if len(out) >= limit:
                return out
    return out


def test_extracts_pure_number_from_known_samples():
    """对本地真实 OLE bin 子集跑提取，至少 1 个返回纯数字。"""
    bins = _find_ole_bins(limit=100)
    if not bins:
        pytest.skip("no local OLE bin samples")
    extracted_count = sum(1 for p in bins if extract_simple_number(p) is not None)
    # 真实数学卷里通常 10-25% 是简单数字 OLE；保守断言 ≥ 1
    assert extracted_count >= 1, (
        f"expected at least 1 simple-number OLE in {len(bins)} bins, got {extracted_count}"
    )


def test_extraction_results_match_safe_format():
    """提取出的所有结果必须满足白名单格式：纯数字 / N:M / N%。"""
    import re
    # 必须匹配 mtef_extract 内部白名单之一
    pat = re.compile(
        r'^([0-9]{1,3}'
        r'|[0-9]{1,3}\.[0-9]{1,2}'
        r'|[0-9]{1,3}%'
        r'|[0-9]+:[0-9]+)$'
    )
    bins = _find_ole_bins(limit=200)
    if not bins:
        pytest.skip("no local OLE bin samples")
    for p in bins:
        result = extract_simple_number(p)
        if result is not None:
            assert pat.match(result), f"{p.name} extracted invalid: {result!r}"
