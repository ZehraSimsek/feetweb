import { forwardRef, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react'
import { Expand, Hand, Minimize, Minus, Plus, ScanLine } from 'lucide-react'
import { ANGLES, BONES, IMAGE_SIZE, POINTS, boundPoint } from './geometry'
import { drawAngleLines } from './angle-drawing'
import { IconButton } from './ui'

const MIN_ZOOM = 0.65
const MAX_ZOOM = 3.5

export function paintScene(context, { image, masks, points, options, selectedAngle, measurements, activePoint, scale }) {
  if (!image) return
  context.save()
  context.beginPath()
  context.rect(0, 0, IMAGE_SIZE, IMAGE_SIZE)
  context.clip()
  context.drawImage(image, 0, 0)
  context.globalAlpha = options.opacity / 100
  for (const bone of BONES) {
    if (!options.bones[bone.key]) continue
    context.shadowColor = bone.color
    context.shadowBlur = options.glow ? 9 : 0
    context.drawImage(masks[bone.key], 0, 0)
  }
  context.globalAlpha = 1
  context.shadowBlur = 0

  const visibleAngles = options.showLines ? ANGLES.filter(({ key }) => selectedAngle === 'all' || selectedAngle === key) : []
  for (const angle of visibleAngles) {
    drawAngleLines(context, angle, measurements[angle.key], scale, selectedAngle !== 'all')
  }
  if (options.showPoints || activePoint) {
    for (const { key, bone } of POINTS) {
      if (!options.showPoints && key !== activePoint) continue
      const point = points[key]
      if (!point) continue
      const isActive = activePoint === key
      const emphasized = visibleAngles.find(({ nodes }) => nodes.includes(key))
      const radius = (isActive ? 5.5 : emphasized ? 4.3 : 3.5) / scale
      context.beginPath()
      context.arc(point.x, point.y, radius, 0, Math.PI * 2)
      context.fillStyle = isActive ? '#fff1aa' : '#f5fcff'
      context.strokeStyle = isActive ? '#f4bd52' : emphasized ? emphasized.color : '#173649'
      context.lineWidth = (isActive || emphasized ? 2 : 1.5) / scale
      context.fill()
      context.stroke()
      if (isActive || options.labels) {
        context.font = '600 ' + 11 / scale + 'px Inter Variable, sans-serif'
        context.textBaseline = 'bottom'
        context.lineWidth = 2.7 / scale
        context.strokeStyle = '#111928'
        context.fillStyle = BONES.find((item) => item.key === bone).color
        context.strokeText(key, point.x + 6 / scale, point.y - 4 / scale)
        context.fillText(key, point.x + 6 / scale, point.y - 4 / scale)
      }
    }
  }
  context.restore()
}

const XrayViewer = forwardRef(function XrayViewer({
  sample, masks, points, options, measurements, selectedAngle, activePoint,
  editing, mode, onPointMove, onBrushStart, onBrushMove, loadingError, onRetry, pending, awaitingAnalysis,
}, ref) {
  const stageRef = useRef(null)
  const viewerRef = useRef(null)
  const canvasRef = useRef(null)
  const gesture = useRef(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [fit, setFit] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [full, setFull] = useState(false)
  const scale = Math.min(size.width / IMAGE_SIZE, size.height / (fit ? IMAGE_SIZE : 330)) * zoom
  const origin = {
    x: size.width / 2 - IMAGE_SIZE * scale / 2 + pan.x,
    y: size.height / 2 - (fit ? IMAGE_SIZE / 2 : 274) * scale + pan.y,
  }
  const scene = {
    image: sample?.image, masks, points, options, selectedAngle, measurements,
    activePoint: editing && mode === 'point' ? activePoint : null,
  }

  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      setSize({ width: entry.contentRect.width, height: entry.contentRect.height })
    })
    observer.observe(stageRef.current)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const update = () => setFull(document.fullscreenElement === viewerRef.current)
    document.addEventListener('fullscreenchange', update)
    return () => document.removeEventListener('fullscreenchange', update)
  }, [])

  useLayoutEffect(() => {
    const canvas = canvasRef.current
    if (!size.width || !size.height) return
    const ratio = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.round(size.width * ratio)
    canvas.height = Math.round(size.height * ratio)
    const context = canvas.getContext('2d')
    context.setTransform(ratio, 0, 0, ratio, 0, 0)
    context.fillStyle = '#10151e'
    context.fillRect(0, 0, size.width, size.height)
    if (scale) {
      context.translate(origin.x, origin.y)
      context.scale(scale, scale)
      paintScene(context, { ...scene, scale })
    }
  })

  useImperativeHandle(ref, () => ({
    exportImage: () => new Promise((resolve, reject) => {
      if (!sample) { reject(new Error('Görüntü henüz hazır değil.')); return }
      const canvas = document.createElement('canvas')
      canvas.width = IMAGE_SIZE
      canvas.height = IMAGE_SIZE
      paintScene(canvas.getContext('2d'), { ...scene, activePoint: null, scale: 1 })
      canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error('Görüntü dışa aktarılamadı.')), 'image/png')
    }),
  }))

  function localPoint(event) {
    const bounds = canvasRef.current.getBoundingClientRect()
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top }
  }

  function imagePoint(local) {
    return boundPoint({ x: (local.x - origin.x) / scale, y: (local.y - origin.y) / scale })
  }

  function start(event) {
    if (!sample || event.button !== 0) return
    const local = localPoint(event)
    const point = imagePoint(local)
    if (editing && (mode === 'paint' || mode === 'erase')) {
      if (
        local.x < origin.x || local.y < origin.y ||
        local.x >= origin.x + scale * IMAGE_SIZE || local.y >= origin.y + scale * IMAGE_SIZE
      ) return
      gesture.current = { type: 'brush' }
      onBrushStart(point)
    } else if (editing && mode === 'point') {
      let nearest = null
      let threshold = 11 / scale
      for (const { key } of POINTS) {
        const distance = Math.hypot(points[key].x - point.x, points[key].y - point.y)
        if (distance < threshold) {
          nearest = key
          threshold = distance
        }
      }
      gesture.current = nearest ? { type: 'point', key: nearest } : { type: 'pan', local, pan }
      if (nearest) onPointMove(nearest, points[nearest])
    } else {
      gesture.current = { type: 'pan', local, pan }
    }
    event.currentTarget.setPointerCapture(event.pointerId)
    setDragging(true)
  }

  function move(event) {
    const active = gesture.current
    if (!active) return
    const local = localPoint(event)
    if (active.type === 'pan') {
      setPan({ x: active.pan.x + local.x - active.local.x, y: active.pan.y + local.y - active.local.y })
    } else if (active.type === 'point') {
      onPointMove(active.key, imagePoint(local))
    } else {
      onBrushMove(imagePoint(local))
    }
  }

  function stop() {
    gesture.current = null
    setDragging(false)
  }

  function changeZoom(diff) {
    setZoom((current) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, current + diff)))
  }

  function resetFit() {
    setFit(true)
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }

  function toggleFull() {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {})
    else viewerRef.current.requestFullscreen?.().catch(() => {})
  }

  return (
    <section ref={viewerRef} className="viewer" aria-label="Röntgen görüntüleyici">
      <div className="viewer-toolbar">
        <div className="viewer-title"><span><ScanLine size={17} /></span><strong>Röntgen görüntüsü</strong></div>
        <div className="viewer-tools">
          <IconButton label="Uzaklaştır" onClick={() => changeZoom(-0.15)} disabled={zoom <= MIN_ZOOM}><Minus size={17} /></IconButton>
          <output aria-label="Yakınlaştırma">{Math.round(zoom * 100)}%</output>
          <IconButton label="Yakınlaştır" onClick={() => changeZoom(0.15)} disabled={zoom >= MAX_ZOOM}><Plus size={17} /></IconButton>
          <span className="tool-divider" />
          <IconButton label="Görüntüye sığdır" onClick={resetFit}><ScanLine size={17} /></IconButton>
          <IconButton label={full ? 'Tam ekrandan çık' : 'Tam ekran'} onClick={toggleFull}>
            {full ? <Minimize size={17} /> : <Expand size={17} />}
          </IconButton>
        </div>
      </div>
      <div ref={stageRef} className={'viewer-stage' + (editing ? ' viewer-editing' : '') + (dragging ? ' dragging' : '')}>
        <canvas
          ref={canvasRef}
          role="img"
          aria-label="Örnek ayak röntgeni, renklendirilmiş kemik maskeleri ve ölçüm noktaları"
          data-testid="xray-canvas"
          onPointerDown={start}
          onPointerMove={move}
          onPointerUp={stop}
          onPointerCancel={stop}
          onLostPointerCapture={stop}
        />
        {sample && <span className="viewer-tag">{pending ? 'Örnek önizleme' : 'Lateral görünüm'}</span>}
        {!sample && (
          <div className="viewer-loading">
            <ScanLine size={31} />
            <p>{loadingError || (awaitingAnalysis ? 'Katmanlar model sonucu hazır olduğunda görüntülenir.' : 'Görüntü katmanları yükleniyor…')}</p>
            {loadingError && <button className="button button-soft" onClick={onRetry}>Yeniden dene</button>}
          </div>
        )}
      </div>
      <div className="viewer-footer">
        <span><Hand size={14} />{editing ? 'Düzeltme modunda' : 'Görüntüyü sürükleyebilirsin'}</span>
        <span>512 × 512 piksel</span>
      </div>
    </section>
  )
})

export default XrayViewer
