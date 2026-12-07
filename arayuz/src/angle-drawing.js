import { degreeLabel, IMAGE_SIZE } from './geometry'

function vector(start, end) {
  return { x: end.x - start.x, y: end.y - start.y }
}

function cross(a, b) {
  return a.x * b.y - a.y * b.x
}

function dot(a, b) {
  return a.x * b.x + a.y * b.y
}

function along(origin, direction, length) {
  return { x: origin.x + direction.x * length, y: origin.y + direction.y * length }
}

function unit(start, end) {
  const delta = vector(start, end)
  const length = Math.hypot(delta.x, delta.y)
  return { x: delta.x / length, y: delta.y / length }
}

function reverse(direction) {
  return { x: -direction.x, y: -direction.y }
}

function intersection([a, b], [c, d]) {
  const first = unit(a, b)
  const second = unit(c, d)
  const determinant = cross(first, second)
  if (Math.abs(determinant) < 1e-6) return null
  return along(a, first, cross(vector(a, c), second) / determinant)
}

function nearSegment(vertex, [start, end]) {
  const direction = unit(start, end)
  const projection = dot(vector(start, vertex), direction)
  const length = Math.hypot(end.x - start.x, end.y - start.y)
  return along(start, direction, Math.max(0, Math.min(projection, length)))
}

export function describeAngle(key, measurement) {
  if (measurement?.value == null) return null
  const [firstSegment, secondSegment] = measurement.segments
  const firstAxis = unit(...firstSegment)
  const secondAxis = unit(...secondSegment)
  let firstRay = key === 'C5MA' ? reverse(firstAxis) : firstAxis
  let secondRay = dot(firstAxis, secondAxis) < 0 ? reverse(secondAxis) : secondAxis
  const vertex = intersection(firstSegment, secondSegment)
  if (key === 'LTCA' && vertex) {
    const reach = (segment, ray) => Math.max(0, ...segment.map((point) => dot(vector(vertex, point), ray)))
    const positive = reach(firstSegment, firstRay) + reach(secondSegment, secondRay)
    const negative = reach(firstSegment, reverse(firstRay)) + reach(secondSegment, reverse(secondRay))
    if (negative > positive) {
      firstRay = reverse(firstRay)
      secondRay = reverse(secondRay)
    }
  }
  const start = Math.atan2(firstRay.y, firstRay.x)
  const sweep = Math.atan2(cross(firstRay, secondRay), dot(firstRay, secondRay))
  const extensions = vertex ? measurement.segments.map((segment) => [vertex, nearSegment(vertex, segment)]) : []
  const usableVertex = vertex && vertex.x > 26 && vertex.y > 26 &&
    vertex.x < IMAGE_SIZE - 26 && vertex.y < IMAGE_SIZE - 26 &&
    extensions.every(([a, b]) => Math.hypot(b.x - a.x, b.y - a.y) < 125)

  if (usableVertex) {
    return { vertex, extensions, start, sweep, rays: [firstRay, secondRay], segments: measurement.segments }
  }

  return {
    vertex: null,
    extensions: [],
    start,
    sweep,
    segments: measurement.segments.map(([a, b]) => {
      const direction = unit(a, b)
      return [along(a, direction, -14), along(b, direction, 14)]
    }),
  }
}

function strokeSegments(context, segments) {
  context.beginPath()
  for (const [a, b] of segments) {
    context.moveTo(a.x, a.y)
    context.lineTo(b.x, b.y)
  }
  context.stroke()
}

function paths(context, segments, color, scale, dashed = false) {
  if (!segments.length) return
  context.setLineDash(dashed ? [5 / scale, 4 / scale] : [])
  context.strokeStyle = '#111b24'
  context.lineWidth = (dashed ? 3 : 4) / scale
  strokeSegments(context, segments)
  context.strokeStyle = color
  context.lineWidth = (dashed ? 1.45 : 2.05) / scale
  strokeSegments(context, segments)
  context.setLineDash([])
}

function arc(context, vertex, radius, start, sweep) {
  context.beginPath()
  context.arc(vertex.x, vertex.y, radius, start, start + sweep, sweep < 0)
  context.stroke()
}

function label(context, text, vertex, direction, radius, color, scale) {
  const fontSize = Math.max(8, 12.5 / scale)
  context.font = '650 ' + fontSize + 'px Inter Variable, sans-serif'
  context.textBaseline = 'middle'
  const width = context.measureText(text).width + fontSize * 1.1
  const height = fontSize * 1.62
  const extent = (width * Math.abs(direction.x) + height * Math.abs(direction.y)) / 2
  const center = along(vertex, direction, radius + extent + 7)
  const x = Math.min(IMAGE_SIZE - width - 6, Math.max(6, center.x - width / 2))
  const y = Math.min(IMAGE_SIZE - height - 6, Math.max(6, center.y - height / 2))
  context.fillStyle = '#12232df0'
  context.beginPath()
  context.roundRect(x, y, width, height, 4)
  context.fill()
  context.fillStyle = color
  context.fillText(text, x + fontSize * .55, y + height / 2)
}

function parallelGuide(context, angle, degrees, sweep) {
  const x = 365
  const y = 183
  context.fillStyle = '#12232df2'
  context.strokeStyle = '#516976'
  context.lineWidth = 1
  context.beginPath()
  context.roundRect(x, y, 129, 66, 6)
  context.fill()
  context.stroke()
  context.font = '650 9px Inter Variable, sans-serif'
  context.textBaseline = 'middle'
  context.fillStyle = angle.color
  context.fillText(angle.key + '  ' + degreeLabel(degrees), x + 7, y + 9)
  context.font = '500 8px Inter Variable, sans-serif'
  context.fillStyle = '#e2eaef'
  context.fillText('Paralel taşıma', x + 7, y + 19)

  const vertex = { x: x + 11, y: y + 43 }
  const half = Math.abs(sweep) / 2
  const length = Math.min(105, 17 / Math.max(.13, Math.sin(half)))
  const end = (direction) => along(vertex, { x: Math.cos(direction), y: Math.sin(direction) }, length)
  context.strokeStyle = angle.color
  context.lineWidth = 1.15
  strokeSegments(context, [[vertex, end(-half)], [vertex, end(half)]])
  arc(context, vertex, length * .72, -half, half * 2)
}

export function drawAngleLines(context, angle, measurement, scale, showLabel) {
  const drawing = describeAngle(angle.key, measurement)
  if (!drawing) return
  context.save()
  context.lineCap = 'round'
  context.lineJoin = 'round'
  if (drawing.vertex) {
    const { vertex, start, sweep } = drawing
    const radius = angle.key === 'C5MA' ? 23 : 29
    const continuations = drawing.rays.flatMap((ray, index) => {
      const end = Math.max(0, ...drawing.segments[index].map((point) => dot(vector(vertex, point), ray)))
      return end < radius + 4 ? [[along(vertex, ray, end), along(vertex, ray, radius + 4)]] : []
    })
    paths(context, [...drawing.extensions, ...continuations], angle.color, scale, true)
    paths(context, drawing.segments, angle.color, scale)
    context.strokeStyle = '#111b24'
    context.lineWidth = 3.5 / scale
    arc(context, vertex, radius, start, sweep)
    context.strokeStyle = angle.color
    context.lineWidth = 1.8 / scale
    arc(context, vertex, radius, start, sweep)
    if (showLabel) {
      const direction = start + sweep / 2
      label(context, angle.key + '  ' + degreeLabel(measurement.value), vertex,
        { x: Math.cos(direction), y: Math.sin(direction) }, radius, angle.color, scale)
    }
  } else {
    paths(context, drawing.segments, angle.color, scale)
    if (showLabel) parallelGuide(context, angle, measurement.value, drawing.sweep)
  }
  context.restore()
}
