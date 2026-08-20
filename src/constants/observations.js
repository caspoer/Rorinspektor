export const OBSERVATIONS = [
  // ── Sprekker og brudd ──────────────────────────────────────────────────────
  { id: 'sprekk_lang',     kode: 'CRL', navn: 'Sprekk (langsgående)',      ikon: '⚡', farge: '#EF4444' },
  { id: 'sprekk_tverr',   kode: 'CRC', navn: 'Sprekk (tverrgående)',      ikon: '💥', farge: '#DC2626' },
  { id: 'rorbrudd',        kode: 'BAB', navn: 'Rørbrudd',                  ikon: '🔴', farge: '#B91C1C' },
  { id: 'hull',            kode: 'BAH', navn: 'Hull i rørvegg',            ikon: '⭕', farge: '#991B1B' },
  { id: 'avskalling',      kode: 'BGA', navn: 'Avskalling/betongfall',     ikon: '🧱', farge: '#6B7280' },
  { id: 'gjengroing',      kode: 'BAC', navn: 'Gjengroing',                ikon: '🌱', farge: '#15803D' },

  // ── Rotinntrenging ─────────────────────────────────────────────────────────
  { id: 'rotinntrenging',  kode: 'RSA', navn: 'Rotinntrenging',            ikon: '🌿', farge: '#16a34a' },

  // ── Deformasjon og feilstilling ────────────────────────────────────────────
  { id: 'deformasjon',     kode: 'DAF', navn: 'Deformasjon',               ikon: '🔸', farge: '#F59E0B' },
  { id: 'deformasjon_v',   kode: 'DAG', navn: 'Deformasjon (vertikal)',    ikon: '⬇️',  farge: '#D97706' },
  { id: 'deformasjon_h',   kode: 'DAH', navn: 'Deformasjon (horisontal)', ikon: '↔️',  farge: '#B45309' },
  { id: 'svanke',          kode: 'SAA', navn: 'Svanke (hengende rør)',     ikon: '〰️', farge: '#6366F1' },
  { id: 'feilstilling',    kode: 'MSA', navn: 'Feilstilling',              ikon: '📐', farge: '#7C3AED' },
  { id: 'korrugering',     kode: 'CCG', navn: 'Korrugering',              ikon: '〽️', farge: '#78716C' },

  // ── Overflate og korrosjon ─────────────────────────────────────────────────
  { id: 'korrosjon',       kode: 'CCF', navn: 'Korrosjon',                 ikon: '🟠', farge: '#EA580C' },
  { id: 'overflateskade',  kode: 'CCB', navn: 'Overflateskade/forvitring', ikon: '🔘', farge: '#9CA3AF' },

  // ── Avleiring og hinder ────────────────────────────────────────────────────
  { id: 'avleiring',       kode: 'DEB', navn: 'Avleiring (løs)',           ikon: '🟤', farge: '#92400E' },
  { id: 'avleiring_fast',  kode: 'DEH', navn: 'Avleiring (fast)',          ikon: '🧱', farge: '#78350F' },
  { id: 'cement_utstikk',  kode: 'DBC', navn: 'Sement/mørtelutstikk',     ikon: '🔩', farge: '#92400E' },
  { id: 'hinder_fast',     kode: 'OBA', navn: 'Hinder (fastsittende)',     ikon: '🚧', farge: '#F97316' },
  { id: 'hinder_avleiret', kode: 'OBB', navn: 'Hinder (avleiret)',        ikon: '🪨', farge: '#A16207' },
  { id: 'fremmedlegeme',   kode: 'OBC', navn: 'Fremmedlegeme',             ikon: '❌', farge: '#EF4444' },

  // ── Skjøter ────────────────────────────────────────────────────────────────
  { id: 'skjot_forsk',     kode: 'DJO', navn: 'Forskjøvet skjøt',         ikon: '↔️',  farge: '#7C3AED' },
  { id: 'apen_skjot',      kode: 'DJL', navn: 'Åpen skjøt',               ikon: '🔓', farge: '#6D28D9' },
  { id: 'mangelfull_skjot', kode: 'JAB', navn: 'Skjøt (pakning mangler)', ikon: '🔧', farge: '#8B5CF6' },
  { id: 'skjot_infiltr',   kode: 'JAC', navn: 'Skjøt (infiltrasjon)',      ikon: '💦', farge: '#60A5FA' },

  // ── Stikkledninger / tilkoblinger ──────────────────────────────────────────
  { id: 'stikkledning',    kode: 'LCA', navn: 'Stikkledning (tilkobling)', ikon: '🔀', farge: '#0EA5E9', info: true },
  { id: 'stikkl_forsk',    kode: 'LCB', navn: 'Stikkledning (forskjøvet)', ikon: '🔀', farge: '#2563EB' },
  { id: 'stikkl_skadet',   kode: 'LCD', navn: 'Stikkledning (skadet)',    ikon: '⚠️',  farge: '#DC2626' },

  // ── Vann og infiltrasjon ───────────────────────────────────────────────────
  { id: 'innfiltrasjon',   kode: 'IAA', navn: 'Innfiltrasjon/lekkasje',   ikon: '💧', farge: '#3B82F6' },
  { id: 'vannlinje',       kode: 'VAA', navn: 'Vannlinje/oppstuvning',    ikon: '🌊', farge: '#0EA5E9' },

  // ── Retnings- og materialendring ───────────────────────────────────────────
  { id: 'retningsendring', kode: 'BDB', navn: 'Retningsendring',          ikon: '↪️',  farge: '#0D9488', info: true },
  { id: 'materialendring', kode: 'BCA', navn: 'Materialendring',          ikon: '🔁', farge: '#0891B2', info: true },
]

// Avvik som er funksjoner/endringer (ikke skader) — har ikke alvorlighetsgrad
export const isInfoType = (id) => !!OBSERVATIONS.find(o => o.id === id)?.info

export const SEVERITY = [
  { grad: 1, label: 'Meget liten', farge: '#16a34a' },
  { grad: 2, label: 'Liten',       farge: '#65a30d' },
  { grad: 3, label: 'Moderat',     farge: '#d97706' },
  { grad: 4, label: 'Stor',        farge: '#ea580c' },
  { grad: 5, label: 'Kritisk',     farge: '#dc2626' },
]

export const KLOKKE_POSISJONER = ['12', '1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11']

export const RORTYPER = [
  { kode: 'PVC',  label: 'PVC' },
  { kode: 'CON',  label: 'Betong' },
  { kode: 'CLY',  label: 'Leire' },
  { kode: 'CAS',  label: 'Støpejern' },
  { kode: 'DI',   label: 'Duktilt støpejern' },
  { kode: 'PP',   label: 'PP' },
  { kode: 'HDPE', label: 'HDPE' },
  { kode: 'GRP',  label: 'GRP (glassfiber)' },
  { kode: 'STL',  label: 'Stål' },
  { kode: 'AC',   label: 'Asbestsement' },
]

export const DIMENSJONER = [
  '75', '90', '100', '110', '125', '150', '160', '200',
  '225', '250', '300', '315', '350', '400', '450', '500',
  '600', '700', '800', '900', '1000',
]

export const MATERIALER = [
  'Plast', 'PVC', 'PP', 'HDPE', 'GRP (glassfiber)',
  'Betong', 'Leire', 'Støpejern', 'Duktilt støpejern', 'Stål', 'Asbestsement',
]

export const AVRENNING_TYPER = ['Opphold', 'Spillvann', 'Overvann', 'Tak', 'Kombinert', 'Drenering']

export const RORBUK_TYPER = ['Spillvann', 'Overvann', 'Tak terrasse', 'Kombinert', 'Drenering', 'Stikkledning']

export const FORARBEID_TYPER = [
  'Ikke rengjort', 'Høytrykkspylt', 'Mekanisk rengjort', 'Delvis rengjort', 'Spylt med hageslange',
]

export const RETNING_TYPER = ['Medstrøms', 'Motstrøms', 'FRA kum', 'TIL kum']

export const KAMERA_TYPER = ['Push-kamera', 'Kamera på vogn', 'Roterende kamera', 'Zoom-kamera', 'Mini-kamera']

export const INSPEKSJONSMETODER = [
  'Rørinspeksjon med stakekamera',
  'Rørinspeksjon med kameratraktor',
  'Rørinspeksjon med satellittkamera',
  'Inspeksjon bare fra kummer',
  'Direkte inspeksjon',
  'Annen metode',
]

export const INSPEKSJONSFORMAL = [
  'Tilstandskontroll',
  'Feillokalisering',
  'Planmessig kartlegging av tilstand',
  'Detaljplanlegging av renovering',
  'Kontroll av nyanlegg',
  'Etterkontroll av renovering',
  'Tilsyn av viktig ledning',
]

export const LENGDEREFERANSER = [
  'Senter kumlokk',
  'Utløp bekk',
  'Innløp bekk',
  'Oppgravd punkt',
  'Stakepunkt',
  'Annet referansepunkt',
]

export const RORFORMER = ['Sirkulær', 'Eggformet', 'Rektangulær', 'Annen form']

export const TIL_STEDE_TYPER = ['Kunden', 'Ingen', 'Representant', 'Forsikringsselskap', 'Rørlegger']

export const MATERIAL_KLASSER = [
  { id: 'mat_plast',      label: 'Plast / PVC / PP / HDPE' },
  { id: 'mat_betong',     label: 'Betong' },
  { id: 'mat_leire',      label: 'Leire' },
  { id: 'mat_stojejern',  label: 'Støpejern / Duktilt støpejern' },
  { id: 'mat_stal',       label: 'Stål' },
  { id: 'mat_grp',        label: 'GRP (glassfiber)' },
  { id: 'mat_asbest',     label: 'Asbestsement' },
]
