# Bygg Android APK – Rørinspektør

## Forutsetninger (installer én gang)

1. **Android Studio** – last ned fra https://developer.android.com/studio
2. **Java JDK 17+** – installeres automatisk med Android Studio
3. **Node.js 20+** – https://nodejs.org

## Første gang: legg til Android-plattform

```bash
npm install
npx cap add android
```

Dette oppretter `android/`-mappen med et komplett Android-prosjekt.

## Bygg og installer APK

### Alternativ A – via kommandolinje

```bash
npm run android:sync        # Bygg web → kopier til android/
cd android
./gradlew assembleDebug     # Bygg debug-APK
```

APK-filen finnes i:
```
android/app/build/outputs/apk/debug/app-debug.apk
```

### Alternativ B – via Android Studio

```bash
npm run android:open        # Åpner Android Studio automatisk
```

I Android Studio: **Build → Build Bundle(s) / APK(s) → Build APK(s)**

For release (signert APK):
**Build → Generate Signed Bundle / APK**

## Oppdater etter kodeendringer

```bash
npm run android:sync        # Bygger web + synkroniserer til Android
```

Deretter bygg APK på nytt i Android Studio eller med Gradle.

## API-nøkkel på Android

**Ikke bygg inn en delt API-nøkkel i APK-en for produksjon.** En nøkkel satt via
`.env` (`VITE_ANTHROPIC_API_KEY`) bakes inn i JS-bundlen ved `npm run build` og
kan hentes ut av hvem som helst som pakker ut/dekompilerer APK-en — de bruker
da din Anthropic-konto og faktureres deg.

Den tiltenkte løsningen er **bring-your-own-key**: hver bruker legger inn sin
egen Anthropic-/Gemini-nøkkel under **Innstillinger** i appen. Nøkkelen lagres
kun lokalt på enheten (`localStorage`) og sendes direkte fra enheten til
Anthropic/Google — den går aldri via en delt server.

`.env`/`VITE_ANTHROPIC_API_KEY` bør kun brukes som en midlertidig snarvei
under lokal utvikling (`npm run dev`), aldri i en APK som distribueres videre.
