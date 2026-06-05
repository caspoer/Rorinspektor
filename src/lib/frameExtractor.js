import { extractFramesFromAvi } from './aviParser.js'
import { extractFramesViaServer } from './yolo.js'
import { getSettings } from './storage.js'

export async function extractFrames(videoFile, intervalSeconds = 3, hastighet = 0.1, onProgress) {
  const name = videoFile.name.toLowerCase()
  const type = videoFile.type.toLowerCase()
  const isAvi = name.endsWith('.avi') || type === 'video/x-msvideo' || type === 'video/avi'
  if (isAvi) {
    // AVI (esp. proprietary DVR MJPEG) is unreliable in-browser. If a YOLO
    // server is configured, let it decode with OpenCV/ffmpeg — far more robust.
    const serverUrl = (getSettings().yoloServerUrl || '').trim()
    if (serverUrl) {
      try {
        return await extractFramesViaServer(videoFile, intervalSeconds, hastighet, onProgress)
      } catch (err) {
        console.warn('[frames] Server-uttrekk feilet, faller tilbake til nettleser-parser:', err)
      }
    }
    return extractFramesFromAvi(videoFile, intervalSeconds, hastighet, onProgress)
  }

  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(videoFile)
    const video = document.createElement('video')
    video.muted = true
    video.preload = 'metadata'

    video.addEventListener('loadedmetadata', () => {
      const duration = video.duration
      const times = []
      for (let t = 0; t < duration; t += intervalSeconds) {
        times.push(t)
      }
      if (times.length === 0) {
        URL.revokeObjectURL(url)
        resolve([])
        return
      }

      const canvas = document.createElement('canvas')
      const ctx = canvas.getContext('2d')
      const frames = []
      let idx = 0

      const captureNext = () => {
        if (idx >= times.length) {
          URL.revokeObjectURL(url)
          resolve(frames)
          return
        }
        video.currentTime = times[idx]
      }

      const MAX_W = 640

      const drawAndCapture = () => {
        const scale = Math.min(1, MAX_W / video.videoWidth)
        canvas.width = Math.round(video.videoWidth * scale)
        canvas.height = Math.round(video.videoHeight * scale)
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
        const base64 = canvas.toDataURL('image/jpeg', 0.72).split(',')[1]
        frames.push({
          timeSeconds: times[idx],
          distanceMeters: parseFloat((times[idx] * hastighet).toFixed(2)),
          base64Jpeg: base64,
        })
        if (onProgress) onProgress(idx + 1, times.length)
        idx++
        captureNext()
      }

      // Wait until the seeked frame is actually decoded before drawing.
      // requestVideoFrameCallback never fires for offscreen video elements,
      // so we use double RAF + small timeout — reliable on Android WebView.
      const waitForDecodedFrame = (cb) => {
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            setTimeout(cb, 30)
          })
        })
      }

      video.addEventListener('seeked', () => waitForDecodedFrame(drawAndCapture))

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
