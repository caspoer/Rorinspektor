import{r as e}from"./storage-CodEAGKk.js";import{r as t}from"./observations-BsltMRn5.js";var n=t.map(e=>`${e.kode} (${e.navn})`).join(`, `);async function r(t,r,i){let a=e();if(!a)throw Error(`API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Anthropic API-nøkkel`);let o=[],s=[];for(let e=0;e<t.length;e+=5)s.push(t.slice(e,e+5));for(let e=0;e<s.length;e++){let t=s[e];i&&i(e+1,s.length);let c=[];for(let e of t)c.push({type:`image`,source:{type:`base64`,media_type:`image/jpeg`,data:e.base64Jpeg}}),c.push({type:`text`,text:`Frame ved ${e.timeSeconds.toFixed(1)}s / ${e.distanceMeters}m fra start`});c.push({type:`text`,text:`Du er en ekspert på rørinspeksjon etter norsk RIN T25:2012-standard (EN 13508-2).
Rørtype: ${r.rortype}, Ø${r.dim}mm.

Analyser disse ${t.length} kamera-frame(s) og identifiser avvik.
Bruk KUN disse WRc/EN 13508-2 kodene: ${n}.

Svar KUN med gyldig JSON-array, ingen annen tekst:
[
  {
    "frameIndex": 0,
    "kode": "CRL",
    "type": "sprekk_lang",
    "navn": "Sprekk (langsgående)",
    "grad": 3,
    "klokke": "6",
    "merknad": "Kortfattet beskrivelse på norsk",
    "confidence": 85
  }
]

Regler:
- frameIndex er 0-basert for dette batch
- grad er 1-5 (1=meget liten, 5=kritisk)
- klokke er klokkestilling (12, 1-11)
- Returner [] hvis ingen avvik
- Maks 3 avvik per frame
- confidence er 0-100`});let l=await fetch(`https://api.anthropic.com/v1/messages`,{method:`POST`,headers:{"Content-Type":`application/json`,"x-api-key":a,"anthropic-version":`2023-06-01`,"anthropic-dangerous-direct-browser-access":`true`},body:JSON.stringify({model:`claude-opus-4-5`,max_tokens:1500,messages:[{role:`user`,content:c}]})});if(!l.ok){let e=await l.text();throw Error(`Anthropic API feil: ${l.status} ${e}`)}let u=((await l.json()).content?.find(e=>e.type===`text`)?.text||`[]`).replace(/```json|```/g,``).trim();try{let e=JSON.parse(u);for(let n of e){let e=t[n.frameIndex??0]||t[0];o.push({id:`OBS-${Date.now()}-${Math.random().toString(36).slice(2)}`,kode:n.kode,type:n.type,navn:n.navn,grad:n.grad||3,klokke:n.klokke||`12`,merknad:n.merknad||``,avstand:e.distanceMeters,frameTime:e.timeSeconds,frameBase64:e.base64Jpeg,confidence:n.confidence||70,status:`pending`})}}catch{}}return o}async function i(t,n){let r=e();if(!r)throw Error(`API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Anthropic API-nøkkel`);let i=n.map(e=>`- ${e.kode} (${e.navn}): grad ${e.grad}/5, kl. ${e.klokke}, ved ${e.avstand}m. ${e.merknad}`).join(`
`);return(await(await fetch(`https://api.anthropic.com/v1/messages`,{method:`POST`,headers:{"Content-Type":`application/json`,"x-api-key":r,"anthropic-version":`2023-06-01`,"anthropic-dangerous-direct-browser-access":`true`},body:JSON.stringify({model:`claude-opus-4-5`,max_tokens:1e3,messages:[{role:`user`,content:`Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Jobb:
Kunde: ${t.kunde}
Adresse: ${t.addr}
Lednings-ID: ${t.ledId}
Fra kum: ${t.fraKum} → Til kum: ${t.tilKum}
Rørtype: ${t.rortype} Ø${t.dim}mm, lengde ${t.lengde}m
Operatør: ${t.operatør}, Firma: ${t.firma}
Dato: ${t.dato}

Observasjoner (${n.length} stk):
${i||`Ingen avvik registrert`}

Skriv:
1. Kort sammendrag (2-3 setninger)
2. Tilstandsvurdering (hva er kritisk, hva kan vente)
3. Anbefalt tiltak

Faglig og kortfattet. Ingen intro som "Her er rapporten".`}]})})).json()).content?.find(e=>e.type===`text`)?.text||`Rapport ikke tilgjengelig.`}export{i as n,r as t};