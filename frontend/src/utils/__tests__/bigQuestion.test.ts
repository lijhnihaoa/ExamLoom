import { describe, it, expect } from 'vitest'
import { isBigQuestion, type BigQRow, type BigQAnswerGroup } from '../bigQuestion'

const GROUPS: BigQAnswerGroup[] = [
  { paper_id: 'P1', answer_items: [{ num: 1 }, { num: 2 }, { num: 3 }, { num: 8 }] },
  { paper_id: 'P2', answer_items: [{ num: 1 }, { num: 2 }] },
]

const row = (
  slot: string,
  type: string,
  paper_id: string,
  original_number: number | null,
  content_text?: string | null,
): BigQRow => ({
  slot: slot as 'question' | 'answer',
  block: { type, paper_id, original_number, content_text },
})

describe('isBigQuestion', () => {
  it.each([
    // 同 paper 有匹配 num: 非大题
    [row('question', 'structured', 'P1', 1), false],
    [row('question', 'structured', 'P1', 8), false],
    // 同 paper 无匹配 num: 大题
    [row('question', 'structured', 'P1', 16), true],
    [row('question', 'structured', 'P1', 22), true],
    // 不同 paper: 大题
    [row('question', 'structured', 'P3', 1), true],
    // image + 有匹配: 非大题
    [row('question', 'image', 'P1', 2), false],
    // image + 无匹配: 大题
    [row('question', 'image', 'P1', 99), true],
    // section_header / choice / fill: 非大题
    [row('question', 'section_header', 'P1', null), false],
    [row('question', 'section_header', 'P1', 1), false],
    [row('question', 'choice', 'P3', null), false],
    [row('question', 'fill', 'P3', 1), false],
    // answer slot: 非大题
    [row('answer', 'structured', 'P1', 1), false],
    // original_number=null: 大题
    [row('question', 'structured', 'P1', null), true],
    [row('question', 'image', 'P1', null), true],
    // 无答案组试卷(如散题集): 识别标准选择题选项与纯填空题
    [row('question', 'structured', 'scratchpad', null, '下列正确的是\nA. 1  B. 2  C. 3  D. 4'), false],
    [row('question', 'structured', 'scratchpad', null, '若 x=1，则 y=____。'), false],
    [row('question', 'structured', 'scratchpad', null, '已知 f(x)=____。(1) 求值；(2) 证明。'), true],
    [row('question', 'structured', 'scratchpad', null, '求证：AB=CD，填 ____ 处成立'), true],
    [row('question', 'structured', 'scratchpad', null, '解：设 x=____，求最大值'), true],
    [row('question', 'structured', 'scratchpad', null, '已知函数 f(x) = x^2，求其最小值。'), true],
  ])('isBigQuestion(%j) -> %s', (r, expected) => {
    expect(isBigQuestion(r, GROUPS)).toBe(expected)
  })

  it('支持通过第三个可选参数传入 content_text 判定无答案组选择题', () => {
    const r = row('question', 'structured', 'scratchpad', null)
    expect(isBigQuestion(r, GROUPS, '选出正确项\nA．甲  B．乙  C．丙  D．丁')).toBe(false)
    expect(isBigQuestion(r, GROUPS, '如图，求三角形面积。')).toBe(true)
  })

  it('同卷重新编号时 paired_block_id 非空或含小问/求证的解答题优先判定为大题', () => {
    const pairedRow: BigQRow = {
      slot: 'question',
      block: {
        type: 'structured',
        paper_id: 'P1',
        original_number: 1,
        paired_block_id: 'ans_1',
        content_text: '已知函数 f(x)=x^2。',
      },
    }
    expect(isBigQuestion(pairedRow, GROUPS)).toBe(true)

    const proofRow: BigQRow = {
      slot: 'question',
      block: {
        type: 'structured',
        paper_id: 'P1',
        original_number: 1,
        paired_block_id: null,
        content_text: '如图：\n（1）求证：AB=CD。',
      },
    }
    expect(isBigQuestion(proofRow, GROUPS)).toBe(true)
  })
})
