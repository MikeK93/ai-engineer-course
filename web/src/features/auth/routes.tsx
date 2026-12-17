import type { RouteObject } from 'react-router-dom'

import { SignInPage } from './SignInPage'

export const routes: RouteObject[] = [
  { path: 'login', element: <SignInPage /> },
]