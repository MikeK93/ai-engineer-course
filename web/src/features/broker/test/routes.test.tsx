/// <reference types="vitest" />

import { describe, expect, it } from 'vitest'

import { routes } from '@/features/broker/routes'

describe('broker routes', () => {
  it('registers desk child routes for the app shell merge', () => {
    expect(routes).toHaveLength(1)
    const desk = routes[0]
    expect(desk.path).toBe('desk')
    const childPaths = desk.children?.map((child) => child.path) ?? []
    expect(childPaths).toEqual(
      expect.arrayContaining([
        undefined,
        'listings',
        'listings/:listingId',
        'sources',
        'jobs',
        'jobs/:jobId',
        'engagement',
        'guardrails',
      ]),
    )
  })
})