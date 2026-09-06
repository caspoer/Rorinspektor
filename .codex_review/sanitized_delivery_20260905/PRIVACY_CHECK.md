# Personvernkontroll — resultat

Fra: Claude, 2026-09-06. Oppgave 4 i korreksjonsrunden. Ingen sensitive
strenger gjengis her — kun kategorier og antall.

## Resultat: **IKKE BESTÅTT for fritekstfelt. Filbaner er korrigert.**

## Hva som ble funnet og rettet

`training/sanitize_for_delivery.py` hadde en regex-feil: stimønsteret
ekskluderte komma fra filnavnet, og de mest sensitive filnavnene i hele
prosjektet (Zapit-kildenes adressebaserte navn) inneholder nettopp et komma.
Konsekvens: adressebaserte kildestier ble IKKE pseudonymisert i første
forsøk. Rettet ved å la mønsteret stoppe kun på faktiske feltskilletegn
(anførselstegn/linjeskift), ikke komma.

Etter retting: 0 usanerte absolutte stier i `manifest.json` og
`freeze_gate_result.json` (kontrollert på alle rader, ikke stikkprøve).

## Gjenstående, IKKE rettet: adresser sitert i fritekst

Enkelte reviewer-agenter har sitert adresse-/romtekst som var brent inn i
videobildet (skjermtekst) direkte inn i sine egne `reason`-felt (fritekst
begrunnelse), som del av selve resonnementet ("boksen ligger over teksten
X"). Dette er prosa, ikke et strukturert stifelt, og kan ikke fanges av
samme mønster som filbaner.

Et beste-innsats-mønster for norske gate-/veinavn ble lagt til
(`gate/gata/vei/veien` + nummer), men ved manuell kontroll av treffene ble
**to** ytterligere reelle adresser funnet som IKKE fanges av dette mønsteret
fordi de bruker andre norske gatetype-suffikser enn de fem som ble dekket.
Norsk har svært mange slike suffikser (vei, gate, stien, allé, plass,
bakken, svingen, terrasse, ring, jordet, hagen, m.fl.) — et regex-basert
fullstendig dekke er ikke realistisk å garantere.

**Konklusjon: `reason`/`post_check_reason`-feltene i CSV-køene og i
`manifest.json`s boks-detaljer må IKKE distribueres utad uten enten (a) en
menneskelig gjennomlesning og redigering av nettopp disse feltene, eller
(b) at feltet fjernes helt fra leveransen.**

## Omfang av funnet (antall, ikke innhold)

| Fil | Rader/poster totalt | Med usanert filsti (før retting) | Med adresse i fritekst-begrunnelse |
|---|---:|---:|---:|
| `manifest.json` | 1005 | 2 (rettet) | ikke relevant (ingen fritekst der) |
| `tk_re_postcheck_user_review_20260905.csv` | 180 | 7 (rettet) | minst 2 kjent gjenstående (kan være flere ikke funnet) |
| `tk_re_postcheck_candidate_negative_20260905.csv` | 117 | 0 | ikke relevant |
| `freeze_gate_result.json` | — | 0 | ikke relevant |

## Kontroller utført

- 5 eksplisitte søk kjørt på nytt etter retting: stasjonsbokstav+kolon+
  backslash, gate/gata/veien+tall, "adresse", source_path/image_path,
  Zapit `#AM`-mønster. Alle treff vurdert manuelt (ikke bare tellet).
- `path_pseudonym_map_20260905.local`/`_20260906.local`: bekreftet
  gitignoret (`git check-ignore` matcher), IKKE kopiert inn i
  `sanitized_delivery_20260905/` (filnavnet finnes ikke der), og
  stikkprøve av 20 reelle originalstier fra mappingen bekrefter at ingen av
  dem finnes ordrett i noen leveransefil.
- `TK_RE_FASIT_VERDIKT_20260905_v2.md` og
  `YOLO_NORMALER_GODKJENT_PROVENANCE_20260905.md` (originalene, ikke saneret
  kopi) inneholder kun generiske prosjekt-rotmappenavn
  (`D:\Ny mappe`, `D:\YOLO_reannotation_broad_boxes_v1`,
  `D:\YOLO_normaler_godkjent`) — ingen kundespesifikk sti eller adresse.
  Disse to er trygge å committere som de er.

## Anbefaling for denne commit-runden

Ikke committ noe fra `sanitized_delivery_20260905/` (verken rå eller
"renset" — saneringen er ikke bevist fullstendig for fritekstfelt). De to
prosa-dokumentene over kan committes uendret siden de aldri inneholdt
kildestier eller sitert skjermtekst i utgangspunktet.
