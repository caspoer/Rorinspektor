// PNG-eksport i nettleseren: SVG -> <img> -> canvas -> data-URL.
// Resultatet kan legges direkte i jsPDF med doc.addImage(dataUrl, 'PNG', ...).

import { sketchToSvgString } from './render.js'

const MAX_CANVAS_PX = 4096
const LOAD_TIMEOUT_MS = 10000

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const image = new Image()
    const timer = setTimeout(() => {
      image.src = ''
      reject(new Error('Tidsavbrudd ved rendering av skisse.'))
    }, LOAD_TIMEOUT_MS)
    image.onload = () => {
      clearTimeout(timer)
      resolve(image)
    }
    image.onerror = () => {
      clearTimeout(timer)
      reject(new Error('Kunne ikke rendre skissen til bilde.'))
    }
    image.src = url
  })
}

/**
 * Returnerer { dataUrl, widthPx, heightPx }. widthPx begrenses til 4096 px for å holde
 * minnebruken nede på eldre Android-nettbrett.
 */
export async function sketchToPngDataUrl(sketch, { widthPx = 1600, showDraft = false, title = '' } = {}) {
  if (typeof document === 'undefined' || typeof Image === 'undefined') {
    throw new Error('PNG-eksport krever nettleser.')
  }
  const width = Math.max(200, Math.min(MAX_CANVAS_PX, Math.round(widthPx)))
  const svg = sketchToSvgString(sketch, { widthPx: width, showDraft, title })
  const blobUrl = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }))
  try {
    const image = await loadImage(blobUrl)
    const height = Math.min(MAX_CANVAS_PX, image.naturalHeight || Math.round(width / 2))
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Canvas 2D er ikke tilgjengelig.')
    context.fillStyle = '#FFFFFF'
    context.fillRect(0, 0, width, height)
    context.drawImage(image, 0, 0, width, height)
    return { dataUrl: canvas.toDataURL('image/png'), widthPx: width, heightPx: height }
  } finally {
    URL.revokeObjectURL(blobUrl)
  }
}
