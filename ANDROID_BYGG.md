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

## AI-nøkler og Android

APK-en inneholder ingen AI-nøkler, og appen spør ikke etter dem. Alt i en APK kan
pakkes ut, så nøklene ligger bare på appserveren (se README.md). Legg aldri en
nøkkel i en variabel som starter med `VITE_`, for den bygges inn i APK-en.

Appen kaller appserveren på relative adresser (`/api/...`). En APK bygget med
`capacitor.config.json` slik den er nå, har ingen serveradresse og når derfor ikke
appserveren. Det gjelder innlogging og all annen bruk av API-et, ikke bare AI.
