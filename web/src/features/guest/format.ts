const usd = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
})

const number = new Intl.NumberFormat('en-US')

const missing = '—'

export function formatPrice(value: number | null): string {
  if (value == null) {
    return missing
  }
  return usd.format(value)
}

export function formatNoi(value: number | null): string {
  if (value == null) {
    return missing
  }
  return usd.format(value)
}

export function formatCapRate(value: number | null): string {
  if (value == null) {
    return missing
  }
  return `${(value * 100).toFixed(2)}%`
}

export function formatSize(value: number | null): string {
  if (value == null) {
    return missing
  }
  return `${number.format(value)} sf`
}

export function formatAsOf(value: string | null): string {
  if (value == null) {
    return missing
  }
  return value
}