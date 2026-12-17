import { describe, expect, it } from 'vitest'

import { splitCitations } from '@/components/desk/citations'

const ASKING =
  'The asking price for a listing at 1028 Johnson Street in Kingston is $1,189,900, as of August 10, 2026 (source: [chunk id pdfs__1028_Johnson_Street_Listing_Brochure_1__compressed_2#f3b0711f1fe5ac88fec497ec0d07f02f83d540eab164555531e3de8290e1b46]).'

describe('splitCitations', () => {
  it('lifts a source parenthetical into a readable source and leaves the sentence', () => {
    const { body, sources } = splitCitations(ASKING)
    expect(body).toBe(
      'The asking price for a listing at 1028 Johnson Street in Kingston is $1,189,900, as of August 10, 2026.',
    )
    expect(sources).toEqual([
      {
        id: 'pdfs__1028_Johnson_Street_Listing_Brochure_1__compressed_2#f3b0711f1fe5ac88fec497ec0d07f02f83d540eab164555531e3de8290e1b46',
        label: '1028 Johnson Street Listing Brochure 1 compressed 2',
      },
    ])
  })

  it('numbers chunks that share a document name', () => {
    const { sources } = splitCitations(
      'See [pdfs__1028_Johnson_Street#aaa] and [pdfs__1028_Johnson_Street#bbb].',
    )
    expect(sources.map((source) => source.label)).toEqual([
      '1028 Johnson Street (1)',
      '1028 Johnson Street (2)',
    ])
  })

  it('strips a chunk id prefix that includes a colon', () => {
    const { sources } = splitCitations(
      'Price is $1 [chunk id: pdfs__1028_Johnson_Street#abc].',
    )
    expect(sources[0]?.label).toBe('1028 Johnson Street')
  })

  it('drops a "chunk_id not cited" placeholder from the body', () => {
    const { body, sources } = splitCitations('Save about $99,158.33 monthly [chunk_id not cited].')
    expect(body).toBe('Save about $99,158.33 monthly.')
    expect(sources).toEqual([])
  })

  it('keeps a bracket that is not a chunk id', () => {
    expect(splitCitations('See [note] in the memo.').body).toBe('See [note] in the memo.')
  })
})