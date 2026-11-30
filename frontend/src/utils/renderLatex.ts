import katex from 'katex'
import 'katex/dist/katex.min.css'

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

export function renderLatexInline(text: string): string {
  if (!text) return ''
  const parts: string[] = []
  const re = /\$([^$\n]+?)\$/g
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    if (m.index > last) parts.push(escapeHtml(text.slice(last, m.index)))
    try {
      parts.push(katex.renderToString(m[1], {
        throwOnError: false,
        trust: false,
        strict: 'ignore',
        output: 'html',
      }))
    } catch {
      parts.push(escapeHtml(m[0]))
    }
    last = m.index + m[0].length
  }
  if (last < text.length) parts.push(escapeHtml(text.slice(last)))
  return parts.join('')
}
