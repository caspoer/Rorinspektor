// Fast demo-URL — bevisst IKKE en Innstillinger-instilling som yoloServerUrl,
// siden dette er en fastsatt lenke besøkende bare skal åpne. Bytt til endelig
// offentlig backend-URL når hosting er valgt (se Del 4 i planen).
const VLM_SERVER_URL = 'http://localhost:8001'

export async function generateVlmReport(images, jobInfo = {}) {
  const res = await fetch(`${VLM_SERVER_URL}/vlm-report`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      images: images.map(img => ({ base64Jpeg: img.base64Jpeg, avstand: img.avstand ?? null })),
      adresse: jobInfo.adresse || null,
      rortype: jobInfo.rortype || null,
    }),
  })

  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new Error(`VLM-server feil (${res.status}): ${text || res.statusText}`)
  }

  return res.json() // { findings: [...], reportText: '...' }
}

// Les en bildefil og lag en nedskalert JPEG-base64-streng (uten data:-prefiks),
// speiler mønsteret i src/pages/Dataset.jsx sin lokale imageFileToBase64().
export function imageFileToBase64(file, maxW = 768) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      URL.revokeObjectURL(url)
      const scale = Math.min(1, maxW / img.naturalWidth)
      const w = Math.round(img.naturalWidth * scale)
      const h = Math.round(img.naturalHeight * scale)
      const canvas = document.createElement('canvas')
      canvas.width = w
      canvas.height = h
      canvas.getContext('2d').drawImage(img, 0, 0, w, h)
      resolve(canvas.toDataURL('image/jpeg', 0.85).split(',')[1])
    }
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error(`Kunne ikke lese ${file.name}`)) }
    img.src = url
  })
}
