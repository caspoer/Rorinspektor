export const ACTIVATION_APPROVALS = Object.freeze([
  {
    key: 'subtypeReportApproved',
    label: 'Jeg har kontrollert subtype-rapporten og bekrefter at ingen intern klasse har kollapset.',
  },
  {
    key: 'visualMissReportApproved',
    label: 'Jeg har kontrollert den visuelle missrapporten, inkludert confidence og IoU ved begge terskler.',
  },
  {
    key: 'validationThresholdApproved',
    label: 'Jeg godkjenner den frosne valideringsvalgte terskelen. Lav terskel er kun diagnostisk.',
  },
  {
    key: 'deploymentApproved',
    label: 'Jeg godkjenner at kandidaten erstatter dagens operasjonelle modell etter omstart.',
  },
])

export function emptyActivationReview() {
  return {
    subtypeReportApproved: false,
    visualMissReportApproved: false,
    validationThresholdApproved: false,
    deploymentApproved: false,
    operatorNotes: '',
  }
}

export function activationReviewComplete(review) {
  return ACTIVATION_APPROVALS.every(({ key }) => review?.[key] === true)
    && typeof review?.operatorNotes === 'string'
    && review.operatorNotes.trim().length > 0
}

export function modelActivationBlockers(model, { role, activeModelId } = {}) {
  const blockers = []
  if (!model) return ['Ingen modellkandidat er valgt.']
  if (role !== 'admin') blockers.push('Bare administrator kan aktivere en operasjonell modell.')
  if (model.status !== 'candidate') blockers.push('Bare modeller med kandidatstatus kan aktiveres.')
  if (activeModelId && model.id === activeModelId) blockers.push('Modellen er allerede operasjonelt aktiv.')

  const threshold = Number(model.validationThreshold)
  if (!(threshold > 0 && threshold <= 1)) blockers.push('Den frosne valideringsterskelen mangler eller er ugyldig.')

  if (!model.weightsFileId || !model.subtypeReportFileId || !model.visualMissReportFileId) {
    blockers.push('En eller flere obligatoriske modellartefakter mangler.')
  }

  const subtypeClasses = model.artifactManifest?.evaluation?.subtypeEvaluation?.classes
    || model.metrics?.subtypeEvaluation?.classes
    || {}
  const subtypeRows = Object.entries(subtypeClasses)
  if (!subtypeRows.length) blockers.push('Subtype-evalueringen mangler.')
  for (const [className, result] of subtypeRows) {
    const matches = Number(result?.matches)
    const groundTruth = Number(result?.groundTruth)
    if (!Number.isSafeInteger(groundTruth) || groundTruth < 1 || !Number.isSafeInteger(matches) || matches < 1 || matches > groundTruth) {
      blockers.push(`Subtype-kollaps eller ugyldig resultat for ${className}.`)
    }
  }

  const missAnalysis = model.artifactManifest?.evaluation?.visualMissAnalysis
    || model.metrics?.visualMissAnalysis
  if (!Array.isArray(missAnalysis?.cases)) {
    blockers.push('Den strukturerte visuelle missanalysen mangler.')
  } else if (missAnalysis.cases.some(item => item?.classification === 'evaluator_error' || item?.classification === 'ground_truth_problem')) {
    blockers.push('Evaluatorfeil eller fasitproblem må korrigeres og evalueres på nytt.')
  }

  return [...new Set(blockers)]
}

export function modelEvidence(model) {
  const manifest = model?.artifactManifest || {}
  const subtypeEvaluation = manifest.evaluation?.subtypeEvaluation || model?.metrics?.subtypeEvaluation || {}
  const visualMissAnalysis = manifest.evaluation?.visualMissAnalysis || model?.metrics?.visualMissAnalysis || {}
  const diagnosticThreshold = manifest.evaluation?.thresholdSelection?.diagnosticThreshold
  return {
    subtypeEvaluation,
    visualMissAnalysis,
    diagnosticThreshold: diagnosticThreshold == null ? null : Number(diagnosticThreshold),
  }
}
