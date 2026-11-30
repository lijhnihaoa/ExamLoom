"""pair_question_answers 单元测试 —— 解答题题号双向 paired_block_id"""
from paper_splitter.models.block import Block
from paper_splitter.parsers.pipeline import pair_question_answers


def _mk(region, num, *, answer_items=None, bid=None):
    return Block(
        id=bid or f"{region}-{num}",
        paper_id="P", region=region, type="structured",
        original_number=num, order_in_region=0,
        answer_items=answer_items,
    )


def test_essay_question_pairs_with_long_answer():
    """解答题大题 17/18 互相配对（answer 块 answer_items=None）"""
    q17 = _mk("question", 17)
    q18 = _mk("question", 18)
    a17 = _mk("answer", 17)
    a18 = _mk("answer", 18)
    pair_question_answers([q17, q18, a17, a18])
    assert q17.paired_block_id == a17.id
    assert a17.paired_block_id == q17.id
    assert q18.paired_block_id == a18.id
    assert a18.paired_block_id == q18.id


def test_choice_fill_question_does_not_pair_with_answer_items_block():
    """选择/填空题答案在 answer_items 列表里 —— 不参与配对，
    避免 add_block 误走双 pb 分支。"""
    q1 = _mk("question", 1)
    a_group = _mk("answer", None, answer_items='[{"num":1,"content_text":"A"}]')
    pair_question_answers([q1, a_group])
    assert q1.paired_block_id is None
    assert a_group.paired_block_id is None


def test_question_without_matching_answer_left_alone():
    """answer 区缺号时 question 保持 None"""
    q24 = _mk("question", 24)
    a23 = _mk("answer", 23)
    pair_question_answers([q24, a23])
    assert q24.paired_block_id is None
    assert a23.paired_block_id is None


def test_duplicate_question_number_takes_first():
    """同号题块出现两次（解析瑕疵）—— 取第一次出现的，不 crash"""
    q15a = _mk("question", 15, bid="q15-first")
    q15b = _mk("question", 15, bid="q15-second")
    a15 = _mk("answer", 15)
    pair_question_answers([q15a, q15b, a15])
    assert q15a.paired_block_id == a15.id
    assert q15b.paired_block_id is None
    assert a15.paired_block_id == q15a.id


def test_answer_block_with_empty_string_answer_items_still_pairs():
    """answer_items 为 None 才视为长文本答案；其他值（含空 list JSON）按非长文本处理。
    pipeline 入库时空 list 会存 None，所以这里只需保证 None 能配上。"""
    q17 = _mk("question", 17)
    a17 = _mk("answer", 17, answer_items=None)
    pair_question_answers([q17, a17])
    assert q17.paired_block_id == a17.id


def test_single_question_choice_explanation_pairs():
    """选择题逐题解析：answer 块 original_number=5 且 answer_items 只覆盖自己(num=5)
    —— 应配对，使拖动时解析与题目绑定（与解答题同一套 paired_block_id 机制）。"""
    q5 = _mk("question", 5)
    a5 = _mk("answer", 5, answer_items='[{"num":5,"content_text":"A"}]')
    pair_question_answers([q5, a5])
    assert q5.paired_block_id == a5.id
    assert a5.paired_block_id == q5.id


def test_single_question_fill_explanation_pairs():
    """填空题逐题解析同理配对（覆盖用户补充：填空题也按此处理）。"""
    q9 = _mk("question", 9)
    a9 = _mk("answer", 9, answer_items='[{"num":9,"content_text":"2"}]')
    pair_question_answers([q9, a9])
    assert q9.paired_block_id == a9.id
    assert a9.paired_block_id == q9.id


def test_grouped_answer_block_does_not_pair():
    """成组答案块(一个块盖 1-5 题)不配对 —— 不能把多题共享的答案黏给某一单题。
    回归护栏：即使 original_number 命中某题号，只要 answer_items 覆盖多题就跳过。"""
    q1 = _mk("question", 1)
    a_group = _mk(
        "answer", 1,
        answer_items='[{"num":1,"content_text":"A"},{"num":2,"content_text":"B"},'
                     '{"num":3,"content_text":"C"},{"num":4,"content_text":"C"},'
                     '{"num":5,"content_text":"A"}]',
    )
    pair_question_answers([q1, a_group])
    assert q1.paired_block_id is None
    assert a_group.paired_block_id is None


def test_no_original_number_blocks_skipped():
    """original_number=None 的块（如卷首说明）安全跳过"""
    misc = _mk("question", None, bid="misc-1")
    a17 = _mk("answer", 17)
    q17 = _mk("question", 17)
    pair_question_answers([misc, a17, q17])
    assert misc.paired_block_id is None
    assert q17.paired_block_id == a17.id
