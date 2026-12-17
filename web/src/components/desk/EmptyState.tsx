export function EmptyState({
  title,
  message,
}: {
  title?: string
  message: string
}) {
  return (
    <div className="rounded-lg border border-dashed border-border bg-card px-4 py-8 text-center">
      {title ? <p className="text-sm font-medium">{title}</p> : null}
      <p className="text-sm text-muted-foreground">{message}</p>
    </div>
  )
}
