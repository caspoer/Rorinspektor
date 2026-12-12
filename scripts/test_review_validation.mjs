import assert from 'node:assert/strict'
import { resolveObservationType, reviewedGrade, reviewShortcutAllowed, reviewEditState, parseReviewedDistance, reviewedDistance, formatDistanceInput } from '../src/lib/reviewValidation.js'

assert.throws(() => reviewedGrade({}, null), /Velg selv/)
assert.throws(() => reviewedGrade(undefined, 3), /ukjent/)
assert.throws(() => reviewedGrade({}, 0), /Velg selv/)
assert.throws(() => reviewedGrade({}, '3'), /Velg selv/)
assert.equal(reviewedGrade({}, 3), 3)
assert.equal(reviewedGrade({ noGrad: true }, null), null)
assert.equal(reviewedGrade({ noGrad: true }, 4), null)
const types = [{ id: 'crack', kode: 'CRL' }, { id: 'branch', kode: 'LCA' }]
assert.equal(resolveObservationType(types, { type: 'crack', kode: 'CRL' }), types[0])
assert.equal(resolveObservationType(types, { type: 'crack', kode: 'LCA' }), null)
assert.equal(resolveObservationType(types, { type: 'unknown', kode: 'CRL' }), null)
assert.equal(resolveObservationType(types, {}), null)
assert.equal(reviewShortcutAllowed({ closest: () => ({}) }), false)
assert.equal(reviewShortcutAllowed({ isContentEditable: true }), false)
assert.equal(reviewShortcutAllowed({ closest: () => null }), true)
// Et ubehandlet funn starter alltid blankt (ingen arv fra forrige funn), selv
// om serveren har foreslått klokke; bekreftede funn beholder inspektørens valg.
// Avstandsfeltet starter med funnets egen avstand (estimat eller bekreftet verdi).
assert.deepEqual(reviewEditState({ status: 'pending', grad: 4, klokke: '7', merknad: '', avstand: 1.02 }), { grad: null, klokke: null, merknad: '', avstand: '1,02' })
assert.deepEqual(reviewEditState({ status: 'confirmed', grad: 3, klokke: '3', merknad: 'Sprekk', avstand: 2.7 }), { grad: 3, klokke: '3', merknad: 'Sprekk', avstand: '2,7' })
assert.deepEqual(reviewEditState({ status: 'confirmed' }), { grad: null, klokke: null, merknad: '', avstand: '' })
assert.deepEqual(reviewEditState(undefined), { grad: null, klokke: null, merknad: '', avstand: '' })

// Avstand: komma og punktum, valgfri «m», avrundet til cm; ugyldig gir tydelig feil.
assert.equal(parseReviewedDistance('2,70'), 2.7)
assert.equal(parseReviewedDistance(' 2.7 m '), 2.7)
assert.equal(parseReviewedDistance('0'), 0)
assert.equal(parseReviewedDistance('12,345'), 12.35)
assert.throws(() => parseReviewedDistance(''), /Skriv inn avstand/)
assert.throws(() => parseReviewedDistance('-1'), /tall i meter/)
assert.throws(() => parseReviewedDistance('2,7,1'), /tall i meter/)
assert.throws(() => parseReviewedDistance('abc'), /tall i meter/)
assert.throws(() => parseReviewedDistance('20000'), /urimelig/)
assert.equal(formatDistanceInput(0.06), '0,06')
assert.equal(formatDistanceInput(null), '')

// Kilde: uendret estimat merkes «estimat», rettet verdi «inspector»; estimatet bevares.
assert.deepEqual(reviewedDistance({ avstand: 1.02 }, '1,02'), { avstand: 1.02, avstandEstimert: 1.02, avstandKilde: 'estimat' })
assert.deepEqual(reviewedDistance({ avstand: 1.02 }, '0,10'), { avstand: 0.1, avstandEstimert: 1.02, avstandKilde: 'inspector' })
// Ved ny gjennomgang av et allerede rettet funn: estimatet er fortsatt originalen.
assert.deepEqual(reviewedDistance({ avstand: 0.1, avstandEstimert: 1.02, avstandKilde: 'inspector' }, '0,10'), { avstand: 0.1, avstandEstimert: 1.02, avstandKilde: 'inspector' })
assert.deepEqual(reviewedDistance({ avstand: null }, '3'), { avstand: 3, avstandEstimert: null, avstandKilde: 'inspector' })
console.log('review validation: grading, per-finding edit state and inspector distance passed')
