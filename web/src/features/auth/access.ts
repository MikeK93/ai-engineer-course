import { ApiError } from '@/api/client'

export type DeskRole = 'guest' | 'investor' | 'broker' | 'admin'

export function normalizeRole(role: string | null | undefined): DeskRole {
  const value = (role ?? '').toLowerCase()
  if (value === 'investor' || value === 'broker' || value === 'admin') {
    return value
  }
  return 'guest'
}

export function homeForRole(role: string | null | undefined): string {
  const key = normalizeRole(role)
  if (key === 'broker') return '/desk/listings'
  if (key === 'admin') return '/admin'
  return '/search'
}

const GUEST_LISTING = /^\/listings\/[^/]+$/
const THREAD = /^\/listings\/[^/]+\/thread$/

export function redirectFor(
  role: string | null | undefined,
  path: string,
  search = '',
): string | null {
  const key = normalizeRole(role)
  const home = homeForRole(role)
  if (path === '/' || path === '') return null
  if (path === '/login') return key === 'guest' ? null : home

  const catalog = path === '/search' || GUEST_LISTING.test(path)
  const investor =
    catalog ||
    THREAD.test(path) ||
    path === '/watchlist' ||
    path === '/sessions' ||
    path.startsWith('/sessions/') ||
    path === '/jobs' ||
    path.startsWith('/jobs/')
  const broker = path === '/desk' || path.startsWith('/desk/')
  const admin = path === '/admin' || path.startsWith('/admin/')

  if (key === 'guest') return catalog ? null : '/login'
  if (key === 'investor' && path === '/ask') {
    return `/sessions${search.startsWith('?') ? search : ''}`
  }
  if (key === 'investor') return investor ? null : home
  if (key === 'broker') return broker ? null : home
  if (
    key === 'admin' &&
    (path === '/desk/sources' ||
      path === '/desk/listings' ||
      path.startsWith('/desk/listings/'))
  ) {
    return null
  }
  if (path === '/admin/sessions') return home
  return admin ? null : home
}

function rawError(error: ApiError): string {
  const body = error.body?.error
  return (typeof body === 'string' ? body : error.message).toLowerCase()
}

function technical(text: string): boolean {
  return /\/(api|sessions|jobs|listings|desk|admin|ask|search|users|sources|watchlist)\b/.test(
    text,
  )
}

function sentenceFor(status: number, raw: string): string {
  if (status === 400 && raw.includes('injection')) {
    return 'That question was blocked by a guardrail.'
  }
  if (status === 400 && raw.includes('file or link')) {
    return 'Send either a file or a link.'
  }
  if (status === 400) return 'That request could not be accepted.'
  if (status === 401 && raw.includes('unknown')) {
    return 'Unknown username or password.'
  }
  if (status === 401) return 'Sign in to continue.'
  if (status === 402) return 'This account is over budget.'
  if (status === 403) return 'You do not have access to that.'
  if (status === 404) return 'That was not found.'
  if (status === 409 && raw.includes('published')) {
    return 'This listing is frozen. Unpublish to edit.'
  }
  if (status === 409 && (raw.includes('busy') || raw.includes('session'))) {
    return 'This session is busy. Wait for the current turn to finish.'
  }
  if (status === 409 && raw.includes('taken')) {
    return 'That username is already taken.'
  }
  if (status === 409 && raw.includes('side effect')) {
    return 'This job already started a side effect and cannot be retried.'
  }
  if (status === 409 && raw.includes('not failed')) {
    return 'Only a failed job can be retried.'
  }
  if (status === 409) return 'That conflicts with the current state.'
  if (status === 429 && (raw.includes('submission') || raw.includes('cap'))) {
    return 'The limit of 10 submissions for this UTC day has been reached.'
  }
  if (status === 429) return 'Too many requests. Wait a moment and try again.'
  if (status === 502) return 'The tool failed. You can try again.'
  if (status === 503 && raw.includes('mcp')) {
    return 'The tools service is unavailable right now.'
  }
  if (status === 503) return 'The service is unavailable right now.'
  return 'The request failed.'
}

export function humanizeError(error: unknown): string {
  if (!(error instanceof ApiError)) {
    if (error instanceof Error && error.message && !technical(error.message)) {
      return error.message
    }
    return 'Something went wrong. Try again.'
  }
  const sentence = sentenceFor(error.status, rawError(error))
  return technical(sentence) ? 'The request failed.' : sentence
}
