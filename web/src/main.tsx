import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClientProvider } from '@tanstack/react-query'
import { RouterProvider } from '@tanstack/react-router'
import { Toaster } from 'sonner'
import './index.css'
import { applyAccent, readAccent } from './lib/accent'
import { queryClient } from './lib/queryClient'
import { router } from './router'

applyAccent(readAccent())

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
      <Toaster
        position='top-center'
        toastOptions={{ style: { borderRadius: 20, fontFamily: 'var(--font-sans)' } }}
      />
    </QueryClientProvider>
  </StrictMode>
)
