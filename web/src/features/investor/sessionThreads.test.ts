import { describe, expect, it } from 'vitest'

import { groupSessions, timeGroupForActivity } from '@/features/investor/sessionThreads'

describe('sessionThreads grouping', () => {
  it('buckets by local day and omits empty groups', () => {
    const now = new Date()
    const today = now.toISOString()
    const yesterday = new Date(now.getTime() - 86_400_000).toISOString()
    const groups = groupSessions([
      { session_id: 'a', activity_at: today },
      { session_id: 'b', activity_at: yesterday },
    ])
    expect(groups.map((group) => group.label)).toEqual(['Today', 'Yesterday'])
  })

  it('puts missing activity in Older', () => {
    expect(timeGroupForActivity(undefined)).toBe('older')
  })
})