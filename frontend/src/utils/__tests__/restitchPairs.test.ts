import { describe, expect, it } from 'vitest'
import { restitchPairs, type RestitchableRow } from '../restitchPairs'

function mkRow(
  id: string,
  slot: 'question' | 'answer',
  blockId: string,
  pairedBlockId: string | null = null,
): RestitchableRow {
  return {
    id,
    slot,
    block: {
      id: blockId,
      paired_block_id: pairedBlockId,
    },
  }
}

describe('restitchPairs', () => {
  it('单题 Q+A 拖乱顺序后自动黏合', () => {
    const q1 = mkRow('pb1', 'question', 'q1', 'a1')
    const a1 = mkRow('pb2', 'answer', 'a1', 'q1')
    const q2 = mkRow('pb3', 'question', 'q2', null)

    expect(restitchPairs([a1, q2, q1]).map(r => r.id)).toEqual(['pb3', 'pb1', 'pb2'])
  })

  it('重复解答题加入两次后无论如何重排都保留全部 4 行且一对一配对', () => {
    const pb1 = mkRow('pb1', 'question', 'q1', 'a1')
    const pb2 = mkRow('pb2', 'answer', 'a1', 'q1')
    const pb3 = mkRow('pb3', 'question', 'q1', 'a1')
    const pb4 = mkRow('pb4', 'answer', 'a1', 'q1')

    const arrangements = [
      [pb1, pb2, pb3, pb4],
      [pb3, pb1, pb2, pb4], // 第 2 个问题移到最前
      [pb2, pb3, pb4, pb1], // 交错打乱
      [pb4, pb3, pb2, pb1], // 完全倒序
      [pb1, pb3, pb2, pb4], // 两题在前、两答在后
    ]

    for (const input of arrangements) {
      const out = restitchPairs(input)
      // 绝不丢失或重复任何一行
      expect(out).toHaveLength(4)
      expect(out.map(r => r.id).sort()).toEqual(['pb1', 'pb2', 'pb3', 'pb4'])
      // 每个问题紧跟一个互不重复的配对答案
      expect(out[0].slot).toBe('question')
      expect(out[1].slot).toBe('answer')
      expect(out[2].slot).toBe('question')
      expect(out[3].slot).toBe('answer')
      expect(out[1].id).not.toBe(out[3].id)
    }
  })

  it('孤儿答案（画布中无对应 question）不会被吞掉', () => {
    const orphan = mkRow('pb-orphan', 'answer', 'a9', 'q9')
    const q1 = mkRow('pb1', 'question', 'q1', null)

    expect(restitchPairs([orphan, q1]).map(r => r.id)).toEqual(['pb-orphan', 'pb1'])
  })

  it('同一题答案数量多于问题数量时保留多余答案行', () => {
    const pb1 = mkRow('pb1', 'question', 'q1', 'a1')
    const pb2 = mkRow('pb2', 'answer', 'a1', 'q1')
    const pb4 = mkRow('pb4', 'answer', 'a1', 'q1')

    const out = restitchPairs([pb2, pb1, pb4])
    expect(out).toHaveLength(3)
    expect(out.map(r => r.id).sort()).toEqual(['pb1', 'pb2', 'pb4'])
    expect(out[0].id).toBe('pb1')
    expect(out[1].id).toBe('pb2')
    expect(out[2].id).toBe('pb4')
  })

  it('同一题问题数量多于答案数量时保留所有问题行', () => {
    const pb1 = mkRow('pb1', 'question', 'q1', 'a1')
    const pb2 = mkRow('pb2', 'answer', 'a1', 'q1')
    const pb3 = mkRow('pb3', 'question', 'q1', 'a1')

    const out = restitchPairs([pb1, pb2, pb3])
    expect(out).toHaveLength(3)
    expect(out.map(r => r.id)).toEqual(['pb1', 'pb2', 'pb3'])
  })
})
