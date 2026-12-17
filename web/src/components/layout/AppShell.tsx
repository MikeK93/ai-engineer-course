import { useEffect, useRef, useState } from 'react'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'

import { ApiError } from '@/api/client'
import { clearSession, setSession } from '@/app/authSlice'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { RoleNav } from '@/components/desk/RoleNav'
import { RouteGuard } from '@/components/desk/RouteGuard'
import { Toaster } from '@/components/ui/sonner'
import { homeForRole, redirectFor } from '@/features/auth/access'
import { SessionGateProvider } from '@/features/auth/session'
import { fetchMe, postLogout } from '@/features/auth/sessionApi'

function roleLabel(role: string): string {
  const value = role.toLowerCase()
  return value.charAt(0).toUpperCase() + value.slice(1)
}

export function AppShell() {
  const dispatch = useAppDispatch()
  const navigate = useNavigate()
  const location = useLocation()
  const client = useQueryClient()
  const username = useAppSelector((state) => state.auth.username)
  const role = useAppSelector((state) => state.auth.role)
  const [ready, setReady] = useState(false)
  const recovering = useRef(false)

  useEffect(() => {
    let cancel = false
    fetchMe()
      .then((me) => {
        if (cancel) return
        if (me) dispatch(setSession(me))
        else dispatch(clearSession())
      })
      .catch(() => {
        if (!cancel) dispatch(clearSession())
      })
      .finally(() => {
        if (!cancel) setReady(true)
      })
    return () => {
      cancel = true
    }
  }, [dispatch])

  useEffect(() => {
    async function recover(error: unknown) {
      if (!(error instanceof ApiError)) return
      if (error.status !== 401 && error.status !== 403) return
      if (recovering.current) return
      recovering.current = true
      try {
        const me = await fetchMe()
        if (me) {
          dispatch(setSession(me))
          return
        }
        dispatch(clearSession())
        const next = redirectFor(null, window.location.pathname)
        if (next) navigate(next, { replace: true })
      } catch {
        dispatch(clearSession())
      } finally {
        recovering.current = false
      }
    }

    const queries = client.getQueryCache().subscribe((event) => {
      if (event.type === 'updated' && event.action.type === 'error') {
        void recover(event.query.state.error)
      }
    })
    const mutations = client.getMutationCache().subscribe((event) => {
      if (event.type === 'updated' && event.action.type === 'error') {
        void recover(event.mutation.state.error)
      }
    })
    return () => {
      queries()
      mutations()
    }
  }, [client, dispatch, navigate])

  async function signOut() {
    try {
      await postLogout()
    } catch {
      // The cookie may already be gone. The client session still ends.
    }
    dispatch(clearSession())
    client.clear()
    navigate('/search', { replace: true })
  }

  return (
    <>
      <SessionGateProvider ready={ready}>
        <div className="flex min-h-svh flex-col bg-background text-foreground">
          <header className="relative z-20 border-b border-border bg-card">
            <div className="mx-auto flex min-h-[60px] max-w-[1160px] flex-wrap items-center gap-x-7 px-6">
              <Link
                to={homeForRole(role)}
                className="py-4 text-[18px] font-semibold text-foreground no-underline hover:text-foreground"
              >
                Listing Desk
              </Link>
              <RoleNav />
              <div className="ml-auto flex items-center gap-3 py-2">
                {username ? (
                  <>
                    {role ? <span className="role-pill">{roleLabel(role)}</span> : null}
                    <span className="text-sm">{username}</span>
                    <button
                      type="button"
                      className="inline-flex min-h-11 items-center px-1 text-sm text-primary"
                      onClick={() => {
                        void signOut()
                      }}
                    >
                      Sign out
                    </button>
                  </>
                ) : ready && location.pathname !== '/login' ? (
                  <Link to="/login" className="inline-flex min-h-11 items-center text-sm">
                    Sign in
                  </Link>
                ) : null}
              </div>
            </div>
          </header>
          <main className="relative z-10 mx-auto w-full max-w-[1160px] flex-1 px-6 pt-8 pb-14">
            <RouteGuard>
              <Outlet />
            </RouteGuard>
          </main>
        </div>
      </SessionGateProvider>
      <Toaster closeButton position="top-right" />
    </>
  )
}
