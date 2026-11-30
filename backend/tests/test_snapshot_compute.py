import json
import hashlib
from pathlib import Path
from paper_splitter.parsers.word import ParsedBlock
from paper_splitter.services.snapshot_compute import compute_snapshot


def _mk(region, type_, num, order, **kw) -> ParsedBlock:
    return ParsedBlock(region=region, type=type_, original_number=num,
                       order_in_region=order, **kw)


def test_compute_basic_counts(tmp_path):
    src = tmp_path / "x.docx"
    src.write_bytes(b"FAKEDOCXBYTES")
    blocks = [
        _mk('question', 'structured', 1, 1, content_text='题1'),
        _mk('question', 'structured', 2, 2, content_text='题2'),
        _mk('answer', 'structured', None, 1, content_text='⟦T1⟧',
            answer_items=[{"num": 1, "content_text": "A"}]),
        _mk('answer', 'structured', 17, 2, content_text='17.解...'),
    ]
    snap = compute_snapshot(blocks, src)

    assert snap['_meta']['source_filename'] == 'x.docx'
    assert snap['_meta']['source_sha256'] == hashlib.sha256(b"FAKEDOCXBYTES").hexdigest()
    assert snap['_meta']['generator_version'] == 1
    assert 'generated_at' in snap['_meta']

    assert snap['summary'] == {
        'total_blocks': 4,
        'questions': 2,
        'answers_independent': 1,
        'answer_groups': 1,
        'section_headers': 0,
    }
    assert snap['questions']['numbers'] == [1, 2]
    assert snap['answers']['groups'] == [{"nums": [1]}]
    assert snap['answers']['independent_numbers'] == [17]


def test_compute_with_image_table_formula_counts(tmp_path):
    src = tmp_path / "x.docx"
    src.write_bytes(b"X")
    blocks = [
        _mk('question', 'structured', 1, 1, image_path='/p1.png'),
        _mk('question', 'structured', 2, 2,
            tables=[{"rows": 2, "cols": 3, "cells": [], "xml": ""}]),
        _mk('question', 'structured', 3, 3,
            formulas=[{"kind": "omml", "xml": ""}]),
        _mk('question', 'structured', 4, 4),  # plain
    ]
    snap = compute_snapshot(blocks, src)
    assert snap['questions']['with_image_count'] == 1
    assert snap['questions']['with_table_count'] == 1
    assert snap['questions']['with_formula_count'] == 1


def test_compute_questions_numbers_preserves_order(tmp_path):
    """题号乱序时, snapshot 必须保留实际顺序(用于抓"题号乱序"回归)。"""
    src = tmp_path / "x.docx"
    src.write_bytes(b"X")
    blocks = [
        _mk('question', 'structured', 1, 1),
        _mk('question', 'structured', 3, 2),  # 跳号
        _mk('question', 'structured', 2, 3),  # 倒序
    ]
    snap = compute_snapshot(blocks, src)
    assert snap['questions']['numbers'] == [1, 3, 2]


def test_compute_multiple_answer_groups(tmp_path):
    src = tmp_path / "x.docx"
    src.write_bytes(b"X")
    blocks = [
        _mk('answer', 'structured', None, 1,
            answer_items=[{"num": n, "content_text": "X"} for n in [1, 2, 3, 4, 5, 6, 7, 8]]),
        _mk('answer', 'structured', None, 2,
            answer_items=[{"num": n, "content_text": "X"} for n in [9, 10, 11, 12]]),
        _mk('answer', 'structured', 17, 3),
        _mk('answer', 'structured', 18, 4),
    ]
    snap = compute_snapshot(blocks, src)
    assert snap['answers']['groups'] == [
        {"nums": [1, 2, 3, 4, 5, 6, 7, 8]},
        {"nums": [9, 10, 11, 12]},
    ]
    assert snap['answers']['independent_numbers'] == [17, 18]


def test_compute_answer_block_with_main_and_items_not_double_counted(tmp_path):
    """answer block 同时有 original_number 和 answer_items 时,
    只计入 groups, 不重复计入 independent_numbers。

    实际触发场景: 朝阳/海淀 2026 高三二模, parser 把选择题答案首行
    "（1）A（2）B（3）C（4）C（5）A" 输出成 main=1 + items=[1..5] 的 block。
    """
    src = tmp_path / "x.docx"
    src.write_bytes(b"X")
    blocks = [
        _mk('answer', 'structured', 1, 1,
            answer_items=[{"num": n, "content_text": "X"} for n in [1, 2, 3, 4, 5]]),
        _mk('answer', 'structured', 6, 2,
            answer_items=[{"num": n, "content_text": "X"} for n in [6, 7, 8, 9, 10]]),
        _mk('answer', 'structured', 16, 3, content_text='16.解...'),
    ]
    snap = compute_snapshot(blocks, src)

    assert snap['answers']['groups'] == [
        {"nums": [1, 2, 3, 4, 5]},
        {"nums": [6, 7, 8, 9, 10]},
    ]
    assert snap['answers']['independent_numbers'] == [16]
    assert snap['summary']['answers_independent'] == 1
    assert snap['summary']['answer_groups'] == 2


def test_compute_serializes_to_stable_json(tmp_path):
    """JSON 输出顺序稳定(_meta/summary/questions/answers)。"""
    src = tmp_path / "x.docx"
    src.write_bytes(b"X")
    snap = compute_snapshot([], src)
    s = json.dumps(snap, ensure_ascii=False, indent=2, sort_keys=False)
    # _meta 必须在 summary 之前
    assert s.index('_meta') < s.index('summary')
    assert s.index('summary') < s.index('questions')
    assert s.index('questions') < s.index('answers')


from paper_splitter.services.snapshot_compute import format_diff


def test_format_diff_identical_returns_empty():
    a = {'summary': {'questions': 28}, 'questions': {'numbers': [1, 2, 3]}}
    assert format_diff(a, a) == ""


def test_format_diff_questions_count_change():
    expected = {'summary': {'questions': 28}, 'questions': {'numbers': list(range(1, 29))}}
    actual = {'summary': {'questions': 27}, 'questions': {'numbers': list(range(1, 28))}}
    diff = format_diff(expected, actual)
    assert "summary.questions: 28 → 27" in diff
    assert "questions.numbers" in diff
    assert "缺失" in diff


def test_format_diff_answer_group_change():
    expected = {'answers': {'groups': [{'nums': [1, 2, 3, 4, 5, 6, 7, 8]}]}}
    actual = {'answers': {'groups': [{'nums': [1, 2, 3, 4, 5, 6, 7]}]}}
    diff = format_diff(expected, actual)
    assert "answers.groups[0].nums" in diff
    assert "8" in diff  # 缺失题号 8


def test_format_diff_ignores_meta_fields():
    """_meta.generated_at 每次跑都不一样, 不该出现在 diff 里。"""
    expected = {'_meta': {'generated_at': '2026-04-01'}, 'summary': {'questions': 28}}
    actual = {'_meta': {'generated_at': '2026-04-26'}, 'summary': {'questions': 28}}
    assert format_diff(expected, actual) == ""


def test_compute_section_header_counted_separately(tmp_path):
    """section_header 块独立计数,不算入 questions"""
    src = tmp_path / "x.docx"
    src.write_bytes(b"X")
    blocks = [
        _mk('question', 'section_header', None, 1, content_text='一、选择题'),
        _mk('question', 'structured', 1, 2, content_text='题1'),
        _mk('question', 'structured', 2, 3, content_text='题2'),
        _mk('question', 'section_header', None, 4, content_text='二、填空题'),
        _mk('question', 'structured', 3, 5, content_text='题3'),
    ]
    snap = compute_snapshot(blocks, src)
    assert snap['summary']['total_blocks'] == 5
    assert snap['summary']['questions'] == 3  # 不含 section header
    assert snap['summary']['section_headers'] == 2
    # questions.numbers 也不应包含 section header (它的 original_number 是 None)
    assert snap['questions']['numbers'] == [1, 2, 3]


def test_compute_section_header_zero_when_no_headers(tmp_path):
    """没有 section header 时, summary.section_headers = 0"""
    src = tmp_path / "x.docx"
    src.write_bytes(b"X")
    blocks = [
        _mk('question', 'structured', 1, 1, content_text='题1'),
    ]
    snap = compute_snapshot(blocks, src)
    assert snap['summary']['section_headers'] == 0
