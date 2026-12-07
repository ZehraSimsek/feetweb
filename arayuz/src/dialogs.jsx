import { useMemo, useRef, useState } from 'react'
import { Check, Download, FileText, HardDriveDownload, ScanLine, Trash2, UploadCloud } from 'lucide-react'
import { dateLabel, isDicomFile, PERMISSIONS, sideLabel, VIEW_ONLY } from './demo-data'
import { degreeLabel } from './geometry'
import reportReference from './measurement-reference.json'
import { renderReportFigure } from './report-export'
import { Avatar, IconButton, Modal } from './ui'

export function NewExperimentDialog({ onClose, onCreate }) {
  const [file, setFile] = useState(null)
  const [side, setSide] = useState('')
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const [busy, setBusy] = useState(false)
  const selection = useRef(0)

  async function pick(candidate) {
    if (!candidate || busy) return
    const request = ++selection.current
    setFile(null)
    setError('')
    try {
      const valid = await isDicomFile(candidate)
      if (request !== selection.current) return
      if (valid) setFile(candidate)
      else setError('DICOM biçiminde bir dosya seç.')
    } catch {
      if (request === selection.current) setError('Seçilen dosya okunamadı.')
    }
  }

  async function submit(event) {
    event.preventDefault()
    if (!file || !side || busy) return
    setBusy(true)
    setError('')
    try {
      await onCreate(file, side)
    } catch (error) {
      setError(error.message)
      setBusy(false)
    }
  }

  return (
    <Modal title="Yeni deney" description="Ayak röntgenini yükle ve tarafını belirt." onClose={() => { if (!busy) onClose() }}>
      <form className="dialog-form" onSubmit={submit}>
        <label
          className={'drop-zone' + (dragging ? ' is-dragging' : '') + (file ? ' has-file' : '')}
          onDragOver={(event) => { event.preventDefault(); if (!busy) setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => { event.preventDefault(); setDragging(false); pick(event.dataTransfer.files[0]) }}
        >
          <input aria-label="DICOM dosyası seç" type="file" accept=".dcm,.dicom,application/dicom" onChange={(event) => pick(event.target.files[0])} disabled={busy} />
          <span className="feature-icon">{file ? <FileText size={23} /> : <UploadCloud size={23} />}</span>
          <strong>{file ? file.name : 'DICOM dosyası seç'}</strong>
          <span>{file ? (file.size / 1024).toLocaleString('tr-TR', { maximumFractionDigits: 1 }) + ' KB' : 'veya dosyayı buraya sürükle'}</span>
        </label>
        <fieldset className="side-field">
          <legend>Ayak tarafı</legend>
          <div className="side-options">
            {[['left', 'Sol ayak'], ['right', 'Sağ ayak']].map(([value, label]) => (
              <label key={value} className={side === value ? 'selected' : ''}>
                <input type="radio" name="side" value={value} checked={side === value} onChange={() => setSide(value)} disabled={busy} />
                {label}
              </label>
            ))}
          </div>
        </fieldset>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="button button-secondary" disabled={busy} onClick={onClose}>Vazgeç</button>
          <button type="submit" className="button button-primary" disabled={!file || !side || busy}>
            <ScanLine size={17} />{busy ? 'Deney kaydediliyor…' : 'Deney oluştur'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

export function ShareDialog({ experiment, onClose, onSave, onRemove }) {
  const [email, setEmail] = useState('')
  const [permissions, setPermissions] = useState(VIEW_ONLY)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function apply(work) {
    setBusy(true)
    setError('')
    try { await work() } catch (error) { setError(error.message) } finally { setBusy(false) }
  }
  function select(value) {
    const shared = experiment.shares.find((user) => user.email === value)
    setEmail(value)
    setPermissions(Object.fromEntries(PERMISSIONS.map(([key]) => [key, Boolean(shared?.[key])])))
  }
  return (
    <Modal title="Deneyi paylaş" description={experiment.title} onClose={() => { if (!busy) onClose() }}>
      <form className="dialog-form" onSubmit={(event) => {
        event.preventDefault()
        if (email.trim() && !busy) apply(() => onSave(email.trim(), permissions))
      }}>
        <div className="share-person">
          <Avatar profile={experiment.owner} /><span><strong>{experiment.owner?.name}</strong></span>
          <span className="plain-badge">Sahip</span>
        </div>
        {experiment.shares.map((user) => (
            <div key={user.id} className="shared-entry">
              <button type="button" className="share-person share-select" onClick={() => select(user.email)} aria-pressed={user.email === email} disabled={busy}>
                <Avatar profile={user} /><span><strong>{user.name}</strong><small>{user.email}</small></span>
                <span className="plain-badge">Görüntüleyebilir</span>
              </button>
              <IconButton label={user.name + ' erişimini kaldır'} disabled={busy} onClick={() => apply(async () => {
                await onRemove(user.id)
                if (user.email === email) select('')
              })}><Trash2 size={16} /></IconButton>
            </div>
        ))}
        <label className="share-email">Paylaşılacak hesabın e-postası
          <input type="email" value={email} maxLength={254} required disabled={busy} onChange={(event) => select(event.target.value)} />
        </label>
          <fieldset className="permissions">
            <legend>Görüntülemeye ek izinler</legend>
            {PERMISSIONS.map(([key, label]) => (
              <label key={key} className="check-row">
                <input type="checkbox" checked={permissions[key]} disabled={busy} onChange={(event) => {
                  const checked = event.target.checked
                  setPermissions((current) => ({ ...current, [key]: checked }))
                }} />
                <span>{label}</span>
              </label>
            ))}
          </fieldset>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="button button-secondary" onClick={onClose} disabled={busy}>Kapat</button>
          <button type="submit" className="button button-primary" disabled={!email.trim() || busy}><Check size={17} />İzinleri kaydet</button>
        </div>
      </form>
    </Modal>
  )
}

export function DownloadDialog({ experiment, access, onClose, onImage, onDicom }) {
  return (
    <Modal title="İndirilebilir dosyalar" description={experiment.title} onClose={onClose}>
      <div className="download-options">
        {access.download && (
          <button className="download-row" type="button" onClick={onImage}>
            <span className="feature-icon"><HardDriveDownload size={19} /></span>
            <span><strong>Katmanlı görüntü</strong><small>Görünen maskeler, noktalar ve açı çizgileri · PNG</small></span>
          </button>
        )}
        {access.dicom && !experiment.sample && (
          <button className="download-row" type="button" onClick={onDicom}>
            <span className="feature-icon"><FileText size={19} /></span>
            <span><strong>Orijinal DICOM</strong><small>{experiment.sourceName}</small></span>
          </button>
        )}
      </div>
    </Modal>
  )
}

export function ReportDialog({ report, scene, access, referenceFiguresAvailable, onClose, onSave, onNew, onDownload }) {
  const [note, setNote] = useState(report.note || '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const overview = useMemo(() => renderReportFigure(scene), [scene])

  async function act(download) {
    if (busy || (download && !access.download) || (!report.id && !access.report)) return
    setBusy(true)
    setError('')
    try {
      const saved = report.id ? report : await onSave(note.trim())
      if (download) await onDownload(saved)
    } catch (error) {
      setError(error.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={report.id ? 'Rapor önizlemesi' : 'Ölçüm raporu oluştur'} onClose={() => { if (!busy) onClose() }} wide>
      <article className="report-sheet">
        <p className="eyebrow">{report.isExample ? 'Örnek ölçüm' : 'Analiz ölçümü'}</p>
        <h2>{report.experimentTitle}</h2>
        <dl className="report-meta">
          <div><dt>Ayak tarafı</dt><dd>{report.side ? sideLabel(report.side) : 'Belirtilmemiş'}</dd></div>
          <div><dt>Analiz sürümü</dt><dd>{report.revisionLabel}</dd></div>
          <div><dt>Rapor tarihi</dt><dd>{dateLabel(report.createdAt)}</dd></div>
        </dl>
        <img className="report-image" src={overview} alt="Rapordaki röntgen, kemik maskeleri ve ölçüm noktaları" />
        <h3 className="report-reference-heading">{reportReference.heading}</h3>
        <div className="report-reference-scroll">
          <table className="report-table report-reference-table">
            <thead><tr><th>Açı</th><th>{report.valueSource === 'reference' ? 'GT ölçümü' : 'Seçili analiz'}</th>
              {reportReference.columns.slice(2).map((label) => <th key={label}>{label}</th>)}
            </tr></thead>
            <tbody>{reportReference.measurements.map(({ code, normal, planus, cavus }) => (
              <tr key={code}><th scope="row">{code}</th><td>{degreeLabel(report.values[code])}</td>
                <td>{normal}</td><td>{planus}</td><td>{cavus}</td></tr>
            ))}</tbody>
          </table>
        </div>
        <p className="report-source">Ölçüm belgesi <strong>{reportReference.measurementSource}</strong>
          {report.valueSource === 'reference' && <> · Vaka {reportReference.caseCode} GT kaynağı <strong>{reportReference.caseSource}</strong></>}
        </p>
        {referenceFiguresAvailable && <details className="report-reference-figures">
          <summary>Ölçüm belgesindeki çizimler</summary>
          {reportReference.figures.map(({ code, figures }) => (
            <section key={code} aria-label={code + ' referans çizimleri'}>
              <h4>{code}</h4>
              <div>{figures.map(({ label, path }) => (
                <figure key={path}>
                  <img src={'/api/example-assets/' + path} alt={code + ' ' + label} loading="lazy" />
                  <figcaption>{label}</figcaption>
                </figure>
              ))}</div>
            </section>
          ))}
        </details>}
        {report.id ? report.note && <div className="report-note"><strong>Rapor notu</strong><p>{report.note}</p></div> : (
          <label className="report-note-input">Rapor notu <small>İsteğe bağlı</small>
            <textarea value={note} rows={2} maxLength={480} disabled={busy} onChange={(event) => setNote(event.target.value)} />
          </label>
        )}
      </article>
      {error && <p className="form-error report-error" role="alert">{error}</p>}
      <div className="dialog-actions report-actions">
        <button className="button button-secondary" onClick={onClose} disabled={busy}>Kapat</button>
        {report.id && access.report && <button className="button button-secondary" onClick={onNew} disabled={busy}>Yeni rapor</button>}
        {!report.id && !access.download && access.report && (
          <button className="button button-primary" onClick={() => act(false)} disabled={busy}><Check size={17} />{busy ? 'PDF hazırlanıyor…' : 'Raporu kaydet'}</button>
        )}
        {access.download && (
          <button className="button button-primary" onClick={() => act(true)} disabled={busy}>
            <Download size={17} />{busy ? 'PDF hazırlanıyor…' : report.id ? 'PDF indir' : 'PDF oluştur ve indir'}
          </button>
        )}
      </div>
    </Modal>
  )
}
