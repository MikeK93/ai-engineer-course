import { StatusChip } from '@/components/desk/StatusChip'

export function GuardrailNotice({
  message = 'This search was blocked by a guardrail.',
}: {
  message?: string
}) {
  return (
    <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-3">
      <StatusChip tone="error">Blocked</StatusChip>
      <p className="text-sm text-muted-foreground">{message}</p>
    </div>
  )
}
