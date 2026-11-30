import { describe, it, expect } from 'vitest'
import { stripLeadingNumber } from '../stripNumber'

describe('stripLeadingNumber', () => {
  // 各种分隔符
  it.each([
    ['5．设直线 l: y=kx-1...', 5, '设直线 l: y=kx-1...'],
    ['5. (1) A  (2) B', 5, '(1) A  (2) B'],
    ['（5）若 a > 0...', 5, '若 a > 0...'],
    ['(5)abc', 5, 'abc'],
    ['12、求证...', 12, '求证...'],
    ['3)选项 A', 3, '选项 A'],
    ['3）选项 A', 3, '选项 A'],
  ])('strips %j with num=%i -> %j', (text, num, expected) => {
    expect(stripLeadingNumber(text, num)).toBe(expected)
  })

  // 不剥
  it.each([
    ['设直线...', 5, '设直线...'],          // 无前缀
    ['5．...', 7, '5．...'],                // 题号对不上
    ['5．...', null, '5．...'],             // original_number=null
    ['12. 设...', 1, '12. 设...'],          // 不可误剥 12 中的 1
  ])('keeps %j with num=%s', (text, num, expected) => {
    expect(stripLeadingNumber(text, num)).toBe(expected)
  })

  // 透传 null/undefined/空
  it('returns "" for empty string', () => {
    expect(stripLeadingNumber('', 5)).toBe('')
  })
  it('returns "" for null text', () => {
    expect(stripLeadingNumber(null, 5)).toBe('')
  })
  it('returns "" for undefined text', () => {
    expect(stripLeadingNumber(undefined, 5)).toBe('')
  })

  // 前导空白 + 分隔符后空白
  it.each([
    ['  5．设...', 5, '设...'],
    ['\t5. 设...', 5, '设...'],
    ['　5. 设...', 5, '设...'],   // 全角空格
    ['5.设...', 5, '设...'],      // 分隔符后无空格
    ['5. 　 设...', 5, '设...'],  // 混合空白
  ])('handles whitespace %j', (text, num, expected) => {
    expect(stripLeadingNumber(text, num)).toBe(expected)
  })
})
