import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { AlertCircle, LoaderCircle, X, Download, type LucideIcon } from 'lucide-react'
import { api, errorText, exportUrl } from './api'

export function useApi<T>(path: string, refresh = 0) {
  const [state, set] = useState<{ data?: T; error?: string; path?: string }>({})
  useEffect(() => {
    let current = true
    api<T>(path)
      .then((data) => current && set({ data, path }))
      .catch((e) => current && set({ error: errorText(e), path }))
    return () => {
      current = false
    }
  }, [path, refresh])
  return state.path === path ? state : {}
}
export function Alert({ children }: { children: ReactNode }) {
  return (
    <div className="alert" role="alert">
      <AlertCircle size={18} />
      <span>{children}</span>
    </div>
  )
}
export function Loading() {
  return (
    <p className="loading" role="status">
      <LoaderCircle size={18} className="spin" />
      Загрузка…
    </p>
  )
}
export function Empty({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon
  title: string
  children?: ReactNode
}) {
  return (
    <div className="empty">
      <span className="empty-symbol">
        <Icon size={24} />
      </span>
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  )
}
export function Modal({
  title,
  onClose,
  children,
  className = '',
}: {
  title: string
  onClose: () => void
  children: ReactNode
  className?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const headingId = useId()
  useLayoutEffect(() => {
    const dialog = ref.current!
    const opener = document.activeElement
    dialog.showModal()
    return () => {
      dialog.close()
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true })
    }
  }, [])
  return (
    <dialog
      ref={ref}
      className={className}
      aria-labelledby={headingId}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div className="modal-body">
        <div className="heading-row">
          <h2 id={headingId}>{title}</h2>
          <button className="icon-btn" aria-label="Закрыть" onClick={onClose}>
            <X size={20} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  )
}
export function ExportLinks({ id }: { id?: string }) {
  return (
    <div className="export-links">
      <Download size={15} />
      {['CSV', 'JSON'].map((f) => (
        <a download key={f} href={exportUrl(f.toLowerCase(), id)} aria-label={'Скачать ' + f}>
          {f}
        </a>
      ))}
    </div>
  )
}
