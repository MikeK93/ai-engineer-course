import type { ReactNode } from 'react'

type Block =
  | { type: 'p'; text: string }
  | { type: 'h'; level: number; text: string }
  | { type: 'ul'; items: string[] }
  | { type: 'ol'; items: string[] }

const INLINE =
  /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g

// shortcut: headings, bold, lists, code, and links only; add a library when answers use tables or nested lists.

export function Markdown({ text }: { text: string }) {
  const blocks = parseBlocks(text)
  return (
    <div className="flex flex-col gap-2">
      {blocks.map((block, index) => renderBlock(block, index))}
    </div>
  )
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

function renderBlock(block: Block, index: number) {
  if (block.type === 'h') {
    const Tag = (`h${block.level}` as 'h1' | 'h2' | 'h3')
    const size =
      block.level === 1 ? 'text-lg' : block.level === 2 ? 'text-base' : 'text-sm'
    return (
      <Tag key={index} className={`${size} font-semibold`}>
        {inline(block.text, `h${index}`)}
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
          <li key={itemIndex}>{inline(item, `${index}-${itemIndex}`)}</li>
        ))}
      </Tag>
    )
  }
  return (
    <p key={index} className="m-0">
      {inline(block.text, `p${index}`)}
    </p>
  )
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
