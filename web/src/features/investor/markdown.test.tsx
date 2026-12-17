import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { StreamTranscript } from '@/components/desk/StreamTranscript'

const ANSWER = [
  'Here are the details for **1028 Johnson Street, Kingston**:',
  '',
  '### Property Highlights:',
  '',
  '- **Asking Price**: $1,189,900',
  '- **Zoning**: UR7',
].join('\n')

describe('answer markdown', () => {
  it('renders headings, bold, and lists in the answer and on a thread message', () => {
    render(
      <StreamTranscript
        stop="answer"
        answer={ANSWER}
        messages={[{ role: 'assistant', content: ANSWER }]}
        tools={[{ id: 'call-1', name: 'search_corpus', status: 'ok', at: '10:30:04' }]}
      />,
    )

    expect(screen.getAllByRole('heading', { name: 'Property Highlights:' })).toHaveLength(2)
    expect(screen.getAllByText('Asking Price').every((node) => node.tagName === 'STRONG')).toBe(
      true,
    )
    expect(screen.getByText('10:30:04')).toBeTruthy()
  })
})