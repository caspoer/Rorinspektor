# Rørinspektør -- documentation

AI-basert analyse av rørinspeksjonsvideoer: TK/RE-deteksjon, vurderingskø, datasett og rapportforslag til manuell kvalitetssikring.

This directory is a wiki maintained by an LLM: linked markdown pages, nothing outside the
repository. The rules are in [`CLAUDE.md`](CLAUDE.md).

## Start here

Wikien startet i grow-modus og har foreløpig én side. Les `README.md` og `AGENTS.md` (arbeidsmodulene) først, deretter:

1. [[lekkasjekontroll]] -- hvordan data splittes og hvorfor reglene er ulike

---

## concepts

_(ingen sider ennå)_

## architecture

_(ingen sider ennå)_

## subsystems

- [[lekkasjekontroll]] -- splittregler, SHA-256-duplikater og `video_id`/inspeksjonsgrupper

## decisions

_(ingen sider ennå)_

## reference

_(ingen sider ennå)_

## operations

_(ingen sider ennå)_

## history

_(ingen sider ennå)_

---

## Using this wiki

```
/docs-sync     right after a deploy or release -- reads only what changed since verified_at
/docs-lint     integrity check (orphans, broken links, broken sources, stale, unverified)
/docs-query    ask the docs. If it is not there, the answer says so
/docs-status   commits not yet reflected, stale pages, recent work
```

Every page carries `verified_at`, the commit it was checked against. Change code, run
`/docs-sync`.
