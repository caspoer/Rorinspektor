export const OBSERVATIONS = [
  { id: 'rotinntrenging', kode: 'RSA', navn: 'Rotiinntrengning',    ikon: '🌿', farge: '#16a34a' },
  { id: 'sprekk_lang',    kode: 'CRL', navn: 'Sprekk (langsgående)', ikon: '⚡', farge: '#EF4444' },
  { id: 'sprekk_tverr',   kode: 'CRC', navn: 'Sprekk (tverrgående)', ikon: '💥', farge: '#DC2626' },
  { id: 'rorbrudd',       kode: 'BAB', navn: 'Rørbrudd',             ikon: '🔴', farge: '#B91C1C' },
  { id: 'deformasjon',    kode: 'DAF', navn: 'Deformasjon',          ikon: '🔸', farge: '#F59E0B' },
  { id: 'avleiring',      kode: 'DEB', navn: 'Avleiring',            ikon: '🟤', farge: '#92400E' },
  { id: 'korrosjon',      kode: 'CCF', navn: 'Korrosjon',            ikon: '🟠', farge: '#EA580C' },
  { id: 'skjot_forsk',    kode: 'DJO', navn: 'Forskjøvet skjøt',    ikon: '↔️',  farge: '#7C3AED' },
  { id: 'apen_skjot',     kode: 'DJL', navn: 'Åpen skjøt',          ikon: '🔓', farge: '#6D28D9' },
  { id: 'stikkledning',   kode: 'LCA', navn: 'Stikkledning',         ikon: '🔀', farge: '#0EA5E9' },
  { id: 'avleiring_fast', kode: 'DEH', navn: 'Fast avleiring',       ikon: '🧱', farge: '#78350F' },
]

export const SEVERITY = [
  { grad: 1, label: 'Meget liten', farge: '#16a34a' },
  { grad: 2, label: 'Liten',       farge: '#65a30d' },
  { grad: 3, label: 'Moderat',     farge: '#d97706' },
  { grad: 4, label: 'Stor',        farge: '#ea580c' },
  { grad: 5, label: 'Kritisk',     farge: '#dc2626' },
]

export const KLOKKE_POSISJONER = ['12', '1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11']

export const RORTYPER = [
  { kode: 'PVC', label: 'PVC' },
  { kode: 'CON', label: 'Betong' },
  { kode: 'CLY', label: 'Leire' },
  { kode: 'CAS', label: 'Støpejern' },
  { kode: 'PP',  label: 'PP' },
  { kode: 'GRP', label: 'GRP (glassfiber)' },
]

export const DIMENSJONER = ['100', '110', '150', '160', '200', '250', '300', '400', '500', '600']
