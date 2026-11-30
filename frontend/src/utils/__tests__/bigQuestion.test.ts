import { describe, it, expect } from 'vitest'
import { isBigQuestion, type BigQRow, type BigQAnswerGroup } from '../bigQuestion'

const GROUPS: BigQAnswerGroup[] = [
  { paper_id: 'P1', answer_items: [{ num: 1 }, { num: 2 }, { num: 3 }, { num: 8 }] },
  { paper_id: 'P2', answer_items: [{ num: 1 }, { num: 2 }] },
]

const row = (slot: string, type: string, paper_id: string,
             original_number: number | null): BigQRow => ({
  slot: slot as 'question' | 'answer',
  block: { type, paper_id, original_number },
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
    // section_header: 非大题
    [row('question', 'section_header', 'P1', null), false],
    [row('question', 'section_header', 'P1', 1), false],
    // answer slot: 非大题
    [row('answer', 'structured', 'P1', 1), false],
    // original_number=null: 大题
    [row('question', 'structured', 'P1', null), true],
    [row('question', 'image', 'P1', null), true],
  ])('isBigQuestion(%j) -> %s', (r, expected) => {
    expect(isBigQuestion(r, GROUPS)).toBe(expected)
  })
})
