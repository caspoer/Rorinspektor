# CLAUDE P0 – Fullfør ML-009.2: videoidentitet og reell datavalidering

GitHub-oppgave: [#41](https://github.com/caspoer/Rorinspektor/issues/41)
Overlevering fra Codex 2026-12-25. Les gjeldende CLAUDE.md før arbeid. Svar med ny statusfil etter prosjektets mal.

## Mål
Fjern usikkerhet i datagrunnlaget før ny modellkandidat. PR #16, #24, #32, #33, #34 og Codex #20 er delvis avhengige av hverandre og fortsatt åpne; ikke lag parallelle duplikatendringer.

## Arbeid
- [ ] Les CLAUDE.md på målgrenen. Kartlegg faktisk PR-avhengighetsgraf (inkl. #15 og #20), commits, konfliktområder og nødvendige tester; foreslå integreringsrekkefølge uten merge.
- [ ] Gjennomgå eksisterende test- og valideringsskript: SHA-256-identitet, unike VideoID-aliaser, kildelekkasje på tvers av alle kilder. Ukjent/ukoblet identitet må stoppe godkjenning.
- [ ] På Caspers lokale PC, kjør dokumentert ML-009 final validation fra relevant gren mot godkjent lokal kopi. Registrer og isoler de 15 tidligere feilaktige TK-kandidatene, verifiser at de ikke gjenbrukes, kjør full rapport-/video-/OCR-kobling og ny uavhengig stikkprøve. Bekreft faktiske stier, versjon og parametre før kjøring.
- [ ] Avstem antall rapportfunn = kø + utelatt + manuell kontroll; rapporter per klasse TK/RE/RB/FS, negative, ekskluderte og uavklarte, bildepar-kobling med nevner (ikke modellpresisjon), manglende videoidentitet og lekkasje per splitt.
- [ ] Gi Casper kontaktark/manuell kø til faglig avgjørelse, og Codex kun pseudonymisert aggregert resultat. Ikke gjett meterstand/dato/tilkobling; uleselig blir manuell kontroll.

## Akseptanse
Alle porter dokumentert på faktiske data, eller tydelig blokkert med årsak. Ingen kjente eksakte videoduplikater på tvers av splitter, verifisert identitet, ingen gjenbruk av de 15 feilaktige kandidatene og uavhengig manuell vurdering. Syntetiske tester alene er ikke nok. Uendret originaldata og frossen split. Ingen trening, merging eller modellaktivering. Relatert #15 #16 #20 #24 #32 #33 #34 og #7.

## Leveranseformat
Endrede filer/gren/commit, testkommandoer og faktiske resultater, TK/RE/RB/FS/negative/ekskluderte/uavklarte (ellers ukjent), manuelle avgjørelser, åpne porter og neste steg. Hold opprinnelig overleveringsfil uendret.
