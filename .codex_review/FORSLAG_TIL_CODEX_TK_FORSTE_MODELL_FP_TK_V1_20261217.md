# Forslag til Codex: første modell er bare TK (`fp-tk-v1`)

Dato: 17.12.2026. Skrevet av Claude etter Caspers beslutning samme dag. Casper har godkjent
anbefalingene 1–7 nedenfor («Ja til alle anbefalingene, skriv Codex-forslaget»).
Linjenumrene gjelder `claude/kind-allen-mhgaw9` på commit `790b0fc`.

Alle endringene her berører filer som er låst for Claude. Derfor er dette et forslag. Diffene i
avsnitt 3 er prøvd i en midlertidig worktree utenfor repoet, og ingenting av det er committet.

## 1. Caspers beslutning (17.12.2026)

- **A. Taksonomi.** `fp-tk-re-v1` endres ikke. Ny versjon `fp-tk-v1` (utkast) med TK som eneste
  treningsklasse. Alle RE-annotasjoner beholdes urørt og sporbare. RE er ikke treningsklasse i
  `fp-tk-v1`.
- **B. Negative for TK.** Bilder med `negative_scope: fp-tk-re-v1` gjelder også som TK-negative.
  Bilder som bare har RE, brukes som TK-negative (vanskelige negative) bare hvis det er registrert
  at de er vurdert for TK. Ellers merkes de `uavklart_for_TK`. De som tas med, merkes
  `negative_scope: fp-tk-v1`.
- **C. Splitt og krav.** Minst 30 TK-forekomster i test, og ingen rør delt mellom splittene.
  RE-tallene rapporteres i tillegg (forekomster og antall ulike rør).
- **D.** Ingen trening før Casper har godkjent splitt, krav og `fp-tk-v1`.

Godkjente anbefalinger:

| # | Beslutning |
|---|---|
| 1 | Codex legger inn `fp-tk-v1` sammen med endret validering, i én endring. |
| 2 | `fp-tk-v1` har aggregatet `TK`, ikke `FP`. En TK-modell skal aldri vises som FP. |
| 3 | `trainingSupported: false` til Casper godkjenner trening (D). |
| 4 | Frysekravene som i `fp-tk-re-v1`. Minst 30 TK i test er et eget krav i fryseport og sammenligning. |
| 5 | Splitt per **adressegruppe** (pseudonymisert, aldri i git). Alle rør på én adresse havner i samme split. |
| 6 | Minst 10 ulike adressegrupper med TK i test. |
| 7 | `negative_scope` og `vurdert_for` registreres per bilde. Mangler feltet, er bildet uavklart. |

## 2. Verifiserte fakta

| Fakta | Kilde |
|---|---|
| Valideringen krever FP = TK ∪ RE i alle taksonomier, også der RE ikke er en klasse. | `server/dataset_preparation.py:81-82`, `app_server/server.mjs:457-460`, `server/inference_contract.py:64-66` |
| Oversikten over taksonomier validerer **alle** taksonomier. Med `fp-tk-v1` lagt inn alene gir `/api/dataset-taxonomies` 500, og `node --test app_server/server.test.mjs` feiler («expected 200, actual 500»). | `server.mjs:1729`, kjørt i midlertidig worktree |
| En negativ er `observation_type: "normal"` med `negative_confirmed: true`. Det finnes ingen opplysning om hvilken taksonomi den gjelder. Feltet `negative_scope` finnes ikke i noen gren. | `server/dataset_preparation.py:196-203`, `git grep` |
| Ved frysing i appen er en negativ `dataset_items.is_negative`. En annotasjon med en klasse utenfor taksonomien gir 409. | `app_server/schema.sql:163`, `server.mjs:639` |
| Serveren gir `operationalClass` lik `FP` bare for klasser i FP-aggregatet, ellers klassenavnet. | `server/main.py:401-404` |
| Appen (`src`) bruker verken `operationalClass` eller FP i dag. Stikkledning vises som LCA. | `git grep` i `src`, `src/constants/observations.js:40` |
| Vurderingskøen er låst til `fp-tk-re-v1`. | `server.mjs:18`, `src/pages/ReviewQueue.jsx:8` |
| Ingen bilder med bare RE er registrert som vurdert for TK. Feltene `full_image_reviewed_for_TK_and_RE_documented` (117 kandidatnegative) og `full_image_reviewed_documented` er `False` overalt. | `.codex_review/sanitized_delivery_20261113/…candidate_negative…csv`, `training/build_reviewed_candidate_v2.py:351` |

### Datastatus (siste registrerte tall i repoet)

Kilde: fryseporten 05.09, kontrollert 13.11 (`STATUS_CLAUDE_20261113.md`), og ML-009.2-kjøringen 17.12.
Appens database og Caspers PC er ikke kontrollert herfra.

| | TK | RE |
|---|---:|---:|
| Treningsklare forekomster | 3 | 48 |
| – fordelt på train / val / test | 3 / 0 / 0 | 36 / 10 / 2 |
| Ulike inspeksjonsgrupper | ≤ 3 | 34–37 |
| Venter i `USER_REVIEW` | 63 | 117 |
| Venter fra ML-009.2 (PENDING + manuell OCR) | 8 + 5 | 4 + 1 |

- Hvert av de 51 treningsklare bildene har ett funn, så ingen bilder har både TK og RE. Alle 48
  RE-bildene er dermed bilder med bare RE, og de blir `uavklart_for_TK`.
- Bekreftede negative: 0. TK-negative som kan merkes `negative_scope: fp-tk-v1` nå: **0**.
- Minst 30 TK i test krever omtrent 200 TK totalt, hvis TK-ene fordeler seg som gruppene (cirka 15 %
  i test). Selv om alt som venter blir godkjent, er det høyst 79 TK.
- «Rør» finnes ikke som felt i dataene. Gruppen er inspeksjonskoden. Derfor er beslutning 5 å
  gruppere på adresse.

## 3. Forslag

Alt i 3.1 bør gå i én endring, slik at den delte kontrakten og de tre valideringene aldri er ute
av takt.

### 3.1 Taksonomi og validering

Ny regel, lik i alle tre valideringene:

- Har taksonomien både `stikkledning` og `retningsendring`, må `FP` finnes og være nøyaktig TK ∪ RE
  (som i dag).
- Mangler en av dem, skal `FP` **ikke** finnes. Et ufullstendig FP-aggregat avvises.

`server/dataset_taxonomies.json` (diffen Casper så og godkjente):

```diff
diff --git a/server/dataset_taxonomies.json b/server/dataset_taxonomies.json
index d5f8ca5..f33eef6 100644
--- a/server/dataset_taxonomies.json
+++ b/server/dataset_taxonomies.json
@@ -56,6 +56,29 @@
         "requireEveryClassInEverySplit": true,
         "requireNegativesInEverySplit": true
       }
+    },
+    "fp-tk-v1": {
+      "label": "TK alene – første modell (utkast)",
+      "status": "draft",
+      "trainingSupported": false,
+      "classMap": {
+        "0": "stikkledning"
+      },
+      "evaluationKeyByClass": {
+        "stikkledning": "TK"
+      },
+      "operationalAggregates": {
+        "TK": [
+          "stikkledning"
+        ]
+      },
+      "freezePolicy": {
+        "minBoxesPerClass": 20,
+        "maxClassRatio": 3,
+        "minConfirmedNegatives": 20,
+        "requireEveryClassInEverySplit": true,
+        "requireNegativesInEverySplit": true
+      }
     }
   }
 }
```

Validering i `app_server/server.mjs`, `server/dataset_preparation.py` og `server/inference_contract.py`:

```diff
diff --git a/app_server/server.mjs b/app_server/server.mjs
index f73254b..c932cda 100644
--- a/app_server/server.mjs
+++ b/app_server/server.mjs
@@ -454,9 +454,14 @@ function operationalAggregatesForTaxonomy(taxonomy) {
     }
     normalized[name] = members
   }
-  const fp = new Set(normalized.FP || [])
-  if (fp.size !== 2 || !fp.has('stikkledning') || !fp.has('retningsendring')) {
-    throw new HttpError(500, 'Taksonomien må definere FP som nøyaktig TK ∪ RE.')
+  // FP = TK ∪ RE når taksonomien har begge klassene; uten begge skal FP ikke finnes.
+  if (classNames.has('stikkledning') && classNames.has('retningsendring')) {
+    const fp = new Set(normalized.FP || [])
+    if (fp.size !== 2 || !fp.has('stikkledning') || !fp.has('retningsendring')) {
+      throw new HttpError(500, 'Taksonomien må definere FP som nøyaktig TK ∪ RE.')
+    }
+  } else if (normalized.FP) {
+    throw new HttpError(500, 'Taksonomien mangler TK eller RE og kan ikke definere FP.')
   }
   return normalized
 }
diff --git a/server/dataset_preparation.py b/server/dataset_preparation.py
index 0ed0ae2..dd29c30 100644
--- a/server/dataset_preparation.py
+++ b/server/dataset_preparation.py
@@ -78,8 +78,13 @@ def training_taxonomy(version: str) -> dict[str, Any]:
             or not set(members).issubset(class_names)
         ):
             raise DatasetPreparationError(f"taksonomiversjonen har ugyldige operasjonelle aggregater: {version}")
-    if set(aggregates.get("FP", [])) != {"stikkledning", "retningsendring"}:
-        raise DatasetPreparationError(f"taksonomiversjonen må definere FP som nøyaktig TK ∪ RE: {version}")
+    # FP = TK ∪ RE når taksonomien har begge klassene. En taksonomi uten begge
+    # (f.eks. fp-tk-v1) skal ikke ha FP, så en TK-modell aldri rapporteres som FP.
+    if {"stikkledning", "retningsendring"} <= class_names:
+        if set(aggregates.get("FP", [])) != {"stikkledning", "retningsendring"}:
+            raise DatasetPreparationError(f"taksonomiversjonen må definere FP som nøyaktig TK ∪ RE: {version}")
+    elif "FP" in aggregates:
+        raise DatasetPreparationError(f"taksonomiversjonen mangler TK eller RE og kan ikke definere FP: {version}")
     policy = taxonomy.get("freezePolicy")
     if not isinstance(policy, dict):
         raise DatasetPreparationError(f"taksonomiversjonen mangler frysepolicy: {version}")
diff --git a/server/inference_contract.py b/server/inference_contract.py
index aeba729..ada6e0a 100644
--- a/server/inference_contract.py
+++ b/server/inference_contract.py
@@ -62,8 +62,11 @@ def _normalize_aggregates(value, class_names: set[str]) -> dict[str, list[str]]:
         normalized[name] = members

     expected_fp = {"stikkledning", "retningsendring"}
-    if set(normalized.get("FP", [])) != expected_fp:
-        raise InferenceContractError("FP må være nøyaktig TK ∪ RE")
+    if expected_fp <= class_names:
+        if set(normalized.get("FP", [])) != expected_fp:
+            raise InferenceContractError("FP må være nøyaktig TK ∪ RE")
+    elif "FP" in normalized:
+        raise InferenceContractError("modellen mangler TK eller RE og kan ikke rapportere FP")
     return normalized


```

Forventet liste i `app_server/server.test.mjs`:

```diff
diff --git a/app_server/server.test.mjs b/app_server/server.test.mjs
index e70e32a..1bae10d 100644
--- a/app_server/server.test.mjs
+++ b/app_server/server.test.mjs
@@ -185,6 +185,16 @@ test('intern API bevarer autorisasjon, rapportgodkjenning og modellsporbarhet',
         requireEveryClassInEverySplit: true, requireNegativesInEverySplit: true,
       },
     },
+    {
+      version: 'fp-tk-v1', label: 'TK alene – første modell (utkast)', status: 'draft', trainingSupported: false,
+      classMap: { 0: 'stikkledning' },
+      evaluationKeyByClass: { stikkledning: 'TK' },
+      operationalAggregates: { TK: ['stikkledning'] },
+      freezePolicy: {
+        minBoxesPerClass: 20, maxClassRatio: 3, minConfirmedNegatives: 20,
+        requireEveryClassInEverySplit: true, requireNegativesInEverySplit: true,
+      },
+    },
   ])

   result = await readResponse(await api('/api/users', {
```

Kontrollert i midlertidig worktree av `790b0fc` med alle fire diffene lagt inn:

| Kontroll | Resultat |
|---|---|
| `node --test app_server/server.test.mjs` | 3/3 bestått (uten testdiffen: 1 feiler, bare fordi listen mangler `fp-tk-v1`) |
| `pytest server` | 29 bestått |
| `training_taxonomy("fp-tk-re-v1")` og `("pipe-findings-v2-draft")` | godtatt, som før |
| `fp-tk-re-v1` uten FP | avvist, som før |
| `fp-tk-v1` slik den står i fila | avvist: «ikke aktivert for trening» (D håndheves av koden) |
| `fp-tk-v1` med `trainingSupported: true` | godtatt |
| `fp-tk-v1` med `FP: [stikkledning]` | avvist: «mangler TK eller RE og kan ikke definere FP» |
| Inferenskontrakt med bare TK, uten FP | godtatt |
| Inferenskontrakt med bare TK og `FP: [stikkledning]` | avvist |

Nye tester som bør legges til:

- `server/test_dataset_preparation.py`: `fp-tk-v1` avvises så lenge `trainingSupported` er false.
  Med true godtas den, og med FP avvises den.
- `server/test_inference_contract.py` (eller tilsvarende): kontrakt med bare TK, med og uten FP.
- `app_server/server.test.mjs`: en taksonomi med bare TK og FP gir 500 med den nye meldingen.

### 3.2 En TK-modell skal aldri vises som FP

- `server/main.py:401-404` gir allerede `operationalClass: "stikkledning"` når FP ikke finnes i
  kontrakten. Det trengs ingen endring der.
- Appen bruker ikke FP i dag. Hvis rapporten senere oppsummerer fornyingspunkter, må den si fra
  når modellen er `fp-tk-v1`, for eksempel slik: «Modellen finner bare stikkledninger.
  Retningsendringer er ikke vurdert.»
- Registrering eller aktivering av en `fp-tk-v1`-modell skal kreve at kontrakten ikke har FP. Det
  følger av 3.1.

### 3.3 `negative_scope` og `vurdert_for` (beslutning 7)

Registreres per bilde, i vurderingskøen og i `dataset_items`:

| Felt | Type | Betydning |
|---|---|---|
| `negative_scope` | liste med taksonomiversjoner | Bildet er bekreftet uten funn for **alle** klassene i hver av disse versjonene. |
| `vurdert_for` | liste med evalueringsnøkler (`TK`, `RE`, …) | Hele bildet er vurdert for disse klassene, enten det har funn eller ikke. |

Regler:

1. En negativ for versjon X gjelder også for versjon Y når alle klassene i Y finnes i X. Altså
   gjelder `fp-tk-re-v1` også for `fp-tk-v1`, men ikke for `pipe-findings-v2-draft` (RB og FS er
   ikke vurdert). Når et bilde tas med på denne måten, skrives `fp-tk-v1` inn i `negative_scope`.
2. Et bilde med bare RE er TK-negativ i `fp-tk-v1` bare når `vurdert_for` inneholder `TK`. Da får
   det `negative_scope` med `fp-tk-v1`. RE-annotasjonen endres ikke.
3. Et bilde med bare RE uten `TK` i `vurdert_for` får status `uavklart_for_TK`. Det holdes utenfor
   `fp-tk-v1`, og antallet telles i manifestet.
4. Et bilde med både TK og RE går inn i `fp-tk-v1` med TK-boksene. RE-annotasjonen står urørt i
   kilden og i manifestet (sporbarhet), men er ikke en treningsetikett.
5. Mangler feltet, gjelder bildet ikke som negativ for noen versjon. Det gjelder aldri
   automatisk, i tråd med CLAUDE.md.
6. Vurderingskøen må få operatøren til å bekrefte hele bildet før `NEGATIVE` gir
   `negative_scope: [fp-tk-re-v1]` og `vurdert_for: [TK, RE]`. Med `REx1` må operatøren svare
   eksplisitt på om hele bildet er sjekket for TK.

**Avgjort av Casper 17.12.2026 (avsnitt 5, punkt 1):** eksisterende `negative_confirmed: true` og
`NEGATIVE` uten scope telles først. Ingen migrering.

### 3.4 Bygging og frysing av et `fp-tk-v1`-datasett

- Gjelder både `server/dataset_preparation.py` (`_build_records`) og `frozenDatasetManifest` i
  `server.mjs`. Regel 1–5 over avgjør hva som tas med.
- I dag hopper `_build_records` over RE-oppføringer som «unsupported». Et bilde med bare RE og
  scope `fp-tk-v1` må derfor kunne komme inn som negativ, mens bilder uten slik scope telles som
  `uavklart_for_TK`.
- Manifestet rapporterer i tillegg RE: forekomster og antall ulike adressegrupper per split, og
  antall `uavklart_for_TK`. Ingen RE-annotasjoner slettes.

### 3.5 Splitt per adressegruppe (beslutning 5)

- Splittgruppen for `fp-tk-v1` er en pseudonymisert adressegruppe, for eksempel
  `ADR-<16 heks>`. Den er en HMAC-SHA256 av normalisert adresse med en lokal nøkkel. Nøkkelen
  ligger bare på Caspers PC og aldri i git, i kode eller i logger.
- Normaliseringen må slå sammen duplikater som «… (1)» og ulike skrivemåter av æ/ø/å. Logikken i
  `training/prepare_dataset_v3.py` (adressegruppe) og `training/kildelekkasje.py` (union-find over
  video-SHA og inspeksjonskode) kan gjenbrukes. Grupper som deler video eller inspeksjon, slås
  sammen.
- Bilder uten kjent adresse slås først opp i den lokale koblingstabellen
  (`video_mapping.local.csv`, bare på Caspers PC) via videoens SHA-256 eller VideoID. Treff betyr
  at et originalnavn for samme video gir en adresse. Gir flere originalnavn ulike adresser, slås
  gruppene sammen. Det velges ikke én av dem (beslutning 2 i avsnitt 5).
- Bilder uten treff kan ikke plasseres trygt. De holdes utenfor `fp-tk-v1` og telles
  (`uten_adressegruppe`). De skal ikke falle tilbake til inspeksjonsgruppe. Antall bilder som fikk
  adresse via oppslaget, telles for seg (`adresse_fra_koblingstabell`).
- Adresser og nøkkel skal aldri stå i `split_manifest.csv`, manifestet eller feilmeldinger. Bare
  `ADR-…` skal stå der.

### 3.6 Testkravet (beslutning 4 og 6)

Minst 30 TK i test og minst 10 ulike adressegrupper med TK i test:

- Claude håndhever kravet nå i sine egne verktøy: `training/sammenlign_modeller.py`
  (`--min-positive 30 --min-inspeksjoner 10`, og støtte for en taksonomi med én klasse) og
  frysesimuleringen.
- Om kravet senere skal inn i `freezePolicy`, for eksempel som `minTestBoxesPerClass` og
  `minTestGroupsPerClass`, er en ny endring i diffen. Den krever et nytt ja fra Casper.

## 4. Rekkefølge og ansvar

1. **Codex:** 3.1 og testene i én PR. Ingen dataendring.
2. **Codex:** 3.3 med skjema, migrering (etter Caspers svar på avsnitt 5) og vurderingskø, deretter 3.4.
3. **Claude:** et lokalt skript for adressegruppe-nøkler (3.5), som kjøres på Caspers PC, og TK-støtte
   i sammenligningsverktøyet (3.6).
4. **Casper:** godkjenner splitt, krav og `fp-tk-v1` (D). Først da settes `trainingSupported: true`
   i en egen endring.

## 5. Beslutninger

1. **Eksisterende negative uten scope** (`negative_confirmed: true` og `NEGATIVE` i køen).
   **Avgjort av Casper 17.12.2026: tell først, ikke migrer.**
   - Codex teller dem og rapporterer antallet, fordelt på `negative_confirmed` i datasettet og
     `NEGATIVE` i vurderingskøen, uten å endre noen rad.
   - Inntil Casper har avgjort noe annet, gjelder de ikke som negative for noen taksonomi med
     scope (regel 5 i 3.3). De får ikke `negative_scope` automatisk.
   - Tellingen skal ikke skrive ut stier, gruppenavn eller adresser.

2. **Adresse til bilder fra kilder uten adresse** (Zapit-videoer med bare inspeksjonskode).
   **Avgjort av Casper 22.12.2026: slå opp først.** Adressen slås opp i den lokale
   koblingstabellen på Caspers PC. Bilder uten treff holdes utenfor (`uten_adressegruppe`).
   Oppslaget skjer lokalt, og verken adresser eller originalnavn skrives til delbare filer (3.5).

## 6. Ikke kontrollert

- Appens database (antall `NEGATIVE`, `negative_confirmed` og bilder vurdert for TK) og dataene
  på Caspers PC.
- At én inspeksjon alltid er ett rør.
- Om adresse finnes for alle kildene, og hvor mange originalnavn i `video_mapping.local.csv` som
  faktisk inneholder en adresse. `training/video_identity.py` på `claude/kind-allen-mhgaw9` sier at
  originalene i OneDrive har adresse i filnavnet. Det er ikke målt her.
- Ingen kjøring med ekte data, modell eller GPU. Ingen trening.
