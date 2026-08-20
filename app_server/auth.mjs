import { createHash, randomBytes, randomUUID, scryptSync, timingSafeEqual } from 'node:crypto'

const SCRYPT_BYTES = 64

export function normalizeEmail(value) {
  return String(value || '').trim().toLowerCase()
}

export function passwordRecord(password, saltHex = randomBytes(16).toString('hex')) {
  if (String(password).length < 12) throw new Error('Passordet må ha minst 12 tegn.')
  const hash = scryptSync(String(password), Buffer.from(saltHex, 'hex'), SCRYPT_BYTES)
  return { salt: saltHex, hash: hash.toString('hex') }
}

export function verifyPassword(password, saltHex, expectedHex) {
  try {
    const actual = scryptSync(String(password), Buffer.from(saltHex, 'hex'), SCRYPT_BYTES)
    const expected = Buffer.from(expectedHex, 'hex')
    return actual.length === expected.length && timingSafeEqual(actual, expected)
  } catch {
    return false
  }
}

export function newSessionToken() {
  return `${randomUUID()}.${randomBytes(32).toString('base64url')}`
}

export function tokenHash(token) {
  return createHash('sha256').update(String(token)).digest('hex')
}

export function parseCookies(header = '') {
  return Object.fromEntries(String(header).split(';').map(part => part.trim()).filter(Boolean).map(part => {
    const index = part.indexOf('=')
    if (index < 0) return [part, '']
    return [part.slice(0, index), decodeURIComponent(part.slice(index + 1))]
  }))
}

export function sessionCookie(token, { secure = false, maxAgeSeconds = 60 * 60 * 12 } = {}) {
  return [
    `ri_session=${encodeURIComponent(token)}`,
    'Path=/',
    'HttpOnly',
    'SameSite=Lax',
    secure ? 'Secure' : '',
    `Max-Age=${maxAgeSeconds}`,
  ].filter(Boolean).join('; ')
}

export function clearSessionCookie({ secure = false } = {}) {
  return ['ri_session=', 'Path=/', 'HttpOnly', 'SameSite=Lax', secure ? 'Secure' : '', 'Max-Age=0'].filter(Boolean).join('; ')
}
