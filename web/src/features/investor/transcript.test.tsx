import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { StreamTranscript } from '@/components/desk/StreamTranscript'
import { formatMessageClock } from '@/features/investor/messageTime'

describe('investor transcript', () => {
  it('exposes remembered text on a remember tool row', () => {
    render(
      <StreamTranscript
        tools={[
          {
            id: 'call-1',
            name: 'remember',
            status: 'ok',
            at: '12:13:42',
            detail: 'saved focus_property=1028 Johnson Street, Kingston (was Contoso investor)',
          },
        ]}
      />,
    )
    const row = screen.getByRole('button', {
      name: /Remembered focus_property=1028 Johnson Street, Kingston \(was Contoso investor\)/i,
    })
    expect(row.getAttribute('title')).toContain('focus_property=1028 Johnson Street')
  })

  it('shows a waiting mark before the first stream event', () => {
    render(<StreamTranscript waiting />)
    expect(screen.getByRole('status', { name: /waiting for a reply/i })).toBeTruthy()
  })

  it('shows Try again on max_steps without chunk debug in the answer body', () => {
    const onTryAgain = vi.fn()
    const debugAnswer =
      'Partial answer: stopped by max_steps.\nRetrieved chunks:\nremember: saved currency_unit=CAD'
    render(
      <StreamTranscript
        stop="max_steps"
        answer={debugAnswer}
        onTryAgain={onTryAgain}
      />,
    )
    expect(screen.getByText(/Stopped before finishing an answer/i)).toBeTruthy()
    expect(screen.queryByText(/Retrieved chunks/i)).toBeNull()
    expect(screen.queryByText(/remember: saved/i)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Try again/i }))
    expect(onTryAgain).toHaveBeenCalledTimes(1)
  })

  it('shows a clock on the investor message from the message at field', () => {
    const iso = '2026-12-17T10:13:14.000Z'
    const clock = formatMessageClock(iso)
    render(
      <StreamTranscript
        messages={[
          {
            role: 'user',
            content: 'Want to send an offer?',
            at: iso,
          },
        ]}
      />,
    )
    expect(screen.getByText(clock)).toBeTruthy()
  })
})