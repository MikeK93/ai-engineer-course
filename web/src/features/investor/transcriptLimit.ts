export function isAgentLimitStop(stop: string | null | undefined): boolean {
  if (!stop) return false
  if (stop === 'answer' || stop === 'confirm') return false
  return true
}

/** Code-made partial from the agent loop, not investor-facing prose. */
export function isGeneratedLimitAnswer(answer: string | null | undefined): boolean {
  if (!answer?.trim()) return true
  const text = answer.trim()
  if (!/^Partial answer: stopped by /i.test(text)) return false
  const afterHeader = text.replace(/^Partial answer: stopped by [^.]+\.\s*/i, '')
  if (!afterHeader) return true
  return /^Retrieved chunks:/i.test(afterHeader)
}

export function answerForLimitStop(
  stop: string | null | undefined,
  answer: string | null | undefined,
): string | null {
  if (!isAgentLimitStop(stop)) return answer?.trim() ?? null
  if (isGeneratedLimitAnswer(answer)) return null
  return answer?.trim() ?? null
}

export function rememberTooltipText(detail: string): string {
  return detail.replace(/^saved\s+/i, '').trim()
}