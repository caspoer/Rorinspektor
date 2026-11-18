import { createInterface } from 'node:readline/promises'
import { stdin, stdout } from 'node:process'
import { randomUUID } from 'node:crypto'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { openDatabase, nowIso } from './db.mjs'
import { normalizeEmail, passwordRecord } from './auth.mjs'

export async function createFirstAdmin({ dbPath, email, fullName, password }) {
  const db = openDatabase(dbPath)
  try {
    const count = db.prepare('SELECT COUNT(*) AS count FROM users').get().count
    if (count > 0) throw new Error('Systemet har allerede brukere. Første administrator kan bare opprettes i en tom database.')
    const normalizedEmail = normalizeEmail(email)
    if (!normalizedEmail.includes('@')) throw new Error('Ugyldig e-postadresse.')
    const name = String(fullName || '').trim()
    if (!name || name.length > 160) throw new Error('Navn må være 1–160 tegn.')
    const record = passwordRecord(password)
    const id = randomUUID()
    const timestamp = nowIso()
    db.prepare(`INSERT INTO users (id, email, full_name, role, password_salt, password_hash, created_at, updated_at)
                VALUES (?, ?, ?, 'admin', ?, ?, ?, ?)`)
      .run(id, normalizedEmail, name, record.salt, record.hash, timestamp, timestamp)
    return { id, email: normalizedEmail, role: 'admin' }
  } finally {
    db.close()
  }
}

// Leser en linje uten å ekko tegnene. Krever interaktiv konsoll.
function readHidden(question) {
  stdout.write(question)
  stdin.setRawMode(true)
  stdin.setEncoding('utf8')
  stdin.resume()
  return new Promise((resolvePromise, reject) => {
    let value = ''
    const cleanup = () => {
      stdin.setRawMode(false)
      stdin.removeListener('data', onData)
      stdin.pause()
    }
    const onData = (chunk) => {
      for (const ch of chunk) {
        if (ch === '\r' || ch === '\n') {
          cleanup()
          stdout.write('\n')
          resolvePromise(value)
          return
        }
        if (ch === '\u0003') {
          cleanup()
          stdout.write('\n')
          reject(new Error('Avbrutt.'))
          return
        }
        if (ch === '\u007f' || ch === '\b') {
          value = value.slice(0, -1)
        } else {
          value += ch
        }
      }
    }
    stdin.on('data', onData)
  })
}

async function main() {
  if (!stdin.isTTY) throw new Error('Kjør create-admin i en interaktiv PowerShell-konsoll, ikke med pipe.')
  const dbPath = process.env.APP_DB_PATH || resolve('app_data', 'rorinspektor.sqlite')
  console.log(`Oppretter første administrator i: ${resolve(dbPath)}`)
  const rl = createInterface({ input: stdin, output: stdout })
  const email = await rl.question('E-post: ')
  const fullName = await rl.question('Navn: ')
  rl.close()
  const password = await readHidden('Passord (minst 12 tegn): ')
  const confirm = await readHidden('Gjenta passord: ')
  if (password !== confirm) throw new Error('Passordene er ikke like.')
  const admin = await createFirstAdmin({ dbPath, email, fullName, password })
  console.log(`Administrator opprettet: ${admin.email}`)
}

const isMain = process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)
if (isMain) {
  main().catch(error => {
    console.error(error.message)
    process.exit(1)
  })
}
