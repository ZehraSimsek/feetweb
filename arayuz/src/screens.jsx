import { useEffect, useRef, useState } from 'react'
import {
  ChevronDown, Folder, FolderOpen, ImageIcon, Layers3, LayoutGrid,
  LogOut, Plus, ScanLine, Search, Share2, ShieldCheck, Users,
} from 'lucide-react'
import { dateLabel, sideLabel } from './demo-data'
import { angleData, IMAGE_URL, loadExample } from './geometry'
import { Avatar, Brand, DemoPill, Status } from './ui'
import { paintScene } from './XrayViewer'

function LandingImage() {
  const canvas = useRef(null)
  const [ready, setReady] = useState(false)
  useEffect(() => {
    let live = true
    loadExample().then((sample) => {
      if (!live || !canvas.current) return
      const context = canvas.current.getContext('2d')
      context.fillStyle = '#10151e'
      context.fillRect(0, 0, 960, 620)
      context.translate(10, -191)
      context.scale(1.9, 1.9)
      paintScene(context, {
        ...sample,
        options: {
          opacity: 43, bones: { c: true, t: true, m1: true, m5: true, n: true },
          glow: true, showLines: true, showPoints: true,
        },
        selectedAngle: 'CPA',
        measurements: angleData(sample.points),
        scale: 1.9,
      })
      setReady(true)
    }).catch(() => {})
    return () => { live = false }
  }, [])

  return (
    <figure className="landing-image">
      <div className="landing-image-top"><ScanLine size={17} />Örnek röntgen incelemesi</div>
      <div className="landing-visual">
        {!ready && <img src={IMAGE_URL} alt="Örnek lateral ayak röntgeni" />}
        <canvas ref={canvas} width="960" height="620" className={ready ? 'visible' : ''} aria-hidden="true" />
      </div>
      <figcaption><span><Layers3 size={15} />5 kemik maskesi</span><span>12 ölçüm noktası</span></figcaption>
    </figure>
  )
}

export function Landing({ profile, exampleAvailable }) {
  return (
    <div className="landing">
      <header className="landing-header shell">
        <Brand />
        <a className="button button-secondary" href={profile ? '#/deneyler' : '#/giris'}>
          {profile ? 'Deneylerime dön' : 'Giriş yap'}
        </a>
      </header>
      <main className="shell">
        <section className={'landing-hero' + (exampleAvailable ? '' : ' landing-hero-sign-in')}>
          <div className="hero-copy">
            <p className="eyebrow">Röntgen inceleme çalışma alanı</p>
            <h1>Ayak röntgenlerini<br className="desktop-break" /> tek ekranda incele.</h1>
            <p className="hero-description">DICOM yükle, kemik maskelerini ve ölçümleri görüntüle. Sonuçları ekibinle incele ve raporla.</p>
            <div className="hero-actions">
              <a className="button button-primary" href={profile ? '#/deneyler' : '#/giris'}>{profile ? 'Deneylerim' : 'Giriş yap'}</a>
              {exampleAvailable && <a className="button button-secondary" href="#/ornek"><ImageIcon size={17} />Örnek sonucu aç</a>}
            </div>
          </div>
          {exampleAvailable && <LandingImage />}
        </section>
        <section className="landing-flow" aria-label="Deney akışı">
          <div><span className="feature-icon"><ScanLine size={21} /></span><div><h2>DICOM yükle</h2><p>Görüntüyü ekle ve ayak tarafını seç.</p></div></div>
          <div><span className="feature-icon"><Layers3 size={21} /></span><div><h2>Katmanları incele</h2><p>Röntgen üzerinde maskeleri ve açıları aç veya gizle.</p></div></div>
          <div><span className="feature-icon"><Users size={21} /></span><div><h2>Ekibinle paylaş</h2><p>İnceleme, düzeltme ve indirme izinlerini yönet.</p></div></div>
        </section>
      </main>
    </div>
  )
}

export function SignIn({ onAuthenticate, demoAvailable, registrationAvailable }) {
  const [register, setRegister] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event) {
    event.preventDefault()
    if (busy) return
    const values = Object.fromEntries(new FormData(event.currentTarget))
    setBusy(true)
    setError('')
    try {
      await onAuthenticate(register ? 'register' : 'login', values)
    } catch (error) {
      setError(error.message)
      setBusy(false)
    }
  }
  return (
    <div className="sign-in">
      <header className="landing-header shell"><Brand /><a className="quiet-link" href="#/">Ana sayfa</a></header>
      <main className="sign-in-main">
        <form className="sign-in-card" onSubmit={submit}>
          <span className="feature-icon"><ShieldCheck size={25} /></span>
          <h1>{register ? 'Hesap oluştur' : 'Giriş yap'}</h1>
          <div className="auth-fields">
            {register && <label>Ad soyad<input name="name" autoComplete="name" maxLength={80} required /></label>}
            <label>E-posta<input name="email" type="email" autoComplete="email" maxLength={254} required /></label>
            <label>Parola<input name="password" type="password" autoComplete={register ? 'new-password' : 'current-password'}
              minLength={register ? 15 : 1} maxLength={128} required />{register && <small>En az 15 karakter</small>}</label>
          </div>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button type="submit" className="button button-primary sign-in-submit" disabled={busy}>
            {busy ? 'İşleniyor…' : register ? 'Hesap oluştur' : 'Oturumu aç'}
          </button>
          {registrationAvailable && <button type="button" className="quiet-link auth-switch" disabled={busy} onClick={() => { setRegister(!register); setError('') }}>
            {register ? 'Mevcut hesabımla giriş yap' : 'Yeni hesap oluştur'}
          </button>}
          {demoAvailable && <a className="button button-secondary sign-in-submit" href="#/ornek">Örnek deneyle devam et</a>}
        </form>
      </main>
    </div>
  )
}

export function AppHeader({ profile, onSignOut }) {
  return (
    <header className="app-header">
      <div className="shell header-inner">
        <Brand href="#/deneyler" />
        <a href="#/deneyler" className="workspace-link"><LayoutGrid size={16} />Deneyler</a>
        <div className="header-account">
          {profile.demo && <DemoPill />}
          <details className="account-menu">
            <summary aria-label="Hesap menüsü"><Avatar profile={profile} /><span>{profile.name}</span><ChevronDown size={15} /></summary>
            <div className="account-popover">
              <div><strong>{profile.name}</strong><span>{profile.email || 'Örnek oturum'}</span></div>
              <button type="button" onClick={onSignOut}><LogOut size={16} />Oturumu kapat</button>
            </div>
          </details>
        </div>
      </div>
    </header>
  )
}

export function Dashboard({ experiments, profile, exampleAvailable, onNew, onOpen }) {
  const owned = experiments.filter((experiment) => experiment.ownerId === profile.id)
  const shared = experiments.filter((experiment) => experiment.ownerId !== profile.id)
  const [tab, setTab] = useState(owned.length ? 'mine' : 'shared')
  const [term, setTerm] = useState('')
  const list = tab === 'mine' ? owned : shared
  const search = term.trim().toLocaleLowerCase('tr-TR')
  const visible = list
    .filter(({ title, sourceName }) => (title + ' ' + sourceName).toLocaleLowerCase('tr-TR').includes(search))
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt))

  return (
    <main className="shell dashboard">
      <div className="page-heading">
        <div><h1>Deneyler</h1><p>Röntgen deneylerini aç, incele ve paylaş.</p></div>
        <div className="analysis-actions">
          {exampleAvailable && !owned.some((experiment) => experiment.sample) && <a className="button button-secondary" href="#/ornek"><ImageIcon size={17} />Örnek deney</a>}
          <button className="button button-primary" onClick={onNew}><Plus size={19} />Yeni deney</button>
        </div>
      </div>
      <section className="library-card" aria-label="Deney listesi">
        <div className="library-toolbar">
          <div className="library-tabs" aria-label="Deney filtresi">
            <button className={tab === 'mine' ? 'active' : ''} aria-pressed={tab === 'mine'} onClick={() => setTab('mine')}>
              <Folder size={17} />Deneylerim <span>{owned.length}</span>
            </button>
            <button className={tab === 'shared' ? 'active' : ''} aria-pressed={tab === 'shared'} onClick={() => setTab('shared')}>
              <Users size={17} />Benimle paylaşılanlar <span>{shared.length}</span>
            </button>
          </div>
          <label className="search-control"><Search size={18} /><input value={term} onChange={(event) => setTerm(event.target.value)} placeholder="Deney ara" aria-label="Deney ara" /></label>
        </div>
        {visible.length ? (
          <div className="experiment-table-wrap">
            <table className="experiment-table">
              <thead><tr><th>Deney adı</th><th>Durum</th><th>Taraf</th><th>Tarih</th><th><span className="sr-only">Aç</span></th></tr></thead>
              <tbody>
                {visible.map((experiment) => (
                  <tr key={experiment.id}>
                    <td>
                      <a href={'#/deney/' + experiment.id} className="experiment-name" onClick={(event) => { event.preventDefault(); onOpen(experiment.id) }}>
                        {experiment.sample
                          ? <img className="experiment-thumb" src={IMAGE_URL} alt="" />
                          : <span className="experiment-thumb experiment-file"><ScanLine size={20} /></span>}
                        <span><strong>{experiment.title}</strong><small>{experiment.sample ? 'Örnek veri' : experiment.sourceName}</small></span>
                      </a>
                    </td>
                    <td><Status sample={experiment.sample} status={experiment.status} /></td>
                    <td>{sideLabel(experiment.side)}</td>
                    <td>{dateLabel(experiment.createdAt)}</td>
                    <td><button className="button button-secondary button-small" onClick={() => onOpen(experiment.id)}><FolderOpen size={15} />Aç</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state">
            <span className="feature-icon">{tab === 'shared' ? <Share2 size={23} /> : <FolderOpen size={23} />}</span>
            <h2>{search ? 'Aramaya uygun deney bulunamadı' : tab === 'shared' ? 'Paylaşılan deney yok' : 'Henüz bir deney yok'}</h2>
            {search && <button className="button button-secondary" onClick={() => setTerm('')}>Aramayı temizle</button>}
            {!search && tab === 'mine' && <button className="button button-primary" onClick={onNew}><Plus size={17} />Yeni deney</button>}
          </div>
        )}
      </section>
    </main>
  )
}

export function MissingExperiment({ message, retry }) {
  return (
    <main className="shell">
      <div className="empty-state missing"><span className="feature-icon"><Folder size={25} /></span><h1>Deneye erişilemiyor</h1>
        {message && <p className="muted">{message}</p>}
        {retry ? <button className="button button-primary" onClick={() => window.location.reload()}>Yeniden dene</button>
          : <a className="button button-primary" href="#/deneyler">Deneylere dön</a>}
      </div>
    </main>
  )
}
