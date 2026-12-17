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

  it('renders the screenshot formula and keeps the sentences around it', () => {
    const formula =
      '\\[ \\text{Monthly Savings} = \\frac{\\text{Total Cost}}{12} = \\frac{1,189,900}{12} \\approx 99,158.33 \\]'
    const doubled =
      '\\\\[ \\\\text{Monthly Savings} = \\\\frac{\\\\text{Total Cost}}{12} = \\\\frac{1,189,900}{12} \\\\approx 99,158.33 \\\\]'
    const around = (math: string) =>
      [
        'The asking price for the property at 1028 Johnson Street, Kingston, is **$1,189,900** (as of August 10, 2026).',
        '',
        'To determine how much you need to save monthly to afford this property in a year, you can divide the total cost by 12 months:',
        '',
        math,
        '',
        'You would need to save approximately **$99,158.33** each month for a year to afford the property.',
      ].join('\n')

    for (const math of [formula, doubled]) {
      const { unmount } = render(
        <StreamTranscript stop="answer" answer={around(math)} />,
      )
      expect(document.body.textContent).not.toContain('\\frac')
      expect(document.body.textContent).toContain(
        'To determine how much you need to save monthly',
      )
      expect(document.body.textContent).toContain(
        'each month for a year to afford the property',
      )
      expect(document.body.textContent).toContain('$1,189,900')
      expect(document.querySelector('.katex')).toBeTruthy()
      unmount()
    }
  })

  it('does not read two bold dollar amounts in one paragraph as inline math', () => {
    const stored =
      'The asking price for a listing in Kingston at 1028 Johnson Street is **$1,189,900** [pdfs__1028_Johnson_Street_Listing_Brochure_1__compressed_2#f3b0]. To afford this property over a year, you would need to stash approximately **$99,158.33** monthly [chunk_id not cited].'
    render(<StreamTranscript stop="answer" answer={stored} />)

    expect(document.querySelector('.katex')).toBeNull()
    expect(document.body.textContent).toContain(
      'To afford this property over a year, you would need to stash approximately',
    )
    expect(screen.getByText('$1,189,900').tagName).toBe('STRONG')
    expect(screen.getByText('$99,158.33').tagName).toBe('STRONG')
    expect(document.body.textContent).not.toContain('chunk_id not cited')
  })

  it('still renders inline dollar math', () => {
    render(<StreamTranscript stop="answer" answer={'Monthly is $x = \\frac{a}{12}$ here.'} />)
    expect(document.querySelector('.katex')).toBeTruthy()
  })

  it('leaves a formula that fails to parse as text', () => {
    render(
      <StreamTranscript
        stop="answer"
        answer={'Before \\[ \\notacommand{ \\] after.'}
      />,
    )
    expect(screen.getByText(/Before/)).toBeTruthy()
    expect(screen.getByText(/after/)).toBeTruthy()
  })
})