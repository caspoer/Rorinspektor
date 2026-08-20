# Modellartefaktkontrakt v1

Dato: 20.08.2026  
Eier av registrering: Codex/appserveren

## Formål

En baseline eller kandidat kan bare registreres mot en frosset datasettversjon når hele reproduksjonspakken foreligger. En databasepost uten den faktiske modellen og evalueringsrapportene regnes ikke som en registrert modell.

## Viktig skille mellom seed-verdiene

- `splitSeed` styrer den deterministiske fordelingen av hele inspeksjonsgrupper til train, val og test.
- `trainingSeed` styrer initialisering og deterministiske valg under modelltreningen.
- Verdiene kan være forskjellige. Den historiske reproduksjonspakken bruker for eksempel treningsseed `42` og split-seed `20260819`.
- Begge verdiene fryses i datasettversjonen, inngår i datasettfingeravtrykket og kontrolleres av Python-treningsserveren.

## Obligatoriske modellartefakter

Registreringskallet krever tre opplastede, ikke-tomme filer:

1. `best.pt`, lagret med filtypekategorien `model`;
2. maskinlesbar subtype-rapport, lagret som `other`;
3. visuell TK-missrapport med overlegg eller en arkivfil som inneholder rapporten og overleggene, lagret som `other`.

Appserveren kontrollerer faktisk filstørrelse og beregner SHA-256 på nytt fra filen på disk før registrering. Lagret metadata alene er ikke tilstrekkelig.

## Obligatorisk metadata

- datasett-ID, semantisk datasettversjon og frosset SHA-256-fingeravtrykk;
- `fp-tk-re-v1` og eksakt klassekart `0=stikkledning`, `1=retningsendring`;
- frosset split-manifest med alle inspeksjonsgrupper;
- split-seed og treningsseed;
- beste epoke;
- frossen offisiell terskel valgt kun på validering;
- lav diagnostisk terskel merket uttrykkelig som diagnostisk, ikke offisiell;
- subtype-resultater for både TK og RE som heltall (`matches` og `groundTruth`);
- antall evaluerte inspeksjonsgrupper;
- GPU-, CUDA-, PyTorch- og Ultralytics-versjoner;
- SHA-256 og filstørrelse for alle tre artefakter.

Serveren bygger et kanonisk `artifactManifest` fra de kontrollerte verdiene. Klienten kan ikke levere et eget manifest som erstatter serverens versjon.

## Historisk baselinekrav

Kontrakttesten bevarer det tidligere etterspurte baseline-eksemplet med:

- `best.pt` fra epoke 38;
- frossen terskel `0.15784055`;
- TK-resultat `0/6` på fire grupper;
- full miljøbeskrivelse;
- subtype-rapport og visuell TK-missrapport.

Dette er et historisk baselineeksempel, ikke en regel om at fremtidige kandidater må ha samme epoke eller resultat. Fremtidige modeller må lagre sine faktiske mål uten å overskrive eller omskrive baseline.

Den faktiske historiske pakken er en **énklassemodell** med utklassen `FP_Fornyingspunkt`; TK og RE er bevart som evalueringssubtyper, men er ikke separate modellutklasser i denne baseline-modellen. Den skal derfor ikke feilregistreres under toklasse-taksonomien `fp-tk-re-v1`. Den nyere interne TK/RE-varianten er en separat modell og har andre faktiske epoke- og testtall.

Integriteten til den historiske pakken er dokumentert i `BASELINE_INTEGRITY_VERIFICATION_20260820.md`. En senere databaseimport av denne eldre modellen må bruke en eksplisitt legacy-/aggregert FP-profil og må ikke omskrive manifestet for å ligne en toklassemodell.

## Avvisningsregler

Registreringen avvises dersom blant annet:

- datasettet ikke er frosset;
- taksonomi eller klassekart avviker;
- treningsseed avviker fra datasettversjonen;
- `best.pt` mangler, er tom, har feil navn eller har endrede bytes;
- terskelen ikke er valgt på validering og eksplisitt frosset;
- lavterskelkjøringen ikke er merket diagnostisk;
- subtype-resultatene er ugyldige eller mangler TK/RE;
- et miljøfelt mangler;
- en av rapportfilene mangler eller er endret på disk.

Ingen av disse kontrollene starter en trening.
