import jsPDF from 'jspdf'
import autoTable from 'jspdf-autotable'

export function downloadPdf(job, observations, reportText) {
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' })
  const W = doc.internal.pageSize.getWidth()

  // Header bar
  doc.setFillColor(13, 18, 32)
  doc.rect(0, 0, W, 28, 'F')
  doc.setTextColor(241, 245, 249)
  doc.setFontSize(16)
  doc.setFont('courier', 'bold')
  doc.text('RØRINSPEKSJONSRAPPORT', 14, 12)
  doc.setFontSize(8)
  doc.setFont('courier', 'normal')
  doc.text('RIN T25:2012 · EN 13508-2 · Gemini-TV kompatibel', 14, 19)
  doc.text(`Generert: ${new Date().toLocaleDateString('nb-NO')}`, W - 14, 19, { align: 'right' })

  let y = 36

  // Job info table
  doc.setTextColor(30, 42, 58)
  doc.setFontSize(10)
  doc.setFont('courier', 'bold')
  doc.text('JOBBINFORMASJON', 14, y)
  y += 4

  const jobFields = [
    ['Kunde', job.kunde || '—'],
    ['Adresse', job.addr || '—'],
    ['Lednings-ID', job.ledId || '—'],
    ['Fra kum', job.fraKum || '—'],
    ['Til kum', job.tilKum || '—'],
    ['Rørtype', `${job.rortype} Ø${job.dim}mm`],
    ['Lengde', `${job.lengde}m`],
    ['Retning', job.retning || 'FRA'],
    ['Operatør', job.operatør || '—'],
    ['Firma', job.firma || '—'],
    ['Dato', job.dato || '—'],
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

  // Observations table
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
    `${typeof o.avstand === 'number' ? o.avstand.toFixed(1) : o.avstand}m`,
    o.kode,
    o.navn,
    String(o.grad),
    `kl. ${o.klokke || '—'}`,
    o.merknad || '',
  ])

  autoTable(doc, {
    startY: y,
    head: [['Avstand', 'Kode', 'Type', 'Grad', 'Posisjon', 'Merknad']],
    body: obsRows,
    theme: 'striped',
    headStyles: { fillColor: [13, 18, 32], textColor: [241, 245, 249], font: 'courier', fontSize: 8 },
    bodyStyles: { font: 'courier', fontSize: 8 },
    columnStyles: {
      0: { cellWidth: 20 },
      1: { cellWidth: 16, fontStyle: 'bold' },
      2: { cellWidth: 40 },
      3: { cellWidth: 12 },
      4: { cellWidth: 20 },
    },
    didParseCell: (data) => {
      if (data.section === 'body' && data.column.index === 3) {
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

  // Footer
  const pageCount = doc.internal.getNumberOfPages()
  for (let i = 1; i <= pageCount; i++) {
    doc.setPage(i)
    doc.setFontSize(7)
    doc.setTextColor(148, 163, 184)
    doc.text(`Side ${i} av ${pageCount}`, W / 2, 290, { align: 'center' })
    doc.text('RIN T25:2012 · EN 13508-2', 14, 290)
    doc.text(job.firma || '', W - 14, 290, { align: 'right' })
  }

  doc.save(`${job.ledId || job.id}_${job.dato}_rapport.pdf`)
}
