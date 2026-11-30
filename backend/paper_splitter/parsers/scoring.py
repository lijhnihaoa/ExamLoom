import re
from paper_splitter.parsers.word import ParsedBlock
from paper_splitter.config import load_config

_cfg = load_config().parser


def score_block(b: ParsedBlock) -> float:
    t = b.content_text or ""
    w = 0.0
    w += 0.30 * (1.0 if b.original_number is not None else 0.0)
    readable = len(re.findall(r'[一-鿿A-Za-z0-9，。？！、；：（）,\.\?!\s]', t))
    w += 0.30 * min(1.0, readable / max(len(t), 1))
    w += 0.15 * 1.0       # 字体一致（v1 暂固定最高）
    w += 0.15 * 1.0       # 数学内容（Word 默认高）
    w += 0.10 * 1.0       # 图形复杂度
    return round(w, 3)


def verdict(score: float) -> str:
    if score >= _cfg.confidence_structured_threshold:
        return "structured"
    if score >= _cfg.confidence_low_threshold:
        return "structured_low"
    return "image"
