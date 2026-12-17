import { describe, expect, it } from 'vitest'

import { ApiError } from '@/api/client'
import { homeForRole, humanizeError, redirectFor } from '@/features/auth/access'

describe('role landing', () => {
  it('sends each role home and keeps guests on the catalog', () => {
    expect(homeForRole(null)).toBe('/search')
    expect(homeForRole('Investor')).toBe('/search')
    expect(homeForRole('broker')).toBe('/desk/listings')
    expect(homeForRole('Admin')).toBe('/admin')

    expect(redirectFor(null, '/')).toBeNull()
    expect(redirectFor(null, '/search')).toBeNull()
    expect(redirectFor(null, '/listings/lst-1')).toBeNull()
    expect(redirectFor(null, '/listings/lst-1/thread')).toBe('/login')
    expect(redirectFor(null, '/desk/listings')).toBe('/login')
    expect(redirectFor('investor', '/watchlist')).toBeNull()
    expect(redirectFor('investor', '/sessions')).toBeNull()
    expect(redirectFor('investor', '/sessions/abc')).toBeNull()
    expect(redirectFor('investor', '/ask')).toBe('/sessions')
    expect(redirectFor('investor', '/ask', '?q=Tacoma')).toBe('/sessions?q=Tacoma')
    expect(redirectFor(null, '/ask')).toBe('/login')
    expect(redirectFor('investor', '/jobs/job-1')).toBeNull()
    expect(redirectFor('investor', '/desk/sources')).toBe('/search')
    expect(redirectFor('Broker', '/search')).toBe('/desk/listings')
    expect(redirectFor('Admin', '/desk/sources')).toBeNull()
    expect(redirectFor('Admin', '/desk/listings')).toBeNull()
    expect(redirectFor('Admin', '/desk/listings/lst-1')).toBeNull()
    expect(redirectFor('Admin', '/desk/jobs')).toBe('/admin')
    expect(redirectFor('Admin', '/desk/engagement')).toBe('/admin')
    expect(redirectFor('Admin', '/admin/sessions/sess-1')).toBeNull()
    expect(redirectFor('Admin', '/admin/sessions')).toBe('/admin')
    expect(redirectFor('admin', '/login')).toBe('/admin')
  })

  it('turns gateway failures into sentences', () => {
    expect(humanizeError(new ApiError('prompt injection', 400))).toBe(
      'That question was blocked by a guardrail.',
    )
    expect(humanizeError(new ApiError('published', 409))).toContain(
      'Unpublish to edit',
    )
    expect(humanizeError(new ApiError('session busy', 409))).toContain('busy')
    expect(humanizeError(new ApiError('submission cap', 429))).toContain('10')
    expect(humanizeError(new ApiError('daily key budget exceeded', 402))).toContain(
      'budget',
    )
    expect(humanizeError(new ApiError('tool failed', 502))).toContain('try again')
    expect(humanizeError(new ApiError('mcp unavailable', 503))).toContain(
      'unavailable',
    )
    expect(humanizeError(new ApiError('GET /sessions/1', 500))).not.toContain(
      '/sessions',
    )
  })
})
