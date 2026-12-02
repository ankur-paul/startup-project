import * as M from '@radix-ui/react-dropdown-menu'
import * as P from '@radix-ui/react-popover'
import { ChevronRight, MoreHorizontal } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

const panel =
  'z-50 min-w-[180px] rounded-xl border border-line bg-surface p-1 text-sm text-ink shadow-pop data-[side=bottom]:mt-1'

export function Menu({
  trigger,
  children,
  align = 'end',
  label = 'More actions',
}: {
  trigger?: ReactNode
  children: ReactNode
  align?: 'start' | 'end' | 'center'
  label?: string
}) {
  return (
    <M.Root modal={false}>
      <M.Trigger asChild>
        {trigger ?? (
          <button
            type="button"
            aria-label={label}
            className="inline-flex size-8 items-center justify-center rounded-lg text-muted hover:bg-surface-2 hover:text-ink data-[state=open]:bg-surface-2"
          >
            <MoreHorizontal className="size-4" />
          </button>
        )}
      </M.Trigger>
      <M.Portal>
        <M.Content align={align} sideOffset={4} className={panel}>
          {children}
        </M.Content>
      </M.Portal>
    </M.Root>
  )
}

export function MenuItem({
  children,
  onSelect,
  icon,
  danger,
  disabled,
}: {
  children: ReactNode
  onSelect?: () => void
  icon?: ReactNode
  danger?: boolean
  disabled?: boolean
}) {
  return (
    <M.Item
      disabled={disabled}
      onSelect={onSelect}
      className={cn(
        'flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-1.5 outline-none select-none data-[disabled]:pointer-events-none data-[disabled]:opacity-50 data-[highlighted]:bg-surface-2',
        danger && 'text-danger',
      )}
    >
      {icon && <span className="text-muted [&>svg]:size-4">{icon}</span>}
      {children}
    </M.Item>
  )
}

export function SubMenu({ label, icon, children }: { label: ReactNode; icon?: ReactNode; children: ReactNode }) {
  return (
    <M.Sub>
      <M.SubTrigger className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-1.5 outline-none select-none data-[highlighted]:bg-surface-2 data-[state=open]:bg-surface-2">
        {icon && <span className="text-muted [&>svg]:size-4">{icon}</span>}
        {label}
        <ChevronRight className="ml-auto size-4 text-muted" />
      </M.SubTrigger>
      <M.Portal>
        <M.SubContent sideOffset={6} className={panel}>
          {children}
        </M.SubContent>
      </M.Portal>
    </M.Sub>
  )
}

export const MenuSeparator = () => <M.Separator className="my-1 h-px bg-line" />
export const MenuLabel = ({ children }: { children: ReactNode }) => (
  <M.Label className="px-2.5 pt-1.5 pb-1 text-xs font-medium text-muted">{children}</M.Label>
)

export function Popover({
  trigger,
  children,
  align = 'start',
  className,
  open,
  onOpenChange,
}: {
  trigger: ReactNode
  children: ReactNode
  align?: 'start' | 'end' | 'center'
  className?: string
  open?: boolean
  onOpenChange?: (o: boolean) => void
}) {
  return (
    <P.Root open={open} onOpenChange={onOpenChange}>
      <P.Trigger asChild>{trigger}</P.Trigger>
      <P.Portal>
        <P.Content align={align} sideOffset={6} className={cn(panel, 'p-3', className)}>
          {children}
        </P.Content>
      </P.Portal>
    </P.Root>
  )
}
