// 按"上传/创建时间"把列表分到时间桶：今天 / 本周 / 本月 / 更早。
// 桶边界用「今天零点」为基准的滚动窗口（可注入 now 便于测试）：
//   今天 = [今天零点, ∞)
//   本周 = [今天零点-6天, 今天零点)
//   本月 = [今天零点-29天, 今天零点-6天)
//   更早 = 其余
// 空桶不产出；桶内按时间倒序（新→旧）。

export interface RecencyGroup<T> {
  key: 'today' | 'week' | 'month' | 'earlier'
  label: string
  items: T[]
}

const DAY = 86400

function startOfDay(epochSec: number): number {
  const d = new Date(epochSec * 1000)
  d.setHours(0, 0, 0, 0)
  return Math.floor(d.getTime() / 1000)
}

export function groupByRecency<T>(
  items: T[],
  getTime: (t: T) => number,
  now: number = Math.floor(Date.now() / 1000),
): RecencyGroup<T>[] {
  const todayStart = startOfDay(now)
  const weekStart = todayStart - 6 * DAY
  const monthStart = todayStart - 29 * DAY

  const buckets: Record<RecencyGroup<T>['key'], T[]> = {
    today: [], week: [], month: [], earlier: [],
  }
  for (const it of items) {
    const t = getTime(it)
    if (t >= todayStart) buckets.today.push(it)
    else if (t >= weekStart) buckets.week.push(it)
    else if (t >= monthStart) buckets.month.push(it)
    else buckets.earlier.push(it)
  }

  const labels: Record<RecencyGroup<T>['key'], string> = {
    today: '今天', week: '本周', month: '本月', earlier: '更早',
  }
  const order: RecencyGroup<T>['key'][] = ['today', 'week', 'month', 'earlier']
  const out: RecencyGroup<T>[] = []
  for (const key of order) {
    const arr = buckets[key]
    if (!arr.length) continue
    arr.sort((a, b) => getTime(b) - getTime(a))
    out.push({ key, label: labels[key], items: arr })
  }
  return out
}
