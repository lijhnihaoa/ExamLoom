import { describe, it, expect } from 'vitest'
import { computeDisplayNumbers, type DisplayNumberRow } from '../displayNumbers'

const Q = (id: string, paired: string | null = null): DisplayNumberRow => ({
  slot: 'question',
  block: { id, paired_block_id: paired },
})

const A = (id: string, paired: string | null): DisplayNumberRow => ({
  slot: 'answer',
  block: { id, paired_block_id: paired },
})

describe('computeDisplayNumbers', () => {
  it('单 question, 无 answer', () => {
    expect(computeDisplayNumbers([Q('a')])).toEqual([1])
  })

  it('多 question 顺序 1..N', () => {
    expect(computeDisplayNumbers([Q('a'), Q('b'), Q('c')])).toEqual([1, 2, 3])
  })

  it('question + paired answer 共享题号', () => {
    // 题1: pb1, 答1: pb2 paired→pb1.block.id='qa'
    const rows = [
      Q('qa', 'aa'),
      A('aa', 'qa'),
    ]
    expect(computeDisplayNumbers(rows)).toEqual([1, 1])
  })

  it('question + answer 多对配对', () => {
    const rows = [
      Q('q1', 'a1'),
      A('a1', 'q1'),
      Q('q2', 'a2'),
      A('a2', 'q2'),
    ]
    expect(computeDisplayNumbers(rows)).toEqual([1, 1, 2, 2])
  })

  it('question 重复加 2 次, 各自独立题号', () => {
    // root bug 复现: 同一 block 加 2 次 应当显示不同号
    const rows = [
      Q('q1'),         // 题1
      Q('q1'),         // 题2 (同 block, 但显示号不同)
    ]
    expect(computeDisplayNumbers(rows)).toEqual([1, 2])
  })

  it('question 重复 3 次, 配对 answer 也重复 3 次, 按出现顺序对应', () => {
    const rows = [
      Q('q1', 'a1'),    // 题1
      A('a1', 'q1'),    // 答1
      Q('q1', 'a1'),    // 题2 (重复)
      A('a1', 'q1'),    // 答2 (重复)
      Q('q1', 'a1'),    // 题3 (重复)
      A('a1', 'q1'),    // 答3 (重复)
    ]
    expect(computeDisplayNumbers(rows)).toEqual([1, 1, 2, 2, 3, 3])
  })

  it('question 重复但只有一个 answer, answer 贴第一个 question', () => {
    const rows = [
      Q('q1', 'a1'),    // 题1
      Q('q1', 'a1'),    // 题2
      A('a1', 'q1'),    // 答? -> 应当为 1 (第一个未消费 question 号)
    ]
    expect(computeDisplayNumbers(rows)).toEqual([1, 2, 1])
  })

  it('question 1 个但 answer 有 2 个 (越界 clamp 到最后一个 q)', () => {
    const rows = [
      Q('q1', 'a1'),    // 题1
      A('a1', 'q1'),    // 答1
      A('a1', 'q1'),    // 多余 answer -> clamp 到题1
    ]
    expect(computeDisplayNumbers(rows)).toEqual([1, 1, 1])
  })

  it('孤儿 answer (无 paired) 走 fallback 独立计数', () => {
    const rows = [
      Q('q1'),          // 题1
      A('orphan', null),// 答1 (fallback)
      A('also', 'unknown'), // 答2 (fallback, paired 找不到)
    ]
    expect(computeDisplayNumbers(rows)).toEqual([1, 1, 2])
  })

  it('混合: 顺序的 question + 顺序的 answer + 重复 + 孤儿', () => {
    const rows = [
      Q('q1', 'a1'),    // 题1
      A('a1', 'q1'),    // 答1
      Q('q2'),          // 题2
      Q('q1', 'a1'),    // 题3 (q1 重复)
      A('a1', 'q1'),    // 答? -> 题3 (第二个 q1)
      A('orphan', null),// 答 fallback=1
    ]
    expect(computeDisplayNumbers(rows)).toEqual([1, 1, 2, 3, 3, 1])
  })

  it('空 list', () => {
    expect(computeDisplayNumbers([])).toEqual([])
  })

  it('section_header 类型仍当 question 算 (slot=question)', () => {
    // section_header 块的 slot 也是 'question', 所以会占一个题号
    // 这与 CanvasArea 现状一致, 保持兼容
    const rows = [
      Q('section'),     // 题1 (section header)
      Q('q1'),          // 题2
    ]
    expect(computeDisplayNumbers(rows)).toEqual([1, 2])
  })
})
