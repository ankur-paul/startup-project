import { useState } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '@/lib/api'
import { keys, useMe } from '@/lib/queries'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/misc'
import { Logo } from '@/components/AppShell'

export function LoginPage() {
  const [params] = useSearchParams()
  const next = params.get('next') || '/chat'
  const expired = params.get('expired') === '1'
  const navigate = useNavigate()
  const qc = useQueryClient()
  const me = useMe()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (me.data && !expired) return <Navigate to={next} replace />

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const t = await api.login(email, password)
      qc.setQueryData(keys.me, t)
      navigate(next.startsWith('/') && !next.startsWith('//') ? next : '/chat', { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not log in. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center px-4 py-12">
      <form onSubmit={submit} className="w-full max-w-[360px] rounded-2xl border border-line bg-surface p-7 shadow-sm">
        <Logo className="mb-6 text-lg" />
        <h1 className="text-xl font-semibold">Log in</h1>
        {expired ? (
          <p className="mt-1 text-sm text-muted">Your session ended. Log in to carry on where you were.</p>
        ) : (
          <p className="mt-1 text-sm text-muted">Your chemistry teaching copilot.</p>
        )}
        <div className="mt-6 space-y-4">
          <div>
            <label htmlFor="email" className="mb-1.5 block text-sm font-medium">
              Email
            </label>
            <Input id="email" type="email" autoComplete="username" autoFocus required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div>
            <label htmlFor="password" className="mb-1.5 block text-sm font-medium">
              Password
            </label>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <Button type="submit" variant="primary" className="w-full justify-center" loading={busy}>
            Log in
          </Button>
        </div>
        {import.meta.env.VITE_USE_MOCKS !== 'false' && (
          <p className="mt-6 border-t border-line pt-4 text-xs text-muted">
            Mock mode — the demo login is in <code>project/frontend/README.md</code>.
          </p>
        )}
      </form>
    </div>
  )
}
