import { StatusChip } from '@/components/desk/StatusChip'

export function ErrorState({ message }: { message: string }) {
  return (
    <div
      role="alert"
      className="flex items-start gap-2 rounded-lg border border-border bg-card px-4 py-3"
    >
      <StatusChip tone="error">Error</StatusChip>
      <p className="text-sm text-foreground">{message}</p>
    </div>
  )
}
