import { apiFetch, parseApiError, readJson } from '@/api/client'

export type Me = {
  username: string
  role: string
}

export async function fetchMe(): Promise<Me | null> {
  const response = await apiFetch('/me')
  if (response.status === 401) return null
  if (!response.ok) throw await parseApiError(response)
  return readJson<Me>(response)
}

export async function postLogout(): Promise<void> {
  const response = await apiFetch('/logout', { method: 'POST' })
  if (response.status === 204 || response.ok) return
  throw await parseApiError(response)
}
