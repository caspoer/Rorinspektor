import test from 'node:test'
import assert from 'node:assert/strict'

import {
  classifyAnalyzeResult,
  formatMarkdownTable,
  parseArgs,
  sanitizePath,
} from './verify_active_yolo_server.mjs'

test('parseArgs parses and normalizes required flags', () => {
  const parsed = parseArgs([
    '--server-url', 'https://example.test/',
    '--dim-text', '160',
    '--dim-number', '160',
    '--provider', 'vlm',
    '--timeout-ms', '5000',
  ])
  assert.equal(parsed.serverUrl, 'https://example.test')
  assert.equal(parsed.dimText, '160')
  assert.equal(parsed.dimNumber, 160)
  assert.equal(parsed.providerLabel, 'VLM')
  assert.equal(parsed.timeoutMs, 5000)
})

test('sanitizePath removes local path details', () => {
  assert.equal(sanitizePath('/opt/models/best.pt'), 'best.pt')
  assert.equal(sanitizePath('C:\\models\\approved\\best.pt'), 'best.pt')
  assert.equal(sanitizePath(null), null)
})

test('classifyAnalyzeResult extracts only field and type for 422', () => {
  const result = classifyAnalyzeResult(422, {
    detail: [
      {
        loc: ['body', 'dim'],
        msg: 'Input should be a valid string',
        type: 'string_type',
        input: 150,
      },
    ],
  })
  assert.equal(result.kind, 'validation_error')
  assert.deepEqual(result.issues, [{ field: 'body.dim', category: 'string_type' }])
})

test('classifyAnalyzeResult maps 503 to model_port_closed', () => {
  const result = classifyAnalyzeResult(503, { detail: 'modellkontrakt finnes ikke' })
  assert.equal(result.kind, 'model_port_closed')
  assert.deepEqual(result.issues, [{ field: 'detail', category: 'modellkontrakt finnes ikke' }])
})

test('formatMarkdownTable renders expected columns', () => {
  const table = formatMarkdownTable({
    rows: [
      {
        test: 'GET /health',
        http: 200,
        contract: 'loaded',
        inference: 'ready',
        imageDistance: '-',
      },
    ],
  })
  assert.match(table, /\| Test \| HTTP \| Kontrakt \| Inferens \| Bilde\/avstand \|/)
  assert.match(table, /\| GET \/health \| 200 \| loaded \| ready \| - \|/)
})
