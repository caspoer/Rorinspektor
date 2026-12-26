# Forslag til Codex: kvalitetskrav i modellporten

Bakgrunn: `MODELLKVALITET_PILOTPORT_20261225.md` (issue #39). Filene under er låst for Claude og er ikke endret.

## Problem

1. Aktiveringen i `app_server/server.mjs` avviser en klasse bare når `matches < 1`. Modellen fra 27.11.2026
   (SHA-256 `37C7B42D…`) har TK 2/11 og RE 1/2 og oppfyller dermed tallkravet. De andre kontrollene
   (registrering, artefakter og operatørens godkjenninger) gjelder fortsatt.
2. `build_test_evidence` i `server/candidate_evaluation.py` regner ut falske positive per klasse, men lagrer bare
   `matches` og `groundTruth`. Operatøren kan derfor ikke se presisjonen før godkjenning.

## Forslag

1. Lagre `falsePositives` per klasse i `subtype_report.json`, med ny `schemaVersion`. Eldre rapporter vises
   som «presisjon ukjent» og kan ikke aktiveres.
2. Legg minstekrav per klasse i taksonomien: antall fasitbokser, antall inspeksjonsgrupper, recall og
   presisjon. Aktivering avvises når kravene mangler eller ikke er oppfylt.
3. Casper fastsatte 26.12.2026 **recall ≥ 0,90 og presisjon ≥ 0,80, for TK og RE hver for seg**. Verdiene legges
   i taksonomien, ikke som standardverdier i koden. Minste antall fasitbokser og grupper er ikke fastsatt.

## Akseptansekrav

- En kandidat med TK 2/11 og RE 1/2 avvises, også når alle fire operatørgodkjenningene er gitt.
- En kandidat som oppfyller kravet samlet for FP, men ikke for både TK og RE, avvises.
- En taksonomi uten fastsatte krav gir avvisning, ikke aktivering.
- En rapport uten falske positive gir avvisning med en forståelig melding.
- `npm run test:model-registry`, `npm run test:app-server` og `npm run test:candidate-evaluation` består.

## Skal ikke gjøres

Ingen trening, aktivering eller ny evaluering av eksisterende modeller som del av denne endringen.

## Også

`AGENTS.md`, modul 6, oppgir TK 0/6 for v3-modellen. Kildefilene sier 0/3; 0/6 gjelder énklassemodellen
`yolo26n_fp_640_e80_20260819`. Rett linjen når Casper har bekreftet det.
