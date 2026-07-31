import type { DecimalString, IsoDateTimeString } from '../types/trade'

const BUSINESS_TIMEZONE = 'Asia/Shanghai'
const DECIMAL_PATTERN = /^([+-]?)(\d+)(?:\.(\d*))?$/

function decimalParts(value: DecimalString, fractionDigits = 2) {
  const match = value.trim().match(DECIMAL_PATTERN)
  if (!match) return null
  const sign = match[1] === '-' ? '-' : match[1] === '+' ? '+' : ''
  const integer = (match[2] || '0').replace(/^0+(?=\d)/, '')
  const fraction = (match[3] || '').padEnd(fractionDigits, '0').slice(0, fractionDigits)
  return { sign, integer, fraction }
}

export function decimalDirection(value: DecimalString): -1 | 0 | 1 {
  const parts = decimalParts(value, 8)
  if (!parts) return 0
  const zero = /^0+$/.test(`${parts.integer}${parts.fraction}`)
  if (zero) return 0
  return parts.sign === '-' ? -1 : 1
}

export function formatMoney(value: DecimalString): string {
  const parts = decimalParts(value)
  if (!parts) return '—'
  const grouped = parts.integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${parts.sign === '-' ? '-' : ''}¥${grouped}.${parts.fraction}`
}

export function formatDiff(value: DecimalString): { text: string; tone: 'buy' | 'sell' | 'flat' } {
  const direction = decimalDirection(value)
  const absolute = value.replace(/^[+-]/, '')
  if (direction > 0) return { text: `净买入 +${formatMoney(absolute)}`, tone: 'buy' }
  if (direction < 0) return { text: `净卖出 -${formatMoney(absolute)}`, tone: 'sell' }
  return { text: `买卖平衡 ${formatMoney('0')}`, tone: 'flat' }
}

export function formatRatioPercent(value: DecimalString): string {
  const parts = decimalParts(value, 8)
  if (!parts) return '—'
  const digits = `${parts.integer}${parts.fraction}`.replace(/^0+/, '') || '0'
  const decimalPosition = parts.integer.length + 2
  const source = `${parts.integer}${parts.fraction}`.padEnd(decimalPosition, '0')
  const integer = (source.slice(0, decimalPosition).replace(/^0+/, '') || '0')
  const fraction = source.slice(decimalPosition).replace(/0+$/, '').slice(0, 2)
  return `${parts.sign}${integer}${fraction ? `.${fraction}` : ''}%`
}

export function formatPercent(value: DecimalString | null): string {
  if (value === null) return '—'
  const parts = decimalParts(value, 2)
  if (!parts) return '—'
  const grouped = parts.integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${parts.sign}${grouped}.${parts.fraction}%`
}

const dateTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  timeZone: BUSINESS_TIMEZONE,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})

function dateParts(value: Date): Record<string, string> {
  return Object.fromEntries(
    dateTimeFormatter
      .formatToParts(value)
      .filter((part) => part.type !== 'literal')
      .map((part) => [part.type, part.value]),
  )
}

export function formatBusinessDateTime(value: IsoDateTimeString | Date | null): string {
  if (!value) return '—'
  const date = value instanceof Date ? value : new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  const parts = dateParts(date)
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`
}

export function businessDateToday(): string {
  return formatBusinessDateTime(new Date()).slice(0, 10)
}

export function toShanghaiIso(value?: string): string | undefined {
  if (!value) return undefined
  if (/[zZ]|[+-]\d{2}:\d{2}$/.test(value)) return value
  return `${value}+08:00`
}

export function progressNumber(value: DecimalString): number {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? Math.min(100, Math.max(0, parsed)) : 0
}

export function eventDetailText(detail: Record<string, unknown>): string {
  const preferred = ['reason', 'message', 'actual_progress', 'requested_progress']
  const entries = preferred
    .filter((key) => detail[key] !== undefined)
    .map((key) => `${detailKeyLabel(key)}：${String(detail[key])}`)
  if (entries.length) return entries.join('；')
  return Object.entries(detail)
    .map(([key, value]) => `${detailKeyLabel(key)}：${String(value)}`)
    .join('；') || '—'
}

function detailKeyLabel(key: string): string {
  return {
    reason: '备注',
    message: '说明',
    actual_progress: '实际进度',
    requested_progress: '目标进度',
    previous_error_message: '原错误信息',
    signal_id: '信号ID',
    account_id: '账户ID',
    rebuild_from_id: '前序指令',
    replaced_by_id: '后续指令',
    request_id: '请求ID',
    attempt_id: '尝试ID',
    basket_id: '篮子ID',
    snapshot_id: '快照ID',
    canceled_count: '已撤数量',
    pending_cancel_count: '待撤数量',
  }[key] || key
}
