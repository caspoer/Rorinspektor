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

export async function extractFrames(videoFile, intervalSeconds = 3, hastighet = 0.1, onProgress) {
  if (!Number.isFinite(intervalSeconds) || intervalSeconds <= 0) throw new Error('Bildeintervallet må være et positivt tall.')
  if (!Number.isFinite(hastighet) || hastighet < 0) throw new Error('Hastigheten må være et ikke-negativt tall.')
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
      throw new Error(`Kunne ikke trekke ut AVI-bilder lokalt: ${error.message || 'ukjent feil'}`, { cause: error })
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
          if (!(video.videoWidth > 0 && video.videoHeight > 0)) throw new Error(UNDECODABLE_VIDEO)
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
