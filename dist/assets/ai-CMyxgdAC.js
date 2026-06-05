import{i as e,l as t}from"./storage-uJoowYfZ.js";import{s as n}from"./observations-CkAvcP_a.js";import{t as r}from"./yolo-C79Hbs5X.js";var i=n.map(e=>`${e.kode} (${e.navn})`).join(`, `);async function a(t,n,r){let a=e();if(!a)throw Error(`API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Anthropic API-nøkkel`);let o=[],s=[];for(let e=0;e<t.length;e+=5)s.push(t.slice(e,e+5));for(let e=0;e<s.length;e++){let t=s[e];r&&r(e+1,s.length);let c=[];for(let e of t)c.push({type:`image`,source:{type:`base64`,media_type:`image/jpeg`,data:e.base64Jpeg}}),c.push({type:`text`,text:`Frame ved ${e.timeSeconds.toFixed(1)}s / ${e.distanceMeters}m fra start`});c.push({type:`text`,text:`Du er en ekspert på rørinspeksjon etter norsk RIN T25:2012-standard (EN 13508-2).
Rørtype: ${n.rortype}, Ø${n.dim}mm.

Analyser disse ${t.length} kamera-frame(s) og identifiser avvik.
Bruk KUN disse WRc/EN 13508-2 kodene: ${i}.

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
- klokke er klokkestilling (12, 1-11) — angi alltid eksakt posisjon
- For stikkledninger (LCA, LCB, LCD): sett klokke til faktisk tilkoblingsposisjon (typisk "3", "9" eller "12")
- Returner [] hvis ingen avvik
- Maks 3 avvik per frame
- confidence er 0-100`});let l=await fetch(`https://api.anthropic.com/v1/messages`,{method:`POST`,headers:{"Content-Type":`application/json`,"x-api-key":a,"anthropic-version":`2023-06-01`,"anthropic-dangerous-direct-browser-access":`true`},body:JSON.stringify({model:`claude-sonnet-4-5`,max_tokens:1500,messages:[{role:`user`,content:c}]})});if(!l.ok){let e=await l.text();throw l.status===401?Error(`API-nøkkel ugyldig (401). Sjekk at nøkkelen i Innstillinger starter med sk-ant- og er aktiv på console.anthropic.com.`):Error(`Anthropic API feil: ${l.status} ${e}`)}let u=((await l.json()).content?.find(e=>e.type===`text`)?.text||`[]`).replace(/```json|```/g,``).trim();try{let e=JSON.parse(u);for(let n of e){let e=t[n.frameIndex??0]||t[0];o.push({id:`OBS-${Date.now()}-${Math.random().toString(36).slice(2)}`,kode:n.kode,type:n.type,navn:n.navn,grad:n.grad||3,klokke:n.klokke||`12`,merknad:n.merknad||``,avstand:e.distanceMeters,frameTime:e.timeSeconds,frameBase64:e.base64Jpeg,confidence:n.confidence||70,status:`pending`})}}catch{}}return o}async function o(t,n){let r=e();if(!r)throw Error(`API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Anthropic API-nøkkel`);let i=n.map(e=>`- ${e.kode} (${e.navn}): grad ${e.grad}/5, kl. ${e.klokke}, ved ${e.avstand}m. ${e.merknad}`).join(`
`);return(await(await fetch(`https://api.anthropic.com/v1/messages`,{method:`POST`,headers:{"Content-Type":`application/json`,"x-api-key":r,"anthropic-version":`2023-06-01`,"anthropic-dangerous-direct-browser-access":`true`},body:JSON.stringify({model:`claude-sonnet-4-5`,max_tokens:1e3,messages:[{role:`user`,content:`Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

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

Faglig og kortfattet. Ingen intro som "Her er rapporten".`}]})})).json()).content?.find(e=>e.type===`text`)?.text||`Rapport ikke tilgjengelig.`}var s=n.map(e=>`${e.kode} (${e.navn})`).join(`, `),c=(e,t,n)=>`Du er en ekspert på rørinspeksjon etter norsk RIN T25:2012-standard (EN 13508-2).
Rørtype: ${t}, Ø${n}mm.

Analyser disse ${e} kamera-frame(s) og identifiser avvik.
Bruk KUN disse WRc/EN 13508-2 kodene: ${s}.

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
- klokke er klokkestilling (12, 1-11) — angi alltid eksakt posisjon
- For stikkledninger (LCA, LCB, LCD): sett klokke til faktisk tilkoblingsposisjon (typisk "3", "9" eller "12")
- Returner [] hvis ingen avvik
- Maks 3 avvik per frame
- confidence er 0-100`;function l(e,t){let n=[];for(let r of e){let e=t[r.frameIndex??0]||t[0];n.push({id:`OBS-${Date.now()}-${Math.random().toString(36).slice(2)}`,kode:r.kode,type:r.type,navn:r.navn,grad:r.grad||3,klokke:r.klokke||`12`,merknad:r.merknad||``,avstand:e.distanceMeters,frameTime:e.timeSeconds,frameBase64:e.base64Jpeg,confidence:r.confidence||70,status:`pending`})}return n}function u(){return(t().geminiApiKey||``).trim()}function d(e){return new Promise(t=>setTimeout(t,e))}async function f(e,t,n=4){let r=15e3;for(let i=0;i<=n;i++){let a=await fetch(`https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key=${e}`,{method:`POST`,headers:{"Content-Type":`application/json`},body:JSON.stringify(t)});if(a.ok)return a.json();if(a.status===429&&i<n){await d(r),r=Math.min(r*2,12e4);continue}throw await a.text().catch(()=>``),a.status===429?Error(`Gemini daglig kvote brukt opp (429). Alternativer: (1) Bytt til Claude i Innstillinger, (2) Vent til kvoten nullstilles (midnatt Pacific), (3) Oppgrader til betalt Gemini-plan på aistudio.google.com.`):a.status===400?Error(`Gemini API feil (400). Sjekk at API-nøkkelen er gyldig og at Gemini API er aktivert.`):a.status===401||a.status===403?Error(`Gemini API-nøkkel ugyldig. Sjekk nøkkelen i Innstillinger.`):Error(`Gemini API feil: ${a.status}`)}}var p=4500;async function m(e,t,n){let r=u();if(!r)throw Error(`Gemini API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Google Gemini API-nøkkel`);let i=[],a=[];for(let t=0;t<e.length;t+=5)a.push(e.slice(t,t+5));for(let e=0;e<a.length;e++){let o=a[e];n&&n(e+1,a.length);let s=[];for(let e of o)s.push({inlineData:{mimeType:`image/jpeg`,data:e.base64Jpeg}}),s.push({text:`Frame ved ${e.timeSeconds.toFixed(1)}s / ${e.distanceMeters}m fra start`});s.push({text:c(o.length,t.rortype||t.material,t.dim)});let u=((await f(r,{contents:[{parts:s}]})).candidates?.[0]?.content?.parts?.[0]?.text||`[]`).replace(/```json|```/g,``).trim();try{i.push(...l(JSON.parse(u),o))}catch{}e<a.length-1&&await d(p)}return i}async function h(e,t){let n=u();if(!n)throw Error(`Gemini API-nøkkel mangler – gå til Innstillinger (⚙) og legg inn Google Gemini API-nøkkel`);let r=t.map(e=>`- ${e.kode} (${e.navn}): grad ${e.grad}/5, kl. ${e.klokke}, ved ${e.avstand}m. ${e.merknad}`).join(`
`);return(await f(n,{contents:[{parts:[{text:`Skriv en profesjonell rørinspeksjonsrapport på norsk (RIN T25:2012).

Jobb:
Kunde: ${e.kunde}
Adresse: ${e.addr}
Lednings-ID: ${e.ledId}
Fra kum: ${e.fraKum} → Til kum: ${e.tilKum}
Rørtype: ${e.rortype} Ø${e.dim}mm, lengde ${e.lengde}m
Operatør: ${e.operatør}, Firma: ${e.firma}
Dato: ${e.dato}

Observasjoner (${t.length} stk):
${r||`Ingen avvik registrert`}

Skriv:
1. Kort sammendrag (2-3 setninger)
2. Tilstandsvurdering (hva er kritisk, hva kan vente)
3. Anbefalt tiltak

Faglig og kortfattet. Ingen intro som "Her er rapporten".`}]}]})).candidates?.[0]?.content?.parts?.[0]?.text||`Rapport ikke tilgjengelig.`}function g(){return t().aiProvider||`claude`}function _(e,t,n){let i=g();return i===`yolo`?r(e,t,n):i===`gemini`?m(e,t,n):a(e,t,n)}function v(e,t){return g()===`gemini`?h(e,t):o(e,t)}export{v as n,_ as t};