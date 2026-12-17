export type SourceRef = {
  id: string
  label: string
}

const BRACKET = /\[[^\]]+\]/g

/** Pull chunk-id citations out of answer text so the prose is not a raw id dump. */
export function splitCitations(text: string): { body: string; sources: SourceRef[] } {
  const sources: SourceRef[] = []
  const seen = new Set<string>()

  const stripped = text.replace(BRACKET, (full) => {
    const raw = full.slice(1, -1).trim()
    const id = raw.replace(/^chunk[_ ]?id\s*:?\s*/i, '').trim()
    // The model sometimes writes a placeholder when it has nothing to cite.
    if (/^chunk[_ ]?id\s+(?:not|no|missing|n\/a)\b/i.test(raw)) return ''
    if (!/[_#@]/.test(id)) return full
    if (!seen.has(id)) {
      seen.add(id)
      sources.push({ id, label: sourceLabel(id) })
    }
    return ''
  })

  const body = stripped
    .replace(/\s*\(\s*source\s*:\s*\)/gi, '')
    .replace(/(^|\s)source\s*:\s*(?=[.,;)]|$)/gi, '$1')
    .replace(/\(\s*\)/g, '')
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/\s+([.,;:])/g, '$1')
    .trim()

  return { body, sources: numberRepeatedChunks(sources) }
}

/** Same document name, different chunk ids. (1), (2), … is citation order, not a page index. */
function numberRepeatedChunks(sources: SourceRef[]): SourceRef[] {
  const counts = new Map<string, number>()
  for (const source of sources) {
    counts.set(source.label, (counts.get(source.label) ?? 0) + 1)
  }
  const seen = new Map<string, number>()
  return sources.map((source) => {
    if ((counts.get(source.label) ?? 0) < 2) return source
    const n = (seen.get(source.label) ?? 0) + 1
    seen.set(source.label, n)
    return { ...source, label: `${source.label} (${n})` }
  })
}

function sourceLabel(id: string): string {
  const doc = id.split('#')[0] ?? id
  return doc
    .replace(/^(pdfs|html|md)__+/i, '')
    .replace(/_+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}
