import { describe, it, expect } from 'vitest'
import { groupByRecency } from '../groupByRecency'

const DAY = 86400
// 固定 now = 某天的 12:00（用本地零点推导桶边界，注入 now 保证确定性）
const NOW = Math.floor(new Date(2026, 5, 24, 12, 0, 0).getTime() / 1000)
const todayStart = Math.floor(new Date(2026, 5, 24, 0, 0, 0).getTime() / 1000)

function item(id: string, t: number) { return { id, t } }
const getT = (x: { t: number }) => x.t

describe('groupByRecency', () => {
  it('分到 今天/本周/本月/更早 四桶', () => {
    const items = [
      item('today', todayStart + 3600),      // 今天
      item('week', todayStart - 3 * DAY),     // 本周(近6天内)
      item('month', todayStart - 20 * DAY),   // 本月(近29天内)
      item('old', todayStart - 100 * DAY),    // 更早
    ]
    const g = groupByRecency(items, getT, NOW)
    expect(g.map(x => x.key)).toEqual(['today', 'week', 'month', 'earlier'])
    expect(g.map(x => x.items[0].id)).toEqual(['today', 'week', 'month', 'old'])
    expect(g.map(x => x.label)).toEqual(['今天', '本周', '本月', '更早'])
  })

  it('空桶不产出', () => {
    const items = [item('a', todayStart + 10), item('b', todayStart - 200 * DAY)]
    const g = groupByRecency(items, getT, NOW)
    expect(g.map(x => x.key)).toEqual(['today', 'earlier'])  // 无 week/month
  })

  it('桶内按时间倒序(新→旧)', () => {
    const items = [
      item('older', todayStart - 5 * DAY),
      item('newer', todayStart - 2 * DAY),
    ]
    const g = groupByRecency(items, getT, NOW)
    expect(g[0].key).toBe('week')
    expect(g[0].items.map(x => x.id)).toEqual(['newer', 'older'])
  })

  it('边界:今天零点算今天,零点前 1 秒算本周', () => {
    const items = [item('atMidnight', todayStart), item('justBefore', todayStart - 1)]
    const g = groupByRecency(items, getT, NOW)
    const byKey = Object.fromEntries(g.map(x => [x.key, x.items.map(i => i.id)]))
    expect(byKey.today).toEqual(['atMidnight'])
    expect(byKey.week).toEqual(['justBefore'])
  })

  it('空输入返回空数组', () => {
    expect(groupByRecency([], getT, NOW)).toEqual([])
  })
})
