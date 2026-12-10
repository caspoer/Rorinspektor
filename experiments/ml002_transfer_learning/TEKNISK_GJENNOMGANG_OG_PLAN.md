# ML-002 – teknisk gjennomgang og plan

## Verifisert utgangspunkt

Den best dokumenterte, komplette lokale kandidaten er
`server/training_runs/20261129T233714Z_08171511-250c-4a5d-80db-ac167ee1edf0_singleworker`.
Den inneholder 134 JPEG-er med tilhørende YOLO-labeler og en fast, pseudonymisert
gruppebasert split: 90 train-bilder/38 grupper, 20 val-bilder/7 grupper og 24
test-bilder/9 grupper (54 grupper totalt). Snapshoten inneholder bare
`stikkledning` og `retningsendring`.

Kjente begrensninger som må stå i resultatet:

- Det finnes ingen positiv TK+RE-samforekomst på image-nivå. Dette er teknisk
  multilabel-format, men ikke en sterk test av samforekomst.
- RE har bare to positive testbilder. Holdout-metrikker vil ha svært stor
  usikkerhet og kan ikke brukes som produksjonsbevis.
- Splitmanifestet beviser at det registrerte `group`-feltet ikke krysser
  train/val/test, men det finnes ingen lokal gruppe→fysisk-rør-/inspeksjons-
  proveniens som beviser den semantikken.
- Alle 134 aktuelle JPEG-filer avviker fra SHA-256-feltet i `split_manifest.csv`.
  En lokal kontroll fant alle 134 tilsvarende filer i
  `.codex_review/freeze_candidate_20261127_184049/candidate/images/{split}`;
  samtlige av disse filenes SHA-256 matcher manifestet. Ingen er byte-identiske
  med JPEG-ene i 20261129-snapshoten. En skrivefri rekonstruksjon med Pillow
  12.2.0 (`convert('RGB')` og JPEG `quality=95`) produserte byte-identiske
  filer for alle 134 bildene i minnet. Alle bildepar har samme dimensjoner;
  alle 90 bokser beholdt klasse-ID, og største koordinatforskjell var
  0,00000049265, forenlig med avrunding til seks desimaler. Bevarte Python-
  bytekodefragmenter nevner lagring som JPEG med kvalitet 95. Dette forklarer
  avviket reproduserbart, men identifiserer ikke sikkert den historiske
  kjøringen. Porten for full trening består inntil proveniensen er attestert;
  fysisk gruppeidentitet og etikettenes faglige korrekthet er fortsatt åpne.
- Lokalt OCR-verktøy var ikke tilgjengelig ved revisjonen. Visuelle stikkprøver
  viser dato/avstand/tid i topperlegg, men kan ikke utelukke klasse- eller
  gruppeinformasjon for hele datasettet. Derfor maskeres toppsonene og en
  menneskelig overlay-attestasjon kreves før full trening.
- Det verifiserte Python-miljøet var CPU-only ved revisjonen; lokale ImageNet
  ResNet-50- og DINOv2 ViT-S/14-vekter ble ikke påvist. Ingen vekter eller
  inspeksjonsmateriale ble lastet opp eller lastet ned.

## Plan og isolering

1. Kjøre `audit` read-only mot den frosne snapshoten. Den avleder multi-hot
   image-labels fra YOLO-bokser og skriver kun under denne ML-002-mappen.
2. Bruke den samme immutable manifesten og toppmaskeringen for ResNet-50 og
   fryst DINOv2. Begge får separate binære hoder og BCE-with-logits.
3. Lage DINO-cache per splitt, med kilde-, modell-, lokal vekt-, lokal
   kode-, taksonomi- og preprocessing-fingeravtrykk. Dette er fryst inferens,
   aldri prosjektspesifikk selvveiledet fortrening.
4. Ved godkjent full kjøring: trene kun på train, velge terskler kun på val,
   fryse tersklene og evaluere test én gang med Macro F1, precision, recall,
   PR-AUC, binære forvekslingsmatriser, GPU-minne, treningstid og
   inferenshastighet.
5. Utsette SwAV til både ResNet-50 og DINOv2 er fullstendig evaluert på et
   dokumentert og tilstrekkelig datasett.

## Dry-run i stedet for trening

Bare audit og en syntetisk hode-smoke-test skal kjøres nå. Smoke-testen bruker
ett optimaliseringssteg på tilfeldige features for å kontrollere at separate
hoder, BCE og logging fungerer. Den bruker ikke kildebilder til trening og
beviser ikke tilgjengelighet eller kvalitet på pretrained ResNet/DINO.

Full trening er default-blokkert til tre manuelle attestasjoner (overlegg,
fysisk gruppe og hash-semantikk) samt statistiske minimumskrav er oppfylt. Kun
statistikk kan overstyres eksplisitt med `--allow-insufficient-data`; integritet
og attestasjoner kan aldri overstyres med et enkelt flagg.
