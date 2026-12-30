// 与 backend/paper_splitter/services/strip_number.py 行为对齐。
// 测试用例同步在 src/utils/__tests__/stripNumber.test.ts、stripLineWs.test.ts 与
// backend/tests/test_strip_number.py、test_strip_line_ws.py。

const LEADING_WS_RE = /^[ 　\t\u00a0]+/
const WS_PATTERN = '[ 　\\t\\u00a0]*'

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

export function stripLineLeadingWs(text: string | null | undefined): string {
  if (text == null || text === '') return ''
  return text.split('\n').map(line => line.replace(LEADING_WS_RE, '')).join('\n')
}

export function stripLeadingNumber(
  text: string | null | undefined,
  originalNumber: number | null | undefined,
): string {
  if (text == null || text === '') return text ?? ''
  if (originalNumber == null) return text

  const n = escapeRegExp(String(originalNumber))
  // 与 backend/paper_splitter/services/strip_number.py 对齐，支持三类前缀（含 NBSP）：
  // (a) <n> + 可选空白 + 分隔符 (".", "．", "、", ")", "）")
  // (b) 开括号 + 可选空白 + <n> + 可选空白 + 闭括号（支持半全角混配）
  // (c) 中文题号 "第 <n> 题/道" + 可选冒号/点号/顿号
  const pat = new RegExp(
    `^${WS_PATTERN}(?:` +
    `${n}${WS_PATTERN}[\\.．、\\)）]` +
    `|[（\\(]${WS_PATTERN}${n}${WS_PATTERN}[）\\)]` +
    `|第${WS_PATTERN}${n}${WS_PATTERN}[题道](?:${WS_PATTERN}[:：\\.．、])?` +
    `)${WS_PATTERN}`
  )
  const m = text.match(pat)
  if (!m) return text
  return text.slice(m[0].length)
}
