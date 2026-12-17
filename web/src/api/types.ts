/** JSON body on successful POST /login (no `next` redirect). */
export type LoginResponse = {
  username: string
  role: string
}

/**
 * The gateway sets an HttpOnly account cookie on success; the SPA cannot read it.
 * Use credentialed requests and treat this body as the signed-in identity for UI state.
 */

export type ApiErrorBody = {
  error?: string
  detail?: string | { msg?: string }[]
}