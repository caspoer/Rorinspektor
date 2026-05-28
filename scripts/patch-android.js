// Patches android/app/build.gradle after cap sync
// Fixes: getDefaultProguardFile('proguard-android.txt') is no longer supported
import { readFileSync, writeFileSync, existsSync } from 'fs'
import { resolve, dirname } from 'path'
import { fileURLToPath } from 'url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const gradlePath = resolve(__dirname, '../android/app/build.gradle')

if (!existsSync(gradlePath)) {
  console.log('android/app/build.gradle not found — skipping patch')
  process.exit(0)
}

const original = readFileSync(gradlePath, 'utf8')
const patched = original.replace(
  /getDefaultProguardFile\(['"]proguard-android\.txt['"]\)/g,
  "getDefaultProguardFile('proguard-android-optimize.txt')"
)

if (original === patched) {
  console.log('✓ build.gradle already patched')
} else {
  writeFileSync(gradlePath, patched, 'utf8')
  console.log('✓ Patched build.gradle: proguard-android.txt → proguard-android-optimize.txt')
}
