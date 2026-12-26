#!/usr/bin/env node

import crypto from 'node:crypto'
import path from 'node:path'

const SYNTHETIC_JPEG_BASE64 =
  '/9j/4AAQSkZJRgABAQAAAQABAAD/2wCEAAkGBxAQEBAQEA8PDw8PDw8PDw8PDw8PDw8QFREWFhURFRUYHSggGBolGxUVITEhJSkrLi4uFx8zODMsNygtLisBCgoKDg0OGhAQGy0mICYtLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLf/AABEIAAEAAQMBIgACEQEDEQH/xAAXAAADAQAAAAAAAAAAAAAAAAAAAQID/8QAFhEBAQEAAAAAAAAAAAAAAAAAABEh/9oADAMBAAIQAxAAAAGQqAAAAAAAAAAAAP/EABkQAQADAQEAAAAAAAAAAAAAAAIAAREhMf/aAAgBAQABBQJQbM9x5R0d/8QAFhEBAQEAAAAAAAAAAAAAAAAAABEh/9oACAEDAQE/AVf/xAAVEQEBAAAAAAAAAAAAAAAAAAAQEf/aAAgBAgEBPwFH/8QAGhAAAgMBAQAAAAAAAAAAAAAAAAERITFBcf/aAAgBAQAGPwK0mC4ctLr/xAAbEAEBAAICAwAAAAAAAAAAAAABEQAhMUFRcf/aAAgBAQABPyFh+HMrV7drQWfSMw8VWmBTtj//2gAMAwEAAgADAAAAEOAP/8QAFhEBAQEAAAAAAAAAAAAAAAAAABEh/9oACAEDAQE/EFn/xAAVEQEBAAAAAAAAAAAAAAAAAAAQEf/aAAgBAgEBPxBk/8QAHBABAQACAQUAAAAAAAAAAAAAAREAITFBUWFx/9oACAEBAAE/EE1I3nlfo9Pks8mRWIc9W7wQQ7uEF7CNxYwklC0oP/9k='

export function parseArgs(argv) {
  const args = {
    serverUrl: '',
    dimText: '150',
    dimNumber: 150,
    providerLabel: 'YOLO',
    timeoutMs: 12000,
  }
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index]
    if (token === '--server-url') args.serverUrl = String(argv[index + 1] || '')
    if (token === '--dim-text') args.dimText = String(argv[index + 1] || '')
    if (token === '--dim-number') args.dimNumber = Number(argv[index + 1] || '150')
    if (token === '--provider') args.providerLabel = String(argv[index + 1] || 'YOLO').toUpperCase()
    if (token === '--timeout-ms') args.timeoutMs = Number(argv[index + 1] || '12000')
  }
  args.serverUrl = args.serverUrl.trim().replace(/\/$/, '')
  if (!args.serverUrl) throw new Error('Mangler --server-url')
  if (!Number.isFinite(args.dimNumber)) throw new Error('--dim-number må være et tall')
  if (!Number.isFinite(args.timeoutMs) || args.timeoutMs < 1000) throw new Error('--timeout-ms må være >= 1000')
  return args
}

function nowIso() {
  return new Date().toISOString()
}

function serverAlias(urlValue) {
  const hash = crypto.createHash('sha256').update(urlValue).digest('hex').toUpperCase()
  return `SRV-${hash.slice(0, 8)}`
}

export function sanitizePath(filePath) {
  if (!filePath || typeof filePath !== 'string') return null
  const normalized = filePath.replace(/\\/g, '/')
  return path.posix.basename(normalized)
}

function readValidationList(payload) {
  if (!payload || typeof payload !== 'object') return []
  if (!Array.isArray(payload.detail)) return []
  return payload.detail
    .map(detail => {
      if (!detail || typeof detail !== 'object') return null
      const location = Array.isArray(detail.loc) ? detail.loc : []
      const field = location.filter(item => typeof item === 'string').join('.')
      return {
        field: field || 'unknown',
        category: typeof detail.type === 'string' ? detail.type : 'unknown',
      }
    })
    .filter(Boolean)
}

export function classifyAnalyzeResult(status, payload) {
  if (status === 200) return { kind: 'ok', issues: [] }
  if (status === 422) return { kind: 'validation_error', issues: readValidationList(payload) }
  if (status === 503) {
    return {
      kind: 'model_port_closed',
      issues: [{ field: 'detail', category: typeof payload?.detail === 'string' ? payload.detail : 'service_unavailable' }],
    }
  }
  return { kind: 'http_error', issues: [] }
}

async function requestJson(urlValue, options, timeoutMs) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await fetch(urlValue, { ...options, signal: controller.signal })
    const contentType = response.headers.get('content-type') || ''
    const isJson = contentType.includes('application/json')
    const payload = isJson ? await response.json().catch(() => null) : await response.text().catch(() => null)
    return { status: response.status, ok: response.ok, payload }
  } catch (error) {
    throw new Error(`${options?.method || 'GET'} ${urlValue} feilet: ${error.message}`)
  } finally {
    clearTimeout(timer)
  }
}

function buildAnalyzeBody(dimValue) {
  return {
    frames: [
      {
        base64Jpeg: SYNTHETIC_JPEG_BASE64,
        timeSeconds: 1.25,
        distanceMeters: 3.5,
      },
    ],
    dim: dimValue,
    material: 'Plast',
  }
}

async function runCheck(config) {
  const alias = serverAlias(config.serverUrl)
  const report = {
    timestamp: nowIso(),
    serverAlias: alias,
    providerLabel: config.providerLabel,
    health: null,
    rows: [],
    blocked: false,
  }

  const healthReply = await requestJson(`${config.serverUrl}/health`, { method: 'GET' }, config.timeoutMs)
  report.health = healthReply
  const inference = healthReply?.payload?.inference || {}
  const modelBaseName = sanitizePath(healthReply?.payload?.model)
  const operationalReady = inference?.operationalReady === true
  report.rows.push({
    test: 'GET /health',
    http: healthReply.status,
    contract: operationalReady ? 'loaded' : 'missing_or_invalid',
    inference: operationalReady ? 'ready' : `blocked:${String(inference?.error || 'unknown')}`,
    imageDistance: '-',
    metadata: {
      model: modelBaseName,
      taxonomyVersion: inference?.taxonomyVersion || null,
      weightsSha256Prefix: typeof inference?.weightsSha256 === 'string' ? inference.weightsSha256.slice(0, 12) : null,
    },
  })

  const textReply = await requestJson(
    `${config.serverUrl}/analyze`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildAnalyzeBody(config.dimText)),
    },
    config.timeoutMs,
  )
  const textClass = classifyAnalyzeResult(textReply.status, textReply.payload)
  report.rows.push({
    test: 'POST /analyze dim=text',
    http: textReply.status,
    contract: operationalReady ? 'loaded' : 'not_ready',
    inference: textClass.kind,
    imageDistance: 'synthetic_jpeg + distanceMeters',
    metadata: textClass.issues,
  })
  if (textReply.status === 503) {
    report.blocked = true
    return report
  }

  const numberReply = await requestJson(
    `${config.serverUrl}/analyze`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildAnalyzeBody(config.dimNumber)),
    },
    config.timeoutMs,
  )
  const numberClass = classifyAnalyzeResult(numberReply.status, numberReply.payload)
  report.rows.push({
    test: 'POST /analyze dim=number',
    http: numberReply.status,
    contract: operationalReady ? 'loaded' : 'not_ready',
    inference: numberClass.kind,
    imageDistance: 'synthetic_jpeg + distanceMeters',
    metadata: numberClass.issues,
  })

  if (numberReply.status === 422 || textReply.status === 422) {
    report.blocked = true
  }
  return report
}

export function formatMarkdownTable(report) {
  const lines = []
  lines.push('| Test | HTTP | Kontrakt | Inferens | Bilde/avstand |')
  lines.push('|---|---:|---|---|---|')
  for (const row of report.rows) {
    lines.push(`| ${row.test} | ${row.http} | ${row.contract} | ${row.inference} | ${row.imageDistance} |`)
  }
  return lines.join('\n')
}

function printReport(report) {
  console.log(`Verifiseringstid: ${report.timestamp}`)
  console.log(`Server: ${report.serverAlias} (${report.providerLabel})`)
  const healthMeta = report.rows[0]?.metadata || {}
  console.log(`Health metadata: model=${healthMeta.model || 'n/a'}, taxonomy=${healthMeta.taxonomyVersion || 'n/a'}, weights=${healthMeta.weightsSha256Prefix || 'n/a'}`)
  console.log('')
  console.log(formatMarkdownTable(report))
  const validationIssues = report.rows
    .flatMap(row => (Array.isArray(row.metadata) ? row.metadata : []))
    .filter(issue => issue?.field)
  if (validationIssues.length > 0) {
    console.log('')
    console.log('Valideringsfelt (uten input/base64):')
    for (const issue of validationIssues) {
      console.log(`- field=${issue.field}, category=${issue.category}`)
    }
  }
  if (report.blocked) {
    console.log('')
    console.log('PILOT_STATUS: BLOCKED')
  } else {
    console.log('')
    console.log('PILOT_STATUS: READY_FOR_MANUAL_SEGMENT_TEST')
  }
}

export async function main(argv = process.argv.slice(2)) {
  const config = parseArgs(argv)
  const report = await runCheck(config)
  printReport(report)
  if (report.blocked) process.exitCode = 2
}

if (import.meta.url === `file://${process.argv[1]}`) {
  main().catch(error => {
    console.error(`Verifisering feilet: ${error.message}`)
    process.exitCode = 1
  })
}
