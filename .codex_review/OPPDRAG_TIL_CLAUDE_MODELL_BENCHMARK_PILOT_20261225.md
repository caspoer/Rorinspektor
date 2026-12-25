# CLAUDE P1 – Dokumenter modellkvalitet og pilotens modellport

GitHub-oppgave: [#39](https://github.com/caspoer/Rorinspektor/issues/39)
Overlevering fra Codex 2026-12-25. Les gjeldende CLAUDE.md før arbeid. Svar med ny statusfil etter prosjektets mal.

## Mål
Avgjør hva eksisterende YOLO-modeller kan brukes til i en pilot uten å late som de er salgbare før kvaliteten er målt. Baseline i prosjektet yolo26n_tk_re_internal_v3_640_e80_20260819 har dokumentert TK 0/6 og er ikke godkjent for operasjonell aktivering.

## Arbeid
- [ ] Les CLAUDE.md og #14 (ML-007 OOD), #25 (taksonomi/plan), eksisterende candidate manifests og #7. Kartlegg eksisterende modeller og faktiske evalueringsartefakter med modell-SHA, datasettfingeravtrykk, class map, terskel og godkjenningsstatus. Ikke anta at taksonomiutkast er vedtatt.
- [ ] Når ML-009.2-portene er bestått og Casper har godkjent uavhengig datasettgrunnlag: benchmark eksisterende vekter (ingen ny trening) på samme fryste holdout, med terskel valgt på validering og aldri endret på test.
- [ ] Rapporter TK og RE separat (FP = TK ∪ RE); RB og FS separat hvis dokumentert aktiv taksonomi støtter dem. Oppgi per klasse presisjon, recall, F1, TP/FP/FN, nevner og inspeksjonsgruppe, feiltype og ytelse på kameratype/materiale/lys/dimensjon. Skill observerte resultater fra gamle rapporter. Ikke sammenlign ulike splitter som kontrollert A/B.
- [ ] Lever visuell missrapport til operatør og foreslå konkret neste forbedring uten å starte trening. Vurder om piloten skal bruke manuell registrering og godkjent AI-assistanse dersom ingen modell består.

## Akseptanse
Pseudonymisert benchmark med evidens, gatebeslutning (bestått/blokkert/ukjent), og avgrenset anbefaling til Casper/Codex. Ingen aktivering av baseline eller andre vekter uten eksplisitt godkjenning. Ingen slutt-trening, merging, endring i originaldata/frossen splitt. Test kun godkjent datagrunnlag; ikke last opp kundemateriale. Relatert #14 #25 #7 og P0-valideringen.

## Leveranseformat
Endrede filer/gren/commit, testkommandoer og faktiske resultater, TK/RE/RB/FS/negative/ekskluderte/uavklarte (ellers ukjent), manuelle avgjørelser, åpne porter og neste steg. Hold opprinnelig overleveringsfil uendret.
