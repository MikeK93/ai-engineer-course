import { describe, expect, it } from 'vitest'

import { routes } from '@/features/admin/routes'

describe('admin routes', () => {
  it('nests admin pages under /admin and has no session index', () => {
    expect(routes).toHaveLength(1)
    const admin = routes[0]
    expect(admin?.path).toBe('admin')
    expect(admin?.children?.some((route) => route.index)).toBe(true)
    const paths = admin?.children?.map((route) => route.path) ?? []
    expect(paths).toContain('users')
    expect(paths).toContain('users/:userId')
    expect(paths).toContain('users/:userId/sessions/:sessionId')
    expect(paths).toContain('jobs')
    expect(paths).toContain('jobs/:jobId')
    expect(paths).toContain('guardrails')
    expect(paths).toContain('sessions/:sessionId')
    expect(paths).not.toContain('sessions')
    expect(paths).not.toContain('/users')
    expect(paths).not.toContain('/ui/admin/sessions')
  })
})