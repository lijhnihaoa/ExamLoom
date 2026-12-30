export interface RestitchableRow {
  id: string
  slot: 'question' | 'answer'
  block: {
    id: string
    paired_block_id: string | null
  }
}

// 解答题 Q+A 是两个独立行，但用户视角是一题。
// 按出现顺序用 FIFO 队列为每个 question 一对一预配 answer，
// 保证输出严格是输入的排列：同一道题重复加入画布时绝不丢弃任何一行，
// 孤儿答案与多余答案行也会原样保留。
export function restitchPairs<T extends RestitchableRow>(rows: readonly T[]): T[] {
  const answerQueues = new Map<string, T[]>()
  for (const r of rows) {
    if (r.slot !== 'answer') continue
    const queue = answerQueues.get(r.block.id)
    if (queue) queue.push(r)
    else answerQueues.set(r.block.id, [r])
  }

  const pairedAnswer = new Map<T, T>()
  const reservedAnswers = new Set<T>()
  for (const r of rows) {
    if (r.slot !== 'question' || !r.block.paired_block_id) continue
    const queue = answerQueues.get(r.block.paired_block_id)
    if (queue && queue.length > 0) {
      const ans = queue.shift()!
      pairedAnswer.set(r, ans)
      reservedAnswers.add(ans)
    }
  }

  const out: T[] = []
  for (const r of rows) {
    if (reservedAnswers.has(r)) continue
    out.push(r)
    const ans = pairedAnswer.get(r)
    if (ans) out.push(ans)
  }
  return out
}
