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

const MAX_W = 640

async function resizeJpegFrame(bytes) {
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

    if (!srcW || !srcH) return base64FromBytes(bytes)

    const scale = Math.min(1, MAX_W / srcW)
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(srcW * scale)
    canvas.height = Math.round(srcH * scale)
    canvas.getContext('2d').drawImage(source, 0, 0, canvas.width, canvas.height)
    if (source.close) source.close()
    return canvas.toDataURL('image/jpeg', 0.72).split(',')[1]
  } catch {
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
  // assume 25 fps for framerate estimation when no header info
  const fps = 25
  const intervalFrames = Math.max(1, Math.round(intervalSeconds * fps))
  const results = []
  for (let s = 0; s < frames.length; s += intervalFrames) {
    const { start, end } = frames[s]
    const b64 = await resizeJpegFrame(bytes.subarray(start, end))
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
    const b64 = await resizeJpegFrame(frameBytes)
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
