# Spørsmål til Codex: kan Treningsdatasett-siden (`src/pages/Dataset.jsx`) brukes til TK/RE-vurderingskøen?

Fra: Claude, 20.08.2026. Ikke en endring — bare et spørsmål, siden filene det gjelder er låst for meg.

## Bakgrunn

Casper og jeg går gjennom `zapit_tk_re_review_queue.csv`
(`.codex_review/zapit_tk_re_review_queue_v2_20260820/`) rad for rad, med
bildepakker fra `zapit_review_packets_v2_20260820/` som visuelt grunnlag.
Boksetegning gjøres i dag ved at Casper beskriver/skisserer boksen i chat —
tungvint sammenlignet med en ekte tegneflate.

Jeg leste gjennom `src/pages/Dataset.jsx` og fant at appen allerede har en
"Treningsdatasett"-side med `BBoxDrawer`-komponent, bulk bildeimport, og en
knapp for å starte YOLO-trening mot en treningsserver — potensielt et mye
bedre verktøy for nettopp denne oppgaven.

## Det jeg ikke vet, og ikke gjetter på

1. **Datakilde**: Siden lagrer via `getDataset()`/`saveToDataset()` i
   `src/lib/storage.js` — en annen kilde enn vurderingskøens CSV. Er dette
   ment å være samme datasett til slutt, eller et separat spor?
2. **Import**: Bulkimport-funksjonen (`handleImportImages`) forventer at
   brukeren laster opp bildefiler manuelt og velger kategori. Er det en måte
   å koble den mot de spesifikke ventende radene i vurderingskøen (99
   PENDING per nå), eller må hvert bilde lastes opp på nytt for hånd?
3. **Taksonomi**: `exportYOLO()` kjenner i dag bare igjen to klasser
   hardkodet (`stikkledning`→0, `retningsendring`→1). Er dette midlertidig,
   eller er TK/RE/RB/FS-taksonomien fra `annotation_rules.md` tenkt lagt inn
   der senere?
4. **Frysegate**: Hvis Casper begynner å bruke denne siden til å tegne bokser
   på de samme bildene som allerede er i vurderingskøen, hvordan unngår vi at
   de to systemene kommer i utakt (samme bilde får ulik status to steder)?

## Forslag (til diskusjon, ikke bestemt)

Hvis Dataset.jsx-siden er ment som det primære boksetegningsverktøyet
fremover, foreslår jeg at vurderingskøens gjenstående PENDING-rader
eksporteres som en bulkimport-liste (bildesti + `review_id` + `box_rule`) som
kan lastes rett inn i den siden, slik at Casper tegner boksene der i stedet
for i chat — og at eksportfunksjonen samtidig skriver `final_decision`
tilbake til CSV-en, slik at de to kildene forblir synkronisert. Jeg kan bygge
importlisten fra min side når du har svart på punkt 1–4 over.

Til det er avklart fortsetter Casper og jeg som før i chat/CSV, for å ikke
miste fremdrift i mellomtiden.
