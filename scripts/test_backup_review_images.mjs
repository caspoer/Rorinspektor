import assert from 'node:assert/strict'
import { createBackupData, importAllData } from '../src/lib/storage.js'

const local = new Map()
globalThis.localStorage = {
  getItem: key => local.has(key) ? local.get(key) : null,
  setItem: (key, value) => local.set(key, String(value)),
  removeItem: key => local.delete(key),
}
const images = new Map()
let nextId = 0
Object.defineProperty(globalThis, 'crypto', { configurable: true, value: { randomUUID: () => `new-${++nextId}` } })
globalThis.indexedDB = {
  open() {
    const request = {}
    queueMicrotask(() => {
      request.result = {
        close() {},
        transaction() {
          const tx = { error: null }
          const adds = []
          tx.objectStore = () => ({
            add(value, key) { adds.push([key, value]) },
            get(key) {
              const read = {}
              queueMicrotask(() => { read.result = images.get(key); read.onsuccess?.() })
              return read
            },
          })
          queueMicrotask(() => {
            if (adds.some(([key]) => images.has(key))) {
              tx.error = new Error('key collision')
              tx.onabort?.()
            } else {
              adds.forEach(([key, value]) => images.set(key, value))
              tx.oncomplete?.()
            }
          })
          return tx
        },
      }
      request.onsuccess?.()
    })
    return request
  },
}

const originalKey = 'review-image:v1:original'
images.set(originalKey, 'ZmFrZQ==')
local.set('ri_jobs', JSON.stringify([{ id: 'job', segmenter: [{ id: 'seg', obs: [{ frameStorageKey: originalKey }] }] }]))
local.set('ri_dataset', JSON.stringify([{ id: 'data', frameStorageKey: originalKey }]))
local.set('ri_settings', JSON.stringify({ apiKey: 'secret-a', geminiApiKey: 'secret-b', firma: 'Firma' }))
const backup = await createBackupData()
assert.equal(backup.version, 3)
assert.equal(backup.reviewImages[originalKey], 'ZmFrZQ==')
assert.equal(backup.settings.apiKey, undefined)
assert.equal(backup.settings.geminiApiKey, undefined)

local.set('ri_jobs', '[]')
local.set('ri_dataset', '[]')
local.set('ri_settings', JSON.stringify({ apiKey: 'local-a', geminiApiKey: 'local-b' }))
const restored = await importAllData(backup)
assert.equal(restored.images, 1)
const restoredKey = JSON.parse(local.get('ri_jobs'))[0].segmenter[0].obs[0].frameStorageKey
assert.notEqual(restoredKey, originalKey)
assert.equal(images.get(restoredKey), 'ZmFrZQ==')
assert.equal(JSON.parse(local.get('ri_dataset'))[0].frameStorageKey, restoredKey)
assert.equal(JSON.parse(local.get('ri_settings')).apiKey, 'local-a')
assert.equal(JSON.parse(local.get('ri_settings')).geminiApiKey, 'local-b')

const before = [...local.entries()]
await assert.rejects(importAllData({ ...backup, reviewImages: {} }), /mangler et gyldig rapportbilde/)
await assert.rejects(importAllData({ ...backup, jobs: [null] }), /Oppdrag må ha entydige ID-er/)
await assert.rejects(importAllData({ version: 3, jobs: [{}] }), /Oppdrag må ha entydige ID-er/)
await assert.rejects(importAllData({ version: 3, jobs: [{ id: 'job', segmenter: [{}] }] }), /Segmenter må ha entydige ID-er/)
assert.deepEqual([...local.entries()], before)

images.set('review-image:v1:new-2', 'ZXhpc3Rpbmc=')
await assert.rejects(importAllData(backup), /key collision/)
assert.equal(images.get('review-image:v1:new-2'), 'ZXhpc3Rpbmc=')
assert.deepEqual([...local.entries()], before)

let failDataset = true
globalThis.localStorage.setItem = (key, value) => {
  if (key === 'ri_dataset' && failDataset) { failDataset = false; throw new Error('quota') }
  local.set(key, String(value))
}
await assert.rejects(importAllData(backup), /Tidligere lokallager ble gjenopprettet/)
assert.deepEqual([...local.entries()], before, 'failed import restores all previous localStorage values')

local.set('ri_jobs', JSON.stringify([{ id: 'original', note: 'x'.repeat(1400) }]))
local.set('ri_dataset', '[]')
local.set('ri_settings', '{}')
const quotaOriginals = [...local.entries()]
globalThis.localStorage.setItem = (key, value) => {
  const proposed = new Map(local)
  proposed.set(key, String(value))
  if ([...proposed.values()].reduce((sum, item) => sum + item.length, 0) > 2500) throw new Error('quota')
  local.set(key, String(value))
}
await assert.rejects(importAllData({ version: 3, jobs: [], dataset: [{ id: 'new', text: 'd'.repeat(1200) }],
  settings: { note: 's'.repeat(1800) } }), /Tidligere lokallager ble gjenopprettet/)
assert.deepEqual([...local.entries()], quotaOriginals, 'rollback must free later writes before restoring larger earlier values')
globalThis.localStorage.setItem = (key, value) => local.set(key, String(value))
local.set('ri_settings', JSON.stringify({ apiKey: 'local-a', geminiApiKey: 'local-b' }))
await importAllData({ version: 2, jobs: [{ id: 'legacy' }], dataset: [], settings: { firma: 'Eldre', apiKey: 'old' } })
assert.equal(JSON.parse(local.get('ri_jobs'))[0].id, 'legacy')
assert.equal(JSON.parse(local.get('ri_settings')).apiKey, 'local-a')
images.delete(originalKey)
local.set('ri_jobs', JSON.stringify([{ id: 'missing', segmenter: [{ obs: [{ frameStorageKey: originalKey }] }] }]))
local.set('ri_dataset', '[]')
await assert.rejects(createBackupData(), /mangler/)
console.log('backup: images, credentials, missing data, collisions and v2 compatibility passed')
