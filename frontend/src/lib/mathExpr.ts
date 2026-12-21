/**
 * Safe arithmetic for resolution fields, e.g. "192*4" or "192x8".
 * Recursive-descent parser: no eval, no Function constructor.
 * Supports + - * / , x or X as multiply, parentheses, decimals and whitespace.
 */

type Token =
  | { kind: 'num'; value: number }
  | { kind: 'op'; value: '+' | '-' | '*' | '/' }
  | { kind: 'lparen' }
  | { kind: 'rparen' }

function tokenize(input: string): Token[] | null {
  const tokens: Token[] = []
  let i = 0
  while (i < input.length) {
    const ch = input[i]
    if (/\s/.test(ch)) {
      i++
      continue
    }
    if (/[0-9.]/.test(ch)) {
      let text = ''
      while (i < input.length && /[0-9.]/.test(input[i])) {
        text += input[i]
        i++
      }
      if (!/^(\d+\.?\d*|\.\d+)$/.test(text)) return null
      tokens.push({ kind: 'num', value: Number(text) })
      continue
    }
    if (ch === '+' || ch === '-') {
      tokens.push({ kind: 'op', value: ch })
    } else if (ch === '*' || ch === 'x' || ch === 'X') {
      tokens.push({ kind: 'op', value: '*' })
    } else if (ch === '/') {
      tokens.push({ kind: 'op', value: '/' })
    } else if (ch === '(') {
      tokens.push({ kind: 'lparen' })
    } else if (ch === ')') {
      tokens.push({ kind: 'rparen' })
    } else {
      return null
    }
    i++
  }
  return tokens
}

class Parser {
  private pos = 0
  private tokens: Token[]
  constructor(tokens: Token[]) {
    this.tokens = tokens
  }

  atEnd(): boolean {
    return this.pos >= this.tokens.length
  }

  private peek(): Token | undefined {
    return this.tokens[this.pos]
  }

  // expression := term (('+' | '-') term)*
  parseExpression(): number | null {
    let left = this.parseTerm()
    if (left === null) return null
    for (;;) {
      const t = this.peek()
      if (!t || t.kind !== 'op' || (t.value !== '+' && t.value !== '-')) break
      this.pos++
      const right = this.parseTerm()
      if (right === null) return null
      left = t.value === '+' ? left + right : left - right
    }
    return left
  }

  // term := factor (('*' | '/') factor)*
  private parseTerm(): number | null {
    let left = this.parseFactor()
    if (left === null) return null
    for (;;) {
      const t = this.peek()
      if (!t || t.kind !== 'op' || (t.value !== '*' && t.value !== '/')) break
      this.pos++
      const right = this.parseFactor()
      if (right === null) return null
      if (t.value === '/') {
        if (right === 0) return null
        left = left / right
      } else {
        left = left * right
      }
    }
    return left
  }

  // factor := ('+' | '-') factor | '(' expression ')' | number
  private parseFactor(): number | null {
    const t = this.peek()
    if (!t) return null
    if (t.kind === 'op' && (t.value === '+' || t.value === '-')) {
      this.pos++
      const inner = this.parseFactor()
      if (inner === null) return null
      return t.value === '-' ? -inner : inner
    }
    if (t.kind === 'lparen') {
      this.pos++
      const inner = this.parseExpression()
      if (inner === null) return null
      const close = this.peek()
      if (!close || close.kind !== 'rparen') return null
      this.pos++
      return inner
    }
    if (t.kind === 'num') {
      this.pos++
      return t.value
    }
    return null
  }
}

/**
 * Evaluate a simple arithmetic expression and return a rounded positive
 * integer, or null if the expression is invalid or not a positive size.
 */
export function evaluateMathExpr(input: string): number | null {
  if (typeof input !== 'string') return null
  const trimmed = input.trim()
  if (trimmed === '' || trimmed.length > 200) return null
  const tokens = tokenize(trimmed)
  if (!tokens || tokens.length === 0) return null
  const parser = new Parser(tokens)
  const value = parser.parseExpression()
  if (value === null || !parser.atEnd()) return null
  if (!Number.isFinite(value)) return null
  const rounded = Math.round(value)
  if (rounded <= 0) return null
  return rounded
}

/** Split a "WxH" resolution string into its two parts, or null. */
export function splitResolution(resolution: string | null | undefined): { w: string; h: string } | null {
  if (!resolution) return null
  const match = /^\s*(\d+)\s*[xX×]\s*(\d+)\s*$/.exec(resolution)
  if (!match) return null
  return { w: match[1], h: match[2] }
}
