import { cn } from '@/lib/utils'

export function Skeleton({
  className,
  card = false,
}: {
  className?: string
  card?: boolean
}) {
  return (
    <div aria-hidden className={cn('skeleton', card && 'skeleton-card', className)} />
  )
}
