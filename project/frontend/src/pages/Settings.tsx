import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { Globe, LogOut, X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { keys, useMe, useSettings } from '@/lib/queries'
import { Button } from '@/components/ui/button'
import { Input, PageHeader, Skeleton } from '@/components/ui/misc'
import { ErrorState } from '@/components/States'
import { useToast } from '@/components/Toast'

function normaliseSite(raw: string) {
  const s = raw.trim().toLowerCase()
  if (!s) return null
  try {
    const u = new URL(s.includes('://') ? s : `https://${s}`)
    if (!u.hostname.includes('.')) return null
    return u.hostname.replace(/^www\./, '') + (u.pathname !== '/' ? u.pathname.replace(/\/$/, '') : '')
  } catch {
    return null
  }
}

export function SettingsPage() {
  const settings = useSettings()
  const me = useMe()
  const qc = useQueryClient()
  const toast = useToast()
  const navigate = useNavigate()
  const [site, setSite] = useState('')
  const [siteError, setSiteError] = useState<string | null>(null)

  const saveSites = async (preferredSites: string[], undo?: string[]) => {
    const prev = settings.data
    qc.setQueryData(keys.settings, { preferredSites })
    try {
      await api.saveSettings({ preferredSites })
      if (undo)
        toast({
          message: 'Website removed',
          action: { label: 'Undo', onClick: () => saveSites(undo) },
        })
    } catch (e) {
      qc.setQueryData(keys.settings, prev)
      toast({ message: e instanceof ApiError ? e.message : 'Could not save.', tone: 'error' })
    }
  }

  const add = (e: React.FormEvent) => {
    e.preventDefault()
    const s = normaliseSite(site)
    if (!s) {
      setSiteError('Enter a web address, like ncert.nic.in')
      return
    }
    const list = settings.data?.preferredSites ?? []
    if (list.includes(s)) {
      setSiteError('That website is already on the list.')
      return
    }
    setSiteError(null)
    setSite('')
    saveSites([...list, s])
  }

  return (
    <div className="mx-auto max-w-[680px] px-6 py-8 lg:px-10">
      <PageHeader title="Settings" />

      <section className="mb-10">
        <h2 className="text-[15px] font-semibold">Preferred websites</h2>
        <p className="mt-0.5 mb-4 text-sm text-muted">The AI searches these first when it looks things up on the web.</p>
        {settings.isPending && <Skeleton className="h-24 w-full" />}
        {settings.isError && <ErrorState error={settings.error} onRetry={() => settings.refetch()} />}
        {settings.data && (
          <>
            {settings.data.preferredSites.length > 0 ? (
              <ul className="mb-3 divide-y divide-line rounded-xl border border-line bg-surface">
                {settings.data.preferredSites.map((s) => (
                  <li key={s} className="flex items-center gap-3 px-4 py-2.5">
                    <Globe className="size-4 text-muted" />
                    <span className="flex-1 text-sm">{s}</span>
                    <button
                      type="button"
                      aria-label={`Remove ${s}`}
                      onClick={() =>
                        saveSites(
                          settings.data!.preferredSites.filter((x) => x !== s),
                          settings.data!.preferredSites,
                        )
                      }
                      className="rounded-md p-1 text-muted hover:bg-surface-2 hover:text-ink"
                    >
                      <X className="size-4" />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mb-3 text-sm text-muted">No websites yet. The AI searches the whole web.</p>
            )}
            <form onSubmit={add} className="flex gap-2">
              <Input
                value={site}
                onChange={(e) => {
                  setSite(e.target.value)
                  setSiteError(null)
                }}
                placeholder="e.g. ncert.nic.in"
                aria-label="Website to add"
                aria-invalid={!!siteError}
              />
              <Button type="submit">Add</Button>
            </form>
            {siteError && (
              <p role="alert" className="mt-2 text-sm text-danger">
                {siteError}
              </p>
            )}
          </>
        )}
      </section>

      <section className="mb-10">
        <h2 className="mb-4 text-[15px] font-semibold">Account</h2>
        <dl className="mb-6 grid grid-cols-[100px_1fr] gap-y-2 text-sm">
          <dt className="text-muted">Name</dt>
          <dd>{me.data?.name}</dd>
          <dt className="text-muted">Email</dt>
          <dd>{me.data?.email}</dd>
        </dl>
        <PasswordForm />
      </section>

      <Button
        variant="ghost"
        onClick={async () => {
          try {
            await api.logout()
          } finally {
            qc.clear()
            navigate('/login', { replace: true })
          }
        }}
      >
        <LogOut className="size-4" /> Log out
      </Button>
    </div>
  )
}

function PasswordForm() {
  const [open, setOpen] = useState(false)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  if (!open)
    return (
      <Button size="sm" onClick={() => setOpen(true)}>
        Change password
      </Button>
    )
  return (
    <form
      className="max-w-sm space-y-3 rounded-xl border border-line bg-surface p-4"
      onSubmit={async (e) => {
        e.preventDefault()
        setBusy(true)
        setError(null)
        try {
          await api.changePassword(current, next)
          toast({ message: 'Password changed' })
          setOpen(false)
          setCurrent('')
          setNext('')
        } catch (err) {
          setError(err instanceof ApiError ? err.message : 'Could not change the password.')
        } finally {
          setBusy(false)
        }
      }}
    >
      <div>
        <label htmlFor="cur" className="mb-1 block text-xs font-medium text-muted">
          Current password
        </label>
        <Input id="cur" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required autoFocus />
      </div>
      <div>
        <label htmlFor="new" className="mb-1 block text-xs font-medium text-muted">
          New password
        </label>
        <Input id="new" type="password" autoComplete="new-password" minLength={8} value={next} onChange={(e) => setNext(e.target.value)} required />
      </div>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" size="sm" loading={busy}>
          Change password
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
