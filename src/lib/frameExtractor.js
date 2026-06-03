import { extractFramesFromAvi } from './aviParser.js'
import { scoreCanvas } from './sharpness.js'
import { getSettings } from './storage.js'

const MAX_W = 640
const CANDIDATES_PER_INTERVAL = 3

async function extractFramesViaServer(videoFile, intervalSeconds, hastighet, onProgress) {
  const serverUrl = (getSettings().yoloServerUrl || '').trim().replace(/\/$/, '')
  if (!serverUrl) return null

  if (onProgress) onProgress(0, 1)
  const formData = new FormData()
  formData.append('file', videoFile)
  formData.append('interval_seconds', String(intervalSeconds))
  formData.append('hastighet', String(hastighet))

  try {
    const res = await fetch(`${serverUrl}/extract-frames`, { method: 'POST', body: formData })
    if (!res.ok) return null
    const data = await res.json()
    if (data.error || !Array.isArray(data.frames) || data.frames.length === 0) return null
    if (onProgress) onProgress(1, 1)
    return data.frames
  } catch {
    return null
  }
}

export async function extractFrames(videoFile, intervalSeconds = 3, hastighet = 0.1, onProgress) {
  const name = videoFile.name.toLowerCase()
  const type = videoFile.type.toLowerCase()
  const isAvi = name.endsWith('.avi') || type === 'video/x-msvideo' || type === 'video/avi'
  if (isAvi) {
    // Server-side extraction handles proprietary MJPEG cameras that browsers can't decode
    const serverFrames = await extractFramesViaServer(videoFile, intervalSeconds, hastighet, onProgress)
    if (serverFrames) return serverFrames
    return extractFramesFromAvi(videoFile, intervalSeconds, hastighet, onProgress)
  }

  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(videoFile)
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
          const t = targets[targetIdx]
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

      video.addEventListener('seeked', () => waitForDecodedFrame(drawAndScore))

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
