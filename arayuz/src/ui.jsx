import { useEffect, useId, useRef } from 'react'
import { Activity, CircleCheck, Clock3, ScanLine, X } from 'lucide-react'

export function Brand({ href = '#/', compact = false }) {
  return (
    <a href={href} className="brand" aria-label="OrtoLab ana sayfa">
      <span className="brand-mark"><ScanLine size={23} strokeWidth={1.85} /><i /></span>
      {!compact && <span>Orto<span className="brand-accent">Lab</span></span>}
    </a>
  )
}

export function Avatar({ profile, size = '' }) {
  const initials = profile?.name?.trim().split(/\s+/).slice(0, 2).map((word) => word[0]).join('').toLocaleUpperCase('tr-TR')
  return <span className={'avatar ' + size} data-profile={profile?.id}>{initials || 'OL'}</span>
}

export function IconButton({ label, children, className = '', ...props }) {
  return <button type="button" className={'icon-button ' + className} aria-label={label} title={label} {...props}>{children}</button>
}

export function Status({ sample, status }) {
  return sample || status === 'ready'
    ? <span className="status status-ready"><CircleCheck size={14} />Hazır</span>
    : <span className="status status-pending"><Clock3 size={14} />{status === 'failed' ? 'Analiz başarısız' : status === 'processing' ? 'Analiz sürüyor' : 'Model bekleniyor'}</span>
}

export function Modal({ title, description, onClose, children, wide = false }) {
  const dialogRef = useRef(null)
  const headingId = useId()

  useEffect(() => {
    const dialog = dialogRef.current
    dialog.showModal()
    return () => dialog.close()
  }, [])

  return (
    <dialog
      ref={dialogRef}
      className={'dialog' + (wide ? ' dialog-wide' : '')}
      aria-labelledby={headingId}
      onCancel={(event) => { event.preventDefault(); onClose() }}
      onClick={(event) => { if (event.target === event.currentTarget) onClose() }}
    >
      <div className="dialog-content">
        <div className="dialog-heading">
          <div><h2 id={headingId}>{title}</h2>{description && <p>{description}</p>}</div>
          <IconButton label="Kapat" onClick={onClose}><X size={19} /></IconButton>
        </div>
        {children}
      </div>
    </dialog>
  )
}

export function DemoPill() {
  return <span className="demo-pill"><Activity size={14} />Demo ortamı</span>
}
