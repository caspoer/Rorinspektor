import { jsPDF } from 'jspdf'
import autoTable from 'jspdf-autotable'

const MISSING = 'Ikke oppgitt'
const value = v => v == null || String(v).trim() === '' ? MISSING : String(v)
// Norsk desimalkomma, som i skjermrapporten.
const distance = v => v == null || String(v).trim() === '' ? MISSING : `${String(v).replace('.', ',')} m`

/** Build a PDF locally, so the same export can be verified before saving. */
export function buildReportPdf(job, reportText = '') {
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4', compress: false })
  const W = doc.internal.pageSize.getWidth()
  const H = doc.internal.pageSize.getHeight()
  const warnings = []
  let y = 20

  function room(height) {
    if (y + height > H - 20) { doc.addPage(); y = 20 }
  }
  function title(text, fontSize = 11) {
    room(16)
    doc.setTextColor(30, 42, 58)
    doc.setFont('helvetica', 'bold')
    doc.setFontSize(fontSize)
    const lines = doc.splitTextToSize(text, W - 28)
    for (const line of lines) { room(7); doc.text(line, 14, y); y += 6 }
    y += 2
  }
  function table(body, head) {
    room(20)
    autoTable(doc, {
      startY: y,
      head: head ? [head] : [],
      body,
      theme: head ? 'striped' : 'plain',
      headStyles: { fillColor: [13, 18, 32], textColor: [255, 255, 255] },
      styles: { font: 'helvetica', fontSize: 8, cellPadding: 2, overflow: 'linebreak' },
      margin: { left: 14, right: 14, bottom: 20 },
    })
    y = doc.lastAutoTable.finalY + 8
  }
  function linesOfText(text) {
    doc.setFont('helvetica', 'normal')
    doc.setFontSize(9)
    for (const line of doc.splitTextToSize(text, W - 28)) {
      room(6)
      doc.text(line, 14, y)
      y += 5
    }
    y += 4
  }

  title('RØRINSPEKSJONSRAPPORT', 16)
  table([
    ['Kunde', value(job.kunde)], ['Adresse', value(job.addr)],
    ['Operatør', value(job.operatør)], ['Firma', value(job.firma)],
    ['Inspeksjonsdato', value(job.dato)], ['Oppdrag', value(job.vaarRef || job.oppdragNr || job.id)],
  ])

  const segments = Array.isArray(job.segmenter) ? job.segmenter : []
  if (!segments.length) linesOfText('Ingen segmenter er registrert i oppdraget.')
  for (const [index, seg] of segments.entries()) {
    const segmentName = value(seg.navn)
    title(`Segment ${index + 1}: ${segmentName}`)
    table([
      ['Lednings-ID', value(seg.ledId)], ['Fra kum', value(seg.fraKum)],
      ['Til kum', value(seg.tilKum)], ['Retning', value(seg.retning)],
      ['Rørtype', value(seg.rortype || seg.rorBruk)], ['Materiale', value(seg.material)],
      ['Dimensjon', seg.dim == null || String(seg.dim).trim() === '' ? MISSING : `${seg.dim} mm`],
      ['Lengde', distance(seg.lengde)], ['Standard (registrert)', value(seg.standard)],
    ])
    // Samme rekkefølge som skjermrapporten (Report.jsx): stigende avstand.
    const observations = (Array.isArray(seg.obs) ? seg.obs : []).filter(o => o.status === 'confirmed')
      .sort((a, b) => (a.avstand || 0) - (b.avstand || 0))
    title(`Bekreftede observasjoner: ${observations.length}`, 10)
    if (!observations.length) {
      linesOfText('Ingen bekreftede observasjoner registrert for dette segmentet.')
      continue
    }
    table(observations.map((o, i) => [
      String(i + 1), o.avstandKilde === 'estimat' ? `${distance(o.avstand)} (est.)` : distance(o.avstand), value(o.kode), value(o.navn || o.type),
      value(o.grad), value(o.klokke), value(o.merknad),
    ]), ['Nr.', 'Avstand', 'Kode', 'Observasjon', 'Grad', 'Kl.', 'Merknad'])

    title('Bilder knyttet til observasjoner', 10)
    for (const [i, o] of observations.entries()) {
      const caption = `Observasjon ${i + 1}: ${value(o.kode)}, ${distance(o.avstand)}`
      room(14)
      linesOfText(caption)
      if (!o.frameBase64) {
        if (o.frameStorageKey || o.imageLoadError) {
          const warning = `Segment ${index + 1}, observasjon ${i + 1}: lagret bilde kunne ikke hentes.`
          warnings.push(warning)
          linesOfText(warning)
        } else {
          linesOfText('Bilde er ikke lagret for observasjonen.')
        }
        continue
      }
      const image = o.frameBase64.startsWith('data:') ? o.frameBase64 : `data:image/jpeg;base64,${o.frameBase64}`
      try {
        const properties = doc.getImageProperties(image)
        const maxWidth = W - 28
        const maxHeight = 100
        const ratio = Math.min(maxWidth / properties.width, maxHeight / properties.height)
        const imageWidth = properties.width * ratio
        const imageHeight = properties.height * ratio
        room(imageHeight + 5)
        doc.addImage(image, properties.fileType, 14, y, imageWidth, imageHeight)
        y += imageHeight + 5
      } catch {
        const warning = `Segment ${index + 1}, observasjon ${i + 1}: bildet kunne ikke leses eller legges inn.`
        warnings.push(warning)
        linesOfText(warning)
      }
    }
  }

  if (reportText) {
    title('AI-generert vurdering - må kontrolleres av rørinspektør', 10)
    linesOfText(reportText)
  }
  const pageCount = doc.internal.getNumberOfPages()
  for (let i = 1; i <= pageCount; i++) {
    doc.setPage(i)
    doc.setFont('helvetica', 'normal')
    doc.setFontSize(7)
    doc.setTextColor(100, 116, 139)
    doc.text(`Side ${i} av ${pageCount}`, W / 2, H - 7, { align: 'center' })
  }
  return { doc, warnings }
}

export function downloadPdf(job, reportText = '') {
  const { doc, warnings } = buildReportPdf(job, reportText)
  const identifier = String(job.vaarRef || job.oppdragNr || job.id || 'oppdrag').replace(/[\\/:*?"<>|]/g, '_')
  const date = String(job.dato || 'uten_dato').replace(/[\\/:*?"<>|]/g, '_')
  doc.save(`${identifier}_${date}_rapport.pdf`)
  return warnings
}
