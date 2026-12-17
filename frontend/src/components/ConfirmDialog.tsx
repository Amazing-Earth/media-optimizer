import { useEffect, useRef, type ReactNode } from 'react'
import { Button } from './ui'

export default function ConfirmDialog({
  title,
  message,
  confirmLabel = 'Confirm',
  confirmKind = 'primary',
  cancelLabel = 'Cancel',
  busy = false,
  onConfirm,
  onCancel,
}: {
  title: string
  message: ReactNode
  confirmLabel?: string
  confirmKind?: 'primary' | 'danger'
  cancelLabel?: string
  busy?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const el = ref.current
    if (el && !el.open) el.showModal()
    el?.querySelector<HTMLButtonElement>('footer button')?.focus()  // Cancel
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby="confirm-title"
      onCancel={e => { e.preventDefault(); e.stopPropagation(); if (!busy) onCancel() }}
      onClick={e => { if (e.target === ref.current && !busy) onCancel() }}
      className="m-auto w-[min(28rem,calc(100vw-1.5rem))] overflow-hidden rounded-xl border border-line bg-panel text-fg p-0 backdrop:bg-black/60"
    >
      <div className="p-5">
        <h2 id="confirm-title" className="text-base font-semibold">{title}</h2>
        <div className="mt-2 text-sm text-muted whitespace-pre-line">{message}</div>
      </div>
      <footer className="flex items-center justify-end gap-2 px-5 py-3 border-t border-line">
        <Button disabled={busy} onClick={onCancel}>{cancelLabel}</Button>
        <Button kind={confirmKind} disabled={busy} onClick={onConfirm}>{confirmLabel}</Button>
      </footer>
    </dialog>
  )
}
