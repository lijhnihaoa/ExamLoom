// 判定 question 块是否为"大题"(需要学生答题空白)。
//
// 与 backend/paper_splitter/services/big_question.py 行为对齐:
// - section_header 块: 非大题
// - answer slot: 非大题
// - original_number=null: 视为大题(识别失败时保守留空白)
// - 其他 question: 在 same paper_id 的 answer_groups 里能找到 original_number
//   对应的 answer_item.num → 选择/填空, 非大题; 否则视为大题。

export interface BigQRow {
  slot: 'question' | 'answer'
  block: {
    type: string
    paper_id: string
    original_number: number | null
  }
}

export interface BigQAnswerGroup {
  paper_id: string
  answer_items: { num: number | null }[]
}

export function isBigQuestion(
  row: BigQRow,
  answerGroups: BigQAnswerGroup[],
): boolean {
  if (row.slot !== 'question') return false
  if (row.block.type === 'section_header') return false
  if (row.block.original_number == null) return true
  for (const g of answerGroups) {
    if (g.paper_id !== row.block.paper_id) continue
    if (g.answer_items.some(i => i.num === row.block.original_number)) {
      return false
    }
  }
  return true
}
