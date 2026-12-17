import { createHash } from 'node:crypto'
import { createReadStream, existsSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { basename, dirname, extname, isAbsolute, relative, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { normalizeVideoIdentity, unresolvedVideoLink, videoSplitGroups } from '../app_server/video_identity.mjs'

const VALID_DECISIONS = new Set(['PENDING', 'TKx1', 'TKx2', 'REx1', 'NEGATIVE', 'EXCLUDE'])
const ALLOWED_FINAL_DECISIONS = new Set(['TKx1', 'TKx2', 'REx1', 'NEGATIVE', 'EXCLUDE'])
const VALID_CLASSES = new Set(['stikkledning', 'retningsendring'])

function requireText(value, name) {
  const text = String(value || '').trim()
  if (!text) throw new Error(`${name} mangler.`)
  return text
}

function requireSha256(value, name) {
  const digest = requireText(value, name).toUpperCase()
  if (!/^[A-F0-9]{64}$/.test(digest)) throw new Error(`${name} må være 64 heksadesimale tegn.`)
  return digest
}

function pathInside(root, candidate) {
  const fromRoot = relative(root, candidate)
  return fromRoot === '' || (!fromRoot.startsWith('..') && !isAbsolute(fromRoot))
}

function normalizeBox(value, name) {
  if (!value || !['cx', 'cy', 'w', 'h'].every(field => Number.isFinite(Number(value[field])))) {
    throw new Error(`${name} mangler gyldige YOLO-koordinater.`)
  }
  const bbox = Object.fromEntries(['cx', 'cy', 'w', 'h'].map(field => [field, Number(value[field])]))
  const { cx, cy, w, h } = bbox
  if (w <= 0 || h <= 0 || w > 0.9 || h > 0.9 || w * h > 0.45 || cx - w / 2 < 0 || cx + w / 2 > 1 || cy - h / 2 < 0 || cy + h / 2 > 1) {
    throw new Error(`${name} er utenfor bildet eller dekker et urimelig stort område.`)
  }
  return bbox
}

function normalizeAnnotations(decision, annotations, reviewId) {
  const list = Array.isArray(annotations) ? annotations : []
  const normalized = list.map((annotation, index) => {
    const className = requireText(annotation?.className, `${reviewId}: klasse for boks ${index + 1}`)
    if (!VALID_CLASSES.has(className)) throw new Error(`${reviewId}: ugyldig klasse ${className}.`)
    return { ...annotation, className, bbox: normalizeBox(annotation.bbox, `${reviewId}: boks ${index + 1}`) }
  })
  const tk = normalized.filter(annotation => annotation.className === 'stikkledning').length
  const re = normalized.filter(annotation => annotation.className === 'retningsendring').length
  if (decision === 'PENDING' && normalized.length !== 0) throw new Error(`${reviewId}: PENDING kan ikke ha fasitbokser.`)
  if (decision === 'TKx1' && (tk !== 1 || re !== 0)) throw new Error(`${reviewId}: TKx1 krever nøyaktig én TK-boks.`)
  if (decision === 'TKx2' && (tk !== 2 || re !== 0)) throw new Error(`${reviewId}: TKx2 krever nøyaktig to TK-bokser.`)
  if (decision === 'REx1' && (tk !== 0 || re !== 1)) throw new Error(`${reviewId}: REx1 krever nøyaktig én RE-boks.`)
  if (decision === 'NEGATIVE' && normalized.length !== 0) throw new Error(`${reviewId}: NEGATIVE kan ikke ha positive fasitbokser.`)
  if (decision === 'EXCLUDE' && normalized.length !== 0) throw new Error(`${reviewId}: EXCLUDE kan ikke ha fasitbokser.`)
  return normalized
}

export async function sha256File(path) {
  const hash = createHash('sha256')
  for await (const chunk of createReadStream(path)) hash.update(chunk)
  return hash.digest('hex').toUpperCase()
}

export async function prepareManifest(manifestPath) {
  const absoluteManifestPath = resolve(manifestPath)
  const manifestDir = dirname(absoluteManifestPath)
  const raw = JSON.parse(await readFile(absoluteManifestPath, 'utf8'))
  if (Number(raw.schemaVersion) !== 1) throw new Error('Importmanifestet må bruke schemaVersion 1.')

  const queueVersion = requireText(raw.queueVersion, 'queueVersion')
  const sourceCsvPath = resolve(manifestDir, requireText(raw.sourceCsvPath, 'sourceCsvPath'))
  const sourceCsvSha256 = requireSha256(raw.sourceCsvSha256, 'sourceCsvSha256')
  const imageRoot = resolve(manifestDir, requireText(raw.imageRoot, 'imageRoot'))
  if (!existsSync(sourceCsvPath)) throw new Error(`Kilde-CSV finnes ikke: ${sourceCsvPath}`)
  if (!existsSync(imageRoot)) throw new Error(`Bilderoten finnes ikke: ${imageRoot}`)
  if (await sha256File(sourceCsvPath) !== sourceCsvSha256) throw new Error('Kilde-CSV har en annen SHA-256 enn importmanifestet.')
  if (!Array.isArray(raw.items) || raw.items.length === 0) throw new Error('Importmanifestet inneholder ingen køposter.')

  const reviewIds = new Set()
  const imageHashes = new Set()
  const items = []
  for (let index = 0; index < raw.items.length; index += 1) {
    const item = raw.items[index]
    const reviewId = requireText(item.reviewId, `items[${index}].reviewId`)
    if (reviewIds.has(reviewId)) throw new Error(`Review-ID ${reviewId} finnes flere ganger i manifestet.`)
    reviewIds.add(reviewId)
    const sourceImagePath = resolve(manifestDir, requireText(item.sourceImagePath, `${reviewId}: sourceImagePath`))
    if (!pathInside(imageRoot, sourceImagePath)) throw new Error(`${reviewId}: kildebildet ligger utenfor imageRoot.`)
    if (!existsSync(sourceImagePath)) throw new Error(`${reviewId}: kildebildet finnes ikke: ${sourceImagePath}`)
    const sourceImageSha256 = requireSha256(item.sourceImageSha256, `${reviewId}: sourceImageSha256`)
    if (imageHashes.has(sourceImageSha256)) throw new Error(`${reviewId}: samme bildefingeravtrykk finnes flere ganger i manifestet.`)
    imageHashes.add(sourceImageSha256)
    if (await sha256File(sourceImagePath) !== sourceImageSha256) throw new Error(`${reviewId}: kildebildet har en annen SHA-256 enn manifestet.`)
    const allowedDecisions = [...new Set((Array.isArray(item.allowedDecisions) ? item.allowedDecisions : []).map(String))]
    if (allowedDecisions.length === 0 || allowedDecisions.some(value => !ALLOWED_FINAL_DECISIONS.has(value))) {
      throw new Error(`${reviewId}: allowedDecisions er tom eller ugyldig.`)
    }
    const decision = String(item.decision || 'PENDING')
    if (!VALID_DECISIONS.has(decision)) throw new Error(`${reviewId}: ugyldig beslutning ${decision}.`)
    if (decision !== 'PENDING' && !allowedDecisions.includes(decision)) throw new Error(`${reviewId}: beslutningen er ikke tillatt for posten.`)
    const suggestedDecision = String(item.suggestedDecision || '').trim()
    if (suggestedDecision && (!ALLOWED_FINAL_DECISIONS.has(suggestedDecision) || !allowedDecisions.includes(suggestedDecision))) {
      throw new Error(`${reviewId}: suggestedDecision er ugyldig eller ikke tillatt for posten.`)
    }
    if (decision !== 'PENDING' && suggestedDecision && suggestedDecision !== decision) {
      throw new Error(`${reviewId}: suggestedDecision kan ikke avvike fra en endelig beslutning.`)
    }
    const identity = normalizeVideoIdentity(item)
    if (unresolvedVideoLink(identity) && !['PENDING', 'EXCLUDE'].includes(decision)) throw new Error(`${reviewId}: Uavklart videoidentitet; kun PENDING/EXCLUDE.`)
    if (identity.videoLinkStatus === 'tvetydig' && !['PENDING', 'EXCLUDE'].includes(decision)) throw new Error(`${reviewId}: tvetydig video må vurderes i appen.`)
    items.push({
      reviewId,
      ...identity,
      inspectionGroup: requireText(item.inspectionGroup, `${reviewId}: inspectionGroup`),
      observationBundle: String(item.observationBundle || '').trim(),
      sourceImagePath,
      sourceImageSha256,
      allowedDecisions,
      boxRule: String(item.boxRule || '').trim(),
      decision,
      suggestedDecision,
      annotations: normalizeAnnotations(decision, item.annotations, reviewId),
      reviewerNote: String(item.reviewerNote || '').trim(),
    })
  }

  videoSplitGroups(items.map(item => ({ ...item, group: item.inspectionGroup })))
  const counts = {
    itemCount: items.length,
    pendingCount: items.filter(item => item.decision === 'PENDING').length,
    inspectionGroupCount: new Set(items.map(item => item.inspectionGroup)).size,
    observationBundleCount: new Set(items.map(item => item.observationBundle).filter(Boolean)).size,
  }
  return {
    schemaVersion: 1,
    queueVersion,
    sourceCsvPath,
    sourceCsvSha256,
    imageRoot,
    items,
    counts,
    manifestPath: absoluteManifestPath,
  }
}

function contentTypeFor(path) {
  const extension = extname(path).toLowerCase()
  if (extension === '.png') return 'image/png'
  if (extension === '.webp') return 'image/webp'
  return 'image/jpeg'
}

function cookieFrom(response) {
  const header = typeof response.headers.getSetCookie === 'function'
    ? response.headers.getSetCookie()[0]
    : response.headers.get('set-cookie')
  return String(header || '').split(';')[0]
}

function apiClient(baseUrl) {
  let cookie = ''
  const request = async (path, { method = 'GET', body, raw, contentType } = {}) => {
    // Dette er en direkte CLI-klient, ikke en nettleser. Origin utelates med vilje:
    // serveren bruker Origin-kontroll mot CSRF for nettlesere, mens CLI-en fortsatt
    // må autentiseres med en gyldig, kortlivet sesjonscookie.
    const headers = {}
    if (cookie) headers.cookie = cookie
    let payloadBody
    if (raw !== undefined) {
      payloadBody = raw
      headers['content-type'] = contentType || 'application/octet-stream'
    } else if (body !== undefined) {
      payloadBody = JSON.stringify(body)
      headers['content-type'] = 'application/json'
    }
    const response = await fetch(new URL(path, baseUrl), { method, headers, body: payloadBody })
    const nextCookie = cookieFrom(response)
    if (nextCookie) cookie = nextCookie
    const payload = (response.headers.get('content-type') || '').includes('application/json') ? await response.json() : null
    if (!response.ok) {
      const error = new Error(payload?.error || `API-feil ${response.status}`)
      error.status = response.status
      error.details = payload?.details
      throw error
    }
    return payload
  }
  return { request }
}

async function verifyExistingCutover(client, queue, manifest) {
  const exported = await client.request(`/api/review-queues/${encodeURIComponent(queue.id)}/export`)
  if (queue.name !== manifest.queueVersion) throw new Error('Eksisterende kø har samme kildehash, men et annet kønavn.')
  if ((exported.items || []).length !== manifest.counts.itemCount) throw new Error('Eksisterende cutover-kø har et annet antall poster enn manifestet.')
  const manifestById = new Map(manifest.items.map(item => [item.reviewId, item]))
  for (const item of exported.items || []) {
    const expected = manifestById.get(item.reviewId)
    if (!expected || item.sourceImageSha256 !== expected.sourceImageSha256 || item.inspectionGroup !== expected.inspectionGroup || JSON.stringify(normalizeVideoIdentity(item)) !== JSON.stringify(normalizeVideoIdentity(expected))) {
      throw new Error(`Eksisterende cutover-kø avviker ved ${item.reviewId}.`)
    }
  }
}

export async function commitManifest(manifest, { appUrl, email, password, logger = console.log } = {}) {
  const baseUrl = new URL(appUrl || 'http://127.0.0.1:8787')
  const client = apiClient(baseUrl)
  await client.request('/api/auth/login', {
    method: 'POST',
    body: { email: requireText(email, 'RI_IMPORT_EMAIL'), password: requireText(password, 'RI_IMPORT_PASSWORD') },
  })
  const created = await client.request('/api/review-queues', {
    method: 'POST',
    body: {
      name: manifest.queueVersion,
      schemaVersion: manifest.schemaVersion,
      sourceName: basename(manifest.sourceCsvPath),
      sourceSha256: manifest.sourceCsvSha256,
    },
  })
  const queue = created.queue
  if (queue.cutoverAt) {
    await verifyExistingCutover(client, queue, manifest)
    logger(`Køen ${queue.name} er allerede importert og kontrollert. Ingen endringer utført.`)
    return { queue, counts: manifest.counts, idempotent: true }
  }

  for (let index = 0; index < manifest.items.length; index += 1) {
    const item = manifest.items[index]
    const bytes = await readFile(item.sourceImagePath)
    const query = new URLSearchParams({ kind: 'dataset_image', filename: basename(item.sourceImagePath) })
    const uploaded = await client.request(`/api/uploads?${query}`, {
      method: 'POST', raw: bytes, contentType: contentTypeFor(item.sourceImagePath),
    })
    if (uploaded.file.sha256 !== item.sourceImageSha256) throw new Error(`${item.reviewId}: serverens bildefingeravtrykk avviker etter opplasting.`)
    await client.request(`/api/review-queues/${encodeURIComponent(queue.id)}/items`, {
      method: 'POST',
      body: { ...item, imageFileId: uploaded.file.id },
    })
    logger(`[${index + 1}/${manifest.items.length}] ${item.reviewId}`)
  }

  const cutover = await client.request(`/api/review-queues/${encodeURIComponent(queue.id)}/cutover`, {
    method: 'POST',
    body: {
      confirmed: true,
      expectedItemCount: manifest.counts.itemCount,
      expectedPendingCount: manifest.counts.pendingCount,
      expectedInspectionGroupCount: manifest.counts.inspectionGroupCount,
      expectedObservationBundleCount: manifest.counts.observationBundleCount,
    },
  })
  logger(`Cutover fullført: ${cutover.counts.itemCount} poster, ${cutover.counts.pendingCount} ventende.`)
  return cutover
}

function usage() {
  return [
    'Bruk:',
    '  node scripts/import_review_queue_manifest.mjs <manifest.json>',
    '  node scripts/import_review_queue_manifest.mjs <manifest.json> --commit [--app-url http://127.0.0.1:8787]',
    '',
    'Uten --commit valideres bare manifest, CSV, bilder og SHA-256.',
    'Ved --commit må RI_IMPORT_EMAIL og RI_IMPORT_PASSWORD være satt.',
  ].join('\n')
}

async function main(argv) {
  if (argv.includes('--help') || argv.includes('-h') || argv.length === 0) {
    console.log(usage())
    return
  }
  const manifestPath = argv.find(value => !value.startsWith('--'))
  if (!manifestPath) throw new Error('Manifestfil mangler.')
  const appUrlIndex = argv.indexOf('--app-url')
  const appUrl = appUrlIndex >= 0 ? argv[appUrlIndex + 1] : process.env.RI_APP_URL
  const manifest = await prepareManifest(manifestPath)
  console.log(JSON.stringify({
    mode: argv.includes('--commit') ? 'commit' : 'dry-run',
    queueVersion: manifest.queueVersion,
    sourceCsvSha256: manifest.sourceCsvSha256,
    imageRoot: manifest.imageRoot,
    counts: manifest.counts,
  }, null, 2))
  if (!argv.includes('--commit')) {
    console.log('Validering fullført. Ingen data er sendt til serveren.')
    return
  }
  await commitManifest(manifest, {
    appUrl: appUrl || 'http://127.0.0.1:8787',
    email: process.env.RI_IMPORT_EMAIL,
    password: process.env.RI_IMPORT_PASSWORD,
  })
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href
if (isMain) {
  main(process.argv.slice(2)).catch(error => {
    console.error(`Import av vurderingskø mislyktes: ${error.message}`)
    if (error.details) console.error(JSON.stringify(error.details, null, 2))
    process.exitCode = 1
  })
}
