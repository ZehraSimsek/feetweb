import { useEffect, useState } from 'react'
import { CircleCheck, CircleAlert, LoaderCircle, X } from 'lucide-react'
import AnalysisScreen from './AnalysisScreen'
import { api } from './api'
import { NewExperimentDialog } from './dialogs'
import { AppHeader, Dashboard, Landing, MissingExperiment, SignIn } from './screens'
import { IconButton } from './ui'

function currentPath() {
  return window.location.hash.slice(1) || '/'
}

function navigate(path) {
  window.location.hash = path
}

function Loading({ label }) {
  return <div className="empty-state shell"><LoaderCircle size={25} aria-hidden="true" /><p role="status">{label}</p></div>
}

export default function App() {
  const [path, setPath] = useState(currentPath)
  const [session, setSession] = useState(null)
  const [sessionError, setSessionError] = useState('')
  const [experiments, setExperiments] = useState([])
  const [detail, setDetail] = useState(null)
  const [detailError, setDetailError] = useState('')
  const [showNew, setShowNew] = useState(false)
  const [notice, setNotice] = useState(null)
  const profile = session?.user
  const example = path === '/ornek' || path === '/deney/ornek-002'
  const experimentId = !example && path.startsWith('/deney/') ? path.slice('/deney/'.length) : null
  const canOpenExample = Boolean(session?.exampleAvailable && (profile || session?.demoAvailable))

  useEffect(() => {
    const changed = () => { setPath(currentPath()); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', changed)
    let active = true
    api('/auth/session').then((result) => { if (active) setSession(result) })
      .catch((error) => { if (active) setSessionError(error.message) })
    return () => { active = false; window.removeEventListener('hashchange', changed) }
  }, [])

  useEffect(() => {
    if (!example || !canOpenExample) return
    let active = true
    async function openExample() {
      const signedIn = profile ? session : await api('/auth/demo', { method: 'POST' })
      const result = await api('/experiments/example', { method: 'POST' })
      if (active) {
        setSession(signedIn)
        navigate('/deney/' + result.id)
      }
    }
    openExample().catch((error) => {
      if (active) { setNotice({ message: error.message, error: true }); navigate('/deneyler') }
    })
    return () => { active = false }
  }, [example, canOpenExample, session, profile])

  useEffect(() => {
    if (!profile || experimentId || example || ['/', '/giris'].includes(path)) return
    let active = true
    api('/experiments').then((items) => { if (active) setExperiments(items) })
      .catch((error) => { if (active) setNotice({ message: error.message, error: true }) })
    return () => { active = false }
  }, [profile, experimentId, example, path])

  useEffect(() => {
    if (!profile || !experimentId) return
    let active = true
    setDetailError('')
    api('/experiments/' + experimentId).then((study) => { if (active) setDetail(study) })
      .catch((error) => { if (active) setDetailError(error.message) })
    return () => { active = false }
  }, [profile, experimentId])

  useEffect(() => {
    if (!profile || !experimentId || detail?.id !== experimentId || !detail.modelConfigured ||
        !['pending', 'processing'].includes(detail.status)) return
    let active = true
    const poll = setInterval(() => {
      api('/experiments/' + experimentId).then((study) => { if (active) setDetail(study) })
        .catch((error) => { if (active && error.status === 404) setDetailError(error.message) })
    }, 2500)
    return () => { active = false; clearInterval(poll) }
  }, [profile, experimentId, detail?.id, detail?.modelConfigured, detail?.status])

  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(null), 4400)
    return () => clearTimeout(timer)
  }, [notice])

  async function authenticate(mode, form) {
    const result = await api('/auth/' + mode, { method: 'POST', body: form })
    setSession(result)
    if (!example && !experimentId) navigate('/deneyler')
  }

  async function signOut() {
    try {
      await api('/auth/logout', { method: 'POST' })
      setShowNew(false)
      setExperiments([])
      setDetail(null)
      setSession((current) => ({ ...current, user: null }))
      navigate('/giris')
    } catch (error) {
      setNotice({ message: error.message, error: true })
    }
  }

  async function createExperiment(file, side) {
    const form = new FormData()
    form.set('dicom', file)
    form.set('side', side)
    const experiment = await api('/experiments', { method: 'POST', body: form })
    setShowNew(false)
    navigate('/deney/' + experiment.id)
    setNotice({ message: 'Deney kaydedildi.' })
  }

  async function mutate(route, body, method = 'POST') {
    const result = await api('/experiments/' + experimentId + '/' + route, { method, body })
    const refreshed = await api('/experiments/' + experimentId)
    setDetail(refreshed)
    return result
  }

  if (sessionError) return <MissingExperiment message={sessionError} retry />
  if (!session) return <Loading label="Oturum kontrol ediliyor…" />
  if (path === '/') return <Landing profile={profile} exampleAvailable={canOpenExample} />
  if (example && !session.exampleAvailable) return <MissingExperiment message="Bu kurulumda örnek vaka hazır değil." />
  if (example && canOpenExample) return <Loading label="Örnek deney açılıyor…" />
  if (path === '/giris' || !profile) {
    return <SignIn onAuthenticate={authenticate} demoAvailable={session.demoAvailable} registrationAvailable={session.registrationAvailable} />
  }

  return (
    <>
      <AppHeader profile={profile} onSignOut={signOut} />
      {experimentId
        ? detailError ? <MissingExperiment message={detailError} />
          : detail?.id === experimentId ? <AnalysisScreen key={experimentId} experiment={detail} access={detail.access}
            exampleAvailable={session.exampleAvailable}
            mutate={mutate} notify={(message, error = false) => setNotice({ message, error })} />
            : <Loading label="Deney yükleniyor…" />
        : <Dashboard key={profile.id} profile={profile} experiments={experiments} exampleAvailable={session.exampleAvailable}
          onNew={() => setShowNew(true)} onOpen={(id) => navigate('/deney/' + id)} />}
      {showNew && <NewExperimentDialog onClose={() => setShowNew(false)} onCreate={createExperiment} />}
      {notice && <div className={'toast' + (notice.error ? ' toast-error' : '')} role={notice.error ? 'alert' : 'status'}>
        {notice.error ? <CircleAlert size={20} /> : <CircleCheck size={20} />}
        <span>{notice.message}</span><IconButton label="Bildirimi kapat" onClick={() => setNotice(null)}><X size={16} /></IconButton>
      </div>}
    </>
  )
}
