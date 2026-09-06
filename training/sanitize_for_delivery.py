"""Produce a privacy-sanitized copy of a delivery file (JSON, CSV, or
Markdown): every absolute local path is replaced with a pseudonymous
source ID (SRC-00001, SRC-00002, ...). The real path -> pseudonym mapping
is written to a *.local file, which .gitignore already excludes, so the
mapping never leaves this machine.

Zapit-sourced image filenames embed real customer names/addresses
(e.g. "#AM0001_<gatenavn> <husnummer>, <sted>..."), and every source_path/
image_path/render_path in these reports is an absolute D:\\ path - both are
exactly what must not reach a commit, a report, or a commit message.

KNOWN LIMITATION: some review agents quoted address/room text they read
directly off a video overlay into their free-text `reason` fields. This is
prose, not a path, so it is only caught by the best-effort ADDRESS_PATTERN
below - run the explicit greps in the privacy check after sanitizing, don't
assume this script alone proves a file is clean.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

# NOTE: earlier versions excluded ',' from the path body, which broke on the
# most sensitive filenames of all - Zapit's address-derived names embed a
# literal comma (e.g. "...<gatenavn> <nummer>, <sted>_..."), so a
# comma-averse pattern let exactly those paths through unsanitized. Only
# stop at real field delimiters (quote, newline), which a filename cannot
# legitimately contain on Windows.
PATH_PATTERN = re.compile(r"[A-Za-z]:[\\/][^\"'\n]+?\.(?:jpg|jpeg|png|txt|json|csv|mp4)", re.IGNORECASE)

# Best-effort only, NOT a guarantee: some review agents quoted address/room
# text that was burned into the video overlay directly into their free-text
# `reason` (e.g. an agent citing what it read on-screen). That text lives in
# prose, not in a structured path field, so it cannot be caught by
# PATH_PATTERN. This catches the common Norwegian street-address shape as a
# second, independent pass over the same text. Any hit should still be
# manually reviewed - this is a net, not a proof of absence.
ADDRESS_PATTERN = re.compile(r"\b\w+(?:gate|gata|vei|veien)\s+\d+[A-Za-z]?\b", re.IGNORECASE)


def redact_addresses(text: str) -> str:
    return ADDRESS_PATTERN.sub("[ADRESSE FJERNET]", text)


class Pseudonymizer:
    def __init__(self):
        self.map: dict[str, str] = {}
        self.reverse: dict[str, str] = {}

    def get(self, real_path: str) -> str:
        real_path = real_path.strip()
        if real_path in self.map:
            return self.map[real_path]
        pseudonym = f"SRC-{len(self.map) + 1:05d}"
        self.map[real_path] = pseudonym
        self.reverse[pseudonym] = real_path
        return pseudonym

    def sanitize_text(self, text: str) -> str:
        def repl(match: re.Match) -> str:
            return self.get(match.group(0))
        text = PATH_PATTERN.sub(repl, text)
        return redact_addresses(text)


def sanitize_file(path: Path, pseudo: Pseudonymizer) -> str:
    text = path.read_text(encoding="utf-8")
    return pseudo.sanitize_text(text)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in", dest="in_files", type=Path, action="append", required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--map-out", type=Path, required=True,
                     help="Must end in .local (already gitignored) - never commit this file")
    args = ap.parse_args()

    # .gitignore has exactly `*.local` - the name must END in .local, not
    # merely contain it (a name like "map.local.json" does NOT match
    # *.local and would ship the real-path mapping straight into git).
    if not args.map_out.name.endswith(".local"):
        raise SystemExit(f"FEIL: --map-out ({args.map_out}) må ha filnavn som SLUTTER på .local "
                          f"for faktisk å matche .gitignore sitt '*.local' - avbryter for sikkerhets skyld")

    pseudo = Pseudonymizer()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for path in args.in_files:
        sanitized = sanitize_file(path, pseudo)
        out_path = args.out_dir / path.name
        out_path.write_text(sanitized, encoding="utf-8")
        print(f"Sanert: {path} -> {out_path}")

    args.map_out.parent.mkdir(parents=True, exist_ok=True)
    args.map_out.write_text(json.dumps(pseudo.reverse, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(pseudo.map)} unike stier pseudonymisert. Mapping (LOKAL, IKKE COMMIT): {args.map_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
