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

  // On a phone the navigation moves to a tab bar along the bottom (flex-col-reverse puts it last).
  return (
    <div className="flex h-full max-sm:flex-col-reverse">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-accent px-3 py-2 text-accent-fg focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <nav
        aria-label="Main"
        className="flex shrink-0 bg-nav text-nav-fg max-sm:items-center max-sm:px-1 max-sm:pb-[env(safe-area-inset-bottom)] sm:w-[64px] sm:flex-col sm:px-2 sm:py-4 lg:w-[208px] lg:px-3"
      >
        <div className="mb-6 px-2 max-lg:justify-center max-sm:hidden">
          <Logo className="max-lg:[&>span]:hidden" />
        </div>
        <ul className="max-sm:flex max-sm:flex-1 sm:space-y-0.5">
          {NAV.map(({ to, label, Icon }) => (
            <li key={to} className="max-sm:flex-1">
              <NavLink
                to={to}
                className={({ isActive }) =>
                  cn(
                    'relative flex h-9 items-center gap-3 rounded-lg px-2.5 text-sm text-nav-muted transition-colors hover:bg-nav-hover hover:text-nav-fg max-lg:justify-center',
                    'max-sm:h-14 max-sm:flex-col max-sm:gap-1 max-sm:text-[11px]',
                    isActive && 'bg-nav-active font-medium text-nav-fg',
                  )
                }
                title={label}
              >
                <Icon className="size-[18px] shrink-0" aria-hidden />
                <span className="flex-1 max-lg:sr-only max-sm:not-sr-only max-sm:flex-none">{label}</span>
                {to === '/review' && reviewCount > 0 && (
                  <span
                    className="rounded-full bg-unverified-bg px-1.5 text-xs font-semibold text-unverified tabular-nums max-lg:absolute max-lg:top-0.5 max-lg:left-1/2 max-lg:ml-1.5"
                    aria-label={`${reviewCount} to review`}
                  >
                    {reviewCount}
                  </span>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
        <div className="sm:mt-auto">
          <Menu
            align="start"
            trigger={
              <button
                type="button"
                className="flex h-10 w-full items-center gap-2.5 rounded-lg px-2 text-left text-sm hover:bg-nav-hover data-[state=open]:bg-nav-hover max-lg:justify-center max-sm:h-14 max-sm:px-3"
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
