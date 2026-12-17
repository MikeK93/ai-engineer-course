import { Calculator, ChartColumn, Search, Wrench } from 'lucide-react'

import { splitCitations } from '@/components/desk/citations'
import { StatusChip, outcomeTone } from '@/components/desk/StatusChip'
import type { ChipTone } from '@/components/desk/StatusChip'
import { Markdown } from '@/components/desk/markdown'
import { toolLabel } from '@/components/desk/toolLabel'

export type TranscriptMessage = {
  role: string
  content: string
}

export type TranscriptTool = {
  id: string
  name: string
  status?: string
  at?: string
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
  testId,
  review = false,
}: {
  messages?: TranscriptMessage[]
  draft?: string
  tools?: TranscriptTool[]
  answer?: string | null
  stop?: string | null
  unverified?: boolean
  cached?: boolean
  error?: string | null
  testId?: string
  review?: boolean
}) {
  const finished = Boolean(stop || answer)
  return (
    <div className="flex flex-col gap-4">
      {messages.length > 0 ? (
        <ul className="flex flex-col gap-4" data-testid={testId}>
          {messages.map((message, index) => (
            <Bubble
              key={`${message.role}-${index}`}
              role={message.role}
              content={message.content}
              review={review}
            />
          ))}
        </ul>
      ) : testId ? (
        <ul data-testid={testId} />
      ) : null}
      {tools.length > 0 ? (
        <ul className="flex flex-col gap-2" aria-live="polite" aria-label="Tool calls">
          {tools.map((tool) => {
            const badge = toolBadge(tool.status)
            return (
              <li key={tool.id} className="flex items-center gap-2 text-sm">
                <ToolIcon name={tool.name} />
                <span>{toolLabel(tool.name)}</span>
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
      ) : null}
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
      {stop || answer ? (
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
}: {
  role: string
  content: string
  review: boolean
}) {
  const mine = /user|investor|human/i.test(role)
  return (
    <li className={mine ? 'flex flex-col items-end gap-1' : 'flex flex-col items-start gap-1'}>
      <span className="text-xs text-muted-foreground">
        {mine ? (review ? 'Investor' : 'You') : 'Agent'}
      </span>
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
    </li>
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
