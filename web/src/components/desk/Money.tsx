import { cn } from '@/lib/utils'

const fullUsd = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
})

export function moneyFull(value: number): string {
  return fullUsd.format(value)
}

export function Money({
  value,
  prominent = false,
  className,
}: {
  value: number | null
  prominent?: boolean
  className?: string
}) {
  if (value == null) return <span className={className}>—</span>
  return (
    <span
      className={cn(prominent ? 'price-xl' : 'tabular-nums', className)}
      title={moneyFull(value)}
    >
      {moneyFull(value)}
    </span>
  )
}
