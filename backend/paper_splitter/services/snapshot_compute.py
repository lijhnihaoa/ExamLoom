"""根据 parsed blocks 计算 snapshot dict + 生成可读 diff。

snapshot 是中粒度的:存题号列表 + 答案组覆盖范围 + 计数,
不存原文/答案文字/路径/ULID 等不稳定字段。
"""
import hashlib
from datetime import date
from pathlib import Path

from paper_splitter.parsers.word import ParsedBlock

GENERATOR_VERSION = 1


def compute_snapshot(blocks: list[ParsedBlock], src: Path) -> dict:
    """根据解析结果生成 snapshot dict。"""
    section_headers = [b for b in blocks if b.type == 'section_header']
    questions = [b for b in blocks
                 if b.region == 'question' and b.type != 'section_header']
    answers = [b for b in blocks if b.region == 'answer']
    answer_groups = [b for b in answers if b.answer_items]
    # 一个答案块同时含主题号和分项答案时，只计入答案组。
    answers_independent = [b for b in answers
                           if b.original_number is not None and not b.answer_items]

    src_bytes = src.read_bytes() if src.exists() else b''

    return {
        '_meta': {
            'source_filename': src.name,
            'source_sha256': hashlib.sha256(src_bytes).hexdigest(),
            'generated_at': date.today().isoformat(),
            'generator_version': GENERATOR_VERSION,
        },
        'summary': {
            'total_blocks': len(blocks),
            'questions': len(questions),
            'answers_independent': len(answers_independent),
            'answer_groups': len(answer_groups),
            'section_headers': len(section_headers),
        },
        'questions': {
            'numbers': [b.original_number for b in questions
                        if b.original_number is not None],
            'with_image_count': sum(1 for b in questions if b.image_path),
            'with_table_count': sum(1 for b in questions if b.tables),
            'with_formula_count': sum(1 for b in questions if b.formulas),
        },
        'answers': {
            'groups': [
                {'nums': [item['num'] for item in b.answer_items]}
                for b in answer_groups
            ],
            'independent_numbers': [b.original_number for b in answers_independent],
        },
    }


def format_diff(expected: dict, actual: dict) -> str:
    """生成中文友好的 diff 报告; 完全一致则返回空字符串。

    忽略 _meta 字段(generated_at/sha256 等天然漂移)。
    """
    lines: list[str] = []

    # summary 计数差异
    e_sum = expected.get('summary', {})
    a_sum = actual.get('summary', {})
    for key in sorted(set(e_sum) | set(a_sum)):
        if e_sum.get(key) != a_sum.get(key):
            lines.append(f"  summary.{key}: {e_sum.get(key)} → {a_sum.get(key)}")

    # questions.numbers 列表差异
    e_q = expected.get('questions', {})
    a_q = actual.get('questions', {})
    e_nums = e_q.get('numbers', [])
    a_nums = a_q.get('numbers', [])
    if e_nums != a_nums:
        lines.append(f"  questions.numbers (长度 {len(e_nums)} → {len(a_nums)}):")
        missing = sorted(set(e_nums) - set(a_nums))
        extra = sorted(set(a_nums) - set(e_nums))
        if missing:
            lines.append(f"    缺失题号: {missing}")
        if extra:
            lines.append(f"    多出题号: {extra}")
        if not missing and not extra:
            lines.append(f"    顺序变化: {e_nums} → {a_nums}")

    # questions.with_*_count
    for key in ('with_image_count', 'with_table_count', 'with_formula_count'):
        if e_q.get(key) != a_q.get(key):
            lines.append(f"  questions.{key}: {e_q.get(key)} → {a_q.get(key)}")

    # answers.groups
    e_groups = expected.get('answers', {}).get('groups', [])
    a_groups = actual.get('answers', {}).get('groups', [])
    if e_groups != a_groups:
        for i in range(max(len(e_groups), len(a_groups))):
            e_g = e_groups[i] if i < len(e_groups) else None
            a_g = a_groups[i] if i < len(a_groups) else None
            if e_g != a_g:
                e_n = e_g['nums'] if e_g else []
                a_n = a_g['nums'] if a_g else []
                lines.append(f"  answers.groups[{i}].nums: {e_n} → {a_n}")
                missing = sorted(set(e_n) - set(a_n))
                extra = sorted(set(a_n) - set(e_n))
                if missing:
                    lines.append(f"    缺失: {missing}")
                if extra:
                    lines.append(f"    多出: {extra}")

    # answers.independent_numbers
    e_ind = expected.get('answers', {}).get('independent_numbers', [])
    a_ind = actual.get('answers', {}).get('independent_numbers', [])
    if e_ind != a_ind:
        lines.append(f"  answers.independent_numbers: {e_ind} → {a_ind}")
        missing = sorted(set(e_ind) - set(a_ind))
        extra = sorted(set(a_ind) - set(e_ind))
        if missing:
            lines.append(f"    缺失: {missing}")
        if extra:
            lines.append(f"    多出: {extra}")

    return "\n".join(lines)
