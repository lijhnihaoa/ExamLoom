// 计算组卷区每个 row 的显示号 (题1, 题2 ... / 答1, 答2 ...)。
//
// 核心规则:
// - question slot: 按 list 位置顺序赋号 1, 2, 3 ...
// - answer slot: 按 paired_block_id 找对应 question 的号; 同一
//   paired_block_id 多次出现时, 按出现顺序逐个对应 (避免同号重复).
// - 找不到 paired question 的孤儿 answer: 走独立计数 fallback.
//
// 抽出为纯函数便于单元测试; CanvasArea.vue 内 inline computed 调用此函数.

export interface DisplayNumberRow {
  slot: 'question' | 'answer'
  block: {
    id: string
    paired_block_id: string | null
  }
}

export function computeDisplayNumbers(rows: readonly DisplayNumberRow[]): number[] {
  // 第一遍: 给每个 question 按位置赋号, 同时按 block.id 累积所有出现的 q 值
  const blockIdToQs = new Map<string, number[]>()
  let q = 0
  for (const r of rows) {
    if (r.slot === 'question') {
      q += 1
      const arr = blockIdToQs.get(r.block.id)
      if (arr) arr.push(q)
      else blockIdToQs.set(r.block.id, [q])
    }
  }

  // 第二遍: question 用累计计数; answer 按 paired_block_id 取下一个未消费的 q
  const result: number[] = []
  let qSeen = 0
  let aFallback = 0
  const aConsumedByPid = new Map<string, number>()

  for (const r of rows) {
    if (r.slot === 'question') {
      qSeen += 1
      result.push(qSeen)
      continue
    }
    const pid = r.block.paired_block_id
    if (pid) {
      const qs = blockIdToQs.get(pid)
      if (qs && qs.length) {
        const seen = aConsumedByPid.get(pid) ?? 0
        // 同 pid 重复出现时, 第 i 个 answer 对应第 i 个 question;
        // 超出范围则 clamp 到最后一个 (避免越界, 此时多余 answer 都贴最后那道题)
        const idx = Math.min(seen, qs.length - 1)
        result.push(qs[idx])
        aConsumedByPid.set(pid, seen + 1)
        continue
      }
    }
    aFallback += 1
    result.push(aFallback)
  }

  return result
}
