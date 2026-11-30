"""单元测试：_num_label helper（与前端 CanvasBlock.vue::blockNumLabel 一致）。"""
import pytest

from paper_splitter.routers.projects import _num_label


class _StubBlock:
    """对 _num_label 来说,只需要 .original_number 和 .answer_items 两个属性。"""
    def __init__(self, original_number=None, answer_items=None):
        self.original_number = original_number
        self.answer_items = answer_items


def test_num_label_uses_original_number_when_set():
    b = _StubBlock(original_number=25, answer_items='[{"num": 99, "content_text": "x"}]')
    assert _num_label(b) == "25"


def test_num_label_returns_min_max_range_for_multi_num_answer():
    b = _StubBlock(original_number=None,
                   answer_items='[{"num": 1}, {"num": 3}, {"num": 5}]')
    assert _num_label(b) == "1-5"


def test_num_label_returns_single_num_when_min_eq_max():
    b = _StubBlock(original_number=None, answer_items='[{"num": 7}]')
    assert _num_label(b) == "7"


def test_num_label_falls_back_when_answer_items_none():
    b = _StubBlock(original_number=None, answer_items=None)
    assert _num_label(b) == "—"


def test_num_label_falls_back_when_answer_items_invalid_json():
    b = _StubBlock(original_number=None, answer_items="not-json")
    assert _num_label(b) == "—"


def test_num_label_falls_back_when_answer_items_empty_list():
    b = _StubBlock(original_number=None, answer_items="[]")
    assert _num_label(b) == "—"


def test_num_label_ignores_items_without_num_field():
    b = _StubBlock(original_number=None,
                   answer_items='[{"content_text": "x"}, {"num": "not-int"}]')
    assert _num_label(b) == "—"
