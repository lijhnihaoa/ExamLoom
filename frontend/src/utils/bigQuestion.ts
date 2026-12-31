// 判定 question 块是否为"大题"(需要学生答题空白)。
//
// 与 backend/paper_splitter/services/big_question.py 行为对齐:
// - section_header / choice / fill 块: 非大题
// - answer slot: 非大题
// - 若该 paper_id 在 answer_groups 中有条目: 严格按 original_number 是否出现在
//   answer_items.num 判定(original_number=null 保守视为大题)
// - 若该 paper_id 没有任何 answer_groups 且 content_text 非空: 识别明显选项
//   或纯填空横线(无小问/求证/解：)判定为客观题返回 false
// - 其他情况: 视为大题。

const CHOICE_OPT_A_RE = /(?:^|[\s（(])[AＡ][\.．、）)]|(?:^|\n)[ \t\u3000\u00a0]*[AＡ]\s+\S/
const CHOICE_OPT_B_RE = /(?:^|[\s（(])[BＢ][\.．、）)]|(?:^|\n)[ \t\u3000\u00a0]*[BＢ]\s+\S/
const CHOICE_OPT_C_RE = /(?:^|[\s（(])[CＣ][\.．、）)]|(?:^|\n)[ \t\u3000\u00a0]*[CＣ]\s+\S/
const FILL_BLANK_RE = /(?:_{3,}|＿{3,})/
const SUB_OR_PROOF_RE = /(?:[（(]\s*1\s*[）)]|求证|解\s*[:：])/

function looksLikeObjectiveText(text: string): boolean {
  if (
    CHOICE_OPT_A_RE.test(text) &&
    CHOICE_OPT_B_RE.test(text) &&
    CHOICE_OPT_C_RE.test(text)
  ) {
    return true
  }
  if (FILL_BLANK_RE.test(text) && !SUB_OR_PROOF_RE.test(text)) {
    return true
  }
  return false
}

export interface BigQRow {
  slot: 'question' | 'answer'
  block: {
    type: string
    paper_id: string
    original_number: number | null
    paired_block_id?: string | null
    content_text?: string | null
  }
}

export interface BigQAnswerGroup {
  paper_id: string
  answer_items: { num: number | null }[]
}

export function isBigQuestion(
  row: BigQRow,
  answerGroups: BigQAnswerGroup[],
  contentText?: string | null,
): boolean {
  if (row.slot !== 'question') return false
  if (row.block.type === 'section_header' || row.block.type === 'choice' || row.block.type === 'fill') {
    return false
  }
  const text = contentText !== undefined ? contentText : row.block.content_text
  // 同卷多部分重新编号时，已配对独立解答块或含小问/求证特征的解答题优先判为大题
  if (row.block.paired_block_id) return true
  if (text && SUB_OR_PROOF_RE.test(text) && !looksLikeObjectiveText(text)) return true
  const paperGroups = answerGroups.filter(g => g.paper_id === row.block.paper_id)
  if (paperGroups.length === 0) {
    if (text && looksLikeObjectiveText(text)) return false
    return true
  }
  if (row.block.original_number == null) return true
  for (const g of paperGroups) {
    if (g.answer_items.some(i => i.num === row.block.original_number)) {
      return false
    }
  }
  return true
}
