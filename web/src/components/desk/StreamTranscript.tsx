import { Calculator, ChartColumn, Search, Wrench } from 'lucide-react'

import { splitCitations } from '@/components/desk/citations'
import { StatusChip, outcomeTone } from '@/components/desk/StatusChip'
import type { ChipTone } from '@/components/desk/StatusChip'
import { Markdown } from '@/components/desk/markdown'
import { toolLabel } from '@/components/desk/toolLabel'
import { Button } from '@/components/ui/button'
import { formatMessageClock } from '@/features/investor/messageTime'
import {
  answerForLimitStop,
  isAgentLimitStop,
  isGeneratedLimitAnswer,
  rememberTooltipText,
} from '@/features/investor/transcriptLimit'

export type TranscriptMessage = {
  role: string
  content: string
  at?: string
}

export type TranscriptTool = {
  id: string
  name: string
  status?: string
  at?: string
  detail?: string
}

export function StreamTranscript({
  messages = [],
  draft = '',
  tools = [],
  answer,
  stop,
  unverified = false,
  cached = false,
  error,
  waiting = false,
  testId,
  review = false,
  toolsByAssistantTurn,
  onTryAgain,
}: {
  messages?: TranscriptMessage[]
  draft?: string
  tools?: TranscriptTool[]
  toolsByAssistantTurn?: TranscriptTool[][]
  answer?: string | null
  stop?: string | null
  unverified?: boolean
  cached?: boolean
  error?: string | null
  waiting?: boolean
  testId?: string
  review?: boolean
  onTryAgain?: () => void
}) {
  const finished = Boolean(stop || answer)
  const limitStop = isAgentLimitStop(stop)
  const terminalAnswer = answerForLimitStop(stop, answer)
  let assistantTurn = 0
  return (
    <div className="flex flex-col gap-4">
      {messages.length > 0 ? (
        <ul className="flex flex-col gap-4" data-testid={testId}>
          {messages.map((message, index) => {
            const mine = /user|investor|human/i.test(message.role)
            const turnTools =
              !mine && toolsByAssistantTurn
                ? (toolsByAssistantTurn[assistantTurn++] ?? [])
                : []
            const assistantText =
              !mine && isGeneratedLimitAnswer(message.content) ? null : message.content
            return (
              <li key={`${message.role}-${index}`} className="flex flex-col gap-2">
                {!mine && turnTools.length > 0 ? (
                  <ToolCallList tools={turnTools} live={false} />
                ) : null}
                {mine || assistantText !== null ? (
                  <Bubble
                    role={message.role}
                    content={mine ? message.content : assistantText ?? ''}
                    review={review}
                    at={mine ? message.at : undefined}
                  />
                ) : (
                  <StoppedBeforeAnswer onTryAgain={onTryAgain} />
                )}
              </li>
            )
          })}
        </ul>
      ) : testId ? (
        <ul data-testid={testId} />
      ) : null}
      {waiting && !draft ? <WaitingForReply /> : null}
      {tools.length > 0 ? <ToolCallList tools={tools} live /> : null}
      {draft && !finished ? (
        <div className="flex flex-col items-start gap-1">
          <span className="text-xs text-muted-foreground">Agent</span>
          <div className="max-w-[78%] rounded-xl border border-border bg-card px-4 py-3 text-[15px] leading-normal">
            <p className="text-xs font-medium uppercase text-muted-foreground">
              Draft
            </p>
            <div className="mt-1">
              <CitedText text={draft} />
            </div>
          </div>
        </div>
      ) : null}
      {limitStop ? (
        <StoppedBeforeAnswer
          answer={terminalAnswer}
          onTryAgain={onTryAgain}
        />
      ) : stop || answer ? (
        <div className="rounded-[10px] border border-border bg-card p-5 text-[15px] leading-normal">
          <div className="flex flex-wrap items-center gap-2">
            {stop ? (
              <p className="text-muted-foreground">
                {stop.charAt(0).toUpperCase() + stop.slice(1)}
              </p>
            ) : null}
            {unverified ? <StatusChip tone="waiting">Unverified</StatusChip> : null}
            {cached ? <StatusChip tone="slate">Cached</StatusChip> : null}
          </div>
          {answer ? (
            <div className="mt-2">
              <CitedText text={answer} />
            </div>
          ) : null}
        </div>
      ) : null}
      {error ? (
        <p className="text-sm text-foreground" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  )
}

function WaitingForReply() {
  return (
    <div className="flex flex-col items-start gap-1" role="status" aria-label="Waiting for a reply">
      <span className="text-xs text-muted-foreground">Agent</span>
      <div className="rounded-xl border border-border bg-card px-4 py-3">
        <span className="chat-wait" aria-hidden>
          <span />
          <span />
          <span />
        </span>
      </div>
    </div>
  )
}

function StoppedBeforeAnswer({
  answer,
  onTryAgain,
}: {
  answer?: string | null
  onTryAgain?: () => void
}) {
  return (
    <div className="rounded-[10px] border border-border bg-card p-5 text-[15px] leading-normal">
      <p className="text-muted-foreground">Stopped before finishing an answer.</p>
      {answer ? (
        <div className="mt-2">
          <CitedText text={answer} />
        </div>
      ) : null}
      {onTryAgain ? (
        <Button type="button" variant="outline" className="mt-3" onClick={onTryAgain}>
          Try again
        </Button>
      ) : null}
    </div>
  )
}

function ToolCallList({ tools, live }: { tools: TranscriptTool[]; live: boolean }) {
  return (
    <ul
      className="flex flex-col gap-2"
      aria-live={live ? 'polite' : undefined}
      aria-label="Tool calls"
    >
      {tools.map((tool) => {
        const badge = toolBadge(tool.status)
        return (
          <li key={tool.id} className="flex items-center gap-2 text-sm">
            <ToolIcon name={tool.name} />
            <ToolName tool={tool} />
            <StatusChip tone={badge.tone}>{badge.label}</StatusChip>
            {tool.at ? (
              <time className="text-xs text-muted-foreground" dateTime={tool.at}>
                {tool.at}
              </time>
            ) : null}
          </li>
        )
      })}
    </ul>
  )
}

function ToolName({ tool }: { tool: TranscriptTool }) {
  const label = toolLabel(tool.name)
  if (tool.name !== 'remember' || !tool.detail) {
    return <span>{label}</span>
  }
  const remembered = rememberTooltipText(tool.detail)
  return (
    <button
      type="button"
      className="cursor-help border-0 bg-transparent p-0 text-left text-sm underline decoration-dotted decoration-muted-foreground/60 underline-offset-2"
      title={remembered}
      aria-label={`Remembered ${remembered}`}
    >
      {label}
    </button>
  )
}

function toolBadge(status?: string): { label: string; tone: ChipTone } {
  if (!status) return { label: 'Running', tone: 'waiting' }
  if (status === 'ok') return { label: 'Done', tone: 'ok' }
  return { label: status, tone: outcomeTone(status) }
}

function ToolIcon({ name }: { name: string }) {
  const className = 'size-4 shrink-0 text-muted-foreground'
  if (name === 'search_corpus') return <Search className={className} aria-hidden />
  if (name === 'calculate') return <Calculator className={className} aria-hidden />
  if (name === 'property_metrics') return <ChartColumn className={className} aria-hidden />
  return <Wrench className={className} aria-hidden />
}

function Bubble({
  role,
  content,
  review,
  at,
}: {
  role: string
  content: string
  review: boolean
  at?: string
}) {
  const mine = /user|investor|human/i.test(role)
  const clock = at ? formatMessageClock(at) : ''
  return (
    <div className={mine ? 'flex flex-col items-end gap-1' : 'flex flex-col items-start gap-1'}>
      <div className="flex items-center gap-2">
        <span className="text-xs text-muted-foreground">
          {mine ? (review ? 'Investor' : 'You') : 'Agent'}
        </span>
        {mine && clock ? (
          <time className="text-xs text-muted-foreground" dateTime={at}>
            {clock}
          </time>
        ) : null}
      </div>
      <div
        className={
          mine
            ? review
              ? 'max-w-[78%] rounded-xl bg-[#E1EFED] px-4 py-3 text-[15px] leading-normal text-foreground'
              : 'max-w-[78%] rounded-xl bg-primary px-4 py-3 text-[15px] leading-normal text-white'
            : 'max-w-[78%] rounded-xl border border-border bg-card px-4 py-3 text-[15px] leading-normal'
        }
      >
        {mine ? (
          <p className="m-0 whitespace-pre-wrap">{content}</p>
        ) : (
          <CitedText text={content} />
        )}
      </div>
    </div>
  )
}

function CitedText({ text }: { text: string }) {
  const { body, sources } = splitCitations(text)
  return (
    <>
      {body ? <Markdown text={body} /> : null}
      {sources.length > 0 ? (
        <div className="mt-2">
          <p className="text-xs text-muted-foreground">Sources</p>
          <ul className="mt-0.5 list-disc space-y-0.5 pl-4 text-xs text-muted-foreground">
            {sources.map((source) => (
              <li key={source.id} title={source.id}>
                {source.label}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </>
  )
}