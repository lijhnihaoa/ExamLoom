import { describe, it, expect } from 'vitest'
import { renderLatexInline } from '../renderLatex'

describe('renderLatexInline', () => {
  it('纯文本原样返回（HTML 转义）', () => {
    expect(renderLatexInline('hello')).toBe('hello')
    expect(renderLatexInline('a < b')).toBe('a &lt; b')
  })

  it('单段 $...$ 转 KaTeX HTML', () => {
    const out = renderLatexInline('$x^2$')
    expect(out).toContain('katex')  // KaTeX class
    expect(out).not.toContain('$')  // 美元号被吃掉
  })

  it('混合文本与公式', () => {
    const out = renderLatexInline('答案 $\\frac{1}{2}$ 即可')
    expect(out).toContain('答案 ')
    expect(out).toContain(' 即可')
    expect(out).toContain('katex')
  })

  it('非法 LaTeX 不抛错,fallback 原文', () => {
    const out = renderLatexInline('$\\unknowncmd{x}$')
    // throwOnError: false 时 KaTeX 返回带红色的 fallback,不是异常
    expect(out).toBeTruthy()
  })

  it('XSS 防护: <script> 被转义', () => {
    const out = renderLatexInline('<script>alert(1)</script>')
    expect(out).not.toContain('<script>')
    expect(out).toContain('&lt;script&gt;')
  })

  it('XSS 防护: 公式内 \\href 不能注入 javascript:', () => {
    // KaTeX 默认 trust=false, 应该拒绝 javascript: URL
    const out = renderLatexInline('$\\href{javascript:alert(1)}{x}$')
    expect(out).not.toContain('javascript:')
  })
})
