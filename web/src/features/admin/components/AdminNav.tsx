export const ADMIN_TABS = [
  {
    to: '/admin',
    label: 'Dashboard',
    match: (path: string) => path === '/admin',
  },
  {
    to: '/desk/listings',
    label: 'Listings',
    match: (path: string) => path.startsWith('/desk/listings'),
  },
  {
    to: '/desk/sources',
    label: 'Sources',
    match: (path: string) => path.startsWith('/desk/sources'),
  },
  {
    to: '/admin/users',
    label: 'Users',
    match: (path: string) => path.startsWith('/admin/users'),
  },
  {
    to: '/admin/jobs',
    label: 'Jobs',
    match: (path: string) => path.startsWith('/admin/jobs'),
  },
  {
    to: '/admin/guardrails',
    label: 'Guardrails',
    match: (path: string) =>
      path.startsWith('/admin/guardrails') || path.startsWith('/admin/sessions'),
  },
] as const
