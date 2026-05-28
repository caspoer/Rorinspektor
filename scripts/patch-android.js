// Patches Android project files after cap sync
// 1. Fixes proguard-android.txt → proguard-android-optimize.txt
// 2. Adds network_security_config.xml (allows HTTPS to all domains)
// 3. Patches AndroidManifest.xml to reference network security config

import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'fs'
import { resolve, dirname } from 'path'
import { fileURLToPath } from 'url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const androidDir = resolve(__dirname, '../android')

if (!existsSync(androidDir)) {
  console.log('android/ not found — skipping patch (run npx cap add android first)')
  process.exit(0)
}

// ── 1. Fix proguard ──────────────────────────────────────────────────────────
const gradlePath = resolve(androidDir, 'app/build.gradle')
if (existsSync(gradlePath)) {
  const original = readFileSync(gradlePath, 'utf8')
  const patched = original.replace(
    /getDefaultProguardFile\(['"]proguard-android\.txt['"]\)/g,
    "getDefaultProguardFile('proguard-android-optimize.txt')"
  )
  if (original !== patched) {
    writeFileSync(gradlePath, patched, 'utf8')
    console.log('✓ build.gradle: proguard-android.txt → proguard-android-optimize.txt')
  } else {
    console.log('✓ build.gradle already patched')
  }
}

// ── 2. Network security config ───────────────────────────────────────────────
const xmlDir = resolve(androidDir, 'app/src/main/res/xml')
if (!existsSync(xmlDir)) mkdirSync(xmlDir, { recursive: true })

const netSecPath = resolve(xmlDir, 'network_security_config.xml')
const netSecXml = `<?xml version="1.0" encoding="utf-8"?>
<network-security-config>
  <!-- Allow HTTPS to Anthropic API and all other HTTPS endpoints -->
  <base-config cleartextTrafficPermitted="false">
    <trust-anchors>
      <certificates src="system" />
      <certificates src="user" />
    </trust-anchors>
  </base-config>
  <domain-config cleartextTrafficPermitted="false">
    <domain includeSubdomains="true">api.anthropic.com</domain>
    <trust-anchors>
      <certificates src="system" />
    </trust-anchors>
  </domain-config>
</network-security-config>
`
writeFileSync(netSecPath, netSecXml, 'utf8')
console.log('✓ Created network_security_config.xml')

// ── 3. Patch AndroidManifest.xml ─────────────────────────────────────────────
const manifestPath = resolve(androidDir, 'app/src/main/AndroidManifest.xml')
if (existsSync(manifestPath)) {
  let manifest = readFileSync(manifestPath, 'utf8')

  // Add networkSecurityConfig and usesCleartextTraffic to <application> tag
  if (!manifest.includes('networkSecurityConfig')) {
    manifest = manifest.replace(
      /<application/,
      '<application\n        android:networkSecurityConfig="@xml/network_security_config"\n        android:usesCleartextTraffic="false"'
    )
    writeFileSync(manifestPath, manifest, 'utf8')
    console.log('✓ AndroidManifest.xml: added networkSecurityConfig')
  } else {
    console.log('✓ AndroidManifest.xml already patched')
  }
}

console.log('\n✅ Android patch complete')
