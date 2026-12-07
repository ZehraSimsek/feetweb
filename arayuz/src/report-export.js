import { BONES } from './geometry'
import { paintScene } from './XrayViewer'

export function renderReportFigure(scene) {
  const canvas = document.createElement('canvas')
  canvas.width = 960
  canvas.height = 500
  const context = canvas.getContext('2d')
  context.fillStyle = '#10151e'
  context.fillRect(0, 0, canvas.width, canvas.height)
  context.scale(2, 2)
  context.translate(-25, -162)
  paintScene(context, {
    ...scene,
    options: {
      bones: Object.fromEntries(BONES.map(({ key }) => [key, true])),
      opacity: 40,
      showPoints: true,
      showLines: false,
      labels: false,
      glow: false,
    },
    selectedAngle: null,
    activePoint: null,
    scale: 1.1,
  })
  return canvas.toDataURL('image/jpeg', .93)
}
