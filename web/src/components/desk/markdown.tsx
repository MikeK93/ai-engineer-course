import katex from 'katex'
import type { ReactNode } from 'react'

import 'katex/dist/katex.min.css'

type Block =
  | { type: 'p'; text: string }
  | { type: 'h'; level: number; text: string }
  | { type: 'ul'; items: string[] }
  | { type: 'ol'; items: string[] }

type MathSpan = { tex: string; display: boolean }

const INLINE =
  /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g

// shortcut: headings, bold, lists, code, links, and KaTeX. Add a library when answers use tables or nested lists.

export function Markdown({ text }: { text: string }) {
  const extracted = extractMath(text)
  const blocks = parseBlocks(extracted.text)
  return (
    <div className="flex flex-col gap-2">
      {blocks.map((block, index) => renderBlock(block, index, extracted.math))}
    </div>
  )
}

function extractMath(text: string): { text: string; math: MathSpan[] } {
  const delim = /\\{1,2}\[|\\{1,2}\(|\$\$|(?<!\$)\$(?!\$)/g
  const math: MathSpan[] = []
  let out = ''
  let i = 0
  while (i < text.length) {
    delim.lastIndex = i
    const open = delim.exec(text)
    if (!open || open.index < i) {
      out += text.slice(i)
      break
    }
    if (open.index > i) out += text.slice(i, open.index)
    const token = open[0]
    const bodyStart = open.index + token.length
    const closer = token.endsWith('[')
      ? `${token.slice(0, -1)}]`
      : token.endsWith('(')
        ? `${token.slice(0, -1)})`
        : token
    const end = findClose(text, bodyStart, closer)
    if (end < 0) {
      out += token
      i = bodyStart
      continue
    }
    const body = text.slice(bodyStart, end)
    if (token === '$' && !isInlineMath(body)) {
      out += token
      i = bodyStart
      continue
    }
    const display = token.endsWith('[') || token === '$$'
    const marker = `@@MATH${math.length}@@`
    math.push({ tex: normalizeTex(body), display })
    out += display ? `\n\n${marker}\n\n` : marker
    i = end + closer.length
  }
  return { text: out, math }
}

function findClose(text: string, start: number, closer: string): number {
  if (closer !== '$') return text.indexOf(closer, start)
  for (let i = start; i < text.length; i += 1) {
    if (text[i] !== '$') continue
    if (text[i + 1] === '$') {
      i += 1
      continue
    }
    return i
  }
  return -1
}

function isInlineMath(body: string): boolean {
  if (!body || body.startsWith(' ') || body.endsWith(' ') || body.includes('\n')) {
    return false
  }
  if (/^[\d,]+(?:\.\d+)?$/.test(body) || body.includes('**')) return false
  // Two prices in one sentence ("$5 ... $6") are prose, not a formula.
  return !/[A-Za-z]{2,}(?: [A-Za-z]{2,}){2,}/.test(body.replace(/\\text\{[^}]*\}/g, ''))
}

function normalizeTex(tex: string): string {
  let out = tex.trim()
  let prev = ''
  while (out !== prev) {
    prev = out
    out = out.replace(/\\\\(?=[A-Za-z])/g, '\\')
  }
  return out
}

function Formula({ tex, display }: { tex: string; display: boolean }) {
  try {
    const html = katex.renderToString(tex, {
      displayMode: display,
      throwOnError: true,
      output: 'html',
      strict: 'ignore',
    })
    return (
      <span
        className={display ? 'my-1 block overflow-x-auto' : undefined}
        dangerouslySetInnerHTML={{ __html: html }}
      />
    )
  } catch {
    return <span className="whitespace-pre-wrap">{tex}</span>
  }
}

function parseBlocks(text: string): Block[] {
  const blocks: Block[] = []
  let para: string[] = []
  const flush = () => {
    if (para.length === 0) return
    blocks.push({ type: 'p', text: para.join(' ') })
    para = []
  }
  for (const line of text.replace(/\r\n/g, '\n').split('\n')) {
    const heading = /^(#{1,3})\s+(.*)$/.exec(line)
    const bullet = /^[-*]\s+(.*)$/.exec(line)
    const numbered = /^\d+[.)]\s+(.*)$/.exec(line)
    if (heading) {
      flush()
      blocks.push({ type: 'h', level: heading[1].length, text: heading[2] })
    } else if (bullet) {
      flush()
      const last = blocks[blocks.length - 1]
      if (last?.type === 'ul') last.items.push(bullet[1])
      else blocks.push({ type: 'ul', items: [bullet[1]] })
    } else if (numbered) {
      flush()
      const last = blocks[blocks.length - 1]
      if (last?.type === 'ol') last.items.push(numbered[1])
      else blocks.push({ type: 'ol', items: [numbered[1]] })
    } else if (line.trim() === '') {
      flush()
    } else {
      para.push(line.trim())
    }
  }
  flush()
  return blocks
}

function renderBlock(block: Block, index: number, math: MathSpan[]) {
  if (block.type === 'h') {
    const Tag = (`h${block.level}` as 'h1' | 'h2' | 'h3')
    const size =
      block.level === 1 ? 'text-lg' : block.level === 2 ? 'text-base' : 'text-sm'
    return (
      <Tag key={index} className={`${size} font-semibold`}>
        {renderPieces(block.text, `h${index}`, math)}
      </Tag>
    )
  }
  if (block.type === 'ul' || block.type === 'ol') {
    const Tag = block.type
    return (
      <Tag
        key={index}
        className={`${block.type === 'ol' ? 'list-decimal' : 'list-disc'} space-y-0.5 pl-5`}
      >
        {block.items.map((item, itemIndex) => (
          <li key={itemIndex}>{renderPieces(item, `${index}-${itemIndex}`, math)}</li>
        ))}
      </Tag>
    )
  }
  const only = /^@@MATH(\d+)@@$/.exec(block.text.trim())
  if (only) {
    const item = math[Number(only[1])]
    if (item) return <Formula key={index} tex={item.tex} display={item.display} />
  }
  return (
    <p key={index} className="m-0">
      {renderPieces(block.text, `p${index}`, math)}
    </p>
  )
}

function renderPieces(text: string, keyPrefix: string, math: MathSpan[]): ReactNode[] {
  const parts = text.split(/(@@MATH\d+@@)/g)
  const nodes: ReactNode[] = []
  parts.forEach((part, index) => {
    const marker = /^@@MATH(\d+)@@$/.exec(part)
    if (marker) {
      const item = math[Number(marker[1])]
      if (item) {
        nodes.push(
          <Formula key={`${keyPrefix}-m${index}`} tex={item.tex} display={item.display} />,
        )
      }
      return
    }
    if (part) nodes.push(...inline(part, `${keyPrefix}-${index}`))
  })
  return nodes
}

function inline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = []
  let last = 0
  let count = 0
  for (const match of text.matchAll(INLINE)) {
    const index = match.index ?? 0
    if (index > last) nodes.push(text.slice(last, index))
    if (match[1] != null) {
      nodes.push(<strong key={`${keyPrefix}-b${count}`}>{match[1]}</strong>)
    } else if (match[2] != null) {
      nodes.push(
        <code key={`${keyPrefix}-c${count}`} className="rounded bg-muted px-1 text-[0.9em]">
          {match[2]}
        </code>,
      )
    } else if (match[3] != null && match[4] != null) {
      nodes.push(
        <a key={`${keyPrefix}-a${count}`} href={match[4]}>
          {match[3]}
        </a>,
      )
    }
    last = index + match[0].length
    count += 1
  }
  if (last < text.length) nodes.push(text.slice(last))
  return nodes
}
