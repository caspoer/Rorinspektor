import test from 'node:test'
import assert from 'node:assert/strict'
import {
  activationReviewComplete,
  emptyActivationReview,
  modelActivationBlockers,
  modelEvidence,
} from './modelRegistry.js'

function candidate(overrides = {}) {
  return {
    id: 'model-1',
    status: 'candidate',
    validationThreshold: 0.15784055,
    weightsFileId: 'weights',
    subtypeReportFileId: 'subtype',
    visualMissReportFileId: 'miss',
    artifactManifest: {
      evaluation: {
        thresholdSelection: { diagnosticThreshold: 0.001 },
        subtypeEvaluation: {
          groupsEvaluated: 4,
          classes: {
            TK: { matches: 4, groundTruth: 6 },
            RE: { matches: 3, groundTruth: 5 },
          },
        },
        visualMissAnalysis: {
          cases: [{ classification: 'low_confidence' }],
        },
      },
    },
    ...overrides,
  }
}

test('activation review requires four explicit approvals and notes', () => {
  const review = emptyActivationReview()
  assert.equal(activationReviewComplete(review), false)
  for (const key of ['subtypeReportApproved', 'visualMissReportApproved', 'validationThresholdApproved', 'deploymentApproved']) {
    review[key] = true
  }
  assert.equal(activationReviewComplete(review), false)
  review.operatorNotes = 'Kontrollert mot frossen testprotokoll.'
  assert.equal(activationReviewComplete(review), true)
})

test('approved candidate has no client-side activation blockers for admin', () => {
  assert.deepEqual(modelActivationBlockers(candidate(), { role: 'admin', activeModelId: 'other' }), [])
})

test('client-side checks expose subtype collapse and unresolved evaluation problems', () => {
  const model = candidate()
  model.artifactManifest.evaluation.subtypeEvaluation.classes.TK.matches = 0
  model.artifactManifest.evaluation.visualMissAnalysis.cases = [
    { classification: 'evaluator_error' },
  ]
  const blockers = modelActivationBlockers(model, { role: 'inspector' })
  assert.ok(blockers.some(value => value.includes('administrator')))
  assert.ok(blockers.some(value => value.includes('TK')))
  assert.ok(blockers.some(value => value.includes('Evaluatorfeil')))
})

test('evidence is read from the immutable artifact manifest', () => {
  const evidence = modelEvidence(candidate())
  assert.equal(evidence.subtypeEvaluation.groupsEvaluated, 4)
  assert.equal(evidence.visualMissAnalysis.cases.length, 1)
  assert.equal(evidence.diagnosticThreshold, 0.001)
})
