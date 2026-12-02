import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { cn } from '@/lib/utils'

interface ToastInput {
  message: ReactNode
  action?: { label: string; onClick: () => void }
  tone?: 'default' | 'error'
  duration?: number
}
interface ToastItem extends ToastInput {
  id: number
}

const Ctx = createContext<(t: ToastInput) => void>(() => {})

export const useToast = () => useContext(Ctx)

/** Short message at the bottom, with Undo when the action can be undone (PLAN §2.7). */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const seq = useRef(0)

  const dismiss = useCallback((id: number) => setItems((xs) => xs.filter((x) => x.id !== id)), [])

  const show = useCallback(
    (t: ToastInput) => {
      const id = ++seq.current
      setItems((xs) => [...xs.slice(-2), { ...t, id }])
      setTimeout(() => dismiss(id), t.duration ?? (t.action ? 8000 : 4500))
    },
    [dismiss],
  )

  return (
    <Ctx.Provider value={show}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-24 z-[60] flex flex-col items-center gap-2 px-4"
      >
        {items.map((t) => (
          <div
            key={t.id}
            role={t.tone === 'error' ? 'alert' : 'status'}
            className={cn(
              'toast-in pointer-events-auto flex max-w-[560px] items-center gap-4 rounded-xl px-4 py-2.5 text-sm shadow-pop',
              'bg-[#1f1f1d] text-[#f4f4f0] dark:bg-[#ececE7] dark:text-[#1a1a19]',
            )}
          >
            <span className="min-w-0 flex-1">{t.message}</span>
            {t.action && (
              <button
                type="button"
                className="font-semibold text-[#a9b8ff] hover:underline dark:text-[#2d45b8]"
                onClick={() => {
                  t.action!.onClick()
                  dismiss(t.id)
                }}
              >
                {t.action.label}
              </button>
            )}
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              aria-label="Dismiss"
              className="-mr-1 rounded p-0.5 opacity-60 hover:opacity-100"
            >
              <X className="size-3.5" />
            </button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  )
}
