"""Compute display numbers for project canvas rows.

Question rows are numbered 1..N by position; answer rows take the matching
question's number (via paired_block_id), one-to-one in order of appearance;
orphan answer rows fall through to an independent counter. Mirrors
frontend/src/utils/displayNumbers.ts byte-for-byte in behavior.

Used by the export route (and any future consumer that needs a coherent
display numbering for a project's canvas, regardless of duplicate blocks).
"""
from dataclasses import dataclass


@dataclass
class DisplayNumberRow:
    slot: str  # 'question' or 'answer'
    block_id: str
    paired_block_id: str | None


def compute_display_numbers(rows: list[DisplayNumberRow]) -> list[int]:
    # First pass: 给每个 question 按位置赋号, 同时按 block_id 累积所有出现的 q 值
    block_id_to_qs: dict[str, list[int]] = {}
    q = 0
    for r in rows:
        if r.slot == "question":
            q += 1
            block_id_to_qs.setdefault(r.block_id, []).append(q)

    # Second pass: question 用累计计数; answer 按 paired_block_id 取下一个未消费的 q
    result: list[int] = []
    q_seen = 0
    a_fallback = 0
    a_consumed_by_pid: dict[str, int] = {}

    for r in rows:
        if r.slot == "question":
            q_seen += 1
            result.append(q_seen)
            continue
        pid = r.paired_block_id
        if pid:
            qs = block_id_to_qs.get(pid)
            if qs:
                seen = a_consumed_by_pid.get(pid, 0)
                idx = min(seen, len(qs) - 1)
                result.append(qs[idx])
                a_consumed_by_pid[pid] = seen + 1
                continue
        a_fallback += 1
        result.append(a_fallback)

    return result
