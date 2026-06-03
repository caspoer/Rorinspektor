// Pure-JS MJPEG AVI frame extractor (no dependencies)
// Handles RIFF/AVI containers with MJPEG-encoded video streams
import { scoreCanvas } from './sharpness.js'

const CANDIDATES_PER_INTERVAL = 4

function readFourCC(view, offset) {
  return String.fromCharCode(
    view.getUint8(offset), view.getUint8(offset + 1),
    view.getUint8(offset + 2), view.getUint8(offset + 3)
  )
}

function readU32LE(view, offset) {
  return view.getUint32(offset, true)
}

function findChunk(view, startOffset, endOffset, fourcc) {
  let pos = startOffset
  while (pos + 8 <= endOffset) {
    const cc = readFourCC(view, pos)
    const size = readU32LE(view, pos + 4)
    if (cc === fourcc) return { offset: pos + 8, size }
    pos += 8 + size + (size & 1) // pad to even
  }
  return null
}

function base64FromBytes(bytes) {
  let binary = ''
  const len = bytes.length
  for (let i = 0; i < len; i++) binary += String.fromCharCode(bytes[i])
  return btoa(binary)
}

// Standard JPEG Huffman tables — MJPEG-in-AVI commonly omits these.
// Sequence is two DC + two AC tables (luminance + chrominance).
const STANDARD_DHT = new Uint8Array([
  0xFF, 0xC4, 0x01, 0xA2,
  // DC luminance (00)
  0x00, 0x00, 0x01, 0x05, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
  0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B,
  // DC chrominance (01)
  0x01, 0x00, 0x03, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00,
  0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B,
  // AC luminance (10)
  0x10, 0x00, 0x02, 0x01, 0x03, 0x03, 0x02, 0x04, 0x03, 0x05, 0x05, 0x04, 0x04, 0x00, 0x00, 0x01, 0x7D,
  0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
  0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xA1, 0x08, 0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0,
  0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0A, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28,
  0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
  0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
  0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
  0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7,
  0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5,
  0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2,
  0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8,
  0xF9, 0xFA,
  // AC chrominance (11)
  0x11, 0x00, 0x02, 0x01, 0x02, 0x04, 0x04, 0x03, 0x04, 0x07, 0x05, 0x04, 0x04, 0x00, 0x01, 0x02, 0x77,
  0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05, 0x21, 0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71,
  0x13, 0x22, 0x32, 0x81, 0x08, 0x14, 0x42, 0x91, 0xA1, 0xB1, 0xC1, 0x09, 0x23, 0x33, 0x52, 0xF0,
  0x15, 0x62, 0x72, 0xD1, 0x0A, 0x16, 0x24, 0x34, 0xE1, 0x25, 0xF1, 0x17, 0x18, 0x19, 0x1A, 0x26,
  0x27, 0x28, 0x29, 0x2A, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48,
  0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68,
  0x69, 0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87,
  0x88, 0x89, 0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5,
  0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3,
  0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA,
  0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8,
  0xF9, 0xFA,
])

// MJPEG-in-AVI frames sometimes omit the DHT (Huffman) segment. Browsers and
// PIL reject these. Detect and inject standard tables after SOF (FFC0/FFC2).
function fixMjpegHuffman(bytes) {
  if (bytes.length < 4 || bytes[0] !== 0xFF || bytes[1] !== 0xD8) return bytes
  let i = 2
  let sofPos = -1
  let sofLen = 0
  while (i + 3 < bytes.length) {
    if (bytes[i] !== 0xFF) { i++; continue }
    const marker = bytes[i + 1]
    if (marker === 0xC4) return bytes
    // SOF0=baseline, SOF1=extended, SOF2=progressive, SOF3=lossless, SOF5-7=differential
    if (marker >= 0xC0 && marker <= 0xC3) {
      sofPos = i
      sofLen = (bytes[i + 2] << 8) | bytes[i + 3]
      break
    }
    if (marker === 0xD9 || marker === 0xDA) break
    if (marker === 0x00 || marker === 0xFF || marker === 0xD8 || (marker >= 0xD0 && marker <= 0xD7)) { i += 2; continue }
    const segLen = (bytes[i + 2] << 8) | bytes[i + 3]
    if (segLen < 2) return bytes
    i += 2 + segLen
  }
  if (sofPos < 0 || sofLen < 2) return bytes
  const insertAt = sofPos + 2 + sofLen
  if (insertAt > bytes.length) return bytes
  const out = new Uint8Array(bytes.length + STANDARD_DHT.length)
  out.set(bytes.subarray(0, insertAt), 0)
  out.set(STANDARD_DHT, insertAt)
  out.set(bytes.subarray(insertAt), insertAt + STANDARD_DHT.length)
  return out
}

const MAX_W = 640

async function decodeFrameToCanvas(rawBytes) {
  const bytes = fixMjpegHuffman(rawBytes)
  const blob = new Blob([bytes], { type: 'image/jpeg' })
  try {
    // createImageBitmap decodes directly from Blob — more permissive than Image element
    // for non-standard MJPEG frames from industrial cameras
    const bmp = await createImageBitmap(blob)
    const scale = Math.min(1, MAX_W / bmp.width)
    const w = Math.round(bmp.width * scale)
    const h = Math.round(bmp.height * scale)
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    canvas.getContext('2d', { willReadFrequently: true }).drawImage(bmp, 0, 0, w, h)
    bmp.close()
    return { canvas, fallback: null }
  } catch (bmpErr) {
    // Fall back to Image element
    const url = URL.createObjectURL(blob)
    try {
      const img = await new Promise((res, rej) => {
        const el = new Image()
        el.onload = () => res(el)
        el.onerror = () => rej(new Error('img load failed'))
        el.src = url
      })
      const scale = Math.min(1, MAX_W / img.naturalWidth)
      const w = Math.round(img.naturalWidth * scale)
      const h = Math.round(img.naturalHeight * scale)
      const canvas = document.createElement('canvas')
      canvas.width = w
      canvas.height = h
      canvas.getContext('2d', { willReadFrequently: true }).drawImage(img, 0, 0, w, h)
      return { canvas, fallback: null }
    } catch (imgErr) {
      const head = Array.from(bytes.subarray(0, 12)).map(b => b.toString(16).padStart(2, '0')).join(' ')
      const tail = Array.from(bytes.subarray(Math.max(0, bytes.length - 4))).map(b => b.toString(16).padStart(2, '0')).join(' ')
      console.warn(`AVI frame decode failed (${rawBytes.length}B → ${bytes.length}B) head=[${head}] tail=[${tail}]:`, bmpErr.message)
      return { canvas: null, fallback: base64FromBytes(bytes) }
    } finally {
      URL.revokeObjectURL(url)
    }
  }
}

async function pickSharpestFrame(bytes, candidates) {
  let best = null
  for (const { offset, size } of candidates) {
    const { canvas, fallback } = await decodeFrameToCanvas(bytes.subarray(offset, offset + size))
    if (!canvas) {
      if (!best) best = { score: -1, base64: fallback }
      continue
    }
    const score = scoreCanvas(canvas)
    if (!best || score > best.score) {
      const base64 = canvas.toDataURL('image/jpeg', 0.78).split(',')[1]
      best = { score, base64 }
    }
  }
  return best || { score: 0, base64: '' }
}

async function extractRawMjpeg(bytes, intervalSeconds, hastighet, onProgress) {
  // Fallback: scan file for raw concatenated JPEG frames (SOI=0xFFD8, EOI=0xFFD9)
  const frames = []
  let i = 0
  while (i < bytes.length - 1) {
    if (bytes[i] === 0xFF && bytes[i + 1] === 0xD8) {
      let j = i + 2
      while (j < bytes.length - 1) {
        if (bytes[j] === 0xFF && bytes[j + 1] === 0xD9) {
          frames.push({ start: i, end: j + 2 })
          i = j + 2
          break
        }
        j++
      }
      if (j >= bytes.length - 1) break
    } else {
      i++
    }
  }
  if (frames.length === 0) throw new Error('Fant ingen JPEG-frames i filen. Filen kan være skadet eller i et format som ikke støttes.')
  // assume 25 fps for framerate estimation when no header info
  const fps = 25
  const intervalFrames = Math.max(1, Math.round(intervalSeconds * fps))
  const totalIntervals = Math.ceil(frames.length / intervalFrames)
  const results = []
  let outIdx = 0
  for (let s = 0; s < frames.length; s += intervalFrames) {
    const candidates = pickCandidates(frames, s, intervalFrames, CANDIDATES_PER_INTERVAL)
      .map(({ start, end }) => ({ offset: start, size: end - start }))
    const best = await pickSharpestFrame(bytes, candidates)
    const timeSeconds = s / fps
    results.push({
      timeSeconds,
      distanceMeters: parseFloat((timeSeconds * hastighet).toFixed(2)),
      base64Jpeg: best.base64,
      sharpness: Math.round(best.score * 10) / 10,
    })
    outIdx++
    if (onProgress) onProgress(outIdx, totalIntervals)
  }
  return results
}

function pickCandidates(arr, startIdx, intervalFrames, count) {
  const end = Math.min(arr.length, startIdx + intervalFrames)
  const span = end - startIdx
  if (span <= 1) return [arr[startIdx]]
  const n = Math.min(count, span)
  const step = (span - 1) / (n - 1)
  const out = []
  for (let i = 0; i < n; i++) {
    const idx = startIdx + Math.round(i * step)
    out.push(arr[idx])
  }
  return out
}

export async function extractFramesFromAvi(file, intervalSeconds, hastighet, onProgress) {
  const buffer = await file.arrayBuffer()
  const view = new DataView(buffer)
  const bytes = new Uint8Array(buffer)

  // If not RIFF, try raw MJPEG scan (some CCTV cameras write concatenated JPEG frames)
  if (readFourCC(view, 0) !== 'RIFF') {
    return extractRawMjpeg(bytes, intervalSeconds, hastighet, onProgress)
  }
  if (readFourCC(view, 8) !== 'AVI ') throw new Error('Ikke en gyldig AVI-fil (mangler AVI-signatur)')

  const riffSize = readU32LE(view, 4)
  const fileEnd = Math.min(8 + riffSize, buffer.byteLength)

  // Find hdrl LIST
  let pos = 12
  let hdrlOffset = -1, hdrlEnd = -1
  let moviOffset = -1, moviEnd = -1

  while (pos + 8 <= fileEnd) {
    const cc = readFourCC(view, pos)
    const size = readU32LE(view, pos + 4)
    const chunkEnd = pos + 8 + size + (size & 1)

    if (cc === 'LIST') {
      const listType = readFourCC(view, pos + 8)
      if (listType === 'hdrl') { hdrlOffset = pos + 12; hdrlEnd = pos + 8 + size }
      if (listType === 'movi') { moviOffset = pos + 12; moviEnd = pos + 8 + size }
    }
    pos = chunkEnd
  }

  if (hdrlOffset < 0) throw new Error('AVI-filen mangler hdrl-blokk')
  if (moviOffset < 0) throw new Error('AVI-filen mangler movi-blokk (ingen videodata)')

  // Read avih — get fps and total frames
  const avih = findChunk(view, hdrlOffset, hdrlEnd, 'avih')
  if (!avih) throw new Error('AVI-filen mangler avih-chunk')
  const microSecPerFrame = readU32LE(view, avih.offset)
  const totalFrames = readU32LE(view, avih.offset + 16)
  const fps = microSecPerFrame > 0 ? 1_000_000 / microSecPerFrame : 25

  // Find first video stream (strl → strh)
  let strlOffset = hdrlOffset
  let codec = ''
  while (strlOffset < hdrlEnd) {
    const cc = readFourCC(view, strlOffset)
    const sz = readU32LE(view, strlOffset + 4)
    if (cc === 'LIST' && readFourCC(view, strlOffset + 8) === 'strl') {
      const strhResult = findChunk(view, strlOffset + 12, strlOffset + 8 + sz, 'strh')
      if (strhResult) {
        const fccType = readFourCC(view, strhResult.offset)
        if (fccType === 'vids') {
          codec = readFourCC(view, strhResult.offset + 4).trim().toUpperCase()
          break
        }
      }
    }
    strlOffset += 8 + sz + (sz & 1)
  }

  if (codec !== 'MJPG' && codec !== 'MJPEG' && codec !== '') {
    throw new Error(
      `AVI-filen bruker codec "${codec}" som ikke støttes i nettleseren. ` +
      'Konverter filen til MP4 (H.264) med f.eks. VLC eller Handbrake og prøv igjen.'
    )
  }

  // Collect all 00dc (video) frames from movi
  const frameOffsets = []
  let scanPos = moviOffset
  while (scanPos + 8 <= moviEnd) {
    const cc = readFourCC(view, scanPos)
    const sz = readU32LE(view, scanPos + 4)
    // 00dc = first stream video, also handle 00__/idx chunks inside sub-lists
    if ((cc === '00dc' || cc === '00db') && sz > 0) {
      frameOffsets.push({ offset: scanPos + 8, size: sz })
    } else if (cc === 'LIST') {
      // recurse into rec LIST
      scanPos += 12
      continue
    }
    scanPos += 8 + sz + (sz & 1)
  }

  if (frameOffsets.length === 0) {
    // Try raw MJPEG scan as last resort
    return extractRawMjpeg(bytes, intervalSeconds, hastighet, onProgress)
  }

  // Diagnostic: dump first 16 bytes of first frame + codec
  const f0 = frameOffsets[0]
  const hex = Array.from(bytes.subarray(f0.offset, f0.offset + Math.min(16, f0.size)))
    .map(b => b.toString(16).padStart(2, '0')).join(' ')
  console.log(`AVI parsed: codec="${codec}", fps=${fps}, frames=${frameOffsets.length}, first frame ${f0.size}B starts: ${hex}`)

  // If first chunk doesn't start with JPEG SOI (FFD8), the chunks aren't MJPEG —
  // fall back to scanning the whole file for JPEG markers.
  if (bytes[f0.offset] !== 0xFF || bytes[f0.offset + 1] !== 0xD8) {
    console.warn('AVI chunks are not MJPEG — falling back to raw JPEG scan')
    return extractRawMjpeg(bytes, intervalSeconds, hastighet, onProgress)
  }

  const intervalFrames = Math.max(1, Math.round(intervalSeconds * fps))
  const startIndices = []
  for (let i = 0; i < frameOffsets.length; i += intervalFrames) {
    startIndices.push(i)
  }

  const results = []
  for (let s = 0; s < startIndices.length; s++) {
    const startIdx = startIndices[s]
    const candidates = pickCandidates(frameOffsets, startIdx, intervalFrames, CANDIDATES_PER_INTERVAL)
    const best = await pickSharpestFrame(bytes, candidates)
    const timeSeconds = startIdx / fps
    results.push({
      timeSeconds,
      distanceMeters: parseFloat((timeSeconds * hastighet).toFixed(2)),
      base64Jpeg: best.base64,
      sharpness: Math.round(best.score * 10) / 10,
    })
    if (onProgress) onProgress(s + 1, startIndices.length)
  }

  return results
}
