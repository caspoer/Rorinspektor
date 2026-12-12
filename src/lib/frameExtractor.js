import { extractFramesFromAvi } from './aviParser.js'
import { scoreCanvas } from './sharpness.js'

const MAX_W = 640
const CANDIDATES_PER_INTERVAL = 3

const UNDECODABLE_VIDEO =
  'Nettleseren kan ikke dekode bildene i denne videoen (bildesporet har størrelse 0×0). ' +
  'Vanlig årsak er eldre MPEG-4 Part 2 («FMP4») eller H.265. ' +
  'Konverter filen til MP4 (H.264) med for eksempel HandBrake eller VLC, og prøv igjen.'

/** MP4/MOV (ISO-mediefil) har «ftyp» på byte 4–7, uansett filendelse. */
export function isIsoMediaHeader(bytes) {
  return bytes.length >= 8 && bytes[4] === 0x66 && bytes[5] === 0x74 && bytes[6] === 0x79 && bytes[7] === 0x70
}

async function readHeader(file, length) {
  const buffer = typeof file.slice === 'function'
    ? await file.slice(0, length).arrayBuffer()
    : await file.arrayBuffer()
  return new Uint8Array(buffer, 0, Math.min(length, buffer.byteLength))
}

/**
 * Bare servere på eget maskin/lokalnett regnes som lokale. Inspeksjonsvideo skal
 * ikke lastes opp til skytjenester (heller ikke via tunneler som devtunnels/ngrok).
 */
export function isLocalServerUrl(raw) {
  let url
  try { url = new URL(String(raw ?? '').trim()) } catch { return false }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return false
  const host = url.hostname.toLowerCase().replace(/^\[|\]$/g, '')
  if (host === 'localhost' || host.endsWith('.localhost') || host.endsWith('.local') || host === '::1') return true
  const m = host.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/)
  if (!m) return false
  const [a, b, c, d] = m.slice(1).map(Number)
  if ([a, b, c, d].some(n => n > 255)) return false
  return a === 127 || a === 10 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31) || (a === 169 && b === 254)
}

/**
 * Trekker ut bilder lokalt i nettleseren. Bare hvis nettleseren ikke kan dekode
 * videoen, og serveradressen er lokal, dekodes den av den lokale serveren (OpenCV).
 */
export async function extractFrames(videoFile, intervalSeconds = 3, hastighet = 0.1, onProgress, { serverUrl } = {}) {
  if (!Number.isFinite(intervalSeconds) || intervalSeconds <= 0) throw new Error('Bildeintervallet må være et positivt tall.')
  if (!Number.isFinite(hastighet) || hastighet < 0) throw new Error('Hastigheten må være et ikke-negativt tall.')
  try {
    return await extractFramesInBrowser(videoFile, intervalSeconds, hastighet, onProgress)
  } catch (error) {
    if (error?.code !== 'UNDECODABLE_VIDEO') throw error
    const url = String(serverUrl ?? '').trim()
    if (!url) {
      throw new Error(`${error.message} Alternativt: start den lokale serveren på PC-en og legg inn adressen i Innstillinger.`, { cause: error })
    }
    if (!isLocalServerUrl(url)) {
      throw new Error(`${error.message} Videoen ble ikke sendt til serveren, fordi adressen ikke er på ditt eget nettverk. Inspeksjonsvideo lastes ikke opp til skytjenester.`, { cause: error })
    }
    return extractFramesViaLocalServer(videoFile, intervalSeconds, hastighet, onProgress, url)
  }
}

async function extractFramesViaLocalServer(videoFile, intervalSeconds, hastighet, onProgress, serverUrl) {
  const base = serverUrl.replace(/\/+$/, '')
  if (onProgress) onProgress(0, 1)
  const form = new FormData()
  form.append('file', videoFile, videoFile.name || 'video')
  form.append('interval_seconds', String(intervalSeconds))
  form.append('hastighet', String(hastighet))
  let res
  try {
    res = await fetch(`${base}/extract-frames`, { method: 'POST', body: form })
  } catch (error) {
    throw new Error(`Nettleseren kan ikke dekode videoen, og fikk ikke kontakt med den lokale serveren (${base}). Er serveren startet, og er enheten på samme nett?`, { cause: error })
  }
  if (!res.ok) throw new Error(`Lokal server kunne ikke dekode videoen (HTTP ${res.status}).`)
  const data = await res.json().catch(() => null)
  if (!data || data.error) throw new Error(`Lokal server kunne ikke dekode videoen: ${data?.error || 'ugyldig svar'}`)
  if (!Array.isArray(data.frames) || data.frames.length === 0) throw new Error('Lokal server fant ingen bilder i videoen.')
  const frames = data.frames.map((f, i) => {
    const t = Number(f?.timeSeconds)
    const b64 = typeof f?.base64Jpeg === 'string' ? f.base64Jpeg : ''
    if (!Number.isFinite(t) || t < 0 || !/^[A-Za-z0-9+/]+={0,2}$/.test(b64)) {
      throw new Error(`Lokal server ga et ugyldig bilde (nr. ${i + 1}). Analysen ble stoppet.`)
    }
    // Avstanden regnes ut her, med samme formel som i nettleseren.
    return { timeSeconds: t, distanceMeters: parseFloat((t * hastighet).toFixed(2)), base64Jpeg: b64, sharpness: Number(f.sharpness) || 0, decodedBy: 'local-server' }
  })
  if (onProgress) onProgress(1, 1)
  return frames
}

async function extractFramesInBrowser(videoFile, intervalSeconds, hastighet, onProgress) {
  const name = videoFile.name.toLowerCase()
  const type = videoFile.type.toLowerCase()
  let isAvi = name.endsWith('.avi') || type === 'video/x-msvideo' || type === 'video/avi'
  let source = videoFile
  if (isAvi && isIsoMediaHeader(await readHeader(videoFile, 12))) {
    // Noen kameraer lagrer MP4-filer med endelsen .avi. Les dem som vanlig video, ikke som RIFF-AVI.
    isAvi = false
    if (typeof videoFile.slice === 'function') source = videoFile.slice(0, videoFile.size, 'video/mp4')
  }
  if (isAvi) {
    // The original video remains local; unsupported codecs produce a clear error.
    try {
      return await extractFramesFromAvi(videoFile, intervalSeconds, hastighet, onProgress)
    } catch (error) {
      throw Object.assign(new Error(`Kunne ikke trekke ut AVI-bilder lokalt: ${error.message || 'ukjent feil'}`, { cause: error }), error?.code ? { code: error.code } : {})
    }
  }

  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(source)
    const video = document.createElement('video')
    video.muted = true
    video.preload = 'metadata'

    video.addEventListener('loadedmetadata', () => {
      const duration = video.duration
      const targets = []
      for (let t = 0; t < duration; t += intervalSeconds) {
        targets.push(t)
      }
      if (targets.length === 0) {
        URL.revokeObjectURL(url)
        resolve([])
        return
      }

      const canvas = document.createElement('canvas')
      const ctx = canvas.getContext('2d', { willReadFrequently: true })
      const frames = []
      let targetIdx = 0
      let candIdx = 0
      let bestForTarget = null

      const captureNext = () => {
        if (targetIdx >= targets.length) {
          URL.revokeObjectURL(url)
          resolve(frames)
          return
        }
        const baseTime = targets[targetIdx]
        const offsets = candidateOffsets(intervalSeconds, CANDIDATES_PER_INTERVAL)
        const seekTime = Math.min(duration - 0.001, baseTime + offsets[candIdx])
        video.currentTime = Math.max(0, seekTime)
      }

      const drawAndScore = () => {
        const scale = Math.min(1, MAX_W / video.videoWidth)
        canvas.width = Math.round(video.videoWidth * scale)
        canvas.height = Math.round(video.videoHeight * scale)
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
        const score = scoreCanvas(canvas)
        if (!bestForTarget || score > bestForTarget.score) {
          const base64 = canvas.toDataURL('image/jpeg', 0.78).split(',')[1]
          bestForTarget = { score, base64, time: video.currentTime }
        }

        candIdx++
        if (candIdx >= CANDIDATES_PER_INTERVAL) {
          const t = bestForTarget.time
          frames.push({
            timeSeconds: t,
            distanceMeters: parseFloat((t * hastighet).toFixed(2)),
            base64Jpeg: bestForTarget.base64,
            sharpness: Math.round(bestForTarget.score * 10) / 10,
          })
          if (onProgress) onProgress(targetIdx + 1, targets.length)
          targetIdx++
          candIdx = 0
          bestForTarget = null
        }
        captureNext()
      }

      const waitForDecodedFrame = (cb) => {
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            setTimeout(cb, 30)
          })
        })
      }

      // drawAndScore kjører i en timer. Et unntak der ville ellers ikke nå løftet,
      // og analysen ville hengt på «Trekker ut frames... 0/0» uten feilmelding.
      let failed = false
      const drawAndScoreSafely = () => {
        if (failed) return
        try {
          // Etter seeked har en dekodbar video alltid bildestørrelse. 0×0 betyr at
          // nettleseren leste beholderen, men ikke kan dekode videosporet.
          if (!(video.videoWidth > 0 && video.videoHeight > 0)) throw Object.assign(new Error(UNDECODABLE_VIDEO), { code: 'UNDECODABLE_VIDEO' })
          drawAndScore()
        } catch (error) {
          failed = true
          URL.revokeObjectURL(url)
          reject(error instanceof Error ? error : new Error(String(error)))
        }
      }

      video.addEventListener('seeked', () => waitForDecodedFrame(drawAndScoreSafely))

      video.addEventListener('error', () => {
        URL.revokeObjectURL(url)
        reject(new Error(
          'Kunne ikke laste videofilen. ' +
          'Støttede formater: MP4 (H.264), MOV, WebM, MKV, AVI (MJPEG). ' +
          'WMV og H.265-kodet AVI støttes ikke på Android.'
        ))
      })

      captureNext()
    })

    video.addEventListener('error', () => {
      URL.revokeObjectURL(url)
      reject(new Error(
        'Kunne ikke laste videofilen. ' +
        'Støttede formater: MP4 (H.264), MOV, WebM, MKV, AVI (MJPEG).'
      ))
    })

    video.src = url
  })
}

function candidateOffsets(interval, count) {
  const window = Math.min(interval * 0.8, 1.2)
  const step = window / Math.max(1, count - 1)
  const offsets = []
  for (let i = 0; i < count; i++) offsets.push(i * step)
  return offsets
}
