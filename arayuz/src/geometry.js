export const IMAGE_SIZE = 512
export const EXAMPLE_ASSETS = '/api/example-assets/'
export const IMAGE_URL = EXAMPLE_ASSETS + 'ornek/x.jpg'

import { BONES, POINTS } from './measurements.js'
export { BONES, POINTS, ANGLES, angleData, degreeLabel } from './measurements.js'

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => {
      if (image.naturalWidth === IMAGE_SIZE && image.naturalHeight === IMAGE_SIZE) resolve(image)
      else reject(new Error('Örnek görüntü boyutu beklenen değerle eşleşmiyor.'))
    }
    image.onerror = () => reject(new Error('Örnek görüntü katmanları yüklenemedi.'))
    image.src = url
  })
}

function makeCanvas() {
  const canvas = document.createElement('canvas')
  canvas.width = IMAGE_SIZE
  canvas.height = IMAGE_SIZE
  return canvas
}

function maskPixels(image) {
  const canvas = makeCanvas()
  const context = canvas.getContext('2d', { willReadFrequently: true })
  context.drawImage(image, 0, 0)
  return context.getImageData(0, 0, IMAGE_SIZE, IMAGE_SIZE)
}

function colorMask(image, color) {
  const pixels = maskPixels(image)
  const red = parseInt(color.slice(1, 3), 16)
  const green = parseInt(color.slice(3, 5), 16)
  const blue = parseInt(color.slice(5, 7), 16)
  for (let i = 0; i < pixels.data.length; i += 4) {
    pixels.data[i + 3] = pixels.data[i] > 127 ? 255 : 0
    pixels.data[i] = red
    pixels.data[i + 1] = green
    pixels.data[i + 2] = blue
  }
  const canvas = makeCanvas()
  canvas.getContext('2d').putImageData(pixels, 0, 0)
  return canvas
}

function centroid(image) {
  const { data } = maskPixels(image)
  let total = 0
  let x = 0
  let y = 0
  for (let pixel = 0; pixel < data.length / 4; pixel += 1) {
    if (data[pixel * 4] <= 127) continue
    x += pixel % IMAGE_SIZE
    y += Math.floor(pixel / IMAGE_SIZE)
    total += 1
  }
  if (!total) throw new Error('Bir örnek nokta maskesi boş.')
  return { x: x / total, y: y / total }
}

let samplePromise
export function loadExample() {
  const base = EXAMPLE_ASSETS + 'ornek/'
  if (!samplePromise) {
    samplePromise = Promise.all([
      loadImage(IMAGE_URL),
      Promise.all(BONES.map(async ({ key, color }) => [key, colorMask(await loadImage(base + 'kemk/' + key + '.jpg'), color)])),
      Promise.all(POINTS.map(async ({ key, file }) => [key, centroid(await loadImage(base + 'kp/' + file + '.jpg'))])),
    ]).then(([image, masks, points]) => ({
      image,
      masks: Object.fromEntries(masks),
      points: Object.fromEntries(points),
    })).catch((error) => {
      samplePromise = undefined
      throw error
    })
  }
  return samplePromise
}

export async function loadAnalysis(run) {
  const [image, masks] = await Promise.all([
    loadImage(run.imageUrl),
    Promise.all(BONES.map(async ({ key, color }) => [key, colorMask(await loadImage(run.maskUrls[key]), color)])),
  ])
  return { image, masks: Object.fromEntries(masks), points: run.points }
}

export function masksWithEdits(baseMasks, strokes) {
  if (!strokes.length) return baseMasks
  const masks = { ...baseMasks }
  for (const bone of BONES) {
    const edits = strokes.filter((stroke) => stroke.bone === bone.key)
    if (!edits.length) continue
    const canvas = makeCanvas()
    const context = canvas.getContext('2d')
    context.drawImage(baseMasks[bone.key], 0, 0)
    context.lineJoin = 'round'
    context.lineCap = 'round'
    context.strokeStyle = bone.color
    context.fillStyle = bone.color
    for (const edit of edits) {
      context.globalCompositeOperation = edit.mode === 'erase' ? 'destination-out' : 'source-over'
      context.lineWidth = edit.radius * 2
      const [first, ...rest] = edit.points
      context.beginPath()
      if (!rest.length) {
        context.arc(first.x, first.y, edit.radius, 0, Math.PI * 2)
        context.fill()
      } else {
        context.moveTo(first.x, first.y)
        rest.forEach(({ x, y }) => context.lineTo(x, y))
        context.stroke()
      }
    }
    masks[bone.key] = canvas
  }
  return masks
}

export function boundPoint({ x, y }) {
  return {
    x: Math.max(0, Math.min(IMAGE_SIZE - 1, x)),
    y: Math.max(0, Math.min(IMAGE_SIZE - 1, y)),
  }
}
