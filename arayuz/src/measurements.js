export const BONES = [
  { key: 't', label: 'Talus', color: '#a78bfa' },
  { key: 'c', label: 'Kalkaneus', color: '#f4b66d' },
  { key: 'm1', label: '1. metatars', color: '#55cbed' },
  { key: 'm5', label: '5. metatars', color: '#f486bc' },
  { key: 'n', label: 'Naviküler', color: '#6bd7a4' },
]

export const POINTS = [
  ...[1, 2, 3, 4].map((n) => ({ key: 'pt' + n, bone: 't', file: 'pt/' + n })),
  ...[1, 2].map((n) => ({ key: 'pc' + n, bone: 'c', file: 'pc/' + n })),
  ...[1, 2, 3, 4].map((n) => ({ key: 'pmo' + n, bone: 'm1', file: 'pm1/' + n })),
  ...[1, 2].map((n) => ({ key: 'pms' + n, bone: 'm5', file: 'pm5/' + n })),
]

export const ANGLES = [
  { key: 'CPA', label: 'Kalkaneal eğim açısı', color: '#76e4ca', nodes: ['pc1', 'pc2', 'pms2'] },
  { key: 'C5MA', label: 'Kalkaneus–5. metatars', color: '#ffc085', nodes: ['pc1', 'pc2', 'pms1', 'pms2'] },
  { key: 'LTCA', label: 'Lateral talokalkaneal açı', color: '#b5a7ff', nodes: ['pt1', 'pt2', 'pt3', 'pt4', 'pc1', 'pc2'] },
  { key: 'T1MA', label: 'Talus–1. metatars', color: '#8ad7fb', nodes: ['pt1', 'pt2', 'pt3', 'pt4', 'pmo1', 'pmo2', 'pmo3', 'pmo4'] },
]

function midpoint(a, b) {
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
}

function lineAngle([a, b], [c, d]) {
  const ux = b.x - a.x
  const uy = b.y - a.y
  const vx = d.x - c.x
  const vy = d.y - c.y
  const lengths = Math.hypot(ux, uy) * Math.hypot(vx, vy)
  if (lengths === 0) return null
  const product = Math.abs(ux * vx + uy * vy) / lengths
  return Math.acos(Math.min(1, product)) * 180 / Math.PI
}

export function angleData(points) {
  if (!points) return {}
  const { pc1, pc2, pms1, pms2, pt1, pt2, pt3, pt4, pmo1, pmo2, pmo3, pmo4 } = points
  const calcaneus = [pc1, pc2]
  const talus = [midpoint(pt1, pt2), midpoint(pt3, pt4)]
  const first = [midpoint(pmo1, pmo2), midpoint(pmo3, pmo4)]
  const fifth = [pms1, pms2]
  const lines = {
    CPA: [calcaneus, [pc1, pms2]],
    C5MA: [calcaneus, fifth],
    LTCA: [talus, calcaneus],
    T1MA: [talus, first],
  }
  return Object.fromEntries(Object.entries(lines).map(([key, segments]) => {
    const acute = lineAngle(...segments)
    return [key, { segments, value: key === 'C5MA' && acute !== null ? 180 - acute : acute }]
  }))
}

const degreeNumber = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

export function degreeLabel(value) {
  return value == null ? '—' : degreeNumber.format(value) + '°'
}
