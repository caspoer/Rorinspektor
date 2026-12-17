# ML-007 – isolert LODO og OOD

Dette er eksperimentkode for separate TK- og RE-funn på hendelsesnivå, med
klassekart `fp-tk-re-v1` (`0 = TK`, `1 = RE`). Ingen produksjonskode, modeller,
bilder, labels eller tidligere splitter endres. Resultatene er ikke en
YOLO-detektorevaluering eller grunnlag for automatisk produksjonstilpasning.

## Kjør syntetisk dry-run

Krever lokal Python og NumPy. Ingen pakker eller vekter installeres automatisk.
Fra denne mappen:

```powershell
python -B -m unittest discover -s tests -v
python -B -m ml007.dry_run
python -B -m ml007.curves_dry_run
```

Dry-runen bruker bare oppdiktede hendelser, embeddings og sannsynligheter i
minnet. Den beregner folder, OOD- og klassifikasjonsmål og budsjettutvalg; den
leser ingen inspeksjonsfiler, lagrer ingen resultater, laster ingen modeller og
utfører ingen parameteroppdateringer. Tallene er funksjonstester, ikke resultater
for Rørinspektør. `-B` hindrer Python-bytecodefiler under kjøring.

`curves_dry_run` gjennomfører i tillegg baseline og alle fem budsjettstørrelser
for to seeds med en syntetisk prediksjonstestdobbel. Ingen hodeparametre
oppdateres. De 20 bootstrap-replikatene der demonstrerer bare at flyten virker;
de er ikke et anbefalt antall for en reell usikkerhetsanalyse.

## Komponenter og datakontrakt

- `preflight.validate_manifest` validerer eksplisitte påstander om bildehash,
  fysisk rør, dokumentert domene, labelstatus og manuell gjennomgang av tekst og
  duplikater. Det er en kontraktkontroll: den hasher ikke bilder, gjør ikke OCR
  eller pHash og kan ikke bevise at attestasjonene er korrekte. Eksisterende
  ML-002-manifest mangler flere slike felt og kan ikke brukes direkte.
- `splits.lodo_split` holder alle bilder fra en hendelse og et fysisk rør i én
  rolle; den avviser rør som krysser kilde og holdout. Bruk verifiserte ID-er
  og kontroller eksakte og tilnærmede duplikater før splitting. Nyere korrelerte
  bilder uten slik kontroll gir ingen uavhengig test. `lodo_folds` lager én
  fold per domeneverdi og stopper hvis en fold er ugyldig.
- `adaptation.select_nested_events` lager deterministiske nestede utvalg av
  unike, godkjente hendelser fra adapt-rollen. Budsjetter som ikke kan oppfylles
  er `None`; funksjonen utfører ingen tilpasning eller hodetrening.
- `learning_curves.evaluate_learning_curves` kjører nulltilpasning og valgte
  budsjetter per seed på identiske ID- og OOD-holdouter, med faste terskler.
  En leverandør får bare de utvalgte adapt-radene. Den etterfølgende
  prediktoren mottar bare hendelses-ID-er og embeddings for holdout, ikke
  etiketter. Ekstern kode eller closures kan likevel ha annen tilgang; caller
  må dokumentere opprinnelse, uavhengighet og frosne modellvalg. Manglende
  budsjett markeres eksplisitt, og seed-standardavvik er ikke et KI. Med den
  innebygde lineære fabrikken kontrolleres baseline mot kildehodenes egne
  prediksjoner før tilpasning; ved en ekstern fabrikk uten slik kontroll blir
  baseline-identiteten merket `not_verified_external_provider`.
- `linear_heads` inneholder en mulig tilpasningsfabrikk for kopier av uavhengige
  TK/RE-hoder på fryste features. Fabrikken krever eksplisitt treningstillatelse,
  kilde-/preprocessingfingeravtrykk, kvalitetsvurderte hendelser og påstått
  readiness. **Attestasjonsobjektet beviser ikke at frysegatene faktisk er
  bestått.** Kalleren må verifisere dem og kildehodenes proveniens først.
  Optimaliseringsløkken har ikke blitt kjørt eller verifisert; syntetiske tester
  dekker sperrer og ren prediksjon, ikke en parameteroppdatering.
- `uncertainty.paired_pipe_bootstrap` trekker rør separat i ID og OOD, med
  parvise trekk for baseline og tilpasning. Intervallene er betinget på frosne
  prediksjoner og terskler og omfatter ikke usikkerhet fra trening/utvalg.
  Udefinerte replikater telles og rapporteres; to rør er et teknisk minimum,
  ikke nok til å hevde robuste konklusjoner.
- `ood` tilbyr cosinus til treningsprototype, euklidisk KNN, regularisert
  Mahalanobis, middel binær entropi og middel absolutt modelluenighet. Høyere
  skår betyr mer OOD. `ood_metrics` behandler OOD som positiv: FPR95 beregnes
  med høyeste observerte OOD-terskel som gir minst 95 % recall, inkludert ties,
  uten interpolering. Dette er en **deskriptiv testmetrik**, ikke en frosset
  terskel til bruk i felt.
- `evaluate.evaluate_fold` tar ferdige features og sannsynligheter for begge
  backbones samt forhåndsvalgte klasseterskler. Treningsrollen alene definerer
  referansefordelingen; validation er ID-sammenligning, test er OOD, og adapt
  kontrolleres for lekkasje men brukes ikke. Det kreves én rad per hendelse;
  bilder fra samme hendelse må aggregeres etter en forhåndsbestemt regel. Caller
  må kunne dokumentere at prediksjonene ble produsert uten testlekkasje.
  `validation` er her et **urørt ID-holdout**: det kan ikke også brukes til
  valg av modell, hyperparametere, kalibrering eller terskler. Et valsett som ble
  brukt til terskelvalg i ML-002, kan ikke samtidig brukes som uavhengig ID-mål.
  Dette er en forutsetning for kalleren som funksjonen ikke kan bevise selv.
- `backbones` har eksplisitt lokal lasting og fryst inferens for DINOv2 ViT-S/14
  og ResNet-50, med forhåndskjente SHA-256-verdier. DINO-koden er kjørbar lokal
  kode: `source=local` gir ingen nettverkssperre, og lokal kode må være betrodd.
  Reell bildepreprosessering, vekter og inferens er ikke verifisert i ML-007.
- `resources.ResourceMonitor` måler separat tid og PyTorchs prosesslokale peak
  allokert GPU-minne ved eksplisitt CUDA-bruk. Dette er ikke samlet GPU-minne.

`evaluate_fold` rapporterer klassevis recall, gjennomsnittlig presisjon (PR-AUC),
Macro F1, Brier/ECE og worst-group F1. Makro angir hvilke klasser som inngår;
manglende positive gir `None`, ikke null. Worst-group krever både positive og
negative for hver klasse i en gruppe; utilstrekkelige grupper vises separat.
Generaliseringsgap er validation-ID minus test-OOD, og bare definert når begge
klasser har positiv støtte på begge sider. Frivillig paret bootstrap kan gi
betingede intervaller for dette og Macro F1.

## Før reell evaluering

1. Fastslå alle fysiske rør, uavhengige hendelser, domeneverdier og bekreftede
   negativer; registrer også avviste/uklare bilder utenfor evalueringen.
2. Kontroller faktiske filhasher, eksakte og nærduplikater på tvers av kilder,
   tekstoverlegg og maske/boks-overlapp. Gjennomgå kandidater manuelt og følg
   datasettets frysegater. Påstander i `preflight` erstatter ikke dette.
3. Verifiser lokale, betrodde vekter og kodehasher samt preprocessing; bruk
   ingen OOD- eller testdata til valg av modell, terskler eller hyperparametere.
4. Verifiser optimaliseringsløkken separat med egnet syntetisk test før eventuell
   godkjent trening. Gjennomfør deretter uavhengig evaluering per domene og
   seed; udefinerte eller utilstrekkelige folder skal rapporteres.
5. Planlegg antall bootstrap-replikater og mål ressurser før konklusjoner.
   Denne eksperimentmappen åpner ingen produksjonsvei.
