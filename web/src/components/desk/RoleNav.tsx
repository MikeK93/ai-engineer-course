import { NavLink, useLocation } from 'react-router-dom'

import { useAppSelector } from '@/app/hooks'
import { ADMIN_TABS } from '@/features/admin/components/AdminNav'
import { normalizeRole } from '@/features/auth/access'
import { useSessionReady } from '@/features/auth/session'

type Tab = {
  to: string
  label: string
  match: (path: string) => boolean
}

const INVESTOR: Tab[] = [
  {
    to: '/search',
    label: 'Search',
    match: (path) =>
      path === '/search' ||
      (path.startsWith('/listings/') && !path.endsWith('/thread')),
  },
  {
    to: '/watchlist',
    label: 'Watchlist',
    match: (path) => path === '/watchlist',
  },
  {
    to: '/sessions',
    label: 'Sessions',
    match: (path) =>
      path === '/sessions' || path.startsWith('/sessions/') || path.endsWith('/thread'),
  },
  {
    to: '/jobs',
    label: 'Jobs',
    match: (path) => path === '/jobs' || path.startsWith('/jobs/'),
  },
]

const BROKER: Tab[] = [
  {
    to: '/desk/listings',
    label: 'Listings',
    match: (path) => path.startsWith('/desk/listings'),
  },
  {
    to: '/desk/sources',
    label: 'Sources',
    match: (path) => path.startsWith('/desk/sources'),
  },
  {
    to: '/desk/jobs',
    label: 'Ingest jobs',
    match: (path) => path.startsWith('/desk/jobs'),
  },
  {
    to: '/desk/engagement',
    label: 'Engagement',
    match: (path) => path.startsWith('/desk/engagement'),
  },
  {
    to: '/desk/guardrails',
    label: 'Guardrails',
    match: (path) => path.startsWith('/desk/guardrails'),
  },
]

export function RoleNav() {
  const ready = useSessionReady()
  const role = useAppSelector((state) => state.auth.role)
  const { pathname } = useLocation()
  const key = normalizeRole(role)

  if (!ready || pathname === '/login') return null

  const tabs =
    key === 'broker'
      ? BROKER
      : key === 'admin'
        ? ADMIN_TABS
        : key === 'investor'
          ? INVESTOR
          : INVESTOR.slice(0, 1)

  return (
    <nav aria-label="Main" className="flex flex-1 flex-wrap gap-x-[22px]">
      {tabs.map((item) => {
        const active = item.match(pathname)
        return (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === '/admin'}
            className={active ? 'nav-tab nav-tab-active' : 'nav-tab'}
            aria-current={active ? 'page' : undefined}
          >
            {item.label}
          </NavLink>
        )
      })}
    </nav>
  )
}
