# Endringslogg: port av feltklar til samlet hovedlinje

Gren: `claude/feltklar-port`, stablet på PR #10 (`2f9291f`).
Plan: `.codex_review/port_feltklar_20261215/PLAN.md`. Avgjort av Casper 2026-12-15.
Hvem gjør hva: Codex endrer de låste filene. Claude endrer de ulåste, går gjennom alt Codex skriver, tester og committer.

## Utgangspunkt før endringer (2026-12-15, Node 24.19, Python 3.12.10 fra `server/venv`)

| Test | Resultat |
| --- | --- |
| `npm run test:app-server` | 6/6 |
| `npm run test:report-snapshot` | 3/3 |
| `npm run test:model-registry` | 6/6 |
| `npm run test:review-import` | 1/2. Kjent feil fra før: «Endepunktet finnes ikke». |
| `npm run lint` | 1 kjent feil fra før: `app_server/server.test.mjs:1280`, ubrukt `t` |
| `npm run build` | OK (4 s, i et rent arbeidstre) |
| `python -m unittest discover -s server -p "test_*.py"` | 29/29 |

## Steg 0: avtale og plan

- `AGENTS.md` og `CLAUDE.md` har fått et midlertidig unntak for porten (B1) og de faste beslutningene: B3 (video forlater ikke det lokale nettet), B5 (inspektøren setter skadegrad) og B4 (avstandskilde).
- `.codex_review/port_feltklar_20261215/` inneholder planen (`PLAN.md`), oppdraget til Codex (`BRIEF.md`) og svaret fra Codex (`CODEX_SVAR.md`).
- Ingen kode er endret i dette steget.

## Forslag: sikring av YOLO-serveren (2026-12-15, bare dokument)

- Ny fil: `.codex_review/port_feltklar_20261215/FORSLAG_SIKKERHET_YOLO_SERVER.md`.
- Funn i `server/main.py`:
  - ingen autentisering;
  - `/train-material` tar i bruk ny modell automatisk;
  - `/health` viser lokale filstier;
  - CORS `*` og `0.0.0.0` som standard;
  - video leses i sin helhet inn i minnet;
  - ingen grenser på inndata;
  - kappløp ved start av trening.
- Forslaget dekker:
  - servernøkkel på alt unntatt en nedstrippet `/health`;
  - strammere CORS og `127.0.0.1` som standard;
  - størrelsesgrenser og lås rundt start av trening;
  - videodekoding av på Render;
  - nøkkelfelt i appen.
- Foreslått som eget steg 2b.
- **Godkjent av Casper 2026-12-15** («Ja, godkjenn A1–A4»):
  - A1: nøkkelen kreves også fra localhost;
  - A2: serveren lytter på `127.0.0.1` som standard, og LAN er et eget valg;
  - A3: videodekoding er av på Render;
  - A4: eget steg 2b, etter steg 2 og før steg 7.
- Steg 2b er lagt inn i `PLAN.md`.
- Oppdraget til Codex står i `.codex_review/port_feltklar_20261215/STEG2B_BRIEF.md`. Det startes etter at steg 1 og 2 er committet.
- `server/main.py` og `src/lib/yolo.js` er låst, så ingen kode er endret.
