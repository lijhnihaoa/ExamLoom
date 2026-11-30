// 与 backend/paper_splitter/services/strip_number.py 行为对齐。
// 测试用例同步在 src/utils/__tests__/stripNumber.test.ts、stripLineWs.test.ts 与
// backend/tests/test_strip_number.py、test_strip_line_ws.py。

const LEADING_WS = new Set([' ', '　', '\t'])  // 半角 / 全角空格 / tab
const LEADING_WS_RE = /^[ 　\t]+/

export function stripLineLeadingWs(text: string | null | undefined): string {
  if (text == null || text === '') return ''
  return text.split('\n').map(line => line.replace(LEADING_WS_RE, '')).join('\n')
}
const SUFFIXES_AFTER_N = ['.', '．', '、', ')', '）']

export function stripLeadingNumber(
  text: string | null | undefined,
  originalNumber: number | null | undefined,
): string {
  if (text == null || text === '') return text ?? ''
  if (originalNumber == null) return text

  let i = 0
  while (i < text.length && LEADING_WS.has(text[i])) i++
  const rest = text.slice(i)

  const n = String(originalNumber)

  let consumed = 0
  for (const sep of SUFFIXES_AFTER_N) {
    const cand = n + sep
    if (rest.startsWith(cand)) {
      consumed = cand.length
      break
    }
  }
  if (consumed === 0) {
    for (const [left, right] of [['(', ')'], ['（', '）']] as const) {
      const cand = left + n + right
      if (rest.startsWith(cand)) {
        consumed = cand.length
        break
      }
    }
  }

  if (consumed === 0) return text

  let j = i + consumed
  while (j < text.length && LEADING_WS.has(text[j])) j++
  return text.slice(j)
}
