// Pure-JS MJPEG AVI frame extractor (no dependencies)
// Handles RIFF/AVI containers with MJPEG-encoded video streams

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

// Standard JPEG Huffman tables (from ffmpeg's mjpeg2jpeg). CCTV MJPEG-AVI
// frames usually omit the DHT segment — the tables live once in the AVI
// stream header — which makes each frame undecodable by the browser. We
// inject these standard tables right before the SOS marker so the frame
// becomes a self-contained, decodable JPEG.
const JPEG_DHT = new Uint8Array([
  0xFF, 0xC4, 0x01, 0xA2,
  0x00, 0x00, 0x01, 0x05, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00,
  0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07,
  0x08, 0x09, 0x0A, 0x0B,
  0x10, 0x00, 0x02, 0x01, 0x03, 0x03, 0x02, 0x04, 0x03, 0x05, 0x05, 0x04,
  0x04, 0x00, 0x00, 0x01, 0x7D, 0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05,
  0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14,
  0x32, 0x81, 0x91, 0xA1, 0x08, 0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1,
  0xF0, 0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0A, 0x16, 0x17, 0x18, 0x19,
  0x1A, 0x25, 0x26, 0x27, 0x28, 0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38,
  0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4A, 0x53, 0x54,
  0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68,
  0x69, 0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84,
  0x85, 0x86, 0x87, 0x88, 0x89, 0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97,
  0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9, 0xAA,
  0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4,
  0xC5, 0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7,
  0xD8, 0xD9, 0xDA, 0xE1, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9,
  0xEA, 0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA,
  0x01, 0x00, 0x03, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x01,
  0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06,
  0x07, 0x08, 0x09, 0x0A, 0x0B,
  0x11, 0x00, 0x02, 0x01, 0x02, 0x04, 0x04, 0x03, 0x04, 0x07, 0x05, 0x04,
  0x04, 0x00, 0x01, 0x02, 0x77, 0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05,
  0x21, 0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71, 0x13, 0x22, 0x32,
  0x81, 0x08, 0x14, 0x42, 0x91, 0xA1, 0xB1, 0xC1, 0x09, 0x23, 0x33, 0x52,
  0xF0, 0x15, 0x62, 0x72, 0xD1, 0x0A, 0x16, 0x24, 0x34, 0xE1, 0x25, 0xF1,
  0x17, 0x18, 0x19, 0x1A, 0x26, 0x27, 0x28, 0x29, 0x2A, 0x35, 0x36, 0x37,
  0x38, 0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4A, 0x53,
  0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67,
  0x68, 0x69, 0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A, 0x82,
  0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89, 0x8A, 0x92, 0x93, 0x94, 0x95,
  0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA8,
  0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2,
  0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4, 0xD5,
  0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8,
  0xE9, 0xEA, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA,
])

// Walk JPEG segments; if no DHT (0xFFC4) appears before the SOS marker
// (0xFFDA), splice the standard Huffman tables in right before SOS.
function ensureHuffmanTables(bytes) {
  if (bytes[0] !== 0xFF || bytes[1] !== 0xD8) return bytes // not a JPEG
  let pos = 2
  let sosPos = -1
  while (pos < bytes.length - 1) {
    if (bytes[pos] !== 0xFF) { pos++; continue }
    const marker = bytes[pos + 1]
    if (marker === 0xC4) return bytes               // already has DHT
    if (marker === 0xDA) { sosPos = pos; break }    // start of scan
    if (marker === 0xD9) break                       // end of image
    if (marker === 0x01 || (marker >= 0xD0 && marker <= 0xD7) || marker === 0xFF) {
      pos += 2; continue                             // standalone markers
    }
    const len = (bytes[pos + 2] << 8) | bytes[pos + 3]
    if (len < 2) { pos += 2; continue }
    pos += 2 + len
  }
  if (sosPos < 0) return bytes
  const out = new Uint8Array(bytes.length + JPEG_DHT.length)
  out.set(bytes.subarray(0, sosPos), 0)
  out.set(JPEG_DHT, sosPos)
  out.set(bytes.subarray(sosPos), sosPos + JPEG_DHT.length)
  return out
}

// Some DVRs store "headerless" MJPEG: each frame is just SOI + entropy + EOI,
// and the JPEG header (DQT/SOF/DHT/SOS) lives once in the AVI stream-format
// (strf) chunk. Pull that header template out so we can splice it into each
// frame. We capture from the embedded SOI up to and including the SOS header.
function buildJpegHeaderFromStrf(strf) {
  if (!strf || strf.length < 2) return null
  for (let i = 0; i + 1 < strf.length; i++) {
    if (strf[i] === 0xFF && strf[i + 1] === 0xD8) {
      let j = i + 2
      while (j + 3 < strf.length) {
        if (strf[j] === 0xFF && strf[j + 1] === 0xDA) {
          const len = (strf[j + 2] << 8) | strf[j + 3]
          const end = j + 2 + len
          return strf.subarray(i, Math.min(end, strf.length))
        }
        j++
      }
    }
  }
  return null
}

// frameBytes = FF D8 <entropy> [FF D9]; template = FF D8 ...tables... FF DA <sos params>
function reconstructHeaderlessFrame(frameBytes, template) {
  const entropy = frameBytes.subarray(2) // drop the frame's own SOI
  const out = new Uint8Array(template.length + entropy.length)
  out.set(template, 0)
  out.set(entropy, template.length)
  return out
}

// Walk a JPEG header from `start` (which must point at FF D8 followed by a
// marker) up to and including the SOS segment. Returns SOI..SOS or null.
function walkHeaderToSos(bytes, start) {
  let p = start + 2
  let guard = 0
  while (p + 3 < bytes.length && guard++ < 60) {
    if (bytes[p] !== 0xFF) return null
    const marker = bytes[p + 1]
    if (marker === 0xDA) {
      const len = (bytes[p + 2] << 8) | bytes[p + 3]
      return bytes.subarray(start, Math.min(p + 2 + len, bytes.length))
    }
    if (marker === 0xD9) return null
    if (marker === 0x01 || (marker >= 0xD0 && marker <= 0xD7)) { p += 2; continue }
    const len = (bytes[p + 2] << 8) | bytes[p + 3]
    if (len < 2) return null
    p += 2 + len
  }
  return null
}

// Some proprietary DVR "AVI" files have no RIFF structure and store headerless
// MJPEG frames (SOI + entropy + EOI). The JPEG header tables live somewhere
// else in the file. Scan the whole file for a usable SOI..SOS header template.
function findHeaderTemplateInFile(bytes) {
  // Strategy 1: a complete JPEG anywhere — SOI immediately followed by a marker.
  for (let i = 0; i + 3 < bytes.length; i++) {
    if (bytes[i] === 0xFF && bytes[i + 1] === 0xD8 && bytes[i + 2] === 0xFF) {
      const tpl = walkHeaderToSos(bytes, i)
      if (tpl && tpl.length > 4) return tpl
    }
  }
  // Strategy 2: a naked table block (DQT) not wrapped in SOI — wrap it ourselves.
  for (let i = 0; i + 3 < bytes.length; i++) {
    if (bytes[i] === 0xFF && bytes[i + 1] === 0xDB) {
      // walk segments from the DQT until SOS
      let p = i
      let guard = 0
      while (p + 3 < bytes.length && guard++ < 60) {
        if (bytes[p] !== 0xFF) break
        const marker = bytes[p + 1]
        if (marker === 0xDA) {
          const len = (bytes[p + 2] << 8) | bytes[p + 3]
          const block = bytes.subarray(i, Math.min(p + 2 + len, bytes.length))
          const out = new Uint8Array(2 + block.length)
          out[0] = 0xFF; out[1] = 0xD8 // prepend SOI
          out.set(block, 2)
          return out
        }
        if (marker === 0xD9) break
        if (marker === 0x01 || (marker >= 0xD0 && marker <= 0xD7)) { p += 2; continue }
        const len = (bytes[p + 2] << 8) | bytes[p + 3]
        if (len < 2) break
        p += 2 + len
      }
    }
  }
  return null
}

const MAX_W = 640

let _diagCount = 0

function hex(bytes, n) {
  return Array.from(bytes.subarray(0, n)).map(b => b.toString(16).padStart(2, '0')).join(' ')
}

async function resizeJpegFrame(rawBytes, headerTemplate = null) {
  // Headerless frame: SOI immediately followed by entropy data (not a marker).
  // Splice in the header template extracted from strf.
  let input = rawBytes
  let reconstructed = false
  if (headerTemplate && rawBytes[0] === 0xFF && rawBytes[1] === 0xD8 && rawBytes[2] !== 0xFF) {
    input = reconstructHeaderlessFrame(rawBytes, headerTemplate)
    reconstructed = true
  }
  const hadDHT = (() => {
    for (let i = 2; i < input.length - 1; i++) {
      if (input[i] === 0xFF && input[i + 1] === 0xC4) return true
      if (input[i] === 0xFF && input[i + 1] === 0xDA) return false
    }
    return false
  })()
  const bytes = ensureHuffmanTables(input)
  try {
    const blob = new Blob([bytes], { type: 'image/jpeg' })
    let srcW, srcH, source

    if (typeof createImageBitmap !== 'undefined') {
      const bmp = await createImageBitmap(blob)
      srcW = bmp.width; srcH = bmp.height; source = bmp
    } else {
      const url = URL.createObjectURL(blob)
      const img = await new Promise((res, rej) => {
        const i = new Image()
        i.onload = () => res(i)
        i.onerror = rej
        i.src = url
      })
      URL.revokeObjectURL(url)
      srcW = img.naturalWidth; srcH = img.naturalHeight; source = img
    }

    if (_diagCount < 3) {
      console.log(`[AVI-diag] frame ${_diagCount}: ${rawBytes.length}b, start=[${hex(rawBytes, 6)}], reconstructed=${reconstructed}, hadDHT=${hadDHT}, decoded=${srcW}x${srcH}`)
      _diagCount++
    }

    if (!srcW || !srcH) return base64FromBytes(bytes)

    const scale = Math.min(1, MAX_W / srcW)
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(srcW * scale)
    canvas.height = Math.round(srcH * scale)
    canvas.getContext('2d').drawImage(source, 0, 0, canvas.width, canvas.height)
    if (source.close) source.close()
    return canvas.toDataURL('image/jpeg', 0.72).split(',')[1]
  } catch (err) {
    if (_diagCount < 3) {
      console.warn(`[AVI-diag] frame ${_diagCount} DECODE FAILED: ${rawBytes.length}b, start=[${hex(rawBytes, 6)}], reconstructed=${reconstructed}, hadDHT=${hadDHT}, err=${err?.message || err}`)
      _diagCount++
    }
    return base64FromBytes(bytes)
  }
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

  // Detect headerless frames (SOI immediately followed by entropy, not a marker)
  // and find a JPEG header template elsewhere in the file to reconstruct them.
  const firstStart = frames[0].start
  const headerless = bytes[firstStart] === 0xFF && bytes[firstStart + 1] === 0xD8 && bytes[firstStart + 2] !== 0xFF
  const headerTemplate = headerless ? findHeaderTemplateInFile(bytes) : null
  console.log(`[AVI-diag] raw scan: ${frames.length} frames, headerless=${headerless}, headerTemplate=${headerTemplate?.length || 0}b`)

  if (headerless && !headerTemplate) {
    throw new Error(
      'Denne videofilen er fra et DVR/kamera som lagrer bildedata i et proprietært format ' +
      'uten JPEG-tabeller i filen — den kan ikke vises direkte i nettleseren.\n\n' +
      'Løsning: Konverter filen til MP4 først (gratis):\n' +
      '1. Last ned VLC (videolan.org)\n' +
      '2. Media → Konverter/Lagre → legg til filen\n' +
      '3. Velg profil "Video - H.264 + MP3 (MP4)" → Start\n' +
      '4. Last opp MP4-filen i appen i stedet.'
    )
  }

  // assume 25 fps for framerate estimation when no header info
  const fps = 25
  const intervalFrames = Math.max(1, Math.round(intervalSeconds * fps))
  const results = []
  for (let s = 0; s < frames.length; s += intervalFrames) {
    const { start, end } = frames[s]
    const b64 = await resizeJpegFrame(bytes.subarray(start, end), headerTemplate)
    const timeSeconds = s / fps
    results.push({
      timeSeconds,
      distanceMeters: parseFloat((timeSeconds * hastighet).toFixed(2)),
      base64Jpeg: b64,
    })
    if (onProgress) onProgress(Math.floor(s / intervalFrames) + 1, Math.ceil(frames.length / intervalFrames))
  }
  return results
}

export async function extractFramesFromAvi(file, intervalSeconds, hastighet, onProgress) {
  _diagCount = 0
  const buffer = await file.arrayBuffer()
  const view = new DataView(buffer)
  const bytes = new Uint8Array(buffer)

  // If not RIFF, try raw MJPEG scan (some CCTV cameras write concatenated JPEG frames)
  if (readFourCC(view, 0) !== 'RIFF') {
    console.log('[AVI-diag] No RIFF header — using raw MJPEG scan path')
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

  // Find first video stream (strl → strh + strf)
  let strlOffset = hdrlOffset
  let codec = ''
  let strfBytes = null
  while (strlOffset < hdrlEnd) {
    const cc = readFourCC(view, strlOffset)
    const sz = readU32LE(view, strlOffset + 4)
    if (cc === 'LIST' && readFourCC(view, strlOffset + 8) === 'strl') {
      const strhResult = findChunk(view, strlOffset + 12, strlOffset + 8 + sz, 'strh')
      if (strhResult) {
        const fccType = readFourCC(view, strhResult.offset)
        if (fccType === 'vids') {
          codec = readFourCC(view, strhResult.offset + 4).trim().toUpperCase()
          const strfResult = findChunk(view, strlOffset + 12, strlOffset + 8 + sz, 'strf')
          if (strfResult) strfBytes = bytes.subarray(strfResult.offset, strfResult.offset + strfResult.size)
          break
        }
      }
    }
    strlOffset += 8 + sz + (sz & 1)
  }

  const headerTemplate = buildJpegHeaderFromStrf(strfBytes)
  console.log(`[AVI-diag] RIFF/AVI: codec="${codec}", fps=${fps.toFixed(1)}, totalFrames=${totalFrames}, strf=${strfBytes?.length || 0}b, headerTemplate=${headerTemplate?.length || 0}b`)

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

  console.log(`[AVI-diag] movi: found ${frameOffsets.length} video chunks (00dc/00db)`)

  if (frameOffsets.length === 0) {
    // Try raw MJPEG scan as last resort
    console.log('[AVI-diag] No video chunks — falling back to raw MJPEG scan')
    return extractRawMjpeg(bytes, intervalSeconds, hastighet, onProgress)
  }

  const intervalFrames = Math.max(1, Math.round(intervalSeconds * fps))
  const selectedIndices = []
  for (let i = 0; i < frameOffsets.length; i += intervalFrames) {
    selectedIndices.push(i)
  }

  const results = []
  for (let s = 0; s < selectedIndices.length; s++) {
    const idx = selectedIndices[s]
    const { offset, size } = frameOffsets[idx]
    const frameBytes = bytes.subarray(offset, offset + size)
    const b64 = await resizeJpegFrame(frameBytes, headerTemplate)
    const timeSeconds = idx / fps
    results.push({
      timeSeconds,
      distanceMeters: parseFloat((timeSeconds * hastighet).toFixed(2)),
      base64Jpeg: b64,
    })
    if (onProgress) onProgress(s + 1, selectedIndices.length)
  }

  return results
}
