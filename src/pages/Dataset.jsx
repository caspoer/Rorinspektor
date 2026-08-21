import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import BottomNav from '../components/BottomNav.jsx'
import BBoxDrawer from '../components/BBoxDrawer.jsx'
import {
  deleteFromDataset,
  freezeActiveDataset,
  getActiveDatasetVersion,
  getDataset,
  getFrameInterval,
  getFrozenTrainingDataset,
  getSettings,
  saveToDataset,
} from '../lib/storage.js'
import { useAuth } from '../lib/auth-context.js'
import { appApi } from '../lib/api.js'
import {
  ACTIVATION_APPROVALS,
  activationReviewComplete,
  candidateRegistrationPayload,
  emptyActivationReview,
  modelActivationBlockers,
  modelEvidence,
} from '../lib/modelRegistry.js'
import { OBSERVATIONS, SEVERITY, KLOKKE_POSISJONER, MATERIAL_KLASSER, isInfoType } from '../constants/observations.js'
import { extractFrames } from '../lib/frameExtractor.js'
import {
  getTrainingCandidateArtifact,
  getTrainingCandidateManifest,
  getTrainingStatus,
  startMaterialTraining,
  getMaterialTrainingStatus,
  startTraining,
} from '../lib/yolo.js'
import { T } from '../theme.js'

const ACCEPTED_VIDEO = 'video/mp4,video/quicktime,video/x-msvideo,video/avi,video/3gpp,video/x-ms-wmv,video/webm,video/x-matroska,video/*'
const YOLO_CLASSES = OBSERVATIONS.map((o, i) => ({ id: i, kode: o.kode, navn: o.navn, ikon: o.ikon, farge: o.farge }))

const emptyAnnotation = () => ({ type: 'normal', kode: 'NORMAL', grad: 3, klokke: '12', merknad: '', reviewed: false })

const ACCEPTED_IMAGES = 'image/jpeg,image/png,image/webp,image/bmp,image/*'

const MODEL_STATUS_LABELS = {
  candidate: 'Kandidat',
  baseline: 'Baseline',
  retired: 'Pensjonert',
}

const MISS_CLASSIFICATION_LABELS = {
  no_response: 'Ingen respons',
  low_confidence: 'Lav confidence',
  localization_error: 'Lokaliseringsfeil',
  wrong_structure: 'Feil struktur',
  evaluator_error: 'Evaluatorfeil',
  ground_truth_problem: 'Fasitproblem',
}

function formatThreshold(value) {
  const number = Number(value)
  return Number.isFinite(number) ? number.toFixed(6).replace(/0+$/, '').replace(/\.$/, '') : '—'
}

function artifactUrl(fileId) {
  return fileId ? `/api/files/${encodeURIComponent(fileId)}` : null
}

async function sha256Blob(blob) {
  const digest = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())
  return [...new Uint8Array(digest)].map(value => value.toString(16).padStart(2, '0')).join('').toUpperCase()
}

// Read an image file and downscale to a max-width JPEG base64 string (no prefix)
function imageFileToBase64(file, maxW = 640) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      URL.revokeObjectURL(url)
      const scale = Math.min(1, maxW / img.naturalWidth)
      const w = Math.round(img.naturalWidth * scale)
      const h = Math.round(img.naturalHeight * scale)
      const canvas = document.createElement('canvas')
      canvas.width = w
      canvas.height = h
      canvas.getContext('2d').drawImage(img, 0, 0, w, h)
      resolve(canvas.toDataURL('image/jpeg', 0.72).split(',')[1])
    }
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error(`Kunne ikke lese ${file.name}`)) }
    img.src = url
  })
}

export default function Dataset() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [entries, setEntries] = useState([])
  const [datasetVersion, setDatasetVersion] = useState(() => getActiveDatasetVersion())
  const [filter, setFilter] = useState('all')
  const [showClassModal, setShowClassModal] = useState(false)

  // Training video state
  const videoRef = useRef()
  const [trainingVideo, setTrainingVideo] = useState(null)
  const [trainingFrames, setTrainingFrames] = useState([])
  const [extracting, setExtracting] = useState(false)
  const [frameProgress, setFrameProgress] = useState({ cur: 0, total: 0 })
  const [annotations, setAnnotations] = useState({})
  const [savedCount, setSavedCount] = useState(0)

  // Manual entry state
  const [showManualModal, setShowManualModal] = useState(false)
  const [manualForm, setManualForm] = useState(emptyAnnotation())

  // Material annotation state (independent from defect annotations)
  const [materialAnnotations, setMaterialAnnotations] = useState({})

  // Per-frame dismiss state
  const [dismissed, setDismissed] = useState({})

  // Bounding-box editor state — { mode, idx|id, src, label, initialBox }
  const [bboxEditor, setBboxEditor] = useState(null)

  // Bulk image import state
  const imageRef = useRef()
  const [importCategory, setImportCategory] = useState('normal')
  const [importGroup, setImportGroup] = useState('')
  const [confirmNormalImport, setConfirmNormalImport] = useState(false)
  const [importGrad, setImportGrad] = useState(3)
  const [importing, setImporting] = useState(false)
  const [importProgress, setImportProgress] = useState({ cur: 0, total: 0 })
  const [importMsg, setImportMsg] = useState('')

  // YOLO training state
  const [trainStatus, setTrainStatus] = useState(null)
  const [trainMsg, setTrainMsg] = useState('')
  const [freezeMsg, setFreezeMsg] = useState('')
  const [freezing, setFreezing] = useState(false)
  const [matTrainStatus, setMatTrainStatus] = useState(null)
  const [matTrainMsg, setMatTrainMsg] = useState('')
  const [models, setModels] = useState([])
  const [activeModel, setActiveModel] = useState(null)
  const [modelsLoading, setModelsLoading] = useState(false)
  const [modelMsg, setModelMsg] = useState('')
  const [selectedModelId, setSelectedModelId] = useState('')
  const [activationReview, setActivationReview] = useState(() => emptyActivationReview())
  const [activatingModel, setActivatingModel] = useState(false)
  const [registeringCandidate, setRegisteringCandidate] = useState(false)
  const trainingClasses = Object.entries(datasetVersion?.classMap || {})
    .sort(([left], [right]) => Number(left) - Number(right))
    .map(([, className]) => className)
  const trainingClassSet = new Set(trainingClasses)
  const trainingClassLabel = trainingClasses.map(className => OBSERVATIONS.find(item => item.id === className)?.kode || className).join('/')
  const trainingBoxCount = entries.filter(entry => trainingClassSet.has(entry.observation_type) && entry.bbox).length

  const reload = async () => setEntries(await getDataset())

  useEffect(() => {
    let active = true
    getDataset().then(dataset => {
      if (active) setEntries(dataset)
    })
    return () => { active = false }
  }, [])

  useEffect(() => {
    const handleDatasetChanged = () => {
      setDatasetVersion(getActiveDatasetVersion())
      getDataset().then(setEntries)
    }
    window.addEventListener('ri:dataset-changed', handleDatasetChanged)
    return () => window.removeEventListener('ri:dataset-changed', handleDatasetChanged)
  }, [])

  useEffect(() => {
    if (!getSettings().yoloServerUrl) return
    const poll = async () => {
      setTrainStatus(await getTrainingStatus())
      setMatTrainStatus(await getMaterialTrainingStatus())
    }
    poll()
    const id = setInterval(poll, 5000)
    return () => clearInterval(id)
  }, [])

  useEffect(() => {
    if (!datasetVersion?.id || !['admin', 'inspector'].includes(user?.role)) return
    let active = true
    Promise.all([
      appApi.listModels(datasetVersion.id),
      appApi.getActiveModel(),
    ]).then(([listing, operational]) => {
      if (!active) return
      const nextModels = listing.models || []
      setModels(nextModels)
      setActiveModel(operational.model || null)
      setSelectedModelId(current => nextModels.some(model => model.id === current)
        ? current
        : (nextModels.find(model => model.status === 'candidate')?.id || ''))
    }).catch(error => {
      if (active) setModelMsg(`✕ Kunne ikke hente modellregisteret: ${error.message}`)
    }).finally(() => {
      if (active) setModelsLoading(false)
    })
    return () => { active = false }
  }, [datasetVersion?.id, user?.role])

  const handleTrain = async () => {
    setTrainMsg('')
    try {
      if (datasetVersion?.status !== 'frozen') throw new Error('Kontroller og frys datasettversjonen før trening.')
      const frozen = await getFrozenTrainingDataset()
      const result = await startTraining(frozen.entries, 50, frozen.dataset)
      setTrainMsg(`✓ Trening startet (${result.samples_received} prøver, ${result.epochs} epoker)`)
    } catch (err) {
      setTrainMsg('✕ ' + err.message)
    }
  }

  const handleFreeze = async () => {
    setFreezeMsg('')
    const confirmed = window.confirm(
      'Fryse denne datasettversjonen? Alle bilder må være ferdig gjennomgått. Etter frysing kan bokser, klasser og split ikke endres.'
    )
    if (!confirmed) return
    setFreezing(true)
    try {
      const result = await freezeActiveDataset()
      setDatasetVersion(result.dataset)
      setEntries(result.entries)
      const classSummary = Object.entries(result.manifest.classCounts)
        .map(([className, count]) => `${OBSERVATIONS.find(item => item.id === className)?.kode || className} ${count}`)
        .join(', ')
      setFreezeMsg(
        `✓ Fryst: ${classSummary}, ${result.manifest.confirmedNegatives} normalbilder.`
      )
    } catch (error) {
      setFreezeMsg(`✕ ${error.message}`)
    } finally {
      setFreezing(false)
    }
  }

  const handleTrainMaterial = async () => {
    setMatTrainMsg('')
    try {
      const result = await startMaterialTraining(entries, 30)
      setMatTrainMsg(`✓ Materialtrening startet (${result.samples_received} bilder, ${result.epochs} epoker)`)
    } catch (err) {
      setMatTrainMsg('✕ ' + err.message)
    }
  }

  const types = ['all', ...new Set(entries.map(e => e.observation_type).filter(Boolean))]
  const filtered = filter === 'all' ? entries : entries.filter(e => e.observation_type === filter)

  const exportJSON = () => {
    const blob = new Blob([JSON.stringify(filtered, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `ror_dataset_${Date.now()}.json`
    a.click()
  }

  const exportYOLO = () => {
    const classIdByName = Object.fromEntries(Object.entries(datasetVersion?.classMap || {}).map(([classId, className]) => [className, Number(classId)]))
    const manifest = filtered
      .filter(entry => entry.image_url?.startsWith('data:image'))
      .map(entry => ({
        id: entry.id,
        inspection_group: entry.group_id || entry.inspection_group || entry.source_file || '',
        source_file: entry.source_file || '',
        class_name: entry.observation_type,
        class_id: classIdByName[entry.observation_type] ?? null,
        bbox: entry.bbox || null,
        verified: entry.verified === true,
        negative_confirmed: entry.negative_confirmed === true,
      }))
    const blob = new Blob([JSON.stringify(manifest, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `ror_yolo_box_manifest_${Date.now()}.json`
    a.click()
  }

  const refreshModelRegistry = async () => {
    if (!datasetVersion?.id) return
    setModelsLoading(true)
    try {
      const [listing, operational] = await Promise.all([
        appApi.listModels(datasetVersion.id),
        appApi.getActiveModel(),
      ])
      setModels(listing.models || [])
      setActiveModel(operational.model || null)
      setSelectedModelId(current => (listing.models || []).some(model => model.id === current)
        ? current
        : ((listing.models || []).find(model => model.status === 'candidate')?.id || ''))
    } catch (error) {
      setModelMsg(`✕ Kunne ikke hente modellregisteret: ${error.message}`)
    } finally {
      setModelsLoading(false)
    }
  }

  const handleActivateModel = async () => {
    const model = models.find(item => item.id === selectedModelId)
    const blockers = modelActivationBlockers(model, { role: user?.role, activeModelId: activeModel?.id })
    setModelMsg('')
    if (blockers.length) {
      setModelMsg(`✕ ${blockers.join(' ')}`)
      return
    }
    if (!activationReviewComplete(activationReview)) {
      setModelMsg('✕ Alle fire kontrollpunkter og et operatørnotat må fylles ut.')
      return
    }
    const confirmed = window.confirm(
      `Aktivere ${model.name} som operasjonell modell? Dagens modell erstattes kontrollert, og analyseserveren må startes på nytt.`
    )
    if (!confirmed) return
    setActivatingModel(true)
    try {
      const result = await appApi.activateModel(model.id, {
        ...activationReview,
        operatorNotes: activationReview.operatorNotes.trim(),
      })
      setActiveModel(result.model)
      setModels(current => current.map(item => item.id === result.model.id ? result.model : item))
      setActivationReview(emptyActivationReview())
      setSelectedModelId('')
      setModelMsg(result.deployment?.restartRequired
        ? '✓ Modellen er aktivert og kontrakten er lagret. Start analyseserveren på nytt før nye analyser.'
        : '✓ Modellen er aktivert.')
    } catch (error) {
      setModelMsg(`✕ Aktivering ble avvist: ${error.message}`)
    } finally {
      setActivatingModel(false)
    }
  }

  const handleRegisterCandidate = async () => {
    setTrainMsg('')
    setRegisteringCandidate(true)
    try {
      if (datasetVersion?.status !== 'frozen') throw new Error('Datasettversjonen må være fryst.')
      const manifest = await getTrainingCandidateManifest()
      const duplicate = models.find(model =>
        model.artifactManifest?.checkpoint?.sha256 === manifest.files?.weights?.sha256)
      if (duplicate) throw new Error(`Kandidaten er allerede registrert som ${duplicate.name}.`)

      const artifactSpecs = [
        ['weights', 'weightsFileId'],
        ['subtypeReport', 'subtypeReportFileId'],
        ['visualMissReport', 'visualMissReportFileId'],
      ]
      const uploadedFileIds = {}
      for (const [artifactKey, targetKey] of artifactSpecs) {
        const spec = manifest.files?.[artifactKey]
        if (!spec?.filename || !spec?.sha256 || !spec?.kind) throw new Error(`Kandidatmanifestet mangler ${artifactKey}.`)
        const blob = await getTrainingCandidateArtifact(artifactKey)
        const downloadedSha256 = await sha256Blob(blob)
        if (downloadedSha256 !== String(spec.sha256).toUpperCase()) {
          throw new Error(`SHA-256 avviker for ${spec.filename}; kandidaten ble ikke registrert.`)
        }
        const uploaded = await appApi.uploadFile({ blob, filename: spec.filename, kind: spec.kind })
        if (String(uploaded.file?.sha256 || '').toUpperCase() !== downloadedSha256) {
          throw new Error(`Serverlagret SHA-256 avviker for ${spec.filename}.`)
        }
        uploadedFileIds[targetKey] = uploaded.file.id
      }
      const payload = candidateRegistrationPayload(manifest, uploadedFileIds, datasetVersion)
      const registered = await appApi.registerModel(datasetVersion.id, payload)
      setModels(current => [registered.model, ...current])
      setSelectedModelId(registered.model.id)
      setActivationReview(emptyActivationReview())
      setTrainMsg(`✓ Kandidaten ${registered.model.name} er registrert, men ikke aktivert.`)
    } catch (error) {
      setTrainMsg(`✕ Kandidatregistrering mislyktes: ${error.message}`)
    } finally {
      setRegisteringCandidate(false)
    }
  }

  const handleDelete = async (id) => {
    try {
      await deleteFromDataset(id)
      await reload()
    } catch (error) {
      setFreezeMsg(`✕ ${error.message}`)
    }
  }

  const saveMaterialFrame = async (frameIdx, matId) => {
    if (!matId) return
    const frame = trainingFrames[frameIdx]
    const mat = MATERIAL_KLASSER.find(m => m.id === matId)
    await saveToDataset({
      image_url: `data:image/jpeg;base64,${frame.base64Jpeg}`,
      observation_type: matId,
      kode: 'MAT',
      label: mat?.label || matId,
      description: `Materialklassifisering: ${mat?.label || matId}`,
      severity: 0,
      position: '',
      confidence: 100,
      rortype: '',
      dimensjon: '',
      source_file: trainingVideo?.name || '',
      verified: true,
    })
    setSavedCount(c => c + 1)
    await reload()
  }

  // Bulk image import — load existing labeled images straight into the dataset
  const handleImportImages = async (files) => {
    const list = Array.from(files || [])
    if (list.length === 0) return
    if (!importGroup.trim()) {
      setImportMsg('✕ Oppgi inspeksjonsgruppe før import. Gruppen brukes til lekkasjefri train/val/test-splitt.')
      if (imageRef.current) imageRef.current.value = ''
      return
    }
    if (importCategory === 'normal' && !confirmNormalImport) {
      setImportMsg(`✕ Bekreft uttrykkelig at alle valgte bilder er kontrollert og uten ${trainingClassLabel || 'positive treningsfunn'}.`)
      if (imageRef.current) imageRef.current.value = ''
      return
    }
    setImporting(true)
    setImportMsg('')
    setImportProgress({ cur: 0, total: list.length })

    const cat = importCategory
    const isNormal = cat === 'normal'
    const isMaterial = cat.startsWith('mat_')
    const isInfo = !isNormal && !isMaterial && isInfoType(cat)
    const obs = (!isNormal && !isMaterial) ? OBSERVATIONS.find(o => o.id === cat) : null
    const mat = isMaterial ? MATERIAL_KLASSER.find(m => m.id === cat) : null

    let ok = 0
    for (let i = 0; i < list.length; i++) {
      try {
        const b64 = await imageFileToBase64(list[i])
        await saveToDataset({
          image_url: `data:image/jpeg;base64,${b64}`,
          observation_type: cat,
          kode: isNormal ? 'NORMAL' : isMaterial ? 'MAT' : (obs?.kode || ''),
          label: isNormal ? 'Normalt rør' : isMaterial ? (mat?.label || cat) : (obs?.navn || cat),
          description: isNormal ? 'Referansebilde — normalt rør uten avvik'
            : isMaterial ? `Materialklassifisering: ${mat?.label || cat}`
            : '',
          severity: (isNormal || isMaterial || isInfo) ? 0 : importGrad,
          position: '',
          confidence: 100,
          rortype: '',
          dimensjon: '',
          source_file: list[i].name || 'opplastet',
          group_id: importGroup.trim(),
          verified: true,
          negative_confirmed: isNormal,
        })
        ok++
      } catch (err) {
        console.warn('[import]', err)
      }
      setImportProgress({ cur: i + 1, total: list.length })
    }

    setImporting(false)
    setImportMsg(`✓ ${ok} av ${list.length} bilder importert`)
    if (imageRef.current) imageRef.current.value = ''
    await reload()
  }

  // Training video handlers
  const handleTrainingVideo = async (file) => {
    if (!file) return
    setTrainingVideo(file)
    setTrainingFrames([])
    setAnnotations({})
    setMaterialAnnotations({})
    setDismissed({})
    setSavedCount(0)
    setExtracting(true)
    setFrameProgress({ cur: 0, total: 0 })
    try {
      const frames = await extractFrames(file, getFrameInterval(), 0.1, (cur, total) => {
        setFrameProgress({ cur, total })
      })
      setTrainingFrames(frames)
      const initial = {}
      frames.forEach((_, i) => { initial[i] = emptyAnnotation() })
      setAnnotations(initial)
    } catch (err) {
      alert('Kunne ikke laste video: ' + err.message)
    } finally {
      setExtracting(false)
    }
  }

  const updateAnnotation = (frameIdx, field, value) => {
    setAnnotations(prev => {
      const ann = { ...prev[frameIdx], [field]: value, reviewed: true }
      if (field === 'type') {
        const obs = OBSERVATIONS.find(o => o.id === value)
        if (obs) ann.kode = obs.kode
      }
      return { ...prev, [frameIdx]: ann }
    })
  }

  const saveFrame = async (frameIdx) => {
    const frame = trainingFrames[frameIdx]
    const ann = annotations[frameIdx]
    const isNormal = ann.type === 'normal'
    const isInfo = !isNormal && isInfoType(ann.type)
    const obs = isNormal ? null : OBSERVATIONS.find(o => o.id === ann.type)
    if (trainingClassSet.has(ann.type) && !ann.bbox) {
      alert(`${OBSERVATIONS.find(item => item.id === ann.type)?.kode || ann.type} må ha en eksplisitt og tett boks rundt selve fenomenet.`)
      return
    }
    await saveToDataset({
      image_url: `data:image/jpeg;base64,${frame.base64Jpeg}`,
      observation_type: isNormal ? 'normal' : ann.type,
      kode: isNormal ? 'NORMAL' : (obs?.kode || ann.kode),
      label: isNormal ? 'Normalt rør' : (obs?.navn || ann.type),
      description: isNormal ? 'Referansebilde — normalt rør uten avvik' : (ann.merknad || ''),
      severity: (isNormal || isInfo) ? 0 : ann.grad,
      position: isNormal ? '' : `kl. ${ann.klokke}`,
      bbox: isNormal ? null : (ann.bbox || null),
      confidence: 100,
      rortype: '',
      dimensjon: '',
      source_file: trainingVideo?.name || '',
      group_id: trainingVideo?.name || '',
      verified: true,
      negative_confirmed: isNormal,
    })
    setSavedCount(c => c + 1)
    await reload()
  }

  // Lagre/oppdatere boks på en eksisterende datasett-oppføring
  const saveEntryBbox = async (entry, bbox) => {
    await saveToDataset({ ...entry, bbox: bbox || null })
    setBboxEditor(null)
    await reload()
  }

  const saveAllAnnotated = async () => {
    const toSave = trainingFrames
      .map((_, i) => i)
      .filter(i => !dismissed[i] && annotations[i]?.type && annotations[i]?.reviewed === true)
    for (const i of toSave) await saveFrame(i)
  }

  // Manual entry
  const saveManual = async () => {
    const obs = OBSERVATIONS.find(o => o.id === manualForm.type)
    await saveToDataset({
      image_url: '',
      observation_type: manualForm.type,
      kode: obs?.kode || '',
      label: obs?.navn || manualForm.type,
      description: manualForm.merknad || '',
      severity: isInfoType(manualForm.type) ? 0 : manualForm.grad,
      position: `kl. ${manualForm.klokke}`,
      confidence: 100,
      rortype: '',
      dimensjon: '',
      source_file: 'manuell',
      verified: true,
    })
    await reload()
    setShowManualModal(false)
    setManualForm(emptyAnnotation())
  }

  const counts = OBSERVATIONS.map(o => ({ ...o, count: entries.filter(e => e.observation_type === o.id).length }))
  const sevColor = (grad) => SEVERITY.find(s => s.grad === grad)?.farge || T.textMuted
  const obsInfo = (type) => OBSERVATIONS.find(o => o.id === type) || { ikon: '◦', farge: T.textMuted }
  const selectedModel = models.find(model => model.id === selectedModelId) || null
  const selectedModelBlockers = modelActivationBlockers(selectedModel, { role: user?.role, activeModelId: activeModel?.id })
  const canActivateSelectedModel = selectedModelBlockers.length === 0 && activationReviewComplete(activationReview)

  return (
    <div style={{ minHeight: '100vh', background: T.bg, fontFamily: T.fontSans }}>
      <Header back />
      <div style={{ maxWidth: 960, margin: '0 auto', padding: '20px 16px 100px' }}>

        <div style={{ marginBottom: 20 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: T.textPrimary, marginBottom: 4 }}>Treningsdatasett</h1>
          <p style={{ fontSize: 13, color: T.textMuted }}>{entries.length} verifiserte observasjoner · For YOLO8-trening</p>
          {datasetVersion && (
            <p style={{ fontSize: 11, color: datasetVersion.status === 'frozen' ? T.success : T.textMuted, marginTop: 4 }}>
              Versjon {datasetVersion.semanticVersion} · {datasetVersion.status === 'frozen' ? 'fryst og skrivebeskyttet' : 'utkast'}
            </p>
          )}
          <button onClick={() => navigate('/dataset/review-queue')}
            style={{ marginTop: 10, padding: '9px 12px', border: `1px solid ${T.accentBorder}`, borderRadius: 9, background: T.accentLight, color: T.accent, fontSize: 12, fontWeight: 750, cursor: 'pointer', fontFamily: T.fontSans }}>
            Åpne TK/RE-vurderingskø →
          </button>
        </div>

        {/* ── YOLO TRENING ── */}
        {getSettings().yoloServerUrl && (
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 8 }}>YOLO TRENING (SERVER)</div>
            <p style={{ fontSize: 12, color: T.textMuted, marginBottom: 12, marginTop: 0 }}>
              Trener det versjonerte klassekartet {trainingClassLabel || '(mangler)'}. Serveren krever minst 20 verifiserte bokser per klasse,
              eksplisitt bekreftede normalbilder og en fast 70/15/15-splitt per inspeksjonsgruppe.
            </p>

            {datasetVersion?.status !== 'frozen' && ['admin', 'inspector'].includes(user?.role) && (
              <button onClick={handleFreeze} disabled={freezing}
                style={{ width: '100%', padding: '11px', marginBottom: 10, border: `1px solid ${T.accentBorder}`, borderRadius: 10,
                  background: freezing ? T.border : T.accentLight, color: freezing ? T.textMuted : T.accent,
                  fontSize: 13, fontWeight: 700, cursor: freezing ? 'not-allowed' : 'pointer', fontFamily: T.fontSans }}>
                {freezing ? 'Kontrollerer datasettet…' : '🔒 Kontroller og frys datasettversjon'}
              </button>
            )}
            {freezeMsg && <div style={{ marginBottom: 10, fontSize: 12, color: freezeMsg.startsWith('✓') ? T.success : T.danger }}>{freezeMsg}</div>}

            {trainStatus && trainStatus.phase !== 'idle' && (
              <div style={{ background: trainStatus.phase === 'error' ? T.dangerLight : trainStatus.phase === 'candidate_ready' ? T.successLight : T.accentLight, border: `1px solid ${trainStatus.phase === 'error' ? T.dangerBorder : trainStatus.phase === 'candidate_ready' ? T.successBorder : T.accentBorder}`, borderRadius: 8, padding: '10px 12px', marginBottom: 10, fontSize: 12 }}>
                <div style={{ fontWeight: 700, marginBottom: 2 }}>
                  {trainStatus.phase === 'preparing' && '⏳ Forbereder datasett...'}
                  {trainStatus.phase === 'training' && `🤖 Trener (epoke ${trainStatus.epoch}/${trainStatus.total_epochs})`}
                  {trainStatus.phase === 'evaluating_candidate' && '🧪 Velger terskel på validering og evaluerer kandidaten på frosset testsett…'}
                  {trainStatus.phase === 'candidate_ready' && '✓ Kandidatmodell klar — ikke aktiv før evaluering og godkjenning'}
                  {trainStatus.phase === 'done_without_checkpoint' && '⚠ Trening fullført uten kandidatvekter'}
                  {trainStatus.phase === 'error' && `✕ Feil: ${trainStatus.error}`}
                </div>
              {trainStatus.samples > 0 && <div style={{ color: T.textMuted }}>{trainStatus.samples} unike bilder</div>}
              </div>
            )}

            <button onClick={handleTrain}
              disabled={trainStatus?.running || datasetVersion?.status !== 'frozen'}
              style={{ width: '100%', padding: '12px', border: 'none', borderRadius: 10,
                background: trainStatus?.running || datasetVersion?.status !== 'frozen' ? T.border : 'linear-gradient(135deg,#7C3AED,#6D28D9)',
                color: trainStatus?.running || datasetVersion?.status !== 'frozen' ? T.textMuted : '#fff',
                fontSize: 14, fontWeight: 700, cursor: trainStatus?.running || datasetVersion?.status !== 'frozen' ? 'not-allowed' : 'pointer', fontFamily: T.fontSans }}>
              {trainStatus?.running ? 'Trening pågår...'
                : datasetVersion?.status !== 'frozen' ? 'Frys datasettet før trening'
                : `🚀 Tren ${trainingClassLabel} (${trainingBoxCount} bokser)`}
            </button>

            {trainMsg && <div style={{ marginTop: 8, fontSize: 12, color: trainMsg.startsWith('✓') ? T.success : T.danger }}>{trainMsg}</div>}

            {trainStatus?.phase === 'candidate_ready' && trainStatus?.validation_threshold && (
              <div style={{ marginTop: 12, padding: '11px', border: `1px solid ${T.successBorder}`, borderRadius: 9, background: T.successLight }}>
                <div style={{ fontSize: 12, fontWeight: 750, color: T.textPrimary, marginBottom: 4 }}>Evaluert kandidat klar</div>
                <div style={{ fontSize: 10, color: T.textMuted, marginBottom: 8 }}>
                  Offisiell terskel {formatThreshold(trainStatus.validation_threshold)} valgt kun på validering · diagnostisk terskel {formatThreshold(trainStatus.diagnostic_threshold)}.
                  Kandidaten registreres med best.pt, subtype-rapport og visuell PDF-missrapport, men aktiveres ikke.
                </div>
                <button type="button" onClick={handleRegisterCandidate} disabled={registeringCandidate}
                  style={{ width: '100%', padding: '10px', border: `1px solid ${T.successBorder}`, borderRadius: 8, background: registeringCandidate ? T.border : T.success, color: registeringCandidate ? T.textMuted : '#fff', fontSize: 12, fontWeight: 800, cursor: registeringCandidate ? 'not-allowed' : 'pointer', fontFamily: T.fontSans }}>
                  {registeringCandidate ? 'Verifiserer og registrerer artefakter…' : 'Registrer som kandidat for operatørkontroll'}
                </button>
              </div>
            )}

            {/* Material model training */}
            <div style={{ marginTop: 16, paddingTop: 14, borderTop: `1px solid ${T.border}` }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.08em', marginBottom: 6 }}>MATERIALKLASSIFISERING</div>
              <p style={{ fontSize: 12, color: T.textMuted, margin: '0 0 10px 0' }}>
                Tren en separat modell som gjenkjenner rørmaterialet per bilde (plast, betong, støpejern …).
                Brukes til å auto-detektere materialendringer (BCA) under analyse.
              </p>
              {matTrainStatus && matTrainStatus.phase !== 'idle' && (
                <div style={{ background: matTrainStatus.phase === 'error' ? T.dangerLight : matTrainStatus.phase === 'done' ? T.successLight : T.accentLight, border: `1px solid ${matTrainStatus.phase === 'error' ? T.dangerBorder : matTrainStatus.phase === 'done' ? T.successBorder : T.accentBorder}`, borderRadius: 8, padding: '10px 12px', marginBottom: 10, fontSize: 12 }}>
                  <div style={{ fontWeight: 700, marginBottom: 2 }}>
                    {matTrainStatus.phase === 'preparing' && '⏳ Forbereder materialdatasett...'}
                    {matTrainStatus.phase === 'training' && `🤖 Trener materialmodell (epoke ${matTrainStatus.epoch}/${matTrainStatus.total_epochs})`}
                    {matTrainStatus.phase === 'done' && '✓ Materialmodell ferdig — BCA-deteksjon aktiv'}
                    {matTrainStatus.phase === 'error' && `✕ Feil: ${matTrainStatus.error}`}
                  </div>
                  {matTrainStatus.samples > 0 && <div style={{ color: T.textMuted }}>{matTrainStatus.samples} bilder</div>}
                </div>
              )}
              <button onClick={handleTrainMaterial}
                disabled={matTrainStatus?.running}
                style={{ width: '100%', padding: '11px', border: 'none', borderRadius: 10,
                  background: matTrainStatus?.running ? T.border : 'linear-gradient(135deg,#0891B2,#0E7490)',
                  color: matTrainStatus?.running ? T.textMuted : '#fff',
                  fontSize: 13, fontWeight: 700, cursor: matTrainStatus?.running ? 'not-allowed' : 'pointer', fontFamily: T.fontSans }}>
                {matTrainStatus?.running ? 'Materialtrening pågår...' : `🔬 Tren materialmodell (${entries.filter(e => e.observation_type?.startsWith('mat_')).length} bilder)`}
              </button>
              {matTrainMsg && <div style={{ marginTop: 8, fontSize: 12, color: matTrainMsg.startsWith('✓') ? T.success : T.danger }}>{matTrainMsg}</div>}
            </div>
          </div>
        )}

        {/* ── OPERASJONELT MODELLREGISTER ── */}
        {datasetVersion?.id && ['admin', 'inspector'].includes(user?.role) && (
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 8 }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em' }}>OPERASJONELT MODELLREGISTER</div>
              <button type="button" onClick={refreshModelRegistry} disabled={modelsLoading}
                style={{ padding: '6px 9px', border: `1px solid ${T.border}`, borderRadius: 8, background: T.input, color: T.textBody, fontSize: 11, cursor: modelsLoading ? 'not-allowed' : 'pointer', fontFamily: T.fontSans }}>
                {modelsLoading ? 'Henter…' : 'Oppdater'}
              </button>
            </div>
            <p style={{ fontSize: 12, color: T.textMuted, margin: '0 0 12px' }}>
              En ferdig trening lager bare en kandidat. Aktivering krever en frossen datasettversjon, komplette artefakter,
              treff for hver intern subtype og eksplisitt administratorgodkjenning. Ingen kandidat aktiveres automatisk.
            </p>

            <div style={{ padding: '10px 12px', borderRadius: 9, border: `1px solid ${activeModel ? T.successBorder : T.border}`, background: activeModel ? T.successLight : T.input, marginBottom: 12 }}>
              <div style={{ fontSize: 10, fontWeight: 800, color: activeModel ? T.success : T.textMuted, letterSpacing: '0.08em', marginBottom: 4 }}>AKTIV I PRODUKSJON</div>
              {activeModel ? (
                <>
                  <div style={{ fontSize: 13, fontWeight: 750, color: T.textPrimary }}>{activeModel.name}</div>
                  <div style={{ fontSize: 11, color: T.textMuted, marginTop: 3 }}>
                    {activeModel.taxonomyVersion} · terskel {formatThreshold(activeModel.validationThreshold)} · epoke {activeModel.bestEpoch ?? '—'}
                    {activeModel.operationalActivation?.activatedAt ? ` · aktivert ${new Date(activeModel.operationalActivation.activatedAt).toLocaleString('nb-NO')}` : ''}
                  </div>
                  {activeModel.operationalActivation?.contractSha256 && (
                    <div style={{ fontSize: 10, color: T.textMuted, marginTop: 5, overflowWrap: 'anywhere' }}>
                      Kontrakt SHA-256: <code>{activeModel.operationalActivation.contractSha256}</code>
                    </div>
                  )}
                </>
              ) : (
                <div style={{ fontSize: 12, color: T.textMuted }}>Ingen operasjonell modell er registrert som aktiv.</div>
              )}
            </div>

            {modelsLoading && models.length === 0 ? (
              <div style={{ fontSize: 12, color: T.textMuted }}>Henter registrerte modeller…</div>
            ) : models.length === 0 ? (
              <div style={{ fontSize: 12, color: T.textMuted, padding: '10px 0' }}>
                Ingen modell er registrert mot denne datasettversjonen ennå. Registrering må inneholde best.pt, subtype-rapport,
                visuell missrapport, miljøversjoner, seed og den frosne terskelen.
              </div>
            ) : (
              <div style={{ display: 'grid', gap: 10 }}>
                {models.map(model => {
                  const evidence = modelEvidence(model)
                  const subtypeClasses = Object.entries(evidence.subtypeEvaluation?.classes || {})
                  const missCases = evidence.visualMissAnalysis?.cases || []
                  const isActive = activeModel?.id === model.id
                  const blockers = modelActivationBlockers(model, { role: user?.role, activeModelId: activeModel?.id })
                  const checkpoint = model.artifactManifest?.checkpoint || {}
                  const subtypeArtifact = model.artifactManifest?.reports?.subtype || {}
                  const missArtifact = model.artifactManifest?.reports?.visualMiss || {}
                  return (
                    <details key={model.id} open={selectedModelId === model.id}
                      style={{ border: `1px solid ${isActive ? T.successBorder : T.border}`, borderRadius: 10, background: isActive ? T.successLight : T.input, overflow: 'hidden' }}>
                      <summary style={{ listStyle: 'none', cursor: 'pointer', padding: '11px 12px' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10 }}>
                          <div>
                            <div style={{ fontSize: 13, fontWeight: 750, color: T.textPrimary }}>{model.name}</div>
                            <div style={{ fontSize: 11, color: T.textMuted, marginTop: 3 }}>
                              {isActive ? 'Operasjonelt aktiv' : (MODEL_STATUS_LABELS[model.status] || model.status)} · {model.taxonomyVersion}
                              {' · '}epoke {model.bestEpoch ?? '—'} · terskel {formatThreshold(model.validationThreshold)}
                            </div>
                          </div>
                          <span style={{ flexShrink: 0, padding: '3px 7px', borderRadius: 999, fontSize: 10, fontWeight: 800, color: blockers.length ? T.danger : T.success, background: blockers.length ? T.dangerLight : T.successLight, border: `1px solid ${blockers.length ? T.dangerBorder : T.successBorder}` }}>
                            {blockers.length ? `${blockers.length} sperre${blockers.length === 1 ? '' : 'r'}` : 'Klar for godkjenning'}
                          </span>
                        </div>
                      </summary>

                      <div style={{ borderTop: `1px solid ${T.border}`, padding: '12px' }}>
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: 8, marginBottom: 10 }}>
                          <div style={{ fontSize: 11, color: T.textBody }}><b>Seed:</b> {model.seed}</div>
                          <div style={{ fontSize: 11, color: T.textBody }}><b>Validering:</b> {formatThreshold(model.validationThreshold)}</div>
                          <div style={{ fontSize: 11, color: T.textBody }}><b>Diagnostisk:</b> {formatThreshold(evidence.diagnosticThreshold)}</div>
                          <div style={{ fontSize: 11, color: T.textBody }}><b>Grupper evaluert:</b> {evidence.subtypeEvaluation?.groupsEvaluated ?? '—'}</div>
                        </div>

                        <div style={{ fontSize: 10, fontWeight: 800, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 5 }}>SUBTYPE-RESULTAT</div>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
                          {subtypeClasses.length ? subtypeClasses.map(([className, result]) => (
                            <span key={className} style={{ padding: '5px 8px', borderRadius: 7, border: `1px solid ${Number(result.matches) > 0 ? T.successBorder : T.dangerBorder}`, background: Number(result.matches) > 0 ? T.successLight : T.dangerLight, color: T.textBody, fontSize: 11 }}>
                              <b>{className}</b>: {result.matches}/{result.groundTruth}
                            </span>
                          )) : <span style={{ fontSize: 11, color: T.danger }}>Mangler subtype-evaluering.</span>}
                        </div>

                        <details style={{ marginBottom: 10 }}>
                          <summary style={{ cursor: 'pointer', fontSize: 11, fontWeight: 750, color: T.textBody }}>
                            Visuell missanalyse ({missCases.length} tilfelle{missCases.length === 1 ? '' : 'r'})
                          </summary>
                          <div style={{ display: 'grid', gap: 6, marginTop: 7 }}>
                            {missCases.length ? missCases.map(item => (
                              <div key={item.caseId} style={{ padding: '7px 8px', border: `1px solid ${item.classification === 'evaluator_error' || item.classification === 'ground_truth_problem' ? T.dangerBorder : T.border}`, borderRadius: 7, fontSize: 10, color: T.textBody }}>
                                <b>{item.caseId}</b> · {item.evaluationKey} · {MISS_CLASSIFICATION_LABELS[item.classification] || item.classification}
                                {' · '}offisiell/lav: {item.officialPredictions}/{item.diagnosticPredictions}
                                {item.nearestPrediction ? ` · conf ${formatThreshold(item.nearestPrediction.confidence)} · IoU ${formatThreshold(item.nearestPrediction.iou)}` : ' · ingen nær prediksjon'}
                                <div style={{ color: T.textMuted, marginTop: 2, overflowWrap: 'anywhere' }}>{item.inspectionGroup} · {item.overlayPath}</div>
                              </div>
                            )) : <div style={{ color: T.textMuted, fontSize: 10 }}>Ingen miss i den strukturerte analysen.</div>}
                          </div>
                        </details>

                        <details style={{ marginBottom: 10 }}>
                          <summary style={{ cursor: 'pointer', fontSize: 11, fontWeight: 750, color: T.textBody }}>Artefakter, miljø og SHA-256</summary>
                          <div style={{ display: 'grid', gap: 5, marginTop: 7, fontSize: 10, color: T.textMuted }}>
                            <div>Klassekart: <code>{JSON.stringify(model.classMap || {})}</code></div>
                            <div>GPU/CUDA: {model.environment?.gpu || '—'} / {model.environment?.cuda || '—'}</div>
                            <div>PyTorch/Ultralytics: {model.environment?.pytorch || '—'} / {model.environment?.ultralytics || '—'}</div>
                            <div style={{ overflowWrap: 'anywhere' }}>best.pt SHA-256: <code>{checkpoint.sha256 || '—'}</code></div>
                            <div style={{ overflowWrap: 'anywhere' }}>Subtype SHA-256: <code>{subtypeArtifact.sha256 || '—'}</code></div>
                            <div style={{ overflowWrap: 'anywhere' }}>Missrapport SHA-256: <code>{missArtifact.sha256 || '—'}</code></div>
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 3 }}>
                              {artifactUrl(model.weightsFileId) && <a href={artifactUrl(model.weightsFileId)} style={{ color: T.accent }}>best.pt</a>}
                              {artifactUrl(model.subtypeReportFileId) && <a href={artifactUrl(model.subtypeReportFileId)} target="_blank" rel="noreferrer" style={{ color: T.accent }}>Subtype-rapport</a>}
                              {artifactUrl(model.visualMissReportFileId) && <a href={artifactUrl(model.visualMissReportFileId)} target="_blank" rel="noreferrer" style={{ color: T.accent }}>Visuell missrapport</a>}
                            </div>
                          </div>
                        </details>

                        {blockers.length > 0 && (
                          <div style={{ padding: '8px 9px', borderRadius: 7, border: `1px solid ${T.dangerBorder}`, background: T.dangerLight, color: T.danger, fontSize: 10, marginBottom: 9 }}>
                            {blockers.map(value => <div key={value}>• {value}</div>)}
                          </div>
                        )}

                        {user?.role === 'admin' && model.status === 'candidate' && !isActive && (
                          <button type="button" onClick={() => {
                            setSelectedModelId(model.id)
                            setActivationReview(emptyActivationReview())
                            setModelMsg('')
                          }}
                            style={{ width: '100%', padding: '9px', border: `1px solid ${T.accentBorder}`, borderRadius: 8, background: selectedModelId === model.id ? T.accent : T.accentLight, color: selectedModelId === model.id ? '#fff' : T.accent, fontSize: 12, fontWeight: 750, cursor: 'pointer', fontFamily: T.fontSans }}>
                            {selectedModelId === model.id ? 'Valgt for aktiveringskontroll' : 'Velg kandidat for aktiveringskontroll'}
                          </button>
                        )}
                      </div>
                    </details>
                  )
                })}
              </div>
            )}

            {user?.role === 'admin' && selectedModel && (
              <div style={{ marginTop: 14, paddingTop: 14, borderTop: `1px solid ${T.border}` }}>
                <div style={{ fontSize: 11, fontWeight: 800, color: T.textLabel, letterSpacing: '0.08em', marginBottom: 8 }}>
                  AKTIVERINGSKONTROLL — {selectedModel.name}
                </div>
                {ACTIVATION_APPROVALS.map(item => (
                  <label key={item.key} style={{ display: 'flex', gap: 8, alignItems: 'flex-start', padding: '8px 9px', marginBottom: 6, border: `1px solid ${T.border}`, borderRadius: 8, background: T.input, color: T.textBody, fontSize: 11, cursor: 'pointer' }}>
                    <input type="checkbox" checked={activationReview[item.key] === true}
                      onChange={event => setActivationReview(current => ({ ...current, [item.key]: event.target.checked }))} />
                    <span>{item.label}</span>
                  </label>
                ))}
                <label style={{ display: 'block', marginTop: 9 }}>
                  <span style={{ display: 'block', fontSize: 10, fontWeight: 800, color: T.textLabel, letterSpacing: '0.06em', marginBottom: 5 }}>OPERATØRNOTAT (OBLIGATORISK)</span>
                  <textarea value={activationReview.operatorNotes}
                    onChange={event => setActivationReview(current => ({ ...current, operatorNotes: event.target.value }))}
                    maxLength={4000} rows={4}
                    placeholder="Beskriv hva som er kontrollert, beslutningen og eventuelle kjente begrensninger."
                    style={{ width: '100%', boxSizing: 'border-box', resize: 'vertical', padding: '9px 10px', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 12, fontFamily: T.fontSans }} />
                </label>
                {selectedModelBlockers.length > 0 && (
                  <div style={{ marginTop: 8, fontSize: 10, color: T.danger }}>
                    Aktivering er sperret: {selectedModelBlockers.join(' ')}
                  </div>
                )}
                <button type="button" onClick={handleActivateModel}
                  disabled={activatingModel || !canActivateSelectedModel}
                  style={{ width: '100%', padding: '11px', marginTop: 10, border: 'none', borderRadius: 9, background: activatingModel || !canActivateSelectedModel ? T.border : T.danger, color: activatingModel || !canActivateSelectedModel ? T.textMuted : '#fff', fontSize: 13, fontWeight: 800, cursor: activatingModel || !canActivateSelectedModel ? 'not-allowed' : 'pointer', fontFamily: T.fontSans }}>
                  {activatingModel ? 'Aktiverer kontrollert…' : 'Aktiver som operasjonell modell'}
                </button>
              </div>
            )}

            {user?.role !== 'admin' && (
              <div style={{ marginTop: 10, fontSize: 10, color: T.textMuted }}>Du kan kontrollere modellbevisene, men bare administrator kan aktivere en kandidat.</div>
            )}
            {modelMsg && (
              <div style={{ marginTop: 10, fontSize: 12, color: modelMsg.startsWith('✓') ? T.success : T.danger }}>{modelMsg}</div>
            )}
          </div>
        )}

        {/* ── LAST OPP BILDER (BULK) ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 12 }}>LAST OPP BILDER</div>
          <p style={{ fontSize: 12, color: T.textMuted, marginBottom: 14, marginTop: 0 }}>
            Har du allerede bilder sortert i kategorier? Velg kategori, så last opp mange bilder samtidig — de legges rett inn i datasettet for YOLO8.
          </p>

          <div style={{ marginBottom: 12 }}>
            <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>KATEGORI FOR DISSE BILDENE</label>
            <select value={importCategory} onChange={e => { setImportCategory(e.target.value); setConfirmNormalImport(false) }}
              style={{ width: '100%', padding: '10px 12px', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 13, fontFamily: T.fontSans, cursor: 'pointer' }}>
              <option value="normal">~ Normalt rør (ingen avvik)</option>
              <optgroup label="Avvik">
                {OBSERVATIONS.map(o => <option key={o.id} value={o.id}>{o.ikon} {o.kode} — {o.navn}</option>)}
              </optgroup>
              <optgroup label="Rørmateriale">
                {MATERIAL_KLASSER.map(m => <option key={m.id} value={m.id}>🔬 {m.label}</option>)}
              </optgroup>
            </select>
          </div>

          <div style={{ marginBottom: 12 }}>
            <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>INSPEKSJONSGRUPPE</label>
            <input value={importGroup} onChange={e => setImportGroup(e.target.value)}
              placeholder="F.eks. AM0113 eller Solvikveien_1A"
              style={{ width: '100%', boxSizing: 'border-box', padding: '10px 12px', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 13, fontFamily: T.fontSans }} />
            <div style={{ marginTop: 4, fontSize: 10, color: T.textMuted }}>Alle bilder fra samme inspeksjon må bruke nøyaktig samme gruppe.</div>
          </div>

          {importCategory === 'normal' && (
            <label style={{ display: 'flex', gap: 8, alignItems: 'flex-start', marginBottom: 12, padding: 10, border: `1px solid ${T.successBorder}`, borderRadius: 8, background: T.successLight, color: T.textBody, fontSize: 12, cursor: 'pointer' }}>
              <input type="checkbox" checked={confirmNormalImport} onChange={e => setConfirmNormalImport(e.target.checked)} />
              <span>Jeg har kontrollert alle valgte bilder: de inneholder ingen av treningsklassene {trainingClassLabel || '(mangler)'}. Umerkede bilder regnes aldri automatisk som negative.</span>
            </label>
          )}

          {/* Grade selector only for defect categories */}
          {importCategory !== 'normal' && !importCategory.startsWith('mat_') && !isInfoType(importCategory) && (
            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>ALVORLIGHETSGRAD</label>
              <div style={{ display: 'flex', gap: 6 }}>
                {SEVERITY.map(s => (
                  <button key={s.grad} onClick={() => setImportGrad(s.grad)}
                    style={{ flex: 1, padding: '8px 4px', border: `1.5px solid ${importGrad === s.grad ? s.farge : T.border}`, borderRadius: 8, background: importGrad === s.grad ? `${s.farge}15` : T.input, color: importGrad === s.grad ? s.farge : T.textMuted, fontFamily: T.fontSans, fontSize: 13, fontWeight: 700, cursor: 'pointer' }}>
                    {s.grad}
                  </button>
                ))}
              </div>
            </div>
          )}

          <input ref={imageRef} type="file" accept={ACCEPTED_IMAGES} multiple style={{ display: 'none' }}
            onChange={e => handleImportImages(e.target.files)} />

          {importing ? (
            <div>
              <div style={{ fontSize: 12, color: T.textBody, marginBottom: 6 }}>Importerer... {importProgress.cur}/{importProgress.total}</div>
              <div style={{ background: T.bg, borderRadius: 4, height: 6, overflow: 'hidden' }}>
                <div style={{ height: '100%', background: 'linear-gradient(90deg,#0891B2,#0E7490)', borderRadius: 4, transition: 'width 0.3s', width: `${importProgress.total > 0 ? (importProgress.cur / importProgress.total) * 100 : 0}%` }} />
              </div>
            </div>
          ) : (
            <button onClick={() => imageRef.current?.click()}
              style={{ width: '100%', padding: '16px', border: `2px dashed ${T.accentBorder}`, borderRadius: 12, background: T.accentLight, color: T.accent, fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              🖼️ Velg bilder (kan velge mange samtidig)
            </button>
          )}

          {importMsg && <div style={{ marginTop: 8, fontSize: 12, color: importMsg.startsWith('✓') ? T.success : T.danger }}>{importMsg}</div>}
        </div>

        {/* ── LAST OPP TRENINGSVIDEO ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 14, padding: '16px', marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 12 }}>LAST OPP TRENINGSVIDEO</div>
          <p style={{ fontSize: 12, color: T.textMuted, marginBottom: 14, marginTop: 0 }}>
            Last opp CCTV-video, velg frames og annotter manuelt — bygger treningsdatasettet for YOLO8
          </p>

          <input ref={videoRef} type="file" accept={ACCEPTED_VIDEO} style={{ display: 'none' }}
            onChange={e => handleTrainingVideo(e.target.files[0])} />

          {!trainingVideo ? (
            <button onClick={() => videoRef.current?.click()}
              style={{ width: '100%', padding: '20px', border: `2px dashed ${T.accentBorder}`, borderRadius: 12, background: T.accentLight, color: T.accent, fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              📁 Velg treningsvideo (MP4, MOV, AVI, MKV...)
            </button>
          ) : (
            <>
              <div style={{ background: T.successLight, border: `1px solid ${T.successBorder}`, borderRadius: 10, padding: '10px 14px', marginBottom: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ fontSize: 13, fontWeight: 700, color: T.success }}>✓ {trainingVideo.name}</div>
                <button onClick={() => { setTrainingVideo(null); setTrainingFrames([]); setAnnotations({}) }}
                  style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 18 }}>✕</button>
              </div>

              {extracting && (
                <div style={{ marginBottom: 14 }}>
                  <div style={{ fontSize: 12, color: T.textBody, marginBottom: 6 }}>Trekker ut frames... {frameProgress.cur}/{frameProgress.total}</div>
                  <div style={{ background: T.bg, borderRadius: 4, height: 6, overflow: 'hidden' }}>
                    <div style={{ height: '100%', background: 'linear-gradient(90deg,#1D4ED8,#2563EB)', borderRadius: 4, transition: 'width 0.3s', width: `${frameProgress.total > 0 ? (frameProgress.cur / frameProgress.total) * 100 : 0}%` }} />
                  </div>
                </div>
              )}

              {trainingFrames.length > 0 && (
                <>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                    <div style={{ fontSize: 12, color: T.textMuted }}>
                      {trainingFrames.length} frames · {savedCount} lagret
                      {Object.keys(dismissed).length > 0 && ` · ${Object.keys(dismissed).length} forkastet`}
                    </div>
                    <button onClick={saveAllAnnotated}
                      style={{ padding: '8px 16px', border: 'none', borderRadius: 8, background: T.success, color: '#fff', fontSize: 12, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                      ✓ Lagre alle i datasett
                    </button>
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 12 }}>
                    {trainingFrames.map((frame, i) => {
                      if (dismissed[i]) return null
                      const ann = annotations[i] || emptyAnnotation()
                      const isNormal = ann.type === 'normal'
                      const obs = isNormal ? null : OBSERVATIONS.find(o => o.id === ann.type)
                      return (
                        <div key={i} style={{ background: T.bg, border: `1.5px solid ${isNormal ? '#059669' : (obs?.farge || T.border)}`, borderRadius: 12, overflow: 'hidden', position: 'relative' }}>
                          <div style={{ position: 'relative' }}>
                            <img src={`data:image/jpeg;base64,${frame.base64Jpeg}`} alt={`Frame ${i + 1}`}
                              style={{ width: '100%', height: 120, objectFit: 'cover', display: 'block' }} />
                            <button
                              onClick={() => setDismissed(prev => ({ ...prev, [i]: true }))}
                              title="Forkast dette bildet"
                              style={{ position: 'absolute', top: 4, right: 4, width: 22, height: 22, borderRadius: '50%', background: 'rgba(0,0,0,0.55)', border: 'none', color: '#fff', fontSize: 12, lineHeight: '22px', textAlign: 'center', cursor: 'pointer', padding: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                              ✕
                            </button>
                          </div>
                          <div style={{ padding: '10px 12px' }}>
                            <div style={{ fontSize: 10, color: T.textMuted, marginBottom: 6, fontFamily: T.font }}>
                              {frame.timeSeconds.toFixed(1)}s · {frame.distanceMeters.toFixed(1)}m
                            </div>

                            {isNormal ? (
                              <>
                                <div style={{ fontSize: 12, color: '#059669', fontWeight: 700, marginBottom: 8 }}>~ Normalt rør</div>
                                <select defaultValue=""
                                  onChange={e => { if (e.target.value) updateAnnotation(i, 'type', e.target.value) }}
                                  style={{ width: '100%', padding: '7px 10px', background: T.input, border: `1px solid ${T.inputBorder}`, borderRadius: 6, color: T.textMuted, fontSize: 12, fontFamily: T.fontSans, marginBottom: 8, cursor: 'pointer' }}>
                                  <option value="">Er det et avvik? ↓</option>
                                  {OBSERVATIONS.map(o => (
                                    <option key={o.id} value={o.id}>{o.ikon} {o.kode} — {o.navn}</option>
                                  ))}
                                </select>
                                <button onClick={() => saveFrame(i)}
                                  style={{ width: '100%', padding: '9px', border: 'none', borderRadius: 8, background: '#ECFDF5', color: '#059669', fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                                  ~ Lagre som normalt
                                </button>
                              </>
                            ) : (
                              <>
                                <select value={ann.type}
                                  onChange={e => updateAnnotation(i, 'type', e.target.value)}
                                  style={{ width: '100%', padding: '8px 10px', background: T.input, border: `1px solid ${T.inputBorder}`, borderRadius: 6, color: T.textPrimary, fontSize: 12, fontFamily: T.fontSans, marginBottom: 6, cursor: 'pointer' }}>
                                  <option value="normal">~ Normalt rør (ingen avvik)</option>
                                  {OBSERVATIONS.map(o => (
                                    <option key={o.id} value={o.id}>{o.ikon} {o.kode} — {o.navn}</option>
                                  ))}
                                </select>
                                {!isInfoType(ann.type) && (
                                  <div style={{ display: 'flex', gap: 4, marginBottom: 8 }}>
                                    {SEVERITY.map(s => (
                                      <button key={s.grad} onClick={() => updateAnnotation(i, 'grad', s.grad)}
                                        style={{ flex: 1, padding: '6px 2px', border: `1.5px solid ${ann.grad === s.grad ? s.farge : T.border}`, borderRadius: 6, background: ann.grad === s.grad ? `${s.farge}15` : T.input, color: ann.grad === s.grad ? s.farge : T.textMuted, fontFamily: T.fontSans, fontSize: 13, fontWeight: 700, cursor: 'pointer' }}>
                                        {s.grad}
                                      </button>
                                    ))}
                                  </div>
                                )}
                                <div style={{ fontSize: 10, color: T.textMuted, marginBottom: 4 }}>Klokkestilling (hvor i røret)</div>
                                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(6, 1fr)', gap: 3, marginBottom: 8 }}>
                                  {KLOKKE_POSISJONER.map(k => (
                                    <button key={k} onClick={() => updateAnnotation(i, 'klokke', k)}
                                      style={{ padding: '5px 0', border: `1px solid ${ann.klokke === k ? T.accent : T.border}`, borderRadius: 5, background: ann.klokke === k ? T.accentLight : T.input, color: ann.klokke === k ? T.accent : T.textMuted, fontFamily: T.font, fontSize: 11, fontWeight: 700, cursor: 'pointer' }}>
                                      {k}
                                    </button>
                                  ))}
                                </div>
                                <button
                                  onClick={() => setBboxEditor({
                                    mode: 'frame', idx: i,
                                    src: `data:image/jpeg;base64,${frame.base64Jpeg}`,
                                    label: obs?.navn || ann.type,
                                    initialBox: ann.bbox || null,
                                  })}
                                  style={{ width: '100%', padding: '7px', marginBottom: 6, border: `1px dashed ${ann.bbox ? '#EF4444' : T.border}`, borderRadius: 8, background: ann.bbox ? '#FEF2F2' : T.input, color: ann.bbox ? '#EF4444' : T.textMuted, fontSize: 11, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                                  {ann.bbox ? '✓ Område markert — endre' : trainingClassSet.has(ann.type) ? `✏️ Marker område (påkrevd for ${OBSERVATIONS.find(item => item.id === ann.type)?.kode || ann.type})` : '✏️ Marker område'}
                                </button>
                                <button onClick={() => saveFrame(i)}
                                  style={{ width: '100%', padding: '8px', border: 'none', borderRadius: 8, background: obs?.farge ? `${obs.farge}15` : T.accentLight, color: obs?.farge || T.accent, fontSize: 12, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                                  + Lagre som avvik
                                </button>
                              </>
                            )}

                            {/* Material classification section */}
                            <div style={{ marginTop: 10, paddingTop: 8, borderTop: `1px solid ${T.borderLight}` }}>
                              <div style={{ fontSize: 10, color: '#0891B2', fontWeight: 700, marginBottom: 5, letterSpacing: '0.06em' }}>RØRMATERIAL</div>
                              <div style={{ display: 'flex', gap: 5 }}>
                                <select value={materialAnnotations[i] || ''}
                                  onChange={e => setMaterialAnnotations(prev => ({ ...prev, [i]: e.target.value || null }))}
                                  style={{ flex: 1, padding: '6px 8px', background: T.input, border: `1px solid ${materialAnnotations[i] ? '#0891B2' : T.inputBorder}`, borderRadius: 6, color: materialAnnotations[i] ? '#0891B2' : T.textMuted, fontSize: 11, fontFamily: T.fontSans, cursor: 'pointer' }}>
                                  <option value="">Velg material...</option>
                                  {MATERIAL_KLASSER.map(m => (
                                    <option key={m.id} value={m.id}>{m.label}</option>
                                  ))}
                                </select>
                                {materialAnnotations[i] && (
                                  <button onClick={() => saveMaterialFrame(i, materialAnnotations[i])}
                                    style={{ padding: '6px 10px', border: 'none', borderRadius: 6, background: '#ECFEFF', color: '#0891B2', fontSize: 11, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans, whiteSpace: 'nowrap' }}>
                                    💾
                                  </button>
                                )}
                              </div>
                            </div>
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </>
              )}
            </>
          )}
        </div>

        {/* ── YOLO8 EKSPORT ── */}
        <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 12, padding: '16px 18px', marginBottom: 20, boxShadow: T.shadow }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 12 }}>YOLO8 EKSPORT</div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
            <button onClick={exportJSON}
              style={{ padding: '12px', border: `1.5px solid ${T.accentBorder}`, borderRadius: 10, background: T.accentLight, color: T.accent, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              ↓ JSON
            </button>
            <button onClick={exportYOLO}
              style={{ padding: '12px', border: '1.5px solid #DDD6FE', borderRadius: 10, background: '#F5F3FF', color: '#7C3AED', fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              ↓ Boksmanifest
            </button>
            <button onClick={() => { setShowManualModal(true); setManualForm(emptyAnnotation()) }}
              style={{ padding: '12px', border: `1.5px solid ${T.successBorder}`, borderRadius: 10, background: T.successLight, color: T.success, fontSize: 13, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              + Manuell
            </button>
          </div>
          <button onClick={() => setShowClassModal(true)}
            style={{ width: '100%', marginTop: 10, padding: '10px', border: `1px solid ${T.border}`, borderRadius: 8, background: T.bg, color: T.textMuted, fontSize: 12, fontWeight: 600, cursor: 'pointer', fontFamily: T.fontSans }}>
            📋 Vis klasse-mapping (class_id → WRc kode)
          </button>
        </div>

        {/* ── TRENINGSDATASETT PER KLASSE ── */}
        <div style={{ fontSize: 11, fontWeight: 700, color: T.textLabel, letterSpacing: '0.1em', marginBottom: 10 }}>TRENINGSDATASETT PER KLASSE</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 8, marginBottom: 24 }}>
          {counts.map(o => {
            const pct = Math.min(100, Math.round((o.count / 100) * 100))
            return (
              <div key={o.id} style={{ background: T.card, border: `1px solid ${T.border}`, borderLeft: `3px solid ${o.farge}`, borderRadius: 10, padding: '12px 14px', boxShadow: T.shadow }}>
                <div style={{ fontSize: 10, color: T.textMuted, letterSpacing: '0.08em', marginBottom: 4, fontFamily: T.font }}>{o.ikon} {o.kode}</div>
                <div style={{ fontSize: 22, fontWeight: 700, color: o.farge }}>{o.count}</div>
                <div style={{ fontSize: 9, color: T.textMuted, marginBottom: 6 }}>{o.navn}</div>
                <div style={{ background: T.bg, borderRadius: 3, height: 4, overflow: 'hidden' }}>
                  <div style={{ height: '100%', borderRadius: 3, background: o.farge, width: `${pct}%`, transition: 'width 0.3s' }} />
                </div>
                <div style={{ fontSize: 9, color: T.textMuted, marginTop: 3 }}>{o.count}/100 anbefalt</div>
              </div>
            )
          })}
        </div>

        {/* ── FILTER ── */}
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 16 }}>
          {types.map(t => {
            const matInfo = t.startsWith('mat_') ? MATERIAL_KLASSER.find(m => m.id === t) : null
            const label = t === 'all' ? `Alle (${entries.length})` : matInfo ? `${matInfo.label} (${entries.filter(e => e.observation_type === t).length})` : `${t.toUpperCase()} (${entries.filter(e => e.observation_type === t).length})`
            return (
              <button key={t} onClick={() => setFilter(t)} style={{
                padding: '6px 14px', borderRadius: 20, fontFamily: T.fontSans, fontSize: 11, fontWeight: 700, cursor: 'pointer',
                background: filter === t ? T.accent : T.card,
                border: `1.5px solid ${filter === t ? T.accent : T.border}`,
                color: filter === t ? '#fff' : T.textMuted,
              }}>
                {label}
              </button>
            )
          })}
        </div>

        {/* ── ENTRIES GRID ── */}
        {filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '48px 0' }}>
            <div style={{ fontSize: 48, marginBottom: 16 }}>🗄️</div>
            <div style={{ fontSize: 14, color: T.textBody, fontWeight: 600, marginBottom: 6 }}>Ingen data ennå</div>
            <div style={{ fontSize: 12, color: T.textMuted }}>Last opp treningsvideo eller bekreft observasjoner i en inspeksjon</div>
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 10 }}>
            {filtered.map((entry, i) => {
              const isNormal = entry.observation_type === 'normal'
              const isMaterial = entry.observation_type?.startsWith('mat_')
              const matInfo = isMaterial ? MATERIAL_KLASSER.find(m => m.id === entry.observation_type) : null
              const info = isNormal ? { ikon: '~', farge: '#059669' } : isMaterial ? { ikon: '🔬', farge: '#0891B2' } : obsInfo(entry.observation_type)
              const borderColor = isNormal ? '#059669' : isMaterial ? '#0891B2' : T.border
              const displayedAnnotations = entry.annotations?.length
                ? entry.annotations
                : (entry.bbox ? [{ className: entry.observation_type, bbox: entry.bbox }] : [])
              const entryLocked = datasetVersion?.status === 'frozen' || entry.lockedFromReviewQueue
              return (
                <div key={entry.id || i} style={{ background: T.card, border: `1px solid ${borderColor}`, borderLeft: (isNormal || isMaterial) ? `3px solid ${borderColor}` : undefined, borderRadius: 10, overflow: 'hidden', boxShadow: T.shadow }}>
                  {entry.image_url ? (
                    <div style={{ position: 'relative' }}>
                      <img src={entry.image_url} alt="" style={{ width: '100%', height: 110, objectFit: 'cover', display: 'block' }} />
                      {displayedAnnotations.map((annotation, annotationIndex) => annotation.bbox && (
                        <div key={`${entry.id}-box-${annotationIndex}`} style={{ position: 'absolute', border: `2px solid ${annotation.className === 'retningsendring' ? '#F59E0B' : '#EF4444'}`, boxSizing: 'border-box', pointerEvents: 'none',
                          left: `${(annotation.bbox.cx - annotation.bbox.w / 2) * 100}%`, top: `${(annotation.bbox.cy - annotation.bbox.h / 2) * 100}%`,
                          width: `${annotation.bbox.w * 100}%`, height: `${annotation.bbox.h * 100}%` }} />
                      ))}
                    </div>
                  ) : (
                    <div style={{ height: 80, background: T.bg, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 28, color: T.textMuted }}>📷</div>
                  )}
                  <div style={{ padding: '10px 12px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                        <span style={{ fontSize: 14 }}>{info.ikon}</span>
                        <span style={{ fontSize: 11, fontWeight: 700, color: isNormal ? '#059669' : isMaterial ? '#0891B2' : T.textPrimary, fontFamily: T.font }}>{entry.kode || entry.label}</span>
                      </div>
                      <button onClick={() => handleDelete(entry.id)} disabled={entryLocked}
                        title={entry.lockedFromReviewQueue ? 'Promotert fra vurderingskøen og låst' : datasetVersion?.status === 'frozen' ? 'Datasettversjonen er fryst' : 'Slett'}
                        style={{ background: 'none', border: 'none', color: T.textMuted, cursor: entryLocked ? 'not-allowed' : 'pointer', opacity: entryLocked ? 0.45 : 1, fontSize: 14, padding: 2 }}>✕</button>
                    </div>
                    <div style={{ fontSize: 11, color: T.textMuted, marginBottom: 6, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {entry.description || entry.source_file || '—'}
                    </div>
                    {!isNormal && !isMaterial && (
                      <>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          {isInfoType(entry.observation_type)
                            ? <span style={{ fontSize: 11, color: info.farge, fontWeight: 700 }}>Info</span>
                            : <span style={{ fontSize: 11, color: sevColor(entry.severity), fontWeight: 700 }}>Grad {entry.severity}</span>}
                          <span style={{ fontSize: 11, color: T.textMuted, fontFamily: T.font }}>{entry.confidence}%</span>
                        </div>
                        {entry.image_url && !entryLocked && displayedAnnotations.length <= 1 && (
                          <button
                            onClick={() => setBboxEditor({ mode: 'entry', id: entry.id, entry, src: entry.image_url, label: entry.label, initialBox: entry.bbox || null })}
                            style={{ width: '100%', marginTop: 6, padding: '5px', border: `1px dashed ${entry.bbox ? '#EF4444' : T.border}`, borderRadius: 6, background: entry.bbox ? '#FEF2F2' : T.input, color: entry.bbox ? '#EF4444' : T.textMuted, fontSize: 10, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
                            {entry.bbox ? '✓ Boks — endre' : '✏️ Marker område'}
                          </button>
                        )}
                        {entry.lockedFromReviewQueue && (
                          <div style={{ marginTop: 6, padding: '5px 7px', border: `1px solid ${T.accentBorder}`, borderRadius: 6, background: T.accentLight, color: T.accent, fontSize: 9.5, fontWeight: 750 }}>
                            Låst fasit fra vurderingskø · {displayedAnnotations.length} boks{displayedAnnotations.length === 1 ? '' : 'er'}
                          </div>
                        )}
                      </>
                    )}
                    {isNormal && (
                      <div style={{ fontSize: 10, color: '#059669', fontWeight: 600 }}>Referansebilde for AI</div>
                    )}
                    {isMaterial && (
                      <div style={{ fontSize: 10, color: '#0891B2', fontWeight: 600 }}>{matInfo?.label || entry.label}</div>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* ── MANUELL ANNOTERINGS-MODAL ── */}
      {showManualModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.5)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 16, padding: 24, maxWidth: 400, width: '100%', boxShadow: T.shadowMd }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18 }}>
              <div style={{ fontSize: 16, fontWeight: 700, color: T.textPrimary }}>Legg til observasjon</div>
              <button onClick={() => setShowManualModal(false)} style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 20 }}>✕</button>
            </div>

            <div style={{ marginBottom: 14 }}>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>OBSERVASJONSTYPE</label>
              <select value={manualForm.type}
                onChange={e => { const obs = OBSERVATIONS.find(o => o.id === e.target.value); setManualForm(p => ({ ...p, type: e.target.value, kode: obs?.kode || '' })) }}
                style={{ width: '100%', padding: '12px 14px', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 13, fontFamily: T.fontSans, cursor: 'pointer' }}>
                {OBSERVATIONS.map(o => <option key={o.id} value={o.id}>{o.ikon} {o.kode} — {o.navn}</option>)}
              </select>
            </div>

            {!isInfoType(manualForm.type) && (
              <div style={{ marginBottom: 14 }}>
                <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>ALVORLIGHETSGRAD</label>
                <div style={{ display: 'flex', gap: 6 }}>
                  {SEVERITY.map(s => (
                    <button key={s.grad} onClick={() => setManualForm(p => ({ ...p, grad: s.grad }))}
                      style={{ flex: 1, padding: '10px 4px', border: `2px solid ${manualForm.grad === s.grad ? s.farge : T.border}`, borderRadius: 8, background: manualForm.grad === s.grad ? `${s.farge}15` : T.input, color: manualForm.grad === s.grad ? s.farge : T.textMuted, fontFamily: T.fontSans, fontSize: 14, fontWeight: 700, cursor: 'pointer' }}>
                      {s.grad}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div style={{ marginBottom: 14 }}>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 6 }}>KLOKKESTILLING</label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {KLOKKE_POSISJONER.map(k => (
                  <button key={k} onClick={() => setManualForm(p => ({ ...p, klokke: k }))}
                    style={{ width: 42, height: 42, border: `1.5px solid ${manualForm.klokke === k ? T.accent : T.border}`, borderRadius: 8, background: manualForm.klokke === k ? T.accentLight : T.input, color: manualForm.klokke === k ? T.accent : T.textBody, fontFamily: T.font, fontSize: 13, fontWeight: 700, cursor: 'pointer' }}>
                    {k}
                  </button>
                ))}
              </div>
            </div>

            <div style={{ marginBottom: 18 }}>
              <label style={{ fontSize: 11, color: T.textLabel, letterSpacing: '0.06em', display: 'block', marginBottom: 5 }}>MERKNAD</label>
              <textarea value={manualForm.merknad} onChange={e => setManualForm(p => ({ ...p, merknad: e.target.value }))} rows={2}
                style={{ width: '100%', background: T.input, border: `1.5px solid ${T.inputBorder}`, borderRadius: 8, color: T.textPrimary, fontSize: 13, padding: '10px 12px', fontFamily: T.fontSans, resize: 'none', outline: 'none', boxSizing: 'border-box' }}
                placeholder="Valgfri beskrivelse..." />
            </div>

            <button onClick={saveManual}
              style={{ width: '100%', padding: '14px', border: 'none', borderRadius: 10, background: 'linear-gradient(135deg,#1D4ED8,#2563EB)', color: '#fff', fontSize: 14, fontWeight: 700, cursor: 'pointer', fontFamily: T.fontSans }}>
              + Legg til i datasett
            </button>
          </div>
        </div>
      )}

      {/* ── KLASSE-MAPPING MODAL ── */}
      {showClassModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.5)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
          <div style={{ background: T.card, border: `1px solid ${T.border}`, borderRadius: 16, padding: 24, maxWidth: 420, width: '100%', maxHeight: '80vh', overflowY: 'auto', boxShadow: T.shadowMd }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <div style={{ fontSize: 15, fontWeight: 700, color: T.textPrimary }}>Klasse-mapping</div>
              <button onClick={() => setShowClassModal(false)} style={{ background: 'none', border: 'none', color: T.textMuted, cursor: 'pointer', fontSize: 20 }}>✕</button>
            </div>
            <div style={{ fontSize: 12, color: T.textMuted, marginBottom: 14 }}>class_id brukes i YOLO .txt label-filer</div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
              <thead>
                <tr style={{ borderBottom: `1px solid ${T.border}` }}>
                  {['class_id', 'Kode', 'Navn', 'Antall'].map(h => (
                    <th key={h} style={{ padding: '8px 10px', textAlign: 'left', fontSize: 10, color: T.textLabel, letterSpacing: '0.08em', fontWeight: 700 }}>{h.toUpperCase()}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {YOLO_CLASSES.map(c => {
                  const count = entries.filter(e => e.kode === c.kode).length
                  return (
                    <tr key={c.id} style={{ borderBottom: `1px solid ${T.borderLight}` }}>
                      <td style={{ padding: '8px 10px', fontWeight: 700, color: T.accent, fontFamily: T.font }}>{c.id}</td>
                      <td style={{ padding: '8px 10px', fontWeight: 700, color: c.farge, fontFamily: T.font }}>{c.kode}</td>
                      <td style={{ padding: '8px 10px', color: T.textBody }}><span style={{ marginRight: 4 }}>{c.ikon}</span>{c.navn}</td>
                      <td style={{ padding: '8px 10px', color: count > 0 ? T.success : T.textMuted, fontWeight: count > 0 ? 700 : 400 }}>{count}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ── BOUNDING-BOX TEGNER ── */}
      {bboxEditor && (
        <BBoxDrawer
          imageSrc={bboxEditor.src}
          label={bboxEditor.label}
          initialBox={bboxEditor.initialBox}
          onCancel={() => setBboxEditor(null)}
          onSave={(box) => {
            if (bboxEditor.mode === 'frame') {
              updateAnnotation(bboxEditor.idx, 'bbox', box)
              setBboxEditor(null)
            } else {
              saveEntryBbox(bboxEditor.entry, box)
            }
          }}
        />
      )}

      <BottomNav />
    </div>
  )
}
