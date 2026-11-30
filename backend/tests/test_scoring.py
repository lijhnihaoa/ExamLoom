from paper_splitter.parsers.word import ParsedBlock
from paper_splitter.parsers.scoring import score_block, verdict


def test_high_confidence_structured():
    b = ParsedBlock(
        region="question", type="structured",
        original_number=3, order_in_region=3,
        content_text="已知 x + y = 5，求解。",
    )
    s = score_block(b)
    assert s > 0.75
    assert verdict(s) == "structured"


def test_low_confidence_fallback():
    b = ParsedBlock(
        region="question", type="structured",
        original_number=None, order_in_region=1,
        content_text="####乱码######",
    )
    s = score_block(b)
    assert s < 0.5
    assert verdict(s) == "image"
