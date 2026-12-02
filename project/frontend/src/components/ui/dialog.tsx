import * as D from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface DialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: ReactNode
  description?: ReactNode
  children?: ReactNode
  footer?: ReactNode
  className?: string
  /** "sheet" slides in from the right: used for side panels (Compare, Version history). */
  variant?: 'center' | 'sheet'
}

// In-app dialogs only — never window.alert/confirm (PLAN §2.8). Radix traps focus and closes on Esc.
export function Dialog({ open, onOpenChange, title, description, children, footer, className, variant = 'center' }: DialogProps) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 bg-black/30 backdrop-blur-[1px] data-[state=open]:animate-in" />
        <D.Content
          className={cn(
            'fixed z-50 flex flex-col bg-surface text-ink shadow-pop focus:outline-none',
            variant === 'center' &&
              'top-1/2 left-1/2 max-h-[85vh] w-[min(92vw,480px)] -translate-x-1/2 -translate-y-1/2 rounded-2xl',
            variant === 'sheet' && 'inset-y-0 right-0 w-[min(96vw,560px)] border-l border-line',
            className,
          )}
        >
          <div className="flex items-start gap-4 px-6 pt-5 pb-3">
            <div className="min-w-0 flex-1">
              <D.Title className="text-[17px] leading-snug font-semibold">{title}</D.Title>
              {description ? (
                <D.Description className="mt-1 text-sm text-muted">{description}</D.Description>
              ) : (
                <D.Description className="sr-only">Dialog</D.Description>
              )}
            </div>
            <D.Close className="-mr-2 rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-ink" aria-label="Close">
              <X className="size-4" />
            </D.Close>
          </div>
          {children && <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-4">{children}</div>}
          {footer && <div className="flex items-center justify-end gap-2 border-t border-line px-6 py-3.5">{footer}</div>}
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}
