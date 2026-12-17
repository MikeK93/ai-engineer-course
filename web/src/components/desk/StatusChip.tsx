import { cn } from '@/lib/utils'

const TONE = {
  waiting: 'chip chip-waiting',
  ok: 'chip chip-ok',
  error: 'chip chip-error',
  slate: 'chip chip-slate',
} as const

export type ChipTone = keyof typeof TONE

export function StatusChip({
  tone,
  children,
  className,
}: {
  tone: ChipTone
  children: string
  className?: string
}) {
  return <span className={cn(TONE[tone], className)}>{children}</span>
}

export function outcomeTone(outcome: string): ChipTone {
  const value = outcome.toLowerCase()
  if (value === 'rejected' || value === 'blocked' || value === 'error') {
    return 'error'
  }
  if (value === 'allowed' || value === 'published' || value === 'done') {
    return 'ok'
  }
  if (
    value === 'waiting' ||
    value === 'frozen' ||
    value === 'needs_confirm' ||
    value === 'needs_ocr'
  ) {
    return 'waiting'
  }
  return 'slate'
}
