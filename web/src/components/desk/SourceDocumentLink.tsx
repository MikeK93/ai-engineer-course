import type { ReactNode } from 'react'

import { sourceDocumentUrl } from '@/features/broker/sourceDocument'

export function sourceDocumentLabel(
  sourceId: string,
  locator?: string | null,
): string {
  const name = locator?.trim()
  return name || sourceId
}

export function SourceDocumentLink({
  sourceId,
  locator,
  className,
  children,
}: {
  sourceId: string
  locator?: string | null
  className?: string
  children?: ReactNode
}) {
  const label = children ?? sourceDocumentLabel(sourceId, locator)
  return (
    <a
      href={sourceDocumentUrl(sourceId)}
      target="_blank"
      rel="noreferrer"
      className={className ?? 'break-all text-foreground underline'}
    >
      {label}
    </a>
  )
}