# Utkast: register over tilkoblinger, retningsendringer, kummer og avvik

Fra: Claude, 2026-11-13. Status: **UTKAST**. Påvirker ikke aktiv taksonomi
(`fp-tk-re-v1`), ikke treningsdata, ikke fryseport.

Tolkning: «kommer» leses som **kummer** (kumobservasjoner, jf. `annotation_rules.md`,
klasse KM). Bekreft om det var ment noe annet.

## 1. Kategorier i registeret

| Kategori | Hva registreres | WRc-kode i `wrc_classes.py` | Status i dag |
|---|---|---|---|
| **TK** Tilkobling | Én fysisk sidegren/innløp. Boksen dekker bare tilkoblingspunktet | `LCA` stikkledning, `LCB` forskjøvet, `LCD` skadet | Har ID 0 i `fp-tk-re-v1`. Treningsklar: 3 |
| **RE** Retningsendring | Lokal overgang der hovedløpet skifter retning. Boksen dekker bare overgangen | `BDB` | Har ID 1 i `fp-tk-re-v1`. Treningsklar: 48 |
| **KM** Kum | Kum og det karakteristiske kumkantmønsteret. Separat fra tilkoblinger i samme bilde | Mangler i `CLASS_MAP` | Finnes i `annotation_rules.md` (ID 2), ikke i kodet klassekart |
| **ME** Materialendring | Overgang der hovedløpet går inn i et mørkt felt med tydelig materialskifte | `BCA` | Mangler i `project.json`. Neste ledige ID er ikke bekreftet |
| **HIN** Hinder | Fastsittende (`OBA`), avleiret (`OBB`) eller fremmedlegeme (`OBC`) | `OBA`, `OBB`, `OBC` | Finnes i kodet klassekart. Ingen strukturert register |
| **AVV** Avvik | Skader og avvik: sprekk, rørbrudd, skjøt, avleiring, innfiltrasjon osv. | Resten av `CLASS_MAP` | Finnes i kodet klassekart. Ingen samlet register for alle bilder |

Skille: TK og RE er interne klasser. Rapportert FP = TK ∪ RE (`CLAUDE.md`). KM, ME,
HIN og AVV er utenfor FP og blir ikke trent i denne runden.

## 2. Regler som gjelder for alle kategorier

- Uklart bilde → `EXCLUDE`. Aldri automatisk negativt.
- Umerket bilde er aldri negativt.
- Hver fysisk tilkobling er én TK. To uavhengige sidegrener er to TK.
- TK-boksen dekker bare innløpet. RE-boksen dekker bare den lokale overgangen.
- Kum og separate tilkoblinger i samme bilde registreres hver for seg.
- Tiltak (fresing, strømpeforing) er aldri kriterium for kategori.
- Hindringsboks dekker bare hindringen, ikke hele røret.

## 3. Felter per registrering

Ett rad per observasjon. Rå stier, adresser og fritekst skal ikke inn i delbare
filer. Bruk `source_ref`, ikke lokal sti.

| Felt | Forklaring |
|---|---|
| `register_id` | Løpenummer, f.eks. `REG-000001` |
| `inspection_group` | Inspeksjonsgruppe, f.eks. `AM0323` |
| `source_ref` | Pseudonym for bilde eller video (`SRC-N`), ikke lokal sti |
| `frame_time` | Tidspunkt i video, bare hvis verifisert. Ellers tom |
| `kategori` | TK / RE / KM / ME / HIN / AVV |
| `wrc_kode` | F.eks. `LCA`, `BDB`, `OBA`, `CRL` |
| `bbox_cx, bbox_cy, bbox_w, bbox_h` | Normaliserte YOLO-koordinater |
| `certainty` | `SIKKER` / `USIKKER` / `EXCLUDE` |
| `needs_temporal_context` | `true` / `false` |
| `reviewer_decision` | Tom til operatør fyller ut |
| `reviewer_note` | Kort, uten adresser |

Malen ligger i `REGISTER_TEMPLATE_20261113.csv`.

## 4. Hva finnes allerede (verifisert mot filene)

- TK/RE: 3 TK og 48 RE treningsklare. 180 USER_REVIEW-rader.
- KM, ME, HIN og AVV: **ingen strukturerte registreringer.** Treff på ordene
  «kum», «hinder» og «materialendring» i resultatfilene er nøkkelordsøk.
  De er ikke tellinger og skal ikke brukes som tall.

## 5. Avvik mellom kilder som må avklares

- **To ID-systemer for samme klasser.** `fp-tk-re-v1` gir `0=stikkledning, 1=retningsendring`.
  `pipe-findings-v2-draft` gir `2=rorbrudd, 3=skjot_forsk`. `annotation_rules.md`
  bruker `KM=2, TK=3, RB=4, RE=5, BMF=11`. Disse kan ikke brukes sammen før én
  kilde er valgt.
- **ME mangler i `project.json`.** ID 12 er foreslått, men ikke bekreftet.
- **KM mangler i `CLASS_MAP`.** Kum er definert i regler, ikke i kode.

## 6. Anbefalte neste steg

1. Casper bekrefter at «kommer» betyr kummer, og velger én ID-kilde.
2. Når ID-kilde er valgt: legg inn `register-v3-draft` i `server/dataset_taxonomies.json`
   som utkast. Ikke endre `fp-tk-re-v1`.
3. Visuell registrering av KM, ME, HIN og AVV gjøres av Casper eller reviewere.
   Claude kan forberede kandidatlister og kontaktark, men ikke fylle ut
   `reviewer_decision`.
4. Video-kobling (de 64 temporal-sakene og alle nye registreringer) er blokkert
   til OneDrive-mappen er tilgjengelig.
