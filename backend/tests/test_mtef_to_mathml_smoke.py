"""Smoke tests for mtef_to_mathml module.

验证 convert_to_mathml 对 jure fixture 的基本行为：
- 至少有 1 个 fixture 能转出含 <math> 的字符串
- 所有 fixture 不抛异常（能转则转，不能转则返回 None）
- 错误输入（不存在路径、损坏文件）返回 None 且不抛异常
"""
from __future__ import annotations

import random
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from .fixtures.synthetic_mtef import char, line, rgb_definition, template, write_equation

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "mtef" / "jure"
PAPERS_DIR = Path.home() / ".paper_splitter" / "papers"

from paper_splitter.services.mtef_to_mathml import convert_to_mathml

# 有意义 mathml 判定标签集（与 bench 保持一致）
_MEANINGFUL_TAGS = (
    "<mi", "<mn", "<mo", "<msqrt", "<mhome/user8da9073e/projects", "<mfrac",
    "<msub", "<msup", "<msubsup", "<mtable",
)


def _has_meaningful_content(mathml: str | None) -> bool:
    """判定 mathml 是否含有意义的数学内容（不仅仅是空 mrow）。"""
    if not mathml or "<math" not in mathml:
        return False
    return any(tag in mathml for tag in _MEANINGFUL_TAGS)


class TestConvertToMathml:
    def test_equation1_produces_math(self):
        """equation1.bin 是最简单的 fixture，应当能成功转换出 <math>。"""
        path = FIXTURE_DIR / "equation1.bin"
        result = convert_to_mathml(path)
        assert result is not None, "equation1.bin 应当能转换为 MathML"
        assert "<math" in result, f"结果应包含 <math 标签，实际: {result[:200]}"

    def test_equation2_produces_math(self):
        """equation2.bin 包含分数（二次方程公式），应当能转换并输出 mfrac。"""
        path = FIXTURE_DIR / "equation2.bin"
        result = convert_to_mathml(path)
        assert result is not None, "equation2.bin 应当能转换"
        assert "<math" in result
        assert "<mfrac" in result, "equation2 应包含分数结构 <mfrac>"

    def test_output_is_inline_math_not_block(self):
        """convert_to_mathml 输出必须是 inline <math>,不带 display="block"。

        我们的场景是 docx inline 嵌入(公式跟中文同一行),
        block 模式会让公式独占一行,在 BlockGrid 里把公式从行内文本流推出去。
        """
        for fixture in ["equation1.bin", "equation2.bin", "equation3.bin"]:
            path = FIXTURE_DIR / fixture
            if not path.exists():
                continue
            result = convert_to_mathml(path)
            if result is None:
                continue
            assert 'display="block"' not in result, (
                f"{fixture} 输出含 display=\"block\",会在 inline 场景独占一行。"
            )

    def test_equation2_msup_base_not_empty(self):
        """二次方程公式里 b² 必须是非空 base 的 msup,不能是 <msup><mrow/></msup>(失真)。

        回归测试:在 mover 阶段缺失时,b² 会被错误渲染成 <mi>b</mi><msup><mrow/></msup>
        (base 漏读),用户视觉看到的是"b - 4ac"而非"b²-4ac"。
        参考 jure mover.rb 的 move_following_subsup。
        """
        path = FIXTURE_DIR / "equation2.bin"
        result = convert_to_mathml(path)
        assert result is not None
        # 失真模式:空 base mrow,可能形态 <msup><mrow/>... 或 <msup><mrow></mrow>...
        assert "<msup><mrow/>" not in result, (
            f"msup 的 base 槽是空 mrow,base 没被 mover 挪进来 — 失真! 输出片段: {result[:400]}"
        )
        assert "<msup><mrow></mrow>" not in result, (
            f"msup 的 base 槽是空 mrow,base 没被 mover 挪进来 — 失真! 输出片段: {result[:400]}"
        )

    def test_no_exception_on_missing_file(self):
        """不存在的路径应返回 None 而不抛异常。"""
        result = convert_to_mathml("/nonexistent/no_such_file.bin")
        assert result is None

    def test_no_exception_on_corrupted_file(self, tmp_path):
        """损坏文件（非 OLE）应返回 None 而不抛异常。"""
        bad = tmp_path / "corrupted.bin"
        bad.write_bytes(b"NOT_AN_OLE_FILE_GARBAGE_DATA" * 10)
        result = convert_to_mathml(bad)
        assert result is None

    def test_no_exception_on_empty_file(self, tmp_path):
        """空文件应返回 None 而不抛异常。"""
        empty = tmp_path / "empty.bin"
        empty.write_bytes(b"")
        result = convert_to_mathml(empty)
        assert result is None

    def test_all_fixtures_no_exception(self):
        """所有 jure fixture bin 文件：无论能否转换，均不得抛异常。

        成功标准（分三级）：
        - 任何 fixture 不得抛异常（最低要求）
        - 含 <math 才算"可转换"（原始要求）
        - 含有意义元素才算"有内容"（新增观测；comment-only fixture 例外）

        注意：long_uint_comment.bin / mtcomment.bin 是 comment-only 公式，
        正确转换为空 mathml（<math><mrow/></math>），是预期行为而非 bug。
        """
        bins = sorted(FIXTURE_DIR.glob("*.bin"))
        assert len(bins) > 0, "fixture 目录中没有 .bin 文件"

        convertible_count = 0  # 含 <math
        meaningful_count = 0   # 含有意义元素
        none_count = 0
        for path in bins:
            try:
                result = convert_to_mathml(path)
            except Exception as exc:
                pytest.fail(f"{path.name} 抛出了异常: {exc}")

            if result is not None and "<math" in result:
                convertible_count += 1
                if _has_meaningful_content(result):
                    meaningful_count += 1
            else:
                none_count += 1

        # 所有 fixture 都应返回含 <math> 的字符串（不得返回 None）
        assert convertible_count == len(bins), (
            f"expected all {len(bins)} fixtures to convert (contain <math>), "
            f"only {convertible_count} did (none: {none_count})"
        )
        # 打印观测（不断言 meaningful 占比，comment-only fixture 例外）
        print(
            f"\n[fixture observation] {meaningful_count}/{len(bins)} have meaningful content, "
            f"{len(bins)-meaningful_count} are empty/comment-only mathml"
        )


class TestSyntheticRegression:
    def test_frac_with_sqrt_numerator(self, tmp_path):
        root = template(10, 0, line(char("7")))  # tmROOT, square root
        fraction = template(11, 0, line(root), line(char("3")))  # tmFRACT
        result = convert_to_mathml(write_equation(tmp_path / "fraction.bin", fraction))
        assert result is not None
        frac = ET.fromstring(result).find(".//{*}mfrac")
        assert frac is not None and len(frac) == 2
        numerator, denominator = frac
        assert any(node.tag.rsplit("}", 1)[-1] == "msqrt" for node in numerator.iter())
        assert "".join(numerator.itertext()).strip() == "7"
        assert "".join(denominator.itertext()).strip() == "3"

    def test_char_prime_embellishment_preserved(self, tmp_path):
        result = convert_to_mathml(write_equation(tmp_path / "prime.bin", char("q", prime=True)))
        assert result is not None
        sup = ET.fromstring(result).find(".//{*}msup")
        assert sup is not None
        assert [(e.tag.rsplit("}", 1)[-1], e.text) for e in sup] == [("mi", "q"), ("mo", "′")]

    def test_color_def_in_line_no_empty_mathml(self, tmp_path):
        # Reading one byte instead of two per RGB component lands on an early END (0).
        path = write_equation(tmp_path / "color.bin", rgb_definition(300, 17, 760), char("k"))
        result = convert_to_mathml(path)
        assert result is not None
        assert ET.fromstring(result).findtext(".//{*}mi") == "k"


class TestOptionalLocalObservation:
    def test_real_samples_no_empty_mathml(self):
        """从真实样本随机抽 50 个，观测有意义 mathml 占比（不断言阈值）。

        按 §5.0 正确性优先于覆盖率：仅打印观测，不设阈值 assert。
        真实样本路径不存在时直接 skip。
        """
        if not PAPERS_DIR.exists():
            pytest.skip(f"papers dir not found: {PAPERS_DIR}")

        from paper_splitter.services.mtef_extract import extract_simple_text

        all_bins = sorted(PAPERS_DIR.glob("*/formulas/*.bin"))
        if not all_bins:
            pytest.skip("no OLE bins found")

        # 筛出非文本降级的（才是 mathml 路径的候选）
        mathml_candidates = [p for p in all_bins if extract_simple_text(p) is None]
        if not mathml_candidates:
            pytest.skip("all OLE bins are text-degraded, nothing to test")

        sample_size = min(50, len(mathml_candidates))
        random.seed(42)
        sample = random.sample(mathml_candidates, sample_size)

        meaningful = 0
        empty_mathml = 0
        none_result = 0
        for p in sample:
            result = convert_to_mathml(p)
            if _has_meaningful_content(result):
                meaningful += 1
            elif result and "<math" in result:
                empty_mathml += 1
            else:
                none_result += 1

        # 仅打印，不 assert（§5.0 正确性优先于覆盖率）
        print(
            f"\n[real sample observation] n={sample_size}: "
            f"meaningful={meaningful} ({meaningful/sample_size:.1%}), "
            f"empty_mathml={empty_mathml} ({empty_mathml/sample_size:.1%}), "
            f"none={none_result} ({none_result/sample_size:.1%})"
        )
