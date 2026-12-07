import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Brush, CalendarDays, Check, ChevronLeft, Download, Eraser, FileText,
  GitBranch, Layers3, MessageSquare, MousePointer2, Pencil, Ruler, ScanLine, Share2, Undo2,
} from 'lucide-react'
import { api, apiFile } from './api'
import { dateLabel, downloadBlob, sideLabel } from './demo-data'
import { ANGLES, BONES, POINTS, angleData, boundPoint, degreeLabel, loadAnalysis, loadExample, masksWithEdits } from './geometry'
import { DownloadDialog, ReportDialog, ShareDialog } from './dialogs'
import reportReference from './measurement-reference.json'
import { Avatar, Status } from './ui'
import XrayViewer from './XrayViewer'

const DEFAULT_OPTIONS = {
  bones: Object.fromEntries(BONES.map(({ key }) => [key, true])),
  opacity: 42,
  showPoints: true,
  showLines: true,
  labels: false,
  glow: true,
}

function SectionTitle({ icon: Icon, children, aside }) {
  return <div className="section-title"><h2><Icon size={18} />{children}</h2>{aside}</div>
}

function Switch({ label, checked, onChange }) {
  return (
    <label className="switch-row">
      <span>{label}</span>
      <input type="checkbox" role="switch" checked={checked} onChange={(event) => onChange(event.target.checked)} />
    </label>
  )
}

function Measurements({ values, selected, onSelect }) {
  return (
    <section className="inspector-card">
      <SectionTitle icon={Ruler} aside={
        <button type="button" className="angle-all" aria-pressed={selected === 'all'} onClick={() => onSelect('all')}>Tüm çizgiler</button>
      }>Açı ölçümleri</SectionTitle>
      <div className="angle-list">
        {ANGLES.map(({ key, label, color }) => (
          <button key={key} style={{ '--angle-color': color }} className={'angle-row' + (selected === key || selected === 'all' ? ' angle-active' : '')}
            aria-pressed={selected === key} aria-label={key + ' ' + label} onClick={() => onSelect(key)}>
            <span><strong><i aria-hidden="true" />{key}</strong><small>{label}</small></span>
            <output>{degreeLabel(values[key]?.value)}</output>
          </button>
        ))}
      </div>
    </section>
  )
}

function Layers({ options, setOptions }) {
  const change = (key, value) => setOptions((current) => ({ ...current, [key]: value }))
  return (
    <section className="inspector-card layers-card">
      <SectionTitle icon={Layers3}>Görüntü katmanları</SectionTitle>
      <div className="bone-grid">
        {BONES.map(({ key, label, color }) => (
          <button key={key} style={{ '--bone-color': color }} className={'bone-chip' + (options.bones[key] ? ' on' : '')}
            aria-pressed={options.bones[key]} aria-label={label + ' maskesi'}
            onClick={() => setOptions((current) => ({ ...current, bones: { ...current.bones, [key]: !current.bones[key] } }))}>
            <i /><span>{label}</span>{options.bones[key] && <Check size={13} />}
          </button>
        ))}
      </div>
      <label className="slider-row">
        <span>Maske opaklığı <output>%{options.opacity}</output></span>
        <input type="range" min="0" max="100" value={options.opacity} onChange={(event) => change('opacity', Number(event.target.value))} />
      </label>
      <div className="display-switches">
        <Switch label="Ölçüm noktaları" checked={options.showPoints} onChange={(value) => change('showPoints', value)} />
        <Switch label="Açı çizgileri" checked={options.showLines} onChange={(value) => change('showLines', value)} />
        <Switch label="Nokta etiketleri" checked={options.labels} onChange={(value) => change('labels', value)} />
        <Switch label="Maske gölgesi" checked={options.glow} onChange={(value) => change('glow', value)} />
      </div>
    </section>
  )
}

function Editor({ mode, setMode, activePoint, setActivePoint, points, movePoint, brushBone, setBrushBone,
  brushSize, setBrushSize, canUndo, undo, dirty, onCancel, onSave }) {
  const current = points[activePoint]
  return (
    <section className="inspector-card">
      <SectionTitle icon={Pencil}>Düzeltme</SectionTitle>
      <div className="editor-modes" aria-label="Düzeltme aracı">
        {[['point', 'Noktayı taşı', MousePointer2], ['paint', 'Maske boya', Brush], ['erase', 'Maske sil', Eraser]].map(([key, label, Icon]) => (
          <button key={key} className={mode === key ? 'selected' : ''} aria-pressed={mode === key} onClick={() => setMode(key)}>
            <Icon size={16} />{label}
          </button>
        ))}
      </div>
      {mode === 'point' ? (
        <div className="editor-fields">
          <label>Ölçüm noktası
            <select value={activePoint} onChange={(event) => setActivePoint(event.target.value)}>
              {POINTS.map(({ key, bone }) => <option key={key} value={key}>{key} · {BONES.find((item) => item.key === bone).label}</option>)}
            </select>
          </label>
          <div className="coordinate-fields">
            {['x', 'y'].map((axis) => (
              <label key={axis}>{axis.toUpperCase()} (px)
                <input type="number" min="0" max="511" step="0.1" value={Math.round(current[axis] * 10) / 10}
                  onChange={(event) => {
                    if (event.target.value !== '' && Number.isFinite(event.target.valueAsNumber)) {
                      movePoint(activePoint, { ...current, [axis]: event.target.valueAsNumber })
                    }
                  }} />
              </label>
            ))}
          </div>
        </div>
      ) : (
        <div className="editor-fields">
          <label>Kemik maskesi
            <select value={brushBone} onChange={(event) => setBrushBone(event.target.value)}>
              {BONES.map(({ key, label }) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          <label className="slider-row"><span>Fırça yarıçapı <output>{brushSize} px</output></span>
            <input type="range" min="2" max="24" value={brushSize} onChange={(event) => setBrushSize(Number(event.target.value))} />
          </label>
          <button className="button button-secondary button-small" disabled={!canUndo} onClick={undo}><Undo2 size={15} />Son izi geri al</button>
        </div>
      )}
      <div className="editor-actions">
        <button className="button button-secondary button-small" onClick={onCancel}>Vazgeç</button>
        <button className="button button-primary button-small" disabled={!dirty} onClick={onSave}><Check size={15} />Sürümü kaydet</button>
      </div>
    </section>
  )
}

function Feedback({ experiment, revisionId, access, onSave }) {
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const related = experiment.feedback.filter((entry) => entry.revisionId === revisionId)
  const available = experiment.baseRun && access.feedback
  return (
    <section className="inspector-card">
      <SectionTitle icon={MessageSquare}>Geri bildirim</SectionTitle>
      {available && (
        <form className="feedback-form" onSubmit={async (event) => {
          event.preventDefault()
          if (!message.trim() || busy) return
          setBusy(true)
          try { if (await onSave(message.trim())) setMessage('') } finally { setBusy(false) }
        }}>
          <textarea aria-label="İnceleme notu" maxLength={600} rows={3} placeholder="İnceleme notu yaz…" value={message} onChange={(event) => setMessage(event.target.value)} />
          <button className="button button-primary button-small" type="submit" disabled={!message.trim() || busy}>Notu ekle</button>
        </form>
      )}
      {related.length ? <ul className="feedback-list">
        {related.map((entry) => (
          <li key={entry.id}>
            <Avatar profile={entry.author} size="small-avatar" />
            <div><strong>{entry.author?.name}</strong><small>{dateLabel(entry.createdAt)}</small><p>{entry.message}</p></div>
          </li>
        ))}
      </ul> : <p className="empty-note">{experiment.baseRun ? 'Bu sürüm için inceleme notu yok.' : 'İnceleme, model sonucu hazır olduğunda açılacak.'}</p>}
    </section>
  )
}

export default function AnalysisScreen({ experiment, access, exampleAvailable, mutate, notify }) {
  const viewer = useRef(null)
  const [loaded, setLoaded] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [options, setOptions] = useState(DEFAULT_OPTIONS)
  const [selectedAngle, setSelectedAngle] = useState('CPA')
  const [tab, setTab] = useState('analysis')
  const [revisionId, setRevisionId] = useState('base')
  const [draft, setDraft] = useState(null)
  const [mode, setMode] = useState('point')
  const [activePoint, setActivePoint] = useState('pc1')
  const [brushBone, setBrushBone] = useState('c')
  const [brushSize, setBrushSize] = useState(7)
  const [dialog, setDialog] = useState(null)
  const [openReport, setOpenReport] = useState(null)
  const [savingRevision, setSavingRevision] = useState(false)
  const runKey = experiment.baseRun?.id || 'preview'
  const sample = loaded?.key === runKey ? loaded.data : null
  const studyPath = '/experiments/' + experiment.id

  useEffect(() => {
    if (!experiment.baseRun && !exampleAvailable) return
    let active = true
    setLoadError('')
    const task = experiment.baseRun ? loadAnalysis(experiment.baseRun) : loadExample()
    task.then((data) => { if (active) setLoaded({ key: runKey, data }) })
      .catch((error) => { if (active) setLoadError(error.message) })
    return () => { active = false }
  }, [attempt, runKey, exampleAvailable])

  const currentRevision = experiment.revisions.find(({ id }) => id === revisionId)
  const originalPoints = currentRevision?.points || sample?.points
  const originalStrokes = currentRevision?.strokes || EMPTY_STROKES
  const points = draft?.points || originalPoints
  const strokes = draft?.strokes || originalStrokes
  const masks = useMemo(() => sample ? masksWithEdits(sample.masks, strokes) : null, [sample, strokes])
  const values = useMemo(() => angleData(points), [points])
  const editing = Boolean(draft && access.correct)
  const dirty = editing && (strokes.length !== originalStrokes.length || POINTS.some(({ key }) => {
    return points[key].x !== originalPoints[key].x || points[key].y !== originalPoints[key].y
  }))
  const baseLabel = experiment.sample ? 'Örnek ölçüm' : 'Model çıktısı'
  const revisionLabel = currentRevision ? currentRevision.label : baseLabel
  const matchingReports = experiment.reports.filter((report) => report.revisionId === revisionId)
  const savedReport = matchingReports.find((report) => report.templateVersion === reportReference.version)
    || (access.report ? undefined : matchingReports[0])
  const pending = !experiment.baseRun
  const reportRevision = experiment.revisions.find((revision) => revision.id === openReport?.revisionId)
  const reportScene = useMemo(() => {
    if (!sample) return null
    const reportPoints = reportRevision?.points || sample.points
    return {
      image: sample.image,
      masks: masksWithEdits(sample.masks, reportRevision?.strokes || EMPTY_STROKES),
      points: reportPoints,
    }
  }, [sample, reportRevision])

  function beginEdit() {
    setDraft({ points: originalPoints, strokes: originalStrokes })
    setMode('point')
    setTab('review')
  }

  function movePoint(key, point) {
    setActivePoint(key)
    setDraft((current) => current && ({ ...current, points: { ...current.points, [key]: boundPoint(point) } }))
  }

  function startBrush(point) {
    setOptions((current) => ({ ...current, bones: { ...current.bones, [brushBone]: true } }))
    setDraft((current) => current && ({
      ...current, strokes: [...current.strokes, { bone: brushBone, mode, radius: brushSize, points: [point] }],
    }))
  }

  function moveBrush(point) {
    setDraft((current) => {
      if (!current?.strokes.length) return current
      const last = current.strokes.at(-1)
      const previous = last.points.at(-1)
      if (Math.hypot(point.x - previous.x, point.y - previous.y) < 0.8) return current
      return { ...current, strokes: [...current.strokes.slice(0, -1), { ...last, points: [...last.points, point] }] }
    })
  }

  async function saveRevision() {
    if (savingRevision) return
    setSavingRevision(true)
    try {
      const revision = await mutate('revisions', { points, strokes, parentId: revisionId })
      setRevisionId(revision.id)
      setDraft(null)
      setTab('analysis')
      notify('Düzeltme yeni bir sürüm olarak kaydedildi.')
    } catch (error) { notify(error.message, true) } finally { setSavingRevision(false) }
  }

  async function addFeedback(message) {
    try { await mutate('feedback', { revisionId, message }); return true } catch (error) {
      notify(error.message, true)
      return false
    }
  }

  function newReport() {
    if (!access.report || pending || !sample || editing) return
    const useReference = experiment.sample && revisionId === 'base'
    setOpenReport({
      revisionId, revisionLabel, createdAt: new Date().toISOString(),
      experimentTitle: experiment.title, side: experiment.side, sourceName: experiment.sourceName,
      isExample: experiment.sample,
      templateVersion: reportReference.version,
      valueSource: useReference ? 'reference' : 'analysis',
      values: useReference ? { ...experiment.baseRun.referenceValues }
        : Object.fromEntries(ANGLES.map(({ key }) => [key, values[key]?.value ?? null])),
      note: '',
    })
  }

  function showReport() {
    if (savedReport) {
      setOpenReport({
        experimentTitle: experiment.title, side: experiment.side, sourceName: experiment.sourceName,
        valueSource: 'analysis', ...savedReport,
      })
    } else {
      newReport()
    }
  }

  async function saveReport(note) {
    const report = await mutate('reports', { revisionId: openReport.revisionId, note })
    setOpenReport(report)
    return report
  }

  async function downloadReport(report) {
    const file = await apiFile(studyPath + '/reports/' + report.id + '/pdf')
    downloadBlob(file, 'ortolab-olcum-raporu-v' + report.version + '.pdf')
    notify('PDF raporu indirildi.')
  }

  async function exportImage() {
    try {
      if (!access.download || !viewer.current) return
      await api(studyPath + '/exports/permission')
      downloadBlob(await viewer.current.exportImage(), 'ortolab-sonuc.png')
      setDialog(null)
      notify('Katmanlı görüntü indirildi.')
    } catch (error) {
      notify(error.message, true)
    }
  }

  async function exportDicom() {
    try {
      if (!access.dicom) return
      const file = await apiFile(studyPath + '/dicom')
      downloadBlob(file, experiment.sourceName)
      setDialog(null)
      notify('DICOM dosyası indirildi.')
    } catch (error) {
      notify(error.message, true)
    }
  }

  return (
    <main className="shell analysis-page">
      <a className="breadcrumb" href="#/deneyler"><ChevronLeft size={17} />Deneylere dön</a>
      <div className="analysis-heading">
        <div>
          <div className="analysis-title"><h1>{experiment.title}</h1><Status sample={experiment.sample} status={experiment.status} /></div>
          <p className="analysis-meta">
            <span><ScanLine size={15} />{sideLabel(experiment.side)}</span>
            <span><CalendarDays size={15} />{dateLabel(experiment.createdAt)}</span>
            <span>{experiment.sample ? 'Örnek veri' : experiment.sourceName}</span>
          </p>
        </div>
        <div className="analysis-actions">
          {access.manage && <button className="button button-secondary" onClick={() => setDialog('share')}><Share2 size={17} />Paylaş</button>}
          {(access.download || (access.dicom && !experiment.sample)) && (
            <button className="button button-secondary" onClick={() => setDialog('download')}><Download size={17} />İndir</button>
          )}
          {!pending && (access.report || savedReport) && (
            <button className="button button-primary" onClick={showReport} disabled={!sample || editing}><FileText size={17} />{savedReport ? 'Raporu aç' : 'Rapor oluştur'}</button>
          )}
        </div>
      </div>

      {pending && <div className="pending-notice"><ScanLine size={20} /><p>
        <strong>{experiment.status === 'failed' ? 'Analiz tamamlanamadı.' : experiment.modelConfigured ? 'Model çalışması bekleniyor.' : 'Model bağlantısı bekleniyor.'}</strong>
        {exampleAvailable && ' Aşağıdaki katmanlar örnek görüntüye ait.'}</p>
        {experiment.status === 'failed' && access.manage && <button className="button button-secondary button-small" onClick={async () => {
          try { await mutate('retry') } catch (error) { notify(error.message, true) }
        }}>Yeniden dene</button>}
      </div>}

      <div className="analysis-layout">
        <div className="viewer-column">
          <XrayViewer ref={viewer} sample={sample} masks={masks} points={points} options={options} measurements={values}
            selectedAngle={selectedAngle} activePoint={activePoint} editing={editing} mode={mode}
            onPointMove={movePoint} onBrushStart={startBrush} onBrushMove={moveBrush}
            loadingError={loadError} onRetry={() => setAttempt((value) => value + 1)} pending={pending}
            awaitingAnalysis={pending && !exampleAvailable} />
          {!pending && (
            <div className="viewer-actions">
              <label className="version-select"><GitBranch size={17} /><span>Analiz sürümü</span>
                <select aria-label="Analiz sürümü" value={revisionId} disabled={editing} onChange={(event) => setRevisionId(event.target.value)}>
                  <option value="base">{baseLabel}</option>
                  {experiment.revisions.map((revision) => <option key={revision.id} value={revision.id}>{revision.label}</option>)}
                </select>
              </label>
              {access.correct && !editing && <button className="button button-secondary button-small" onClick={beginEdit} disabled={!sample}><Pencil size={16} />Düzelt</button>}
            </div>
          )}
        </div>
        <aside className="inspector" aria-label="Analiz araçları">
          <div className="inspector-tabs" aria-label="Sonuç bölümü">
            <button className={tab === 'analysis' ? 'active' : ''} aria-pressed={tab === 'analysis'} onClick={() => setTab('analysis')} disabled={editing}>Analiz</button>
            <button className={tab === 'review' ? 'active' : ''} aria-pressed={tab === 'review'} onClick={() => setTab('review')}>İnceleme</button>
          </div>
          {tab === 'analysis' ? <>
            <Measurements values={values} selected={options.showLines ? selectedAngle : null} onSelect={(key) => {
              setSelectedAngle(key)
              setOptions((current) => ({ ...current, showLines: true }))
            }} />
            <Layers options={options} setOptions={setOptions} />
          </> : <>
            {editing && <Editor mode={mode} setMode={setMode} activePoint={activePoint} setActivePoint={setActivePoint}
              points={points} movePoint={movePoint} brushBone={brushBone} setBrushBone={setBrushBone} brushSize={brushSize} setBrushSize={setBrushSize}
              canUndo={strokes.length > originalStrokes.length}
              undo={() => setDraft((current) => ({ ...current, strokes: current.strokes.slice(0, -1) }))}
              dirty={dirty && !savingRevision} onCancel={() => { if (!savingRevision) setDraft(null) }} onSave={saveRevision} />}
            <Feedback key={revisionId} experiment={experiment} revisionId={revisionId} access={access} onSave={addFeedback} />
          </>}
        </aside>
      </div>

      {dialog === 'share' && access.manage && <ShareDialog experiment={experiment} onClose={() => setDialog(null)}
        onSave={async (email, permissions) => { await mutate('shares', { email, permissions }, 'PUT'); notify('Paylaşım izinleri güncellendi.') }}
        onRemove={async (id) => { await mutate('shares/' + id, undefined, 'DELETE'); notify('Paylaşım erişimi kaldırıldı.') }} />}
      {dialog === 'download' && <DownloadDialog experiment={experiment} access={access} onClose={() => setDialog(null)} onImage={exportImage} onDicom={exportDicom} />}
      {openReport && reportScene && (
        <ReportDialog key={openReport.id || 'new-report'} report={openReport} scene={reportScene} access={access}
          referenceFiguresAvailable={experiment.referenceFiguresAvailable}
          onClose={() => setOpenReport(null)} onSave={saveReport} onNew={newReport} onDownload={downloadReport} />
      )}
    </main>
  )
}

const EMPTY_STROKES = []
