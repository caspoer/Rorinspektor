// Preserve each observation's segment even when IDs or distances repeat.
export function confirmedReportObservations(job) {
  return (job.segmenter || []).flatMap((segment, index) =>
    (segment.obs || []).filter(obs => obs.status === 'confirmed').map(obs => ({
      ...obs,
      reportSegmentId: segment.id ?? null,
      reportSegmentName: segment.navn || segment.fraKum || `Segment ${index + 1}`,
      reportPipeId: segment.ledId || null,
    })))
}

export function formatReportObservations(observations) {
  return observations.map(o => {
    const segment = o.reportSegmentName || 'Ikke oppgitt'
    const pipe = o.reportPipeId || 'Ikke oppgitt'
    const location = o.avstand == null || o.avstand === '' ? 'ikke oppgitt' : `${o.avstand} m`
    return `- Segment: ${segment} (ID: ${o.reportSegmentId || 'ikke oppgitt'}, lednings-ID: ${pipe}); ${o.kode || 'ukjent kode'} (${o.navn || o.type || 'ukjent'}): grad ${o.grad ?? 'ikke oppgitt'}, kl. ${o.klokke || 'ikke oppgitt'}, ved ${location}. ${o.merknad || ''}`
  }).join('\n')
}

export function reportImageUrl(image) {
  if (!image) return ''
  return image.startsWith('data:image/') ? image : `data:image/jpeg;base64,${image}`
}

export function observationFrameTime(observation) {
  const time = observation.frameTime
  if (time == null || time === '') return null
  const number = Number(time)
  return Number.isFinite(number) && number >= 0 ? number : null
}
