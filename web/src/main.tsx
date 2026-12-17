import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Provider } from 'react-redux'
import { RouterProvider } from 'react-router-dom'

import { queryClient } from '@/app/queryClient'
import { store } from '@/app/store'
import { createAppRouter } from '@/routes/router'

import './index.css'

void createAppRouter().then((router) => {
  const root = document.getElementById('root')
  if (!root) {
    throw new Error('Root element #root not found')
  }
  createRoot(root).render(
    <StrictMode>
      <Provider store={store}>
        <QueryClientProvider client={queryClient}>
          <RouterProvider router={router} />
        </QueryClientProvider>
      </Provider>
    </StrictMode>,
  )
})