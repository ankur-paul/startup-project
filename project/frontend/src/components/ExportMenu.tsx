import { Download, FileText, FileType } from 'lucide-react'
import type { ExportFormat } from '@/lib/types'
import { Button, type ButtonProps } from './ui/button'
import { Menu, MenuItem } from './ui/menu'

/** The Export button: pick Word or PDF, then `onPick` runs the export (T28). */
export function ExportMenu({
  onPick,
  busy,
  disabled,
  label,
  variant,
  size,
}: {
  onPick: (format: ExportFormat) => void
  busy: boolean
  disabled?: boolean
  label: string
  variant?: ButtonProps['variant']
  size?: ButtonProps['size']
}) {
  return (
    <Menu
      align="end"
      trigger={
        <Button variant={variant} size={size} loading={busy} disabled={disabled}>
          {!busy && <Download className={size === 'sm' ? 'size-3.5' : 'size-4'} />} {label}
        </Button>
      }
    >
      <MenuItem icon={<FileText />} onSelect={() => onPick('docx')}>
        Word files (.docx)
      </MenuItem>
      <MenuItem icon={<FileType />} onSelect={() => onPick('pdf')}>
        PDF files
      </MenuItem>
    </Menu>
  )
}
