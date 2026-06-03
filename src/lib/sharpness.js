// Sharpness scoring using mean absolute Laplacian on a downsampled grayscale.
// Higher score = sharper (more edge energy). Blurry frames score near zero.

const SAMPLE_W = 160

export function scoreCanvas(canvas) {
  const w = SAMPLE_W
  const h = Math.max(1, Math.round(canvas.height * (w / canvas.width)))
  const tmp = document.createElement('canvas')
  tmp.width = w
  tmp.height = h
  const ctx = tmp.getContext('2d', { willReadFrequently: true })
  ctx.drawImage(canvas, 0, 0, w, h)
  const { data } = ctx.getImageData(0, 0, w, h)

  const gray = new Uint8ClampedArray(w * h)
  for (let i = 0, j = 0; i < data.length; i += 4, j++) {
    gray[j] = (data[i] * 299 + data[i + 1] * 587 + data[i + 2] * 114) / 1000
  }

  let sum = 0
  let count = 0
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const c = gray[y * w + x]
      const lap = Math.abs(
        gray[(y - 1) * w + x] +
        gray[(y + 1) * w + x] +
        gray[y * w + (x - 1)] +
        gray[y * w + (x + 1)] -
        4 * c
      )
      sum += lap
      count++
    }
  }
  return count > 0 ? sum / count : 0
}

export async function scoreImage(img) {
  const w = SAMPLE_W
  const h = Math.max(1, Math.round(img.naturalHeight * (w / img.naturalWidth)))
  const tmp = document.createElement('canvas')
  tmp.width = w
  tmp.height = h
  tmp.getContext('2d').drawImage(img, 0, 0, w, h)
  return scoreCanvas(tmp)
}
