import { describe, it, expect } from 'vitest'
import { stripLineLeadingWs } from '../stripNumber'

describe('stripLineLeadingWs', () => {
  // 单行：各种空白
  it.each([
    ['设直线...', '设直线...'],                    // 无前导
    ['    8. 如图...', '8. 如图...'],              // 半角空格
    ['　　设...', '设...'],                        // 全角空格
    ['\t设...', '设...'],                          // tab
    ['\u00a0设...', '设...'],                      // NBSP
    [' 　\t\u00a0设...', '设...'],                 // 混合
  ])('single line: %j -> %j', (text, expected) => {
    expect(stripLineLeadingWs(text)).toBe(expected)
  })

  // 多行
  it('strips leading ws on every line', () => {
    expect(stripLineLeadingWs(
      '    8. 如图...\n    ①AE平分∠BAF;\n    ②AE+EF=AF'
    )).toBe(
      '8. 如图...\n①AE平分∠BAF;\n②AE+EF=AF'
    )
  })

  it('keeps inner whitespace inside a line', () => {
    expect(stripLineLeadingWs(
      '(A) ①②③      (B) ②③④      (C) ①④'
    )).toBe(
      '(A) ①②③      (B) ②③④      (C) ①④'
    )
  })

  it('strips line-leading ws but keeps inner ws', () => {
    expect(stripLineLeadingWs(
      '    (A) ①②③      (B) ②③④\n    (C) ①④      (D) ①②③④'
    )).toBe(
      '(A) ①②③      (B) ②③④\n(C) ①④      (D) ①②③④'
    )
  })

  // 空行处理
  it('preserves blank lines', () => {
    expect(stripLineLeadingWs('a\n\nb')).toBe('a\n\nb')
  })

  it('collapses all-ws line to empty line', () => {
    expect(stripLineLeadingWs('a\n   \nb')).toBe('a\n\nb')
  })

  // 透传
  it('returns null for null', () => {
    expect(stripLineLeadingWs(null)).toBe('')
  })
  it('returns "" for undefined', () => {
    expect(stripLineLeadingWs(undefined)).toBe('')
  })
  it('returns "" for empty string', () => {
    expect(stripLineLeadingWs('')).toBe('')
  })

  // 行尾不动
  it('does not rstrip', () => {
    expect(stripLineLeadingWs('abc   ')).toBe('abc   ')
  })

  // CRLF：\r 不在剥除集合，保留
  it('preserves \\r in CRLF lines', () => {
    expect(stripLineLeadingWs('  a\r\n  b')).toBe('a\r\nb')
  })
})
