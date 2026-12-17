import { ApiError } from '@/api/client'
import type { ConfirmBody } from '@/features/investor/types'

function failedAction(body: ConfirmBody | undefined, tool?: string): string {
  const subject =
    tool === 'submit_offer'
      ? 'the offer'
      : tool === 'request_more_details'
        ? 'the request'
        : 'this action'
  if (body?.close) return 'Closing the card'
  if (body?.allow === false) return `Denying ${subject}`
  return `Allowing ${subject}`
}

function serverText(error: ApiError): string {
  const fromBody = error.body?.error
  if (typeof fromBody === 'string' && fromBody.trim()) return fromBody.trim()
  const detail = error.body?.detail
  if (typeof detail === 'string' && detail.trim()) return detail.trim()
  const message = error.message.trim()
  if (!message || /^request failed \(\d+\)$/i.test(message)) return ''
  return message
}

export function confirmErrorMessage(
  error: unknown,
  body?: ConfirmBody,
  tool?: string,
): string {
  const action = failedAction(body, tool)
  if (!(error instanceof ApiError)) {
    const detail = error instanceof Error ? error.message.trim() : ''
    return detail
      ? `${action} did not go through. ${detail}`
      : `${action} did not go through.`
  }
  const text = serverText(error)
  if (!text) return `${action} did not go through (HTTP ${error.status}).`
  return `${action} did not go through (HTTP ${error.status}: ${text}).`
}
