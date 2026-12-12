// Pure-JS MJPEG AVI frame extractor — handles standard and bare (headerless) MJPEG frames
import { scoreCanvas } from './sharpness.js'

const CANDIDATES_PER_INTERVAL = 4

// ── RIFF helpers ──────────────────────────────────────────────────────────────

function readFourCC(view, offset) {
  return String.fromCharCode(
    view.getUint8(offset), view.getUint8(offset + 1),
    view.getUint8(offset + 2), view.getUint8(offset + 3)
  )
}
function readU32LE(view, offset) { return view.getUint32(offset, true) }

function findChunk(view, startOffset, endOffset, fourcc) {
  let pos = startOffset
  while (pos + 8 <= endOffset) {
    const cc = readFourCC(view, pos)
    const size = readU32LE(view, pos + 4)
    if (cc === fourcc) return { offset: pos + 8, size }
    pos += 8 + size + (size & 1)
  }
  return null
}

function base64FromBytes(bytes) {
  let binary = ''
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i])
  return btoa(binary)
}

// ── Standard JPEG Huffman tables ─────────────────────────────────────────────
// Single FF C4 segment with all 4 tables (DC luma, DC chroma, AC luma, AC chroma).

const STANDARD_DHT = new Uint8Array([
  0xFF, 0xC4, 0x01, 0xA2,
  0x00, 0x00, 0x01, 0x05, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
  0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B,
  0x01, 0x00, 0x03, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00,
  0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B,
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

// ── Bare MJPEG header builder ─────────────────────────────────────────────────
// Some CCTV cameras output headerless frames: SOI + raw scan data + EOI.
// Headers (DQT, SOF, DHT, SOS) are stored in the AVI strf chunk, not per-frame.
// When not available from strf, build them using standard Q50 tables.

const LUMA_Q50 = [
  16,11,10,16, 24, 40, 51, 61,
  12,12,14,19, 26, 58, 60, 55,
  14,13,16,24, 40, 57, 69, 56,
  14,17,22,29, 51, 87, 80, 62,
  18,22,37,56, 68,109,103, 77,
  24,35,55,64, 81,104,113, 92,
  49,64,78,87,103,121,120,101,
  72,92,95,98,112,100,103, 99,
]
const CHROMA_Q50 = [
  17,18,24,47,99,99,99,99,
  18,21,26,66,99,99,99,99,
  24,26,56,99,99,99,99,99,
  47,66,99,99,99,99,99,99,
  99,99,99,99,99,99,99,99,
  99,99,99,99,99,99,99,99,
  99,99,99,99,99,99,99,99,
  99,99,99,99,99,99,99,99,
]
// Maps natural-order position (row*8+col) → zigzag index
const ZZ = [
   0, 1, 5, 6,14,15,27,28,
   2, 4, 7,13,16,26,29,42,
   3, 8,12,17,25,30,41,43,
   9,11,18,24,31,40,44,53,
  10,19,23,32,39,45,52,54,
  20,22,33,38,46,51,55,60,
  21,34,37,47,50,56,59,61,
  35,36,48,49,57,58,62,63,
]

function makeDQT(tableId, naturalTable) {
  const zz = new Uint8Array(64)
  for (let i = 0; i < 64; i++) zz[ZZ[i]] = naturalTable[i]
  const seg = new Uint8Array(69)   // FF DB + len(2) + id(1) + data(64) = 69 bytes total (but FF DB not counted in len)
  seg[0] = 0xFF; seg[1] = 0xDB
  seg[2] = 0; seg[3] = 67         // length = 2 (length field) + 1 (table id) + 64 = 67
  seg[4] = tableId
  seg.set(zz, 5)
  return seg
}

function buildJpegHeader(w, h, yHV = 0x21) {
  // yHV: 0x21 = 4:2:2 (H=2,V=1), 0x22 = 4:2:0 (H=2,V=2), 0x11 = 4:4:4
  const parts = [
    new Uint8Array([0xFF, 0xD8]),          // SOI
    new Uint8Array([                        // APP0 JFIF
      0xFF, 0xE0, 0x00, 0x10,
      0x4A, 0x46, 0x49, 0x46, 0x00,        // "JFIF\0"
      0x01, 0x01, 0x00,                    // version 1.1, no density units
      0x00, 0x01, 0x00, 0x01, 0x00, 0x00, // 1x1 density, no thumbnail
    ]),
    makeDQT(0, LUMA_Q50),
    makeDQT(1, CHROMA_Q50),
    new Uint8Array([                        // SOF0
      0xFF, 0xC0, 0x00, 0x11, 0x08,
      (h >> 8) & 0xFF, h & 0xFF,
      (w >> 8) & 0xFF, w & 0xFF,
      0x03,
      0x01, yHV, 0x00,                     // Y component
      0x02, 0x11, 0x01,                    // Cb component
      0x03, 0x11, 0x01,                    // Cr component
    ]),
    STANDARD_DHT,
    new Uint8Array([                        // SOS
      0xFF, 0xDA, 0x00, 0x0C, 0x03,
      0x01, 0x00,                          // Y: DC=0, AC=0
      0x02, 0x11,                          // Cb: DC=1, AC=1
      0x03, 0x11,                          // Cr: DC=1, AC=1
      0x00, 0x3F, 0x00,                    // Ss=0, Se=63, Ah=0, Al=0
    ]),
  ]
  const total = parts.reduce((s, p) => s + p.length, 0)
  const out = new Uint8Array(total)
  let off = 0
  for (const p of parts) { out.set(p, off); off += p.length }
  return out
}

// Reconstruct a bare frame (SOI + raw_scan + EOI) into a browser-decodable JPEG.
// header = complete JPEG up to and including SOS; frame contributes its scan data + EOI.
function wrapBareFrame(frameBytes, header) {
  // frameBytes[0..1] = SOI (FF D8), skip it; rest is scan_data + EOI
  const scan = frameBytes.subarray(2)
  const out = new Uint8Array(header.length + scan.length)
  out.set(header, 0)
  out.set(scan, header.length)
  return out
}

// Extract a JPEG header template from the strf chunk's extra data.
// The extra data may be: (a) a full JPEG image to use as a template,
// (b) the header section (markers up to SOS), or (c) something unrelated.
// We scan for SOI and SOS markers; if found, return SOI..end-of-SOS.
function extractHeaderFromStrf(strfExtra) {
  if (!strfExtra || strfExtra.length < 16) return null
  let soiAt = -1
  for (let i = 0; i < strfExtra.length - 1; i++) {
    if (strfExtra[i] === 0xFF && strfExtra[i + 1] === 0xD8) { soiAt = i; break }
  }
  if (soiAt < 0) return null
  // Walk markers from after SOI until we find SOS (FFDA) or end
  let i = soiAt + 2
  while (i + 3 < strfExtra.length) {
    if (strfExtra[i] !== 0xFF) return null
    const marker = strfExtra[i + 1]
    if (marker === 0xDA) {
      // SOS: include the SOS segment itself, then stop
      const sosLen = (strfExtra[i + 2] << 8) | strfExtra[i + 3]
      if (sosLen < 2 || i + 2 + sosLen > strfExtra.length) return null
      const endOfHeader = i + 2 + sosLen
      return strfExtra.subarray(soiAt, endOfHeader)
    }
    if (marker === 0xD9) return null  // EOI before SOS — not a header template
    if (marker === 0x00 || marker === 0xFF) { i += 2; continue }
    if (marker >= 0xD0 && marker <= 0xD7) { i += 2; continue }
    const segLen = (strfExtra[i + 2] << 8) | strfExtra[i + 3]
    if (segLen < 2) return null
    i += 2 + segLen
  }
  return null
}

// ── DHT injection for standard MJPEG frames that omit the DHT segment ────────

function fixMjpegHuffman(bytes) {
  if (bytes.length < 4 || bytes[0] !== 0xFF || bytes[1] !== 0xD8) return bytes
  let i = 2
  let sofPos = -1, sofLen = 0
  while (i + 3 < bytes.length) {
    if (bytes[i] !== 0xFF) { i++; continue }
    const marker = bytes[i + 1]
    if (marker === 0xC4) return bytes
    if (marker >= 0xC0 && marker <= 0xC3) {
      sofPos = i; sofLen = (bytes[i + 2] << 8) | bytes[i + 3]; break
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

// ── Frame decoder ─────────────────────────────────────────────────────────────

const MAX_W = 640

// Returns true if the frame is "bare": starts with SOI but byte[2] is not FF.
function isBareJpeg(frameBytes) {
  return frameBytes.length > 3 &&
    frameBytes[0] === 0xFF && frameBytes[1] === 0xD8 &&
    frameBytes[2] !== 0xFF
}

async function tryDecode(bytes) {
  const blob = new Blob([bytes], { type: 'image/jpeg' })
  try {
    const bmp = await createImageBitmap(blob)
    const scale = Math.min(1, MAX_W / bmp.width)
    const w = Math.round(bmp.width * scale)
    const h = Math.round(bmp.height * scale)
    const canvas = document.createElement('canvas')
    canvas.width = w; canvas.height = h
    canvas.getContext('2d', { willReadFrequently: true }).drawImage(bmp, 0, 0, w, h)
    bmp.close()
    return canvas
  } catch {
    const url = URL.createObjectURL(blob)
    try {
      const img = await new Promise((res, rej) => {
        const el = new Image()
        el.onload = () => res(el)
        el.onerror = () => rej(new Error('img failed'))
        el.src = url
      })
      const scale = Math.min(1, MAX_W / img.naturalWidth)
      const w = Math.round(img.naturalWidth * scale)
      const h = Math.round(img.naturalHeight * scale)
      const canvas = document.createElement('canvas')
      canvas.width = w; canvas.height = h
      canvas.getContext('2d', { willReadFrequently: true }).drawImage(img, 0, 0, w, h)
      return canvas
    } catch {
      return null
    } finally {
      URL.revokeObjectURL(url)
    }
  }
}

// jpegHeaders: array of pre-built headers to try for bare frames (different subsampling)
async function decodeFrameToCanvas(rawBytes, jpegHeaders = null) {
  // Strategy 1: if frame looks bare (no markers after SOI), try synthesized headers first
  if (isBareJpeg(rawBytes) && jpegHeaders) {
    for (const header of jpegHeaders) {
      const wrapped = wrapBareFrame(rawBytes, header)
      const canvas = await tryDecode(wrapped)
      if (canvas) return { canvas, fallback: null }
    }
  } else {
    // Strategy 2: standard MJPEG with DHT injection
    const bytes = fixMjpegHuffman(rawBytes)
    const canvas = await tryDecode(bytes)
    if (canvas) return { canvas, fallback: null }
  }

  // Strategy 3: standard path failed but maybe the "markers" were actually scan data —
  // try wrapping as bare frame with synthesized headers
  if (jpegHeaders) {
    for (const header of jpegHeaders) {
      const wrapped = wrapBareFrame(rawBytes, header)
      const canvas = await tryDecode(wrapped)
      if (canvas) return { canvas, fallback: null }
    }
  }

  const head = Array.from(rawBytes.subarray(0, 12)).map(b => b.toString(16).padStart(2, '0')).join(' ')
  console.warn(`AVI frame decode failed (${rawBytes.length}B) head=[${head}]`)
  return { canvas: null, fallback: base64FromBytes(rawBytes) }
}

async function pickSharpestFrame(bytes, candidates, jpegHeaders) {
  let best = null
  for (const { offset, size, frameIndex } of candidates) {
    const { canvas } = await decodeFrameToCanvas(bytes.subarray(offset, offset + size), jpegHeaders)
    if (!canvas) {
      continue
    }
    const score = scoreCanvas(canvas)
    if (!best || score > best.score) {
      const base64 = canvas.toDataURL('image/jpeg', 0.78).split(',')[1]
      best = { score, base64, frameIndex }
    }
  }
  if (!best) throw new Error('Kunne ikke dekode noen bilder i AVI-intervallet lokalt. Konverter lokalt til MP4 før analyse.')
  return best
}

function pickCandidates(arr, count) {
  const span = arr.length
  if (span <= 1) return arr
  const n = Math.min(count, span)
  const step = (span - 1) / (n - 1)
  const out = []
  for (let i = 0; i < n; i++) {
    out.push(arr[Math.round(i * step)])
  }
  return out
}

// ── Main AVI extractor ────────────────────────────────────────────────────────

export async function extractFramesFromAvi(file, intervalSeconds, hastighet, onProgress) {
  if (!Number.isFinite(intervalSeconds) || intervalSeconds <= 0) throw new Error('Bildeintervallet må være et positivt tall.')
  if (!Number.isFinite(hastighet) || hastighet < 0) throw new Error('Hastigheten må være et ikke-negativt tall.')
  const buffer = await file.arrayBuffer()
  const view = new DataView(buffer)
  const bytes = new Uint8Array(buffer)

  if (buffer.byteLength < 12 || readFourCC(view, 0) !== 'RIFF') {
    throw new Error('Filen mangler AVI-tidsinformasjon. Konverter lokalt til MP4 før analyse.')
  }
  if (readFourCC(view, 8) !== 'AVI ') throw new Error('Ikke en gyldig AVI-fil')

  const riffSize = readU32LE(view, 4)
  const fileEnd = Math.min(8 + riffSize, buffer.byteLength)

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
  if (moviOffset < 0) throw new Error('AVI-filen mangler movi-blokk')

  const avih = findChunk(view, hdrlOffset, hdrlEnd, 'avih')
  if (!avih) throw new Error('AVI-filen mangler avih-chunk')
  const microSecPerFrame = readU32LE(view, avih.offset)
  let fps = microSecPerFrame > 0 ? 1_000_000 / microSecPerFrame : 0

  // ── Find video stream: strl → strh (vids) + strf (BITMAPINFOHEADER) ──────
  let strlPos = hdrlOffset
  let codec = ''
  let vidW = 0, vidH = 0
  let strfExtra = null
  let streamIndex = 0
  let videoStream = null

  while (strlPos < hdrlEnd) {
    const cc = readFourCC(view, strlPos)
    const sz = readU32LE(view, strlPos + 4)
    if (cc === 'LIST' && readFourCC(view, strlPos + 8) === 'strl') {
      const inner = strlPos + 12
      const innerEnd = strlPos + 8 + sz
      const strh = findChunk(view, inner, innerEnd, 'strh')
      if (strh && readFourCC(view, strh.offset) === 'vids') {
        videoStream = streamIndex
        codec = readFourCC(view, strh.offset + 4).trim().toUpperCase()
        if (strh.size >= 28) {
          const scale = readU32LE(view, strh.offset + 20)
          const rate = readU32LE(view, strh.offset + 24)
          if (scale > 0 && rate > 0) fps = rate / scale
        }
        const strf = findChunk(view, inner, innerEnd, 'strf')
        if (strf && strf.size >= 12) {
          vidW = readU32LE(view, strf.offset + 4)   // BITMAPINFOHEADER.biWidth
          vidH = Math.abs(view.getInt32(strf.offset + 8, true))  // biHeight (abs, may be negative)
          // Extra data beyond BITMAPINFOHEADER (40 bytes) often contains the
          // JPEG header template (DQT+SOF+DHT+SOS) used by this camera
          if (strf.size > 40) {
            strfExtra = bytes.subarray(strf.offset + 40, strf.offset + strf.size)
          }
        }
        break
      }
      streamIndex++
    }
    strlPos += 8 + sz + (sz & 1)
  }

  if (videoStream == null) throw new Error('AVI-filen mangler en identifiserbar videostrøm. Konverter lokalt til MP4 før analyse.')
  if (!Number.isFinite(fps) || fps <= 0) throw new Error('AVI-filen mangler gyldig bildetaktrate; konverter lokalt til MP4 før analyse.')

  if (codec !== 'MJPG' && codec !== 'MJPEG' && codec !== '') {
    throw Object.assign(new Error(
      `AVI-filen bruker codec "${codec}" som ikke støttes. ` +
      'Konverter til MP4 (H.264) med VLC eller Handbrake.'
    ), { code: 'UNDECODABLE_VIDEO' })
  }

  // ── Collect video chunks from movi (any NNdc/NNdb stream) ────────────────
  const frameOffsets = []
  let scanPos = moviOffset
  let frameIndex = 0
  while (scanPos + 8 <= moviEnd) {
    const cc = readFourCC(view, scanPos)
    const sz = readU32LE(view, scanPos + 4)
    const isVideo = cc.slice(0, 2).toLowerCase() === videoStream.toString(16).padStart(2, '0') &&
      cc[2].toLowerCase() === 'd' && ['c', 'b'].includes(cc[3].toLowerCase())
    if (isVideo) {
      if (sz > 0) frameOffsets.push({ offset: scanPos + 8, size: sz, frameIndex })
      frameIndex++
    } else if (cc === 'LIST') {
      scanPos += 12; continue
    }
    scanPos += 8 + sz + (sz & 1)
  }

  const windowBounds = index => `${index * intervalSeconds}–${(index + 1) * intervalSeconds} sekunder`
  const missingWindow = index => new Error(
    `AVI-filen mangler bilder i tidsvinduet ${windowBounds(index)}. Analysen ble stoppet fordi videodekningen er ufullstendig.`
  )
  if (frameOffsets.length === 0 && frameIndex > 0) throw missingWindow(0)
  if (frameOffsets.length === 0) {
    throw new Error('Fant ingen videobilder med pålitelig tidsrekkefølge i AVI-filen. Konverter lokalt til MP4 før analyse.')
  }

  const f0 = frameOffsets[0]
  const hexDump = Array.from(bytes.subarray(f0.offset, f0.offset + Math.min(12, f0.size)))
    .map(b => b.toString(16).padStart(2, '0')).join(' ')
  console.log(`AVI: codec=${codec} fps=${fps.toFixed(1)} frames=${frameOffsets.length} ${vidW}x${vidH} first=[${hexDump}]`)

  // ── Build JPEG headers for bare-frame fallback ────────────────────────────
  const jpegHeaders = []

  // Highest priority: header extracted from strf (camera-specific tables)
  const strfHeader = extractHeaderFromStrf(strfExtra)
  if (strfHeader) {
    jpegHeaders.push(strfHeader)
    console.log(`AVI: extracted ${strfHeader.length}B JPEG header template from strf`)
  }

  // Fallback: synthesize headers using standard Q50 + standard Huffman tables
  const dims = (vidW > 0 && vidH > 0)
    ? [{ w: vidW, h: vidH }]
    : [
        { w: 704, h: 576 }, { w: 720, h: 576 }, { w: 1920, h: 1080 },
        { w: 704, h: 480 }, { w: 352, h: 288 }, { w: 1280, h: 720 },
      ]
  for (const { w, h } of dims) {
    jpegHeaders.push(buildJpegHeader(w, h, 0x21))  // 4:2:2
    jpegHeaders.push(buildJpegHeader(w, h, 0x22))  // 4:2:0
    jpegHeaders.push(buildJpegHeader(w, h, 0x11))  // 4:4:4
  }

  // Use actual frame time, not the position in the compacted frameOffsets
  // array: empty chunks still consume time. Missing windows are errors rather
  // than silently borrowing from the next interval or claiming full coverage.
  const windows = new Map()
  for (const frame of frameOffsets) {
    const windowIndex = Math.floor((frame.frameIndex / fps) / intervalSeconds)
    if (!windows.has(windowIndex)) windows.set(windowIndex, [])
    windows.get(windowIndex).push(frame)
  }

  let expectedWindow = 0
  for (const windowIndex of windows.keys()) {
    if (windowIndex !== expectedWindow) throw missingWindow(expectedWindow)
    expectedWindow++
  }
  const lastWindow = Math.floor(((frameIndex - 1) / fps) / intervalSeconds)
  if (expectedWindow <= lastWindow) throw missingWindow(expectedWindow)

  const results = []
  let processed = 0
  for (const [windowIndex, framesInWindow] of windows.entries()) {
    const candidates = pickCandidates(framesInWindow, CANDIDATES_PER_INTERVAL)
    let best
    try { best = await pickSharpestFrame(bytes, candidates, jpegHeaders) }
    catch (error) {
      throw new Error(`Kunne ikke dekode bilder i AVI-tidsvinduet ${windowBounds(windowIndex)}. Analysen ble stoppet.`, { cause: error })
    }
    const timeSeconds = best.frameIndex / fps
    results.push({
      timeSeconds,
      distanceMeters: parseFloat((timeSeconds * hastighet).toFixed(2)),
      base64Jpeg: best.base64,
      sharpness: Math.round((best.score || 0) * 10) / 10,
    })
    processed++
    if (onProgress) onProgress(processed, windows.size)
  }
  return results
}
