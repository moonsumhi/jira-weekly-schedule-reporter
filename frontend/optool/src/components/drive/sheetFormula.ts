/** A small, deliberately limited formula evaluator for the board's 200 x 26 grid. */
export type SheetFormulaError = '#REF!' | '#DIV/0!' | '#VALUE!' | '#NAME?' | '#CYCLE!' | '#ERROR!' | '#NUM!' | '#N/A'

type Scalar =
  | { kind: 'number'; value: number }
  | { kind: 'text'; value: string }
  | { kind: 'blank' }
  | { kind: 'error'; value: SheetFormulaError }
type Value = Scalar | { kind: 'range'; values: Scalar[]; rows: number; columns: number }
type Token = { kind: 'number' | 'word' | 'string' | 'symbol' | 'end'; text: string }
export interface SheetFormulaSource { rows: number; columns: number; cells: Record<string, string> }

const blank: Scalar = { kind: 'blank' }
const error = (value: SheetFormulaError): Scalar => ({ kind: 'error', value })
const number = (value: number): Scalar => Number.isFinite(value)
  ? { kind: 'number', value }
  : error('#NUM!')
const numericText = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i
const numericLiteral = /^(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?/i
const cellReference = /^([A-Z]+)([1-9]\d*)$/i
const maxFormulaLength = 4096
const maxTokens = 1024
const maxReferenceDepth = 128

class FormulaSyntaxError extends Error {}

function tokenize(source: string): Token[] {
  if (source.length > maxFormulaLength) throw new FormulaSyntaxError()
  const tokens: Token[] = []
  let index = 0
  while (index < source.length) {
    const rest = source.slice(index)
    const space = /^\s+/.exec(rest)
    if (space) {
      index += space[0].length
      continue
    }
    const numeric = numericLiteral.exec(rest)
    if (numeric) {
      tokens.push({ kind: 'number', text: numeric[0] })
      index += numeric[0].length
    } else if (rest[0] === '"') {
      const literal = /^"(?:[^"]|"")*"/.exec(rest)
      if (!literal) throw new FormulaSyntaxError()
      tokens.push({ kind: 'string', text: literal[0].slice(1, -1).replaceAll('""', '"') })
      index += literal[0].length
    } else {
      const word = /^[A-Za-z_][A-Za-z_0-9]*/.exec(rest)
      if (word) {
        tokens.push({ kind: 'word', text: word[0].toUpperCase() })
        index += word[0].length
      } else if ('+-*/^():,=<>!'.includes(rest[0] ?? '')) {
        const comparison = /^(?:<=|>=|<>|!=)/.exec(rest)
        if (comparison) {
          tokens.push({ kind: 'symbol', text: comparison[0] })
          index += comparison[0].length
          continue
        }
        tokens.push({ kind: 'symbol', text: rest[0] ?? '' })
        index++
      } else {
        throw new FormulaSyntaxError()
      }
    }
    if (tokens.length > maxTokens) throw new FormulaSyntaxError()
  }
  tokens.push({ kind: 'end', text: '' })
  return tokens
}

function coordinates(reference: string, rows: number, columns: number): [number, number] | null {
  const match = cellReference.exec(reference)
  if (!match) return null
  const letter = match[1] ?? ''
  let column = 0
  for (const char of letter) column = column * 26 + char.charCodeAt(0) - 64
  const row = Number(match[2])
  if (row < 1 || row > rows || column < 1 || column > columns) return null
  return [row - 1, column - 1]
}

function asNumber(value: Value): Scalar {
  if (value.kind === 'error') return value
  if (value.kind === 'number') return value
  if (value.kind === 'blank') return number(0)
  return error('#VALUE!')
}

class FormulaParser {
  private position = 0

  constructor(
    private readonly tokens: Token[],
    private readonly rows: number,
    private readonly columns: number,
    private readonly getCell: (row: number, column: number, sheetName?: string) => Scalar,
    private readonly getSheet: (name: string) => SheetFormulaSource | undefined,
  ) {}

  parse(): Scalar {
    const value = this.comparison()
    if (this.peek().kind !== 'end') throw new FormulaSyntaxError()
    return value.kind === 'range' ? error('#VALUE!') : value
  }

  private peek(): Token { return this.tokens[this.position] ?? { kind: 'end', text: '' } }
  private take(): Token {
    const token = this.peek()
    this.position++
    return token
  }
  private consume(symbol: string): boolean {
    if (this.peek().text !== symbol) return false
    this.take()
    return true
  }
  private expect(symbol: string): void {
    if (!this.consume(symbol)) throw new FormulaSyntaxError()
  }

  private comparison(): Value {
    let left = this.additive()
    while (['=', '<>', '!=', '<', '>', '<=', '>='].includes(this.peek().text)) {
      const operator = this.take().text
      const right = this.additive()
      if (left.kind === 'error') return left
      if (right.kind === 'error') return right
      if (left.kind === 'range' || right.kind === 'range') return error('#VALUE!')
      const a = left.kind === 'blank' ? 0 : left.value
      const b = right.kind === 'blank' ? 0 : right.value
      if (typeof a !== typeof b) return error('#VALUE!')
      const result = operator === '=' ? a === b
        : operator === '<>' || operator === '!=' ? a !== b
          : operator === '<' ? a < b
            : operator === '>' ? a > b
              : operator === '<=' ? a <= b : a >= b
      left = number(result ? 1 : 0)
    }
    return left
  }

  private additive(): Value {
    let left = this.multiplicative()
    while (this.peek().text === '+' || this.peek().text === '-') {
      const operator = this.take().text
      const right = this.multiplicative()
      left = this.binary(operator, left, right)
    }
    return left
  }

  private multiplicative(): Value {
    let left = this.unary()
    while (this.peek().text === '*' || this.peek().text === '/') {
      const operator = this.take().text
      const right = this.unary()
      left = this.binary(operator, left, right)
    }
    return left
  }

  private unary(): Value {
    if (this.consume('+')) return asNumber(this.unary())
    if (this.consume('-')) {
      const value = asNumber(this.unary())
      return value.kind === 'number' ? number(-value.value) : value
    }
    return this.power()
  }

  private power(): Value {
    const left = this.primary()
    return this.consume('^') ? this.binary('^', left, this.unary()) : left
  }

  private binary(operator: string, left: Value, right: Value): Scalar {
    const a = asNumber(left)
    const b = asNumber(right)
    if (a.kind === 'error') return a
    if (b.kind === 'error') return b
    if (a.kind !== 'number' || b.kind !== 'number') return error('#VALUE!')
    switch (operator) {
      case '+': return number(a.value + b.value)
      case '-': return number(a.value - b.value)
      case '*': return number(a.value * b.value)
      case '/': return b.value === 0 ? error('#DIV/0!') : number(a.value / b.value)
      case '^': return number(a.value ** b.value)
      default: return error('#ERROR!')
    }
  }

  private primary(): Value {
    const token = this.take()
    if (token.kind === 'number') return number(Number(token.text))
    if (token.kind === 'string') return { kind: 'text', value: token.text }
    if (token.text === '(') {
      const value = this.comparison()
      this.expect(')')
      return value
    }
    if (token.kind !== 'word') throw new FormulaSyntaxError()
    if (this.consume('(')) return this.functionCall(token.text)
    if (token.text === 'TRUE') return number(1)
    if (token.text === 'FALSE') return number(0)

    const sheetName = this.consume('!') ? token.text : undefined
    const startToken = sheetName ? this.take() : token
    if (startToken.kind !== 'word') throw new FormulaSyntaxError()
    const dimensions = sheetName ? this.getSheet(sheetName) : { rows: this.rows, columns: this.columns }
    if (!dimensions) return error('#REF!')

    const start = coordinates(startToken.text, dimensions.rows, dimensions.columns)
    if (!start) return cellReference.test(startToken.text) ? error('#REF!') : error('#NAME?')
    if (!this.consume(':')) return this.getCell(start[0], start[1], sheetName)
    const endToken = this.take()
    if (endToken.kind !== 'word' || !cellReference.test(endToken.text)) throw new FormulaSyntaxError()
    const end = coordinates(endToken.text, dimensions.rows, dimensions.columns)
    if (!end) return error('#REF!')
    const values: Scalar[] = []
    for (let row = Math.min(start[0], end[0]); row <= Math.max(start[0], end[0]); row++) {
      for (let column = Math.min(start[1], end[1]); column <= Math.max(start[1], end[1]); column++) {
        values.push(this.getCell(row, column, sheetName))
      }
    }
    return { kind: 'range', values, rows: Math.abs(end[0] - start[0]) + 1, columns: Math.abs(end[1] - start[1]) + 1 }
  }

  private functionCall(name: string): Scalar {
    const arguments_: Value[] = []
    if (!this.consume(')')) {
      do {
        arguments_.push(this.comparison())
      } while (this.consume(','))
      this.expect(')')
    }
    if (!['SUM', 'AVERAGE', 'MIN', 'MAX', 'COUNT', 'COUNTA', 'IF', 'ROUND', 'ABS', 'VLOOKUP'].includes(name)) return error('#NAME?')
    if (name === 'VLOOKUP') {
      if (arguments_.length < 3 || arguments_.length > 4) return error('#ERROR!')
      const lookup = arguments_[0]!
      const table = arguments_[1]!
      const index = asNumber(arguments_[2]!)
      const mode = arguments_[3] ? asNumber(arguments_[3]) : number(1)
      if (lookup.kind === 'error') return lookup
      if (table.kind === 'error') return table
      if (index.kind === 'error') return index
      if (mode.kind === 'error') return mode
      if (lookup.kind === 'range' || table.kind !== 'range' || index.kind !== 'number' || mode.kind !== 'number') return error('#VALUE!')
      if (!Number.isInteger(index.value) || index.value < 1 || index.value > table.columns) return error('#REF!')
      const sought = lookup.kind === 'blank' ? 0 : lookup.value
      let matchedRow = -1
      for (let row = 0; row < table.rows; row++) {
        const candidate = table.values[row * table.columns]
        if (!candidate || candidate.kind === 'error' || candidate.kind === 'blank') continue
        const value = candidate.value
        const equal = typeof value === typeof sought && (typeof value === 'string' && typeof sought === 'string'
          ? value.toLowerCase() === sought.toLowerCase() : value === sought)
        if (equal) { matchedRow = row; break }
        if (mode.value !== 0 && ((typeof value === 'number' && typeof sought === 'number' && value <= sought)
          || (typeof value === 'string' && typeof sought === 'string' && value.toLowerCase() <= sought.toLowerCase()))) matchedRow = row
      }
      if (matchedRow < 0) return error('#N/A')
      return table.values[matchedRow * table.columns + index.value - 1] ?? blank
    }
    if (name === 'IF') {
      if (arguments_.length !== 3) return error('#ERROR!')
      const condition = asNumber(arguments_[0]!)
      if (condition.kind === 'error') return condition
      if (condition.kind !== 'number') return error('#VALUE!')
      const selected = arguments_[condition.value !== 0 ? 1 : 2]!
      return selected.kind === 'range' ? error('#VALUE!') : selected
    }
    if (name === 'ROUND' || name === 'ABS') {
      if (arguments_.length !== (name === 'ROUND' ? 2 : 1)) return error('#ERROR!')
      const value = asNumber(arguments_[0]!)
      if (value.kind !== 'number') return value
      if (name === 'ABS') return number(Math.abs(value.value))
      const digits = asNumber(arguments_[1]!)
      if (digits.kind !== 'number') return digits
      if (!Number.isInteger(digits.value) || Math.abs(digits.value) > 12) return error('#NUM!')
      const factor = 10 ** digits.value
      return number(Math.round((value.value + Number.EPSILON) * factor) / factor)
    }
    const numbers: number[] = []
    let nonEmpty = 0
    for (const argument of arguments_) {
      for (const item of argument.kind === 'range' ? argument.values : [argument]) {
        if (item.kind === 'error') return item
        if (item.kind !== 'blank' && !(item.kind === 'text' && item.value === '')) nonEmpty++
        if (item.kind === 'number') numbers.push(item.value)
      }
    }
    switch (name) {
      case 'SUM': return number(numbers.reduce((sum, value) => sum + value, 0))
      case 'AVERAGE': return numbers.length
        ? number(numbers.reduce((sum, value) => sum + value, 0) / numbers.length)
        : error('#DIV/0!')
      case 'MIN': return number(numbers.length ? Math.min(...numbers) : 0)
      case 'MAX': return number(numbers.length ? Math.max(...numbers) : 0)
      case 'COUNT': return number(numbers.length)
      case 'COUNTA': return number(nonEmpty)
      default: return error('#NAME?')
    }
  }
}

/**
 * Values use the sheet's zero-based `row:column` keys. Construct a new evaluator
 * when the cells or dimensions change; each instance caches dependent cells.
 * Formula text is never changed, executed as JavaScript, or written to storage.
 */
export function createSheetFormulaEvaluator(
  cells: Record<string, string>, rows: number, columns: number,
  options: { sheetName?: string; sheets?: Record<string, SheetFormulaSource> } = {},
) {
  const cache = new Map<string, Scalar>()
  const visiting = new Set<string>()
  const currentName = (options.sheetName ?? 'Sheet1').toUpperCase()
  const sources: Record<string, SheetFormulaSource> = { ...Object.fromEntries(Object.entries(options.sheets ?? {}).map(([name, source]) => [name.toUpperCase(), source])), [currentName]: { rows, columns, cells } }

  function getCell(row: number, column: number, sheetName = currentName): Scalar {
    const name = sheetName.toUpperCase()
    const source = sources[name]
    if (!source || row < 0 || row >= source.rows || column < 0 || column >= source.columns) return error('#REF!')
    const key = `${name}:${row}:${column}`
    const cached = cache.get(key)
    if (cached) return cached
    if (visiting.has(key)) return error('#CYCLE!')
    if (visiting.size >= maxReferenceDepth) return error('#ERROR!')

    const raw = source.cells[`${row}:${column}`] ?? ''
    if (raw === '') return blank
    if (!raw.startsWith('=')) {
      const trimmed = raw.trim()
      const value = numericText.test(trimmed) ? number(Number(trimmed)) : { kind: 'text', value: raw } as Scalar
      cache.set(key, value)
      return value
    }

    visiting.add(key)
    let value: Scalar
    try {
      value = new FormulaParser(tokenize(raw.slice(1)), source.rows, source.columns, getCell,
        name => sources[name.toUpperCase()]).parse()
    } catch {
      value = error('#ERROR!')
    } finally {
      visiting.delete(key)
    }
    cache.set(key, value)
    return value
  }

  return {
    evaluateCell(row: number, column: number): string {
      if (row < 0 || row >= rows || column < 0 || column >= columns) return '#REF!'
      const raw = cells[`${row}:${column}`] ?? ''
      if (!raw.startsWith('=')) return raw
      const value = getCell(row, column)
      if (value.kind === 'error') return value.value
      if (value.kind === 'number') return String(Object.is(value.value, -0) ? 0 : value.value)
      return value.kind === 'text' ? value.value : ''
    },
  }
}
