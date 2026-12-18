import { describe, expect, it } from 'vitest'
import { evaluateMathExpr, splitResolution } from './mathExpr'

describe('evaluateMathExpr', () => {
  it('multiplies with *', () => {
    expect(evaluateMathExpr('192*4')).toBe(768)
    expect(evaluateMathExpr('192*8')).toBe(1536)
  })

  it('treats x and X as multiply', () => {
    expect(evaluateMathExpr('192x4')).toBe(768)
    expect(evaluateMathExpr('192X4')).toBe(768)
  })

  it('divides, adds and subtracts', () => {
    expect(evaluateMathExpr('3840/2')).toBe(1920)
    expect(evaluateMathExpr('1920+192')).toBe(2112)
    expect(evaluateMathExpr('2112-192')).toBe(1920)
  })

  it('handles parentheses, precedence and whitespace', () => {
    expect(evaluateMathExpr('(192*4)+64')).toBe(832)
    expect(evaluateMathExpr('192+4*2')).toBe(200)
    expect(evaluateMathExpr(' 192 * 4 ')).toBe(768)
  })

  it('rounds decimals to a whole pixel count', () => {
    expect(evaluateMathExpr('192*4.5')).toBe(864)
    expect(evaluateMathExpr('1000/3')).toBe(333)
  })

  it('accepts plain numbers', () => {
    expect(evaluateMathExpr('768')).toBe(768)
  })

  it('returns null for invalid or non-positive input', () => {
    for (const bad of ['', '   ', '192*', '192x4*', 'abc', '(1+2', '1+2)', '1/0', '-5', '2 3', '192**4', '.', '0']) {
      expect(evaluateMathExpr(bad), bad).toBeNull()
    }
  })
})

describe('splitResolution', () => {
  it('splits WxH strings', () => {
    expect(splitResolution('8640x1080')).toEqual({ w: '8640', h: '1080' })
    expect(splitResolution('576 X 1536')).toEqual({ w: '576', h: '1536' })
  })

  it('returns null for anything else', () => {
    expect(splitResolution('')).toBeNull()
    expect(splitResolution(null)).toBeNull()
    expect(splitResolution('192*4')).toBeNull()
  })
})
