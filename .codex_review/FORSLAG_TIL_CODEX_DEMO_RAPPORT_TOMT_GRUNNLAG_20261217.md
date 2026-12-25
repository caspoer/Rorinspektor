# Forslag til Codex: demo-rapporten skal ikke si «Ingen avvik» uten grunnlag

Dato: 17.12.2026. Skrevet av Claude etter Copilot-anmeldelsen av PR #17
(caspoer/Rorinspektor#17, tråd `discussion_r4961662290`, «Medium severity»). Anmeldelsen kom etter at
PR-en var merget, så funnet er ikke rettet.

**Status 23.12.2026:** Casper valgte alle tre anbefalingene. Claude har gjort endringen i
caspoer/Rorinspektor#31 (gren `claude/demo-rapport-grunnlag`, commit `a659622`, draft mot
`claude/kind-allen-mhgaw9`). Copilot-tråden på PR #17 har fått svar med lenke og er løst.

## Hvor koden ligger

- `demo_full_report.py` og `training/demo_full_report.py` på `claude/kind-allen-mhgaw9` (PR #16),
  commit `041356e`. De to filene er like bortsett fra `ADAPTER` (linje 16).
- På default-grenen `claude/dazzling-faraday-NQNew` har skriptene fortsatt hardkodet adresse fra før
  PR #17. Rettelsen må derfor legges på PR #16-kjeden eller etter at den er merget.
- Filene er ikke låst i CLAUDE.md. Claude kan gjøre endringen selv hvis brukeren heller vil det.

## Verifisert feil

PR #17 gjorde adressen til et kommandolinjeargument. Skriptet laster modellen og skriver
«Ingen avvik registrert» i rapportgrunnlaget i tre tilfeller der ingen bilder er vurdert:

| Tilfelle | Linje (commit `041356e`) | Hva skjer |
|---|---|---|
| 1. Feilskrevet eller tom adresse | 26-27 | `job_findings` blir tom, men modellen lastes (29-38) og Task B kjøres. |
| 2. Funn finnes, men ingen bildefiler | 68-69 | `continue` hopper over hvert bilde uten melding. |
| 3. Bilder vurdert, men ingen svar er gyldig JSON | 73-81 | Svar uten JSON (`if m:`) og `except json.JSONDecodeError: pass` gir tom `model_findings`. |

I alle tre tilfellene gir linje 98 `defekt_text = "Ingen avvik registrert"`, og linje 135 genererer
rapporten. Manglende datagrunnlag blir altså framstilt som et rør uten skader.

Tilfelle 1 er påvist ved kjøring (se «Testing»). Tilfelle 2 og 3 er påvist med samme oppsett.
Tilfelle 2 og 3 fantes også før PR #17. Tilfelle 1 ble mer sannsynlig da adressen ble et argument.

## Forslag

Samme endring i begge filene. Diffen er laget mot `demo_full_report.py` på `041356e`:

```diff
@@ -25,6 +25,10 @@
 findings = json.loads((findings_root / "findings_with_video.json").read_text(encoding="utf-8"))
 job_findings = [f for f in findings if f["address"] == ADDRESS and f["kode"] != "IA"]
 print(f"{len(job_findings)} funn for {ADDRESS}")
+if not job_findings:
+    # Ingen funn betyr manglende datagrunnlag, ikke et rør uten skader.
+    sys.exit("Ingen funn for denne adressen i findings_with_video.json. Sjekk at adressen er "
+             "skrevet nøyaktig slik den står i filen. Rapport lages ikke.")

 bnb_config = BitsAndBytesConfig(
     load_in_4bit=True, bnb_4bit_quant_type="nf4",
@@ -62,11 +66,15 @@

 print("\n=== TASK A: modellens egne funn per bilde ===")
 model_findings = []
+undersokt = 0  # bilder som finnes og er sendt til modellen
+tolket = 0     # modellsvar med en gyldig observasjoner-liste
 for f in job_findings:
     src_rel = f.get("video_frame") or f.get("image")
     img_path = findings_root / src_rel
     if not img_path.exists():
+        print(f"Mangler bilde: {img_path}")
         continue
+    undersokt += 1
     img = Image.open(img_path).convert("RGB")
     raw = generate(TASK_A_PROMPT, image=img)
     print(f"\n[{f['posisjon_m']}m, fasit={f['kode']}] -> {raw.strip()}")
@@ -74,13 +82,25 @@
     if m:
         try:
             parsed = json.loads(m.group(0))
-            for obs in parsed.get("observasjoner", []):
-                obs["avstand"] = f["posisjon_m"]
-                model_findings.append(obs)
         except json.JSONDecodeError:
-            pass
-
-print(f"\n{len(model_findings)} funn hentet ut fra modellens egne svar")
+            continue
+        observasjoner = parsed.get("observasjoner")
+        if not isinstance(observasjoner, list) or not all(isinstance(o, dict) for o in observasjoner):
+            # {} eller feil form er ingen vurdering. En tom liste er modellens «ingen avvik».
+            print("Svaret mangler en gyldig observasjoner-liste og telles ikke som tolket.")
+            continue
+        tolket += 1
+        for obs in observasjoner:
+            obs["avstand"] = f["posisjon_m"]
+            model_findings.append(obs)
+
+print(f"\n{undersokt} av {len(job_findings)} bilder vurdert, {tolket} svar tolket, "
+      f"{len(model_findings)} funn hentet ut fra modellens egne svar")
+if tolket == 0:
+    sys.exit("Ingen bilder ble vurdert med et tolkbart svar fra modellen. Rapport lages ikke, "
+             "fordi «Ingen avvik registrert» da ville vært uten grunnlag.")
+if tolket < len(job_findings):
+    print(f"ADVARSEL: bare {tolket} av {len(job_findings)} funn har et tolket modellsvar.")

 # Samme skille som src/constants/observations.js sin isInfoType(): disse kodene
 # er IKKE avvik/skader — de er posisjonsmarkører brukt til planlegging (f.eks.
```

Designvalg:

- Sjekk 1 stopper før modellen lastes, slik Copilot foreslo. Det sparer GPU-tid og nedlasting.
- `tolket` teller bare svar med en `observasjoner`-liste der hvert element er et objekt. Et gyldig
  `{"observasjoner": []}` er modellens egen vurdering «ingen avvik» og skal fortsatt gi rapport.
  `{}`, `{"observasjoner": "ingen"}` og lister med tekst i stedet for objekter er ingen vurdering og
  telles ikke. Uten denne kontrollen ville `{}` gitt «Ingen avvik registrert» (Copilot-funn på PR #22,
  `discussion_r4967315008`), og `["BAB"]` ville stoppet skriptet med `TypeError` på `obs["avstand"]`.
- Ved delvis dekning skrives bare en advarsel (se beslutning 1).
- Feilmeldingene skriver ikke ut adressen. Den eksisterende linjen 27 gjør det, lokalt i konsollen.

## Testing

Kjørt i en midlertidig katalog utenfor repoet, med stubber for `torch`, `transformers`, `peft` og
`PIL`. Datafilen hadde bare oppdiktede adresser («Testveien 1-9, Prøveby»). Python 3, ingen GPU.

| Tilfelle | Original | Med rettelse |
|---|---|---|
| Feilskrevet adresse | modellen lastes, Task B kjøres, exit 0 | stopper før modellen lastes, exit 1 |
| Tom adresse (`""`) | ikke kjørt | stopper før modellen lastes, exit 1 |
| Funn uten bildefiler | ikke kjørt | «Mangler bilde», «0 av 1 bilder vurdert», exit 1 |
| Ingen gyldige JSON-svar | ikke kjørt | «2 av 2 bilder vurdert, 0 svar tolket», exit 1 |
| Svar `{}` | ikke kjørt | «… telles ikke som tolket», «0 svar tolket», exit 1 |
| Svar `{"observasjoner": "ingen"}` | ikke kjørt | «… telles ikke som tolket», «0 svar tolket», exit 1 |
| Svar `{"observasjoner": ["BAB"]}` | ikke kjørt | «… telles ikke som tolket», «0 svar tolket», exit 1 |
| Gyldig `{"observasjoner": []}` | ikke kjørt | Task B kjøres, exit 0 |
| Modellen finner avvik | Task B kjøres, exit 0 | Task B kjøres, exit 0 (uendret) |
| 1 av 2 bilder finnes | ikke kjørt | «ADVARSEL: bare 1 av 2 …», Task B kjøres, exit 0 |

Rettelsen er brukt på begge filene med de samme eksakte strengbyttene (ett treff per bytte), og
begge kompilerer (`py_compile`).

Ikke kontrollert: kjøring med ekte modell, GPU og ekte `findings_with_video.json`. Codex eller
brukeren bør kjøre skriptet én gang på maskinen med treningsdataene, med en kjent adresse og
med en bevisst feilskrevet adresse.

## Beslutninger (avgjort av Casper 23.12.2026: alle tre anbefalingene)

1. **Skal delvis dekning stoppe rapporten, eller bare gi advarsel?**
   Anbefaling: bare advarsel. Dette er et demoskript, og advarselen viser tallene. For produksjonsflyten
   i appen bør regelen være strengere, men den bruker ikke dette skriptet. **Valgt: bare advarsel.**
2. **Hvem gjør endringen?**
   Anbefaling: Claude, i en egen gren fra `claude/kind-allen-mhgaw9` med draft-PR mot den, fordi
   filene er Python-skript i Claudes del av arbeidsdelingen og ikke er låst. Alternativ: Codex, etter
   dette forslaget. **Valgt: Claude, i PR #31.**
3. **Skal Copilot-tråden på PR #17 få et svar som peker til dette forslaget?**
   Anbefaling: ja, når endringen er gjort, med lenke til PR-en som retter den. **Valgt: ja. Svaret er
   lagt inn, og tråden er løst.**
