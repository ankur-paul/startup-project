import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { BookOpen, CheckCheck, FileText, LogOut, MessageSquare, Monitor, Moon, Settings, Sun, WifiOff } from 'lucide-react'
import { api, onSessionExpired } from '@/lib/api'
import { useMe, useReviewCount } from '@/lib/queries'
import { useTheme } from '@/lib/theme'
import { cn } from '@/lib/utils'
import { Menu, MenuItem, MenuLabel, MenuSeparator } from './ui/menu'

const NAV = [
  { to: '/chat', label: 'Chat', Icon: MessageSquare },
  { to: '/review', label: 'Review', Icon: CheckCheck },
  { to: '/bank', label: 'Bank', Icon: BookOpen },
  { to: '/papers', label: 'Papers', Icon: FileText },
]

export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2 font-semibold tracking-tight', className)}>
      <svg viewBox="0 0 32 32" className="size-6" aria-hidden>
        <rect width="32" height="32" rx="8" className="fill-accent" />
        <path
          d="M16 6l8.66 5v10L16 26l-8.66-5V11z"
          fill="none"
          className="stroke-accent-fg"
          strokeWidth="2.2"
          strokeLinejoin="round"
        />
        <circle cx="16" cy="16" r="3" className="fill-accent-fg" />
      </svg>
      <span>Copilot</span>
    </span>
  )
}

export function AppShell() {
  const { data: me } = useMe()
  const reviewCount = useReviewCount()
  const [theme, setTheme] = useTheme()
  const navigate = useNavigate()
  const location = useLocation()
  const qc = useQueryClient()
  const online = useOnline()

  // Session expired → Login, then back to the same page (PLAN §9).
  useEffect(() => {
    const off = onSessionExpired(() => {
      qc.clear()
      navigate(`/login?next=${encodeURIComponent(location.pathname + location.search)}&expired=1`, { replace: true })
    })
    return () => {
      off()
    }
  }, [navigate, location, qc])

  const logout = async () => {
    try {
      await api.logout()
    } finally {
      qc.clear()
      navigate('/login', { replace: true })
    }
  }

  return (
    <div className="flex h-full">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-accent px-3 py-2 text-accent-fg focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <nav
        aria-label="Main"
        className="flex w-[64px] shrink-0 flex-col border-r border-line bg-bg px-2 py-4 lg:w-[208px] lg:px-3"
      >
        <div className="mb-6 px-2 max-lg:justify-center">
          <Logo className="max-lg:[&>span]:hidden" />
        </div>
        <ul className="space-y-0.5">
          {NAV.map(({ to, label, Icon }) => (
            <li key={to}>
              <NavLink
                to={to}
                className={({ isActive }) =>
                  cn(
                    'flex h-9 items-center gap-3 rounded-lg px-2.5 text-sm text-muted transition-colors hover:bg-surface-2 hover:text-ink max-lg:justify-center',
                    isActive && 'bg-surface text-ink shadow-[0_0_0_1px_var(--border)] font-medium',
                  )
                }
                title={label}
              >
                <Icon className="size-[18px] shrink-0" aria-hidden />
                <span className="flex-1 max-lg:sr-only">{label}</span>
                {to === '/review' && reviewCount > 0 && (
                  <span
                    className="rounded-full bg-unverified-bg px-1.5 text-xs font-semibold text-unverified tabular-nums max-lg:absolute max-lg:ml-6 max-lg:-mt-5"
                    aria-label={`${reviewCount} to review`}
                  >
                    {reviewCount}
                  </span>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
        <div className="mt-auto">
          <Menu
            align="start"
            trigger={
              <button
                type="button"
                className="flex h-10 w-full items-center gap-2.5 rounded-lg px-2 text-left text-sm hover:bg-surface-2 data-[state=open]:bg-surface-2 max-lg:justify-center"
                aria-label="Account menu"
              >
                <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent">
                  {me?.name?.[0] ?? 'T'}
                </span>
                <span className="min-w-0 flex-1 truncate max-lg:hidden">{me?.name ?? 'Teacher'}</span>
              </button>
            }
          >
            <MenuLabel>{me?.email}</MenuLabel>
            <MenuItem icon={<Settings />} onSelect={() => navigate('/settings')}>
              Settings
            </MenuItem>
            <MenuSeparator />
            <MenuLabel>Theme</MenuLabel>
            {(
              [
                ['light', 'Light', <Sun key="l" />],
                ['dark', 'Dark', <Moon key="d" />],
                ['system', 'Match system', <Monitor key="s" />],
              ] as const
            ).map(([v, l, i]) => (
              <MenuItem key={v} icon={i} onSelect={() => setTheme(v)}>
                <span className="flex-1">{l}</span>
                {theme === v && <span className="text-accent">✓</span>}
              </MenuItem>
            ))}
            <MenuSeparator />
            <MenuItem icon={<LogOut />} onSelect={logout}>
              Log out
            </MenuItem>
          </Menu>
        </div>
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        {!online && (
          <div role="status" className="flex items-center justify-center gap-2 bg-unverified-bg px-4 py-1.5 text-sm text-unverified">
            <WifiOff className="size-4" /> You're offline. Changes will fail until the connection is back.
          </div>
        )}
        <main id="main" className="min-h-0 flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine)
  useEffect(() => {
    const on = () => setOnline(true)
    const off = () => setOnline(false)
    addEventListener('online', on)
    addEventListener('offline', off)
    return () => {
      removeEventListener('online', on)
      removeEventListener('offline', off)
    }
  }, [])
  return online
}
