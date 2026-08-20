import { mkdir, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'

import { buildPdfBytes } from '../../src/lib/exportPdf.js'

const outputPath = 'D:/rorinspektor/output/pdf/rin_tilpasset_godkjent_eksempel_v1.pdf'
const samplePhoto = '/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAeACgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDwKtfw34S1jxddm30jT5r6RfvlAAicEjc5wq52nGSM4wKyK+y/hbpFno/gDQls7dLcXFnFcy7eskropZiepJP5AADgAVHHvGE+EMvhXoUlOpUfLG/wqyu27Wb9Fa/ddfN4W4fjxBipUqs+WEFd23fSy6L1d/Q+bbj4IeN7a3lmfQnKRqXIjuIXYgDPCq5JPsASa4m4t5bS4lgnieGeJikkcilWRgcEEHkEHtX3lXzz+0/pFna6loeoQ26RXl2syXEq8GQJ5ezPYkBiM9cYHQDH59wP4oY3iHNoZVmNCCdRS5ZQurOMXL3lKUtGk9U97adV9ZxNwThspwEsdhKsmoWupWd02lo0l1a36dTxCiiiv6PPyAK9B+HPxn1b4f2/2Ewpqelbi4tpXKtGSDny352gkgkEEcHGCSa8+oryM0ynA51hZYPMKSqU30ffumrNPzTTO/BY/E5bWWIwk3Ca6r8mtmvJ6Hu1x+1LK1vKIPDaRzlSI3kvS6q2OCVEYJGe2Rn1FeQeKvFWo+Mtam1PU5vNuJOFVeEiQdEQdlGf1JOSSTkUV4uS8IZHw9VlWyzDKE2rN3lJ27JybaXe1rno5jn+Z5tBU8bWcorW1klf0ilf5hRRRX2J8+f/2Q=='

const job = {
  id: 'JOB-PDF-QA-001',
  oppdragNr: 'QA-2026-001',
  vaarRef: 'KUNDE-REF-42',
  kunde: 'Eksempel kommune',
  kontakt: 'Kari Kontrollør',
  addr: 'Testveien 12, 0001 Oslo',
  firma: 'Rørinspektør Eksempel AS',
  operatør: 'Ola Operatør',
  dato: '20.08.2026',
  segmenter: [
    {
      id: 'SEG-001', navn: 'Kum 101 til kum 102', fraKum: 'K101', tilKum: 'K102', retning: 'Medstrøms', ledId: 'SP-101-102',
      dim: 160, material: 'PVC', avrenning: 'Selvfall', rorBruk: 'Spillvann', forarbeid: 'Høytrykkspylt', kameratype: 'Stakekamera',
      lengde: 18.4, standard: 'Norsk Vann 234/2018', inspeksjonsmetode: 'Rørinspeksjon med stakekamera',
      inspeksjonsformal: 'Tilstandskontroll', lengdeReferanse: 'Senter kumlokk', rorform: 'Sirkulær',
      overflateforhold: 'Kommunal vei', lagringsmedium: 'Digital video', lagringsreferanse: 'QA-2026-001_SEG-001.mp4',
      generellKommentar: 'Ledningen er inspisert i medstrøms retning. Alle observasjoner er kontrollert av operatør.',
    },
    {
      id: 'SEG-002', navn: 'Kum 102 til kum 103', fraKum: 'K102', tilKum: 'K103', retning: 'Motstrøms', ledId: 'SP-102-103',
      dim: 200, material: 'Betong', avrenning: 'Selvfall', rorBruk: 'Spillvann', forarbeid: 'Høytrykkspylt', kameratype: 'Traktorkamera',
      lengde: 27.1, standard: 'Norsk Vann 234/2018', inspeksjonsmetode: 'Rørinspeksjon med selvgående kamera',
      inspeksjonsformal: 'Tilstandskontroll', lengdeReferanse: 'Senter kumlokk', rorform: 'Sirkulær',
      overflateforhold: 'Grøntareal', lagringsmedium: 'Digital video', lagringsreferanse: 'QA-2026-001_SEG-002.mp4',
      generellKommentar: 'Eksempelsegment brukt til visuell kontroll av rapportoppsettet.',
    },
  ],
}

const observations = [
  {
    id: 'OBS-TK-001', segmentId: 'SEG-001', segmentName: 'Kum 101 til kum 102', type: 'TK', kode: 'TK', navn: 'Tilkobling',
    avstand: 4.2, klokke: '3', grad: 3, confidence: 0.87, bbox: { cx: 0.64, cy: 0.35, w: 0.18, h: 0.16 },
    merknad: 'Selvstendig sidegren. Boksen dekker bare tilkoblingspunktet.', sourceFileId: 'FILE-TK-001', frameBase64: samplePhoto,
  },
  {
    id: 'OBS-RE-001', segmentId: 'SEG-001', segmentName: 'Kum 101 til kum 102', type: 'RE', kode: 'RE', navn: 'Retningsendring',
    avstand: 11.8, klokke: '12', confidence: 0.79, bbox: { cx: 0.49, cy: 0.43, w: 0.22, h: 0.19 },
    merknad: 'Lokalisert overgang der hovedløpet endrer retning.',
  },
  {
    id: 'OBS-RB-001', segmentId: 'SEG-002', segmentName: 'Kum 102 til kum 103', type: 'RB', kode: 'RB', navn: 'Rørbrudd',
    avstand: 8.6, klokke: '7-9', grad: 4, confidence: 0.92, bbox: { cx: 0.42, cy: 0.65, w: 0.24, h: 0.20 },
    merknad: 'Eksempel på senere utvidbar kategori.', sourceFileId: 'FILE-RB-001', frameBase64: samplePhoto,
  },
  {
    id: 'OBS-FS-001', segmentId: 'SEG-002', segmentName: 'Kum 102 til kum 103', type: 'FS', kode: 'FS', navn: 'Forskjøvet skjøt',
    avstand: 19.3, klokke: '10-2', grad: 3, confidence: 0.84, bbox: { cx: 0.51, cy: 0.42, w: 0.28, h: 0.12 },
    merknad: 'Skjøten er lokalisert uten at boksen dekker hele røret.', sourceFileId: 'FILE-FS-001', frameBase64: samplePhoto,
  },
]

const reportText = 'Inspeksjonen viser én tilkobling og én lokalisert retningsendring i første segment. I andre segment er det registrert et eksempel på rørbrudd og en forskjøvet skjøt. FP i operatørvisningen kan aggregeres som TK og RE, mens de interne klassene beholdes for sporbarhet. Rapporten er kontrollert av operatør før godkjenning.'
const meta = {
  status: 'approved', version: 1, generatedAt: '2026-08-20T13:45:00.000Z', approvedAt: '2026-08-20T14:00:00.000Z',
  approvedBy: { fullName: 'Ola Operatør', email: 'ola@example.no' },
  sourceSnapshotSha256: '6A7D1CBBD06EA089F7554DF7A250E14F48399777DE72876D60B0A039620C2F74',
  gradingBasis: 'Intern operatørgradering 1-5. Rapporten hevder ikke formell NS-EN 13508-2-samsvar.',
}

await mkdir(dirname(outputPath), { recursive: true })
await writeFile(outputPath, buildPdfBytes(job, observations, reportText, meta))
console.log(outputPath)
