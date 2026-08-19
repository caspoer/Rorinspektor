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

- En tilkobling som kommer inn ovenfra skal merkes rundt selve innløpet/tilkoblingsløpet, ikke rundt hovedrørets mørke fortsettelse.
- Når hovedrøret fortsetter inn i et mørkt felt med tydelig overgang i materiale, merkes overgangen separat som ME (materialendring).
- ME mangler foreløpig i `project.json`. ID 11 er allerede brukt til BMF i arbeidslabelene; neste ledige ID er 12, men denne må bekreftes og legges inn i klasseoppsettet før ME-labels skrives.
