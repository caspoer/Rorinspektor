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

## Tillegg: API-nøkkel på Android

Legg inn Anthropic API-nøkkelen i `android/app/src/main/res/values/strings.xml`:

```xml
<string name="anthropic_api_key">sk-ant-xxxxxxx</string>
```

Eller bruk `.env`-filen (fungerer via Vite under bygg):
```
VITE_ANTHROPIC_API_KEY=sk-ant-xxxxxxx
```

Nøkkelen bakes inn i appen ved bygg. For produksjon bør kallet gå via en enkel backend.
