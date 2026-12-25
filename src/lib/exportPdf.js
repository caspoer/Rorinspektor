import { jsPDF } from 'jspdf'
import autoTable from 'jspdf-autotable'
import { drawSketchOnPdf } from './sketch/pdf.js'

const REPORT_BASIS = 'RIN-tilpasset operatørkontrollert arbeidsrapport'
const FORMAL_CONFORMANCE_NOTICE = 'Formell Norsk Vann 234/2018-konformitet hevdes ikke før kode- og graderingsgrunnlaget er migrert og operatørvalidert.'

const display = value => (value === null || value === undefined || String(value).trim() === '' ? '-' : String(value))

function formatDate(value, includeTime = false) {
  if (!value) return '-'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return new Intl.DateTimeFormat('nb-NO', {
    dateStyle: 'medium',
    ...(includeTime ? { timeStyle: 'medium' } : {}),
    timeZone: 'Europe/Oslo',
  }).format(date)
}

export function createPdfDocument(job, observations, reportText, meta = {}) {
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' })
  const W = doc.internal.pageSize.getWidth()
  const approved = meta.status === 'approved'
  const generatedAt = meta.generatedAt || new Date().toISOString()

  // Header bar
  doc.setFillColor(13, 18, 32)
  doc.rect(0, 0, W, 30, 'F')
  doc.setTextColor(241, 245, 249)
  doc.setFontSize(16)
  doc.setFont('courier', 'bold')
  doc.text('RØRINSPEKSJONSRAPPORT', 14, 12)
  doc.setFontSize(8)
  doc.setFont('courier', 'normal')
  doc.text(REPORT_BASIS, 14, 18)
  doc.setFont('courier', 'bold')
  doc.setTextColor(approved ? 134 : 253, approved ? 239 : 186, approved ? 172 : 116)
  doc.text(approved ? 'OPERATØRKONTROLL UTFØRT' : 'UTKAST - OPERATØRKONTROLL KREVES', 14, 24)
  doc.setFont('courier', 'normal')
  doc.setTextColor(241, 245, 249)
  doc.text(`Generert: ${formatDate(generatedAt, true)}`, W - 14, 18, { align: 'right' })
  if (meta.version) doc.text(`Versjon ${meta.version}`, W - 14, 24, { align: 'right' })

  let y = 38

  // Job info table
  doc.setTextColor(30, 42, 58)
  doc.setFontSize(10)
  doc.setFont('courier', 'bold')
  doc.text('OPPDRAGSINFORMASJON', 14, y)
  y += 4

  const jobFields = [
    ['Oppdragsnummer', job.oppdragNr || job.id || '-'],
    ['Kunde', job.kunde || '-'],
    ['Adresse', job.addr || '-'],
    ['Kontakt', job.kontakt || '-'],
    ['Kundereferanse', job.vaarRef || '-'],
    ['Operatør', job.operatør || '-'],
    ['Firma', job.firma || '-'],
    ['Dato', job.dato || '-'],
    ['Tilstede', job.tilStede || '-'],
    ['Merking', job.merking || '-'],
    ['Beskrivelse', job.beskrivelse || '-'],
  ]

  autoTable(doc, {
    startY: y,
    head: [],
    body: jobFields,
    theme: 'plain',
    styles: { fontSize: 9, font: 'courier', cellPadding: 2 },
    columnStyles: {
      0: { fontStyle: 'bold', cellWidth: 40, textColor: [71, 85, 105] },
      1: { textColor: [15, 23, 42] },
    },
    margin: { left: 14, right: 14 },
  })

  y = doc.lastAutoTable.finalY + 8

  if (approved) {
    doc.setFont('courier', 'bold')
    doc.setFontSize(10)
    doc.setTextColor(30, 42, 58)
    doc.text('GODKJENNINGSKVITTERING', 14, y)
    y += 4
    autoTable(doc, {
      startY: y,
      body: [
        ['Godkjent av', display(meta.approvedBy?.fullName || meta.approvedBy?.email || meta.approvedBy)],
        ['Godkjent tidspunkt', formatDate(meta.approvedAt, true)],
        ['Kildesnapshot SHA-256', display(meta.sourceSnapshotSha256)],
      ],
      theme: 'grid',
      styles: { fontSize: 7.5, font: 'courier', cellPadding: 2 },
      columnStyles: { 0: { fontStyle: 'bold', cellWidth: 44 }, 1: { overflow: 'linebreak' } },
      margin: { left: 14, right: 14 },
    })
    y = doc.lastAutoTable.finalY + 8
  }

  doc.setFont('courier', 'bold')
  doc.setFontSize(10)
  doc.setTextColor(30, 42, 58)
  doc.text('RAPPORTERINGSGRUNNLAG', 14, y)
  y += 4
  autoTable(doc, {
    startY: y,
    body: [
      ['Arbeidsflyt', REPORT_BASIS],
      ['Formell konformitet', FORMAL_CONFORMANCE_NOTICE],
      ['Gradering', meta.gradingBasis || 'Intern skala 1-5; operatørkontroll kreves.'],
    ],
    theme: 'plain',
    styles: { fontSize: 7.5, font: 'courier', cellPadding: 1.6 },
    columnStyles: { 0: { fontStyle: 'bold', cellWidth: 40, textColor: [71, 85, 105] } },
    margin: { left: 14, right: 14 },
  })
  y = doc.lastAutoTable.finalY + 8

  const segments = Array.isArray(job.segmenter) ? job.segmenter : []
  for (const [index, segment] of segments.entries()) {
    if (y > 235) { doc.addPage(); y = 18 }
    doc.setFont('courier', 'bold')
    doc.setFontSize(10)
    doc.setTextColor(30, 42, 58)
    doc.text(`LEDNINGSSTREKNING ${index + 1} AV ${segments.length}`, 14, y)
    y += 4
    autoTable(doc, {
      startY: y,
      body: [
        ['Navn / lednings-ID', segment.navn || segment.ledId || segment.id, 'Fra - til', `${display(segment.fraKum)} - ${display(segment.tilKum)}`],
        ['Retning', segment.retning, 'Lengdereferanse', segment.lengdeReferanse],
        ['Dimensjon / form', `${display(segment.dim)} mm / ${display(segment.rorform)}`, 'Materiale', segment.material || segment.rortype],
        ['Ledningstype / bruk', segment.rorBruk, 'Avrenning', segment.avrenning],
        ['Inspeksjonsmetode', segment.inspeksjonsmetode, 'Formål', segment.inspeksjonsformal],
        ['Forarbeid', segment.forarbeid, 'Kameratype', segment.kameratype],
        ['Lengde', segment.lengde === null || segment.lengde === undefined ? '-' : `${segment.lengde} m`, 'Kamerahastighet', segment.hastighet ? `${segment.hastighet} m/s` : '-'],
        ['Kodesystem', segment.standard, 'Overflateforhold', segment.overflateforhold],
        ['Lagringsmedium', segment.lagringsmedium, 'Lagringsreferanse', segment.lagringsreferanse],
        ['Generell kommentar', segment.generellKommentar, '', ''],
      ].map(row => row.map(display)),
      theme: 'grid',
      styles: { font: 'courier', fontSize: 7, cellPadding: 1.5 },
      columnStyles: {
        0: { fontStyle: 'bold', cellWidth: 34, textColor: [71, 85, 105] },
        1: { cellWidth: 56 },
        2: { fontStyle: 'bold', cellWidth: 34, textColor: [71, 85, 105] },
      },
      margin: { left: 14, right: 14 },
    })
    y = doc.lastAutoTable.finalY + 8
  }

  // Observations table
  if (y > 250) { doc.addPage(); y = 18 }
  doc.setFont('courier', 'bold')
  doc.setFontSize(10)
  doc.setTextColor(30, 42, 58)
  doc.text(`OBSERVASJONER (${observations.length} stk)`, 14, y)
  y += 4

  const GRAD_COLORS = {
    1: [22, 163, 74],
    2: [101, 163, 13],
    3: [217, 119, 6],
    4: [234, 88, 12],
    5: [220, 38, 38],
  }

  const obsRows = observations.map(o => [
    o.segmentName || o.segmentId || '-',
    o.avstand == null || o.avstand === '' ? '-' : `${typeof o.avstand === 'number' ? o.avstand.toFixed(1) : o.avstand} m`,
    o.kode || o.type || '-',
    o.navn || o.type || '-',
    o.grad == null ? '' : String(o.grad),
    `kl. ${o.klokke || '-'}`,
    o.merknad || '',
  ])

  autoTable(doc, {
    startY: y,
    head: [['Strekning', 'Avstand', 'Kode', 'Observasjon', 'Grad', 'Posisjon', 'Merknad']],
    body: obsRows,
    theme: 'striped',
    headStyles: { fillColor: [13, 18, 32], textColor: [241, 245, 249], font: 'courier', fontSize: 8 },
    bodyStyles: { font: 'courier', fontSize: 8 },
    columnStyles: {
      0: { cellWidth: 27 },
      1: { cellWidth: 17 },
      2: { cellWidth: 14, fontStyle: 'bold' },
      3: { cellWidth: 34 },
      4: { cellWidth: 10 },
      5: { cellWidth: 18 },
    },
    didParseCell: (data) => {
      if (data.section === 'body' && data.column.index === 4) {
        const grad = parseInt(data.cell.raw)
        const color = GRAD_COLORS[grad] || [100, 116, 139]
        data.cell.styles.textColor = color
        data.cell.styles.fontStyle = 'bold'
      }
    },
    margin: { left: 14, right: 14 },
  })

  y = doc.lastAutoTable.finalY + 10

  // Report text
  if (reportText) {
    if (y > 230) { doc.addPage(); y = 20 }
    doc.setFont('courier', 'bold')
    doc.setFontSize(10)
    doc.setTextColor(30, 42, 58)
    doc.text('VURDERING OG ANBEFALINGER', 14, y)
    y += 6
    doc.setFont('courier', 'normal')
    doc.setFontSize(8.5)
    doc.setTextColor(15, 23, 42)
    const lines = doc.splitTextToSize(reportText, W - 28)
    for (const line of lines) {
      if (y > 275) { doc.addPage(); y = 20 }
      doc.text(line, 14, y)
      y += 5
    }
  }

  // Ledningsskisse (valgfri). Tegnes som vektor, slik at serveren kan lage samme side uten canvas.
  const sketchElements = Array.isArray(meta.sketch?.elements) ? meta.sketch.elements : []
  if (sketchElements.length) {
    doc.addPage()
    doc.setFont('courier', 'bold')
    doc.setFontSize(11)
    doc.setTextColor(30, 42, 58)
    doc.text('LEDNINGSSKISSE', 14, 16)
    doc.setFont('courier', 'normal')
    doc.setFontSize(8)
    doc.text('Skjematisk skisse, ikke i målestokk. Avstander er målt langs ledningen.', 14, 22)
    doc.setDrawColor(216, 218, 225)
    doc.setLineWidth(0.2)
    doc.rect(14, 26, W - 28, 236)
    drawSketchOnPdf(doc, meta.sketch, { x: 16, y: 28, width: W - 32, height: 232 })
    const drafts = sketchElements.filter(element => element.auto === true).length
    doc.setFont('courier', 'normal')
    doc.setFontSize(8)
    doc.setTextColor(drafts ? 138 : 30, drafts ? 90 : 42, drafts ? 15 : 58)
    doc.text(drafts
      ? `${drafts} element${drafts === 1 ? '' : 'er'} er ubekreftet autoutkast (vist stiplet) og må kontrolleres.`
      : 'Alle elementer er kontrollert av operatør.', 14, 268)
  }

  const photos = observations.filter(observation => observation.frameBase64)
  if (photos.length) {
    for (const [index, observation] of photos.entries()) {
      doc.addPage()
      doc.setFont('courier', 'bold')
      doc.setFontSize(11)
      doc.setTextColor(30, 42, 58)
      doc.text(`OBSERVASJONSFOTO ${index + 1} AV ${photos.length}`, 14, 16)
      doc.setFont('courier', 'normal')
      doc.setFontSize(8.5)
      doc.text(`${observation.segmentName || observation.segmentId || 'Strekning'} · ${observation.kode || observation.type || ''} · ${observation.avstand ?? '-'} m · kl. ${observation.klokke || '-'}`, 14, 23)
      try {
        doc.addImage(`data:image/jpeg;base64,${observation.frameBase64}`, 'JPEG', 14, 30, W - 28, 101)
      } catch {
        doc.setTextColor(163, 42, 31)
        doc.text('Bildet kunne ikke bygges inn i PDF-filen.', 14, 40)
      }
      doc.setTextColor(30, 42, 58)
      const caption = `${observation.navn || observation.type || ''}${observation.grad ? ` · gradering ${observation.grad}` : ''}${observation.merknad ? ` · ${observation.merknad}` : ''}`
      doc.text(doc.splitTextToSize(caption, W - 28), 14, 138)
      if (observation.sourceFileId) doc.text(`Bildefil-ID: ${observation.sourceFileId}`, 14, 151)
    }
  }

  // Footer
  const pageCount = doc.internal.getNumberOfPages()
  for (let i = 1; i <= pageCount; i++) {
    doc.setPage(i)
    doc.setFontSize(6.5)
    doc.setTextColor(100, 116, 139)
    doc.text(`Side ${i} av ${pageCount}`, W / 2, 290, { align: 'center' })
    doc.text(REPORT_BASIS, 14, 290)
    doc.text(job.firma || '', W - 14, 290, { align: 'right' })
  }

  return doc
}

export function snapshotToPdfData(snapshot, photoBase64ByFileId = {}) {
  const jobData = snapshot?.job || {}
  const job = {
    id: jobData.id,
    oppdragNr: jobData.orderNumber,
    vaarRef: jobData.customerReference,
    kunde: jobData.customer,
    kontakt: jobData.contact,
    addr: jobData.address,
    firma: jobData.company,
    operatør: jobData.operator,
    epost: jobData.email,
    telefon: jobData.phone,
    merking: jobData.marking,
    tilStede: jobData.presentPerson,
    beskrivelse: jobData.description,
    dato: jobData.inspectionDate,
    segmenter: (snapshot?.segments || []).map(segment => ({
      id: segment.id, navn: segment.name, fraKum: segment.fromNode, tilKum: segment.toNode,
      retning: segment.direction, ledId: segment.assetId, dim: segment.dimensionMm,
      rortype: segment.pipeType, material: segment.material, avrenning: segment.drainage,
      rorBruk: segment.pipeUse, forarbeid: segment.prework, kameratype: segment.cameraType,
      lengde: segment.lengthM, hastighet: segment.cameraSpeedMps, standard: segment.codingSystem,
      inspeksjonsmetode: segment.inspectionMethod, inspeksjonsformal: segment.inspectionPurpose,
      lengdeReferanse: segment.lengthReference, overflateforhold: segment.surfaceCondition,
      rorform: segment.pipeShape, lagringsmedium: segment.storageMedium,
      lagringsreferanse: segment.storageReference, generellKommentar: segment.generalComment,
    })),
  }
  const observations = (snapshot?.observations || []).map(observation => ({
    id: observation.id, segmentId: observation.segmentId, segmentName: observation.segmentName,
    type: observation.type, kode: observation.code, navn: observation.name, grad: observation.severity,
    klokke: observation.clockPosition, avstand: observation.distanceM, frameTime: observation.frameTimeS,
    merknad: observation.note, confidence: observation.confidence, bbox: observation.bbox,
    sourceFileId: observation.photoFileId,
    frameBase64: observation.photoFileId ? photoBase64ByFileId[observation.photoFileId] : undefined,
  }))
  return { job, observations, reportText: snapshot?.summary || '', sketch: snapshot?.sketch?.data || null }
}

export function reportPdfFilename(job, meta = {}) {
  const reference = job.oppdragNr || job.ledId || job.id || 'rorinspeksjon'
  const safe = String(reference).replace(/[^a-zA-Z0-9æøåÆØÅ._-]+/g, '_')
  const version = meta.version ? `_v${meta.version}` : ''
  const status = meta.status === 'approved' ? '_godkjent' : '_utkast'
  return `${safe}_${job.dato || 'udatert'}_rapport${version}${status}.pdf`
}

export function buildPdfBytes(job, observations, reportText, meta = {}) {
  return new Uint8Array(createPdfDocument(job, observations, reportText, meta).output('arraybuffer'))
}

export function buildPdfBlob(job, observations, reportText, meta = {}) {
  return new Blob([buildPdfBytes(job, observations, reportText, meta)], { type: 'application/pdf' })
}

export function downloadPdf(job, observations, reportText, meta = {}) {
  createPdfDocument(job, observations, reportText, meta).save(reportPdfFilename(job, meta))
}
