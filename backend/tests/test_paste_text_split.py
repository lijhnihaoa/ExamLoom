from paper_splitter.services.paste_text_split import split_pasted_text


def test_single_choice_question():
    text = "5. 小明从 A 地到 B 地，速度 v=15km/h，则距离为 A. 20 B. 25 C. 30 D. 35"
    blocks = split_pasted_text(text)
    assert len(blocks) == 1
    assert blocks[0]["type"] == "choice"
    assert blocks[0]["stripped_number"] == "5."


def test_single_fill_question():
    text = "已知函数 f(x)=2x+1，则 f(3)=____"
    blocks = split_pasted_text(text)
    assert len(blocks) == 1
    assert blocks[0]["type"] == "fill"


def test_multiple_questions():
    text = "5. 第一题 A. 1 B. 2 C. 3 D. 4\n6. 第二题 ____\n7. 第三题需要证明..."
    blocks = split_pasted_text(text)
    assert len(blocks) == 3
    assert blocks[0]["type"] == "choice"
    assert blocks[1]["type"] == "fill"
    assert blocks[2]["type"] == "essay"


def test_empty_returns_empty_list():
    assert split_pasted_text("") == []
    assert split_pasted_text("   \n  \n") == []


def test_no_number_treated_as_single_essay():
    text = "请证明：对于任意正整数 n，n² 大于等于 n。"
    blocks = split_pasted_text(text)
    assert len(blocks) == 1
    assert blocks[0]["type"] == "essay"
    assert blocks[0]["stripped_number"] is None
