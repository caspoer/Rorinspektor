# rorrapport_video — video→rapport SFT-datasett (skjelett)

Dette er et **skjelett**, ikke et ferdig treningsklart datasett. `assistant`-feltet
i `rorrapport_video_sft.json` inneholder foreløpig kun placeholder-tekst
(`"TODO: fyll inn rapporttekst — ..."`) — ekte rapporttekst er ikke generert.

## Opprinnelse

- Kilde: `%USERPROFILE%\Downloads\Zapit_Videoer\` — 1375 rå rørinspeksjonsvideoer,
  organisert (2026-08-15) i 680 adresse-mapper og deduplisert (3 eksakte duplikater
  fjernet). Se `_manifest.json` / `_manifest.csv` i den mappen for full detalj per
  adresse (meglerkode, filnavn, evt. slettede duplikater).
- `dataset_manifest.csv` i denne mappen er en flatet kopi av samme manifest, til
  bruk i rørinspektør-prosjektet.

## Videoene er IKKE kopiert

`rorrapport_video_sft.json` sin `"videos"`-liste peker med **absolutt sti** rett inn
i `C:/Users/<bruker>/Downloads/Zapit_Videoer/<mappe>/<fil>.mp4`. Dette er bevisst —
datamengden er 145 GB og D:-disken har ikke plass. Ikke flytt eller slett filer i
`Zapit_Videoer` uten å oppdatere/regenerere denne JSON-en (skriptet som bygde den
ligger i sesjonens scratchpad; be om at det kjøres på nytt ved behov).

## Format

ShareGPT video-format, likt `data/mllm_video_demo.json` i
`ailere/LLaMA-Factory`:

```json
{
  "messages": [
    {"role": "user", "content": "<video>Skriv en rørinspeksjonsrapport for denne videoen iht. RIN T25:2012."},
    {"role": "assistant", "content": "TODO: fyll inn rapporttekst — se README.md i denne mappen"}
  ],
  "videos": ["C:/Users/<bruker>/Downloads/Zapit_Videoer/<meglerkode>_<adresse>_<hash>/<fil>.mp4"]
}
```

Adresser med flere beholdte klipp har flere `<video>`-tokens (ett per fil i
`videos`-listen, i samme rekkefølge) — antall tokens matcher alltid antall videoer
(verifisert ved bygging: 0 avvik av 680 rader).

680 rader totalt (én per unik meglerkode+adresse-kombinasjon).

## Neste steg (IKKE gjort her)

1. **Fyll ut ekte `assistant`-tekst.** To realistiske veier:
   - Manuelt: en operatør ser gjennom videoen (evt. via appens Analyze-flyt) og
     skriver/limer inn rapportteksten appen allerede vet hvordan man formaterer
     (se `src/lib/anthropic.js: generateReport()` for stilen: sammendrag,
     tilstandsvurdering, anbefalt tiltak).
   - AI-utkast: la en modell se på hver video og skrive et førsteutkast — MÅ
     kvalitetssjekkes av et menneske før det brukes som gullstandard, det er ikke
     ekte fasit.
2. **Registrer datasettet i LLaMA-Factory** ved å legge denne oppføringen til i
   `ailere/LLaMA-Factory/data/dataset_info.json` (gjøres IKKE automatisk her —
   gjøres normalt som del av `llamafactory-sft`-skillets datasteg):
   ```json
   "rorrapport_video": {
     "file_name": "D:/rorinspektor/data/rorrapport_video/rorrapport_video_sft.json",
     "formatting": "sharegpt",
     "columns": {
       "messages": "messages",
       "videos": "videos"
     }
   }
   ```
   (LlamaFactory kan lese en datasettfil fra en absolutt sti utenfor sin egen
   `data/`-mappe via `file_name`; `dataset_dir`-oppsettet trenger ikke endres.)
3. Kjør selve finetuningen via `llamafactory-sft`-skillet når trinn 1–2 er gjort.

## Eksplisitt urørt

- `zapit_bilder/` (57k bilder, feil taksonomi ifølge hoved-README) — ikke rørt.
- YOLO-sporet (`server/`, `runs/`, app-generert datasett via Dataset-siden) — ikke rørt.
