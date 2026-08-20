# Integritetskontroll av historisk FP-baseline

Dato: 20.08.2026

## Identifisert pakke

Den tidligere etterspurte baseline-modellen er funnet i:

`D:\rorinspektor\runs\fp_fornyingspunkt\yolo26n_fp_640_e80_20260819\baseline_bundle_20260819`

Dette er ikke den nyere interne toklassevarianten i `runs\fp_internal_tk_re`. Baselinepakken er en énklassemodell som predikerer `FP_Fornyingspunkt`, mens TK og RE er bevart som subtyper i fasit og evaluering.

## Verifiserte krav

- Beste checkpoint: epoke 38.
- Treningsseed: `42`.
- Datasettsplitt-seed: `20260819`.
- Valideringsvalgt og frosset confidence: `0.16016016016016016`.
- TK på sammenlignings-holdout: `0/6` bokser på fire grupper.
- GPU: NVIDIA GeForce RTX 5070 Laptop GPU.
- PyTorch: `2.11.0+cu128`.
- CUDA-build: `12.8`.
- Ultralytics: `8.4.121`.
- Visuell TK-missrapport inneholder alle seks TK-miss og bruker lav terskel `0.001` kun diagnostisk.

## Full hashkontroll

`file_hashes_sha256.csv` inneholder 1122 oppføringer. Alle ble kontrollert på nytt mot de faktiske filbytene:

- manglende filer: `0`;
- SHA-256-avvik: `0`.

Kontrollen var skrivebeskyttet og endret ingen filer i den frosne pakken.

## Nøkkelfingeravtrykk

| Fil | Byte | SHA-256 |
|---|---:|---|
| `model/best_epoch38.pt` | 5 377 349 | `FCAB1D3D526950728DED4588C7A682578E8C5222E5B5FEF4400AD46DED5A81E7` |
| `baseline_manifest.json` | 3 688 | `A1EC699B81F762D63A18E42A3CB1F08F13D8946B6019F0BFAF22DAB49468E67F` |
| `dataset_fp_fornyingspunkt_v1/manifest.csv` | 31 776 | `0D14E5A100A618A792D3B4E4B9DB89396FEE75B8CAE1D72608D189900FB0B408` |
| `reports/fp_subtype_metrics.json` | 1 783 | `F4C0F08EAEEEE74C4D600E2C0CD77AE210D3396FBBAB830CDAB647CCC98FD1CC` |
| `reports/tk_miss_visual/tk_miss_diagnostics.json` | 10 914 | `0A51215EEBE20EF93E20C08FA135F033E0ED5E17D395EAED2CB3471879065923` |
| `reports/tk_miss_visual/TK_MISS_VISUAL_REVIEW.md` | 5 463 | `8DA59C9A1C085BE4C4EE9B5EB026A96093A6B6C640D80673BFC2E607DDE042D2` |

## Bevaringsregel

Pakken skal forbli uendret. Nye annotasjoner, Zapit-import, intern TK/RE-trening eller senere RB/FS-taksonomier skal opprettes som nye versjoner. Den historiske baselinepakken skal ikke omskrives, få byttet klassekart eller få resultatene beregnet på nytt med en testvalgt terskel.
