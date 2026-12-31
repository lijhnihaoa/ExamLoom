from pathlib import Path
import fitz
from paper_splitter.parsers.question_numbers import detect
from paper_splitter.parsers.word import (
    ParsedBlock, is_answer_region_marker, is_section_header
)


def parse_pdf_text(path: Path) -> list[ParsedBlock]:
    lines: list[str] = []
    with fitz.open(path) as doc:
        for page in doc:
            for line in page.get_text("text").splitlines():
                line = line.strip()
                if line:
                    lines.append(line)

    region = "question"
    q_order = a_order = 0
    blocks: list[ParsedBlock] = []
    current: ParsedBlock | None = None
    for line in lines:
        if is_answer_region_marker(line):
            # q_order 自 2026-04-27 起包含 section_header 块，跟 word.py 一致
            if region == "question" and q_order >= 3:
                if current:
                    blocks.append(current)
                    current = None
                region = "answer"
            continue
        # section header（仅题目区识别，与 word.py 同步）
        if region == "question" and is_section_header(line):
            if current:
                blocks.append(current)
                current = None
            q_order += 1
            sh = ParsedBlock(
                region="question", type="section_header",
                original_number=None, order_in_region=q_order,
                content_text=line,
            )
            blocks.append(sh)
            continue
        qn = detect(line)
        if qn is not None and qn.scope == "main":
            if current:
                blocks.append(current)
            if region == "question":
                q_order += 1
                order = q_order
            else:
                a_order += 1
                order = a_order
            current = ParsedBlock(
                region=region, type="structured",
                original_number=qn.number, order_in_region=order,
                content_text=line,
            )
        elif current:
            current.content_text += "\n" + line
    if current:
        blocks.append(current)
    return blocks
