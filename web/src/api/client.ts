import type { ApiErrorBody } from '@/api/types'

const API_BASE = '/api'

export class ApiError extends Error {
  readonly status: number
  readonly body: ApiErrorBody | undefined

  constructor(message: string, status: number, body?: ApiErrorBody) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.body = body
  }
}

export function apiUrl(path: string): string {
  if (path.startsWith('http://') || path.startsWith('https://')) {
    return path
  }
  return `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`
}

export async function apiFetch(
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  const headers = new Headers(init.headers)
  if (init.body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  return fetch(apiUrl(path), {
    credentials: 'include',
    ...init,
    headers,
  })
}

export async function readJson<T>(response: Response): Promise<T> {
  const text = await response.text()
  if (!text) {
    return undefined as T
  }
  return JSON.parse(text) as T
}

export async function parseApiError(response: Response): Promise<ApiError> {
  let body: ApiErrorBody | undefined
  try {
    body = await readJson<ApiErrorBody>(response)
  } catch {
    body = undefined
  }
  const detail =
    typeof body?.error === 'string'
      ? body.error
      : typeof body?.detail === 'string'
        ? body.detail
        : `Request failed (${response.status})`
  return new ApiError(detail, response.status, body)
}

export async function apiJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await apiFetch(path, init)
  if (!response.ok) {
    throw await parseApiError(response)
  }
  return readJson<T>(response)
}