import assert from 'node:assert/strict'
import { extractFrames } from '../src/lib/frameExtractor.js'

// All decoding, pixels and video events below are synthetic and stay in memory.
let networkCalls = 0
globalThis.fetch = async () => { networkCalls++; throw new Error('unexpected network') }
globalThis.requestAnimationFrame = callback => callback()
globalThis.URL.createObjectURL = () => 'blob:synthetic'
globalThis.URL.revokeObjectURL = () => {}

// Styrer neste syntetiske video: bildestørrelse og om tegning feiler.
let nextVideoSize = [640, 480]
let drawFailure = null

class FakeCanvas {
  constructor() { this.width = 640; this.height = 480; this.strength = 0 }
  getContext() {
    return {
      drawImage: source => {
        if (drawFailure) throw drawFailure
        // Som i Chrome: et lerret på 0×0 kan ikke tegnes fra.
        if (source instanceof FakeCanvas && (!source.width || !source.height)) throw new Error('InvalidStateError: canvas with a width or height of 0')
        this.strength = source.strength ?? source.currentTime ?? 0
      },
      getImageData: (_x, _y, width, height) => {
        const data = new Uint8ClampedArray(width * height * 4)
        const brightness = Math.min(255, Math.round(this.strength * 40))
        for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
          const v = (x + y) % 2 ? brightness : 0
          const i = (y * width + x) * 4
          data[i] = v; data[i + 1] = v; data[i + 2] = v; data[i + 3] = 255
        }
        return { data }
      },
    }
  }
  toDataURL() { return `data:image/jpeg;base64,${Buffer.from(String(this.strength)).toString('base64')}` }
}

class FakeVideo {
  constructor() { this.listeners = {}; this.duration = 2; [this.videoWidth, this.videoHeight] = nextVideoSize; this._time = 0 }
  addEventListener(name, callback) { (this.listeners[name] ||= []).push(callback) }
  emit(name) { for (const callback of this.listeners[name] || []) callback() }
  set src(_value) { queueMicrotask(() => this.emit('loadedmetadata')) }
  set currentTime(value) { this._time = value; queueMicrotask(() => this.emit('seeked')) }
  get currentTime() { return this._time }
}
globalThis.document = { createElement: type => type === 'video' ? new FakeVideo() : new FakeCanvas() }
globalThis.createImageBitmap = async blob => {
  const bytes = new Uint8Array(await blob.arrayBuffer())
  return { width: 640, height: 480, strength: bytes[4], close() {} }
}

function chunk(name, payload) {
  const header = Buffer.alloc(8)
  header.write(name, 0, 4, 'ascii'); header.writeUInt32LE(payload.length, 4)
  return Buffer.concat([header, payload, payload.length % 2 ? Buffer.alloc(1) : Buffer.alloc(0)])
}
const list = (name, payload) => chunk('LIST', Buffer.concat([Buffer.from(name), payload]))
function makeAvi({ missingFps = false, frameTags = [1, null, 2, 3, 4] } = {}) {
  const avih = Buffer.alloc(56); avih.writeUInt32LE(missingFps ? 0 : 1_000_000, 0)
  const strh = Buffer.alloc(56); strh.write('vidsMJPG', 0, 'ascii')
  if (!missingFps) { strh.writeUInt32LE(1, 20); strh.writeUInt32LE(1, 24) }
  const header = list('hdrl', Buffer.concat([chunk('avih', avih), list('strl', chunk('strh', strh))]))
  const frame = tag => chunk('00dc', Buffer.from([0xff, 0xd8, 0xff, 0xd9, tag, 0]))
  const frames = frameTags.map(tag => tag === null ? chunk('00dc', Buffer.alloc(0)) : frame(tag))
  frames.splice(3, 0, chunk('01dc', Buffer.from([0xff, 0xd8, 0xff, 0xd9, 6, 0])))
  const movi = list('movi', Buffer.concat(frames))
  const payload = Buffer.concat([Buffer.from('AVI '), header, movi])
  const riff = Buffer.alloc(8); riff.write('RIFF'); riff.writeUInt32LE(payload.length, 4)
  return Buffer.concat([riff, payload])
}
const aviFile = bytes => ({ name: 'synthetic.avi', type: 'video/x-msvideo',
  arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) })

const video = await extractFrames({ name: 'synthetic.mp4', type: 'video/mp4' }, 3, 0.1)
assert.equal(video.length, 1)
assert.equal(video[0].timeSeconds, 1.2)
assert.equal(video[0].distanceMeters, 0.12)
assert.equal(Buffer.from(video[0].base64Jpeg, 'base64').toString(), '1.2')

const avi = await extractFrames(aviFile(makeAvi()), 5, 0.1)
assert.equal(avi.length, 1)
assert.equal(avi[0].timeSeconds, 4)
assert.equal(avi[0].distanceMeters, 0.4)
assert.equal(Buffer.from(avi[0].base64Jpeg, 'base64').toString(), '4')
const windows = await extractFrames(aviFile(makeAvi()), 3, 0.1)
assert.deepEqual(windows.map(frame => frame.timeSeconds), [2, 4])
assert.deepEqual(windows.map(frame => frame.distanceMeters), [0.2, 0.4])
assert.deepEqual(windows.map(frame => Buffer.from(frame.base64Jpeg, 'base64').toString()), ['2', '4'])
assert.ok(windows[0].timeSeconds >= 0 && windows[0].timeSeconds < 3)
assert.ok(windows[1].timeSeconds >= 3 && windows[1].timeSeconds < 6)
await assert.rejects(extractFrames(aviFile(makeAvi({ frameTags: [1, null, null, null, null, null, 2] })), 3, 0.1), /tidsvinduet 3–6 sekunder/)
await assert.rejects(extractFrames(aviFile(makeAvi({ frameTags: [null, null, null, 1] })), 3, 0.1), /tidsvinduet 0–3 sekunder/)
await assert.rejects(extractFrames(aviFile(makeAvi({ frameTags: [1, null, null, null] })), 3, 0.1), /tidsvinduet 3–6 sekunder/)
await assert.rejects(extractFrames(aviFile(makeAvi({ frameTags: [null, null] })), 3, 0.1), /tidsvinduet 0–3 sekunder/)
const goodDecoder = globalThis.createImageBitmap
globalThis.createImageBitmap = async () => { throw new Error('synthetic decode error') }
globalThis.Image = class { set src(_value) { queueMicrotask(() => this.onerror()) } }
await assert.rejects(extractFrames(aviFile(makeAvi({ frameTags: [1] })), 3, 0.1), /dekode bilder i AVI-tidsvinduet 0–3 sekunder/)
globalThis.createImageBitmap = goodDecoder
await assert.rejects(extractFrames(aviFile(makeAvi({ missingFps: true })), 4, 0.1), /bildetaktrate/)
await assert.rejects(extractFrames(aviFile(Buffer.from([0xff, 0xd8, 0xff, 0xd9])), 4, 0.1), /tidsinformasjon/)
await assert.rejects(extractFrames(aviFile(makeAvi()), 0, 0.1), /positivt/)

// Ekte feltfiler: «.avi» som egentlig er MP4-beholder (ftyp isom) skal leses som vanlig video,
// ikke avvises som ødelagt AVI.
const mp4Header = Buffer.concat([Buffer.from([0, 0, 0, 0x14]), Buffer.from('ftypisom'), Buffer.alloc(8)])
const mislabeled = await extractFrames(aviFile(mp4Header), 3, 0.1)
assert.equal(mislabeled.length, 1)
assert.equal(mislabeled[0].timeSeconds, 1.2)

// Videospor nettleseren ikke kan dekode (f.eks. MPEG-4 Part 2/«FMP4») gir 0×0. Det skal gi
// en tydelig feil, ikke et ufanget unntak som lar analysen henge på «0/0».
nextVideoSize = [0, 0]
await assert.rejects(extractFrames({ name: 'fmp4.mp4', type: 'video/mp4' }, 3, 0.1), /kan ikke dekode bildene.*H\.264/s)
await assert.rejects(extractFrames(aviFile(mp4Header), 3, 0.1), /kan ikke dekode bildene/)
nextVideoSize = [640, 480]

// Enhver annen tegnefeil skal også avvise løftet.
drawFailure = new Error('syntetisk tegnefeil')
await assert.rejects(extractFrames({ name: 'draw.mp4', type: 'video/mp4' }, 3, 0.1), /syntetisk tegnefeil/)
drawFailure = null

assert.equal(networkCalls, 0)
console.log('video frame selection: local AVI, mislabeled MP4, undecodable video and timing checks passed')
