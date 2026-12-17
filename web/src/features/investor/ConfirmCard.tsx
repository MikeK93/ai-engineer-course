import { useMutation } from '@tanstack/react-query'

import { StatusChip } from '@/components/desk/StatusChip'
import { Button } from '@/components/ui/button'
import { toolLabel } from '@/components/desk/toolLabel'
import { confirmSession } from '@/features/investor/api'
import { confirmErrorMessage } from '@/features/investor/confirmError'
import type { ConfirmBody } from '@/features/investor/types'

type ConfirmCardProps = {
  sessionId: string
  tool?: string
  arguments?: Record<string, unknown>
  onCleared: () => void
  onInvalidateSessions: () => void
}

export function ConfirmCard({
  sessionId,
  tool,
  arguments: toolArgs,
  onCleared,
  onInvalidateSessions,
}: ConfirmCardProps) {
  const decision = useMutation({
    mutationFn: (body: ConfirmBody) => confirmSession(sessionId, body),
    onSuccess: () => {
      onInvalidateSessions()
      onCleared()
    },
  })

  const entries = Object.entries(toolArgs ?? {})

  return (
    <div className="confirm-card flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-[15px] font-semibold">Confirmation required</h2>
        <span className="chip chip-waiting">Waiting on you</span>
      </div>
      <p className="m-0 text-[15px] leading-normal">
        Allow or deny this action. Nothing is sent until you confirm.
      </p>
      {tool ? (
        <div className="mt-3 text-sm">
          <p className="font-medium">{toolLabel(tool)}</p>
          {entries.length > 0 ? (
            <dl className="mt-2 grid gap-1">
              {entries.map(([key, value]) => (
                <div key={key} className="flex gap-2">
                  <dt className="text-muted-foreground">{key}</dt>
                  <dd>
                    {typeof value === 'string' ? value : JSON.stringify(value)}
                  </dd>
                </div>
              ))}
            </dl>
          ) : null}
        </div>
      ) : null}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          type="button"
          disabled={decision.isPending}
          onClick={() => decision.mutate({ allow: true })}
        >
          Allow
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={decision.isPending}
          onClick={() => decision.mutate({ allow: false })}
        >
          Deny
        </Button>
        <Button
          type="button"
          variant="ghost"
          disabled={decision.isPending}
          onClick={() => decision.mutate({ close: true })}
        >
          Close card
        </Button>
      </div>
      {decision.isError ? (
        <p
          className="mt-2 flex items-start gap-2 text-sm text-destructive"
          role="alert"
        >
          <StatusChip tone="error">Error</StatusChip>
          {confirmErrorMessage(decision.error, decision.variables, tool)}
        </p>
      ) : null}
    </div>
  )
}
