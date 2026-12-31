// MathML 安全净化器：使用原生 DOMParser 按标签与属性白名单重建字符串，防御存储型 XSS 与 mXSS。

const ALLOWED_TAGS = new Set([
  'math',
  'mrow',
  'mi',
  'mn',
  'mo',
  'msup',
  'msub',
  'msubsup',
  'mfrac',
  'msqrt',
  'mroot',
  'mover',
  'munder',
  'munderover',
  'mtable',
  'mtr',
  'mtd',
  'mtext',
  'mspace',
  'mpadded',
  'mstyle',
  'menclose',
  'mfenced',
  'mphantom',
  'mmultiscripts',
  'mprescripts',
  'none',
  'semantics',
  'annotation',
])

const ALLOWED_ATTRS = new Set([
  'xmlns',
  'display',
  'mathvariant',
  'stretchy',
  'fence',
  'separator',
  'lspace',
  'rspace',
  'linethickness',
  'scriptlevel',
  'displaystyle',
  'columnalign',
  'rowalign',
  'columnlines',
  'rowlines',
  'frame',
  'accent',
  'accentunder',
  'notation',
  'open',
  'close',
  'separators',
  'width',
  'height',
  'depth',
  'voffset',
])

// HTML 文本集成点及叶子文本标签：仅保留纯文本子节点，剥离所有子元素。
const TEXT_ONLY_TAGS = new Set(['mtext', 'mi', 'mn', 'mo', 'annotation'])

const MATHML_NS = 'http://www.w3.org/1998/Math/MathML'

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function serializeAttrs(el: Element): string {
  const parts: string[] = []
  for (const attr of Array.from(el.attributes)) {
    const name = attr.name.toLowerCase()
    if (!ALLOWED_ATTRS.has(name)) continue
    if (name.startsWith('on')) continue
    if (name === 'xmlns' && attr.value !== MATHML_NS) continue
    parts.push(`${name}="${escapeHtml(attr.value)}"`)
  }
  return parts.length ? ' ' + parts.join(' ') : ''
}

function serializeNode(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) {
    return escapeHtml(node.textContent || '')
  }
  if (node.nodeType !== Node.ELEMENT_NODE) {
    return ''
  }
  const el = node as Element
  const tag = el.localName.toLowerCase()
  if (!ALLOWED_TAGS.has(tag)) {
    // 非白名单元素（含 script/svg/iframe/img/style 等）整棵丢弃
    return ''
  }
  const attrs = serializeAttrs(el)
  if (TEXT_ONLY_TAGS.has(tag)) {
    let text = ''
    for (const child of Array.from(el.childNodes)) {
      if (child.nodeType === Node.TEXT_NODE) {
        text += escapeHtml(child.textContent || '')
      }
    }
    return `<${tag}${attrs}>${text}</${tag}>`
  }
  const inner = Array.from(el.childNodes).map(serializeNode).join('')
  return `<${tag}${attrs}>${inner}</${tag}>`
}

export function sanitizeMathml(raw: string | null | undefined): string {
  if (!raw || typeof DOMParser === 'undefined') return ''
  const doc = new DOMParser().parseFromString(raw, 'text/html')
  // 仅序列化白名单 MathML 元素，避免顶层混入纯文本攻击载荷
  const out = Array.from(doc.body.childNodes)
    .filter(node => node.nodeType === Node.ELEMENT_NODE && ALLOWED_TAGS.has((node as Element).localName.toLowerCase()))
    .map(serializeNode)
    .join('')
  return out.trim()
}
