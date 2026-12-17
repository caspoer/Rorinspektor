# Personvernkontroll — leveranse 2026-11-13

Fra: Claude. Erstatter `sanitized_delivery_20260905/` som leveranse. Ingen
sensitive strenger gjengis her, kun kategorier og antall.

## Resultat: BESTÅTT for de tre filene i denne mappen

## Hva som er gjort

1. `training/sanitize_for_delivery.py` kjørt mot kildene. 1305 unike lokale
   stier er erstattet med pseudonymer (`SRC-N`). Mappingen ligger i
   `.codex_review/path_pseudonym_map_20261113.local` (gitignorert via `*.local`,
   ikke kopiert hit).
2. Fritekstfeltene er fjernet helt fra leveransen (alternativ b i den forrige
   personvernrapporten), fordi sanitizerens adressemønster ikke kan garantere
   fangst av alle norske gatetyper:
   - `post_check_reason` og `user_note` i user-review-CSV-en (180 rader)
   - `evidence` og `note` i candidate-negative-CSV-en (117 rader)
   - `post_check_reason` i `boxes` og `evidence` i manifestet (1005 poster)

## Kontroller etter rensing (telling, ikke innhold)

| Fil | Treff: lokal stasjonssti | Treff: adressemønster | Feltnavn for sti (pseudonymisert verdi) | Fritekstfelt igjen |
|---|---:|---:|---:|---:|
| `manifest.json` | 0 | 0 | 1005 | 0 |
| `tk_re_postcheck_user_review_20260905.csv` | 0 | 0 | 0 | 0 |
| `tk_re_postcheck_candidate_negative_20260905.csv` | 0 | 0 | 1 | 0 |

- Feltet `source_image_path` (manifest) og `image_path` (candidate-negative)
  inneholder kun `SRC-N`-verdier. Feltnavnet treffer søket, verdien gjør ikke det.
- Adressemønsteret er det samme som i sanitizeren, utvidet med vanlige
  norske gatetypesuffikser. Null treff er ikke bevis for at filene er rene,
  men fritekstfeltene som kunne inneholde adresser er fjernet.

## Gjenstående

- `sanitized_delivery_20260905/` skal ikke deles. Den inneholder fortsatt
  fritekst med adressebaserte begrunnelser. Se `DO_NOT_SHARE.md` i den mappen.
- Mappingfilen `.local` skal ikke committes eller flyttes.
