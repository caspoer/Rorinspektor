# Avklarte annoteringsregler

- Ved sammenhengende rust/korrosjon brukes én boks som dekker observasjonens samlede utstrekning, fra første til siste synlige rust.
- Det skal ikke opprettes flere vilkårlige observasjoner for enkeltflekker innenfor samme sammenhengende skadefelt.
- Flere bokser brukes bare når skadeområdene er tydelig adskilt.
- En stor boks kan være korrekt når den faktiske observasjonen dekker en stor del av bildet; arealgrensen på 50 % er et kontrollvarsel, ikke en absolutt feilregel.
- RE (klasse-ID 5) betyr retningsendring.
- BMF (klasse-ID 11) betyr belegg med fett.
- KM (klasse-ID 2) betyr kum.
- Når en kum og separate tilkoblinger er synlige i samme bilde, annoteres kummen og hver tilkobling som egne observasjoner i stedet for én stor felles boks.
- Når bare det karakteristiske kummønsteret eller kumkanten er synlig, brukes en tynn boks rundt selve mønsteret i stedet for en stor boks over hele bildet.
- RB (klasse-ID 4) betyr rørbrudd.
- En RB-boks følger hele den synlige uregelmessige bruddåpningen; den kan være stor når selve bruddet fyller bildet.
### TK og ME i samme bilde

- TK (klasse-ID 3) betyr en faktisk synlig tilkobling/sidegren i rørsystemet. Den rapporteres som TK uavhengig av hvorfor observasjonen senere brukes eller hvilket tiltak som eventuelt velges.
- Behov for fresing, strømpeforing eller et annet tiltak skal aldri brukes som kriterium for om observasjonen er TK. Slike tiltak er bare mulige anvendelser av rapportinformasjonen.
- Hver fysisk tilkobling merkes som én separat TK-observasjon. Boksen skal inneholde det synlige beviset på tilkoblingen: åpningen, relevant kontur/lepp og nødvendig del av innløpsretningen.
- TK-boksen skal ikke utvides over hovedrørets vanlige fortsettelse, separat RE, separat ME, instrumenttekst eller rørvegg som ikke er en del av tilkoblingen.
- En tilkobling som kommer inn ovenfra skal merkes rundt selve innløpet/tilkoblingsløpet, ikke rundt hovedrørets mørke fortsettelse.
- Når hovedrøret fortsetter inn i et mørkt felt med tydelig overgang i materiale, merkes overgangen separat som ME (materialendring).
- ME mangler foreløpig i `project.json`. ID 11 er allerede brukt til BMF i arbeidslabelene; neste ledige ID er 12, men denne må bekreftes og legges inn i klasseoppsettet før ME-labels skrives.

### Skillet mellom TK og RE

- Antall synlige, selvstendige sidegrener brukes som hovedregel for å skille TK fra RE. Det er ikke nok å telle mørke åpninger; hovedrørets vanlige fortsettelse skal ikke telles som en egen TK.
- Én selvstendig sidegren, sammen med hovedrørets synlige fortsettelse, merkes som **én TK**. TK-boksen dekker selve innløpet/tilkoblingspunktet.
- To synlige rørmunninger som er samme rørtrasé og viser at hovedrøret skifter retning, merkes som **én RE**. RE-boksen dekker den lokale overgangen/retningsendringen, ikke hele røret eller begge løpene i full lengde.
- To faktiske, uavhengige sidegrener merkes som **to TK-observasjoner**, ikke som RE.
- Dersom det ikke kan avgjøres om en annen åpning er hovedrørets fortsettelse eller en separat sidegren, skal bildet ikke brukes som sikker TK/RE-fasit. Det kan beholdes som usikker kandidat for manuell avklaring eller ekskluderes fra treningssettet.
