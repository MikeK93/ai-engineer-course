import { apiJson } from '@/api/client'
import type { LoginResponse } from '@/api/types'

export async function postLogin(
  username: string,
  password: string,
): Promise<LoginResponse> {
  const body = new URLSearchParams({ username, password })
  return apiJson<LoginResponse>('/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  })
}