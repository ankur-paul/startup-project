import { QueryClientProvider } from '@tanstack/react-query'
import * as Tooltip from '@radix-ui/react-tooltip'
import { createBrowserRouter, Navigate, Outlet, RouterProvider, useLocation } from 'react-router'
import { queryClient, useMe } from './lib/queries'
import { ToastProvider } from './components/Toast'
import { AppShell } from './components/AppShell'
import { LoginPage } from './pages/Login'
import { ChatPage } from './pages/Chat'
import { ReviewPage } from './pages/Review'
import { BankPage } from './pages/Bank'
import { QuestionPage } from './pages/Question'
import { PapersPage } from './pages/Papers'
import { PaperBuilderPage } from './pages/PaperBuilder'
import { SettingsPage } from './pages/Settings'

function RequireAuth() {
  const me = useMe()
  const location = useLocation()
  if (me.isPending)
    return (
      <div className="flex h-full items-center justify-center" aria-busy="true">
        <span className="sr-only">Loading</span>
      </div>
    )
  if (me.isError) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />
  return <Outlet />
}

const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppShell />,
        children: [
          { index: true, element: <Navigate to="/chat" replace /> },
          { path: 'chat/:id?', element: <ChatPage /> },
          { path: 'review', element: <ReviewPage /> },
          { path: 'bank', element: <BankPage /> },
          { path: 'bank/questions/:id', element: <QuestionPage /> },
          { path: 'papers', element: <PapersPage /> },
          { path: 'papers/:id', element: <PaperBuilderPage /> },
          { path: 'settings', element: <SettingsPage /> },
          { path: '*', element: <Navigate to="/chat" replace /> },
        ],
      },
    ],
  },
])

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Tooltip.Provider delayDuration={400}>
        <ToastProvider>
          <RouterProvider router={router} />
        </ToastProvider>
      </Tooltip.Provider>
    </QueryClientProvider>
  )
}
