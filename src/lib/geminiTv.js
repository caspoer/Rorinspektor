export function generateGeminiTv(job, observations) {
  const lines = [
    'GEMINI;TV;2.5',
    `DATO;${job.dato}`,
    `FIRMA;${job.firma || ''}`,
    `OPERATØR;${job.operatør || ''}`,
    `KUNDE;${job.kunde || ''}`,
    ';',
    `LEDNING;${job.ledId};${job.fraKum};${job.tilKum};${job.rortype};${job.dim};${job.lengde};${job.retning || 'FRA'};`,
    ';',
  ]

  for (const obs of observations) {
    const avstand = typeof obs.avstand === 'number' ? obs.avstand.toFixed(1) : obs.avstand
    lines.push(`OBS;${avstand};${obs.kode};${obs.grad};${obs.klokke || ''};;${obs.sekund || ''};;${obs.merknad || ''}`)
  }

  lines.push(`SLUTT;${job.ledId}`)
  return lines.join('\r\n')
}

export function downloadGeminiTv(job, observations) {
  const content = generateGeminiTv(job, observations)
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${job.ledId || job.id}_${job.dato}_GeminiTV.txt`
  a.click()
  URL.revokeObjectURL(url)
}
