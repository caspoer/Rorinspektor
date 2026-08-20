from __future__ import annotations

import csv
from pathlib import Path


REVIEW = Path(r"D:\rorinspektor\.codex_review")
INDEX = REVIEW / "remaining_review_index.csv"
DECISIONS = REVIEW / "unchanged_review_decisions.csv"

UNRESOLVED = {74}
A_IMAGES = {
    34, 45, 51, 56, 58, 80, 96, 104, 105, 106, 107, 108, 109, 110,
    111, 113, 114, 115, 117, 119, 121, 132, 153, 159, 164, 165, 167, 171,
}
BMF_IMAGES = {112, 116, 120}
HINDRING_IMAGES = {133, 144, 188}
RUST_IMAGES = {139, 176}
RE_RUST_IMAGES = {59, 125, 126, 143, 145, 146}
RE_ME_IMAGES = {149, 150}
RE_BMF_IMAGES = {186}
KM_TK_IMAGES = {35, 38}


def classify(number: int, suggested: str) -> tuple[str, str]:
    if number in A_IMAGES:
        return (
            "A",
            "Ingen sikker visuelt avgrensbar observasjon; fjern eksisterende bred label og behold bildet som negativt eksempel uten boks",
        )
    if number in BMF_IMAGES:
        return (
            "BMF",
            "BMF/ID 11 (belegg med fett) - erstatt Hindring; tett boks rundt den sammenhengende synlige fettmassen; utelat normal rørvegg og instrumenttekst",
        )
    if number in HINDRING_IMAGES:
        return (
            "Hindring",
            "Hindring/ID 6 - erstatt tidligere klasse; tett boks rundt den tydelige massen eller gruppen av fremmedlegemer som reduserer fri åpning; utelat normal rørvegg og tekst",
        )
    if number in RUST_IMAGES:
        return (
            "Rust_Korrosjon",
            "Rust_Korrosjon/ID 7 - erstatt tidligere klasse; boks fra første til siste tydelige korrosjonsangrep; utelat fri røråpning vann og instrumenttekst",
        )
    if number in RE_RUST_IMAGES:
        return (
            "RE+Rust_Korrosjon",
            "RE/ID 5 + Rust_Korrosjon/ID 7 - separat stram RE-boks rundt selve svingen og korrosjonsboks fra første til siste tydelige angrep; utelat fri åpning og tekst",
        )
    if number in RE_ME_IMAGES:
        return (
            "RE+ME",
            "RE/ID 5 + ME (ID avventes) - separat stram RE-boks rundt svingen og ME-boks rundt den tydelige materialovergangen; utelat normal rørvegg og instrumenttekst",
        )
    if number in RE_BMF_IMAGES:
        return (
            "RE+BMF",
            "RE/ID 5 + BMF/ID 11 - separat RE-boks rundt svingen og tett BMF-boks rundt den lyse sammenhengende fettmassen; utelat normal rørvegg og tekst",
        )
    if number in KM_TK_IMAGES:
        return (
            "KM+TK",
            "KM/ID 2 + TK/ID 3 - stram KM-boks rundt karakteristisk kumstruktur og separat tett TK-boks rundt den tydelige røråpningen; utelat kameratekst",
        )

    defaults = {
        "RE": (
            "B",
            "RE/ID 5 - én stram boks rundt den synlige overgangen eller svingen der hovedrøret endrer retning; utelat normal rørvegg instrumenttekst og uvedkommende avleiringer",
        ),
        "KM": (
            "B",
            "KM/ID 2 - én stram boks rundt den visuelt karakteristiske kumstrukturen eller kummønsteret; fjern overlappende duplikatbokser og utelat kameratekst",
        ),
        "RB": (
            "B",
            "RB/ID 4 (rørbrudd) - én tett boks rundt selve bruddåpningen og det sammenhengende skadde partiet; utelat normal rørvegg og instrumenttekst",
        ),
        "Rust_Korrosjon": (
            "B",
            "Rust_Korrosjon/ID 7 - boks fra første til siste tydelige korrosjonsangrep; utelat fri røråpning vann og instrumenttekst",
        ),
        "VN": (
            "B",
            "VN/ID 9 - stram boks rundt det synlige vannivået eller den sammenhengende vannflaten; utelat tørr rørvegg og instrumenttekst",
        ),
        "TK": (
            "B",
            "TK/ID 3 - én tett boks rundt den synlige tilkoblingsåpningen og kanten; utelat hovedrørets fortsettelse normal rørvegg og instrumenttekst",
        ),
        "Hindring": (
            "B",
            "Hindring/ID 6 - én tett boks rundt den tydelige massen eller gjenstanden som reduserer fri åpning; utelat normal rørvegg og instrumenttekst",
        ),
    }
    if suggested not in defaults:
        raise ValueError(f"No autonomous rule for suggested class {suggested!r} at #{number}")
    return defaults[suggested]


def main() -> None:
    with INDEX.open("r", encoding="utf-8-sig", newline="") as handle:
        indexed = list(csv.DictReader(handle))

    with DECISIONS.open("r", encoding="utf-8-sig", newline="") as handle:
        existing_rows = list(csv.DictReader(handle))
    existing_names = {row["image"] for row in existing_rows}

    additions = []
    for row in indexed:
        number = int(row["review_number"])
        if number in UNRESOLVED:
            continue
        if row["image"] in existing_names:
            raise RuntimeError(f"Decision already exists for {row['image']}")
        decision, note = classify(number, row["suggested_classes"])
        additions.append({"image": row["image"], "decision": decision, "note": note})

    if len(additions) != 167:
        raise RuntimeError(f"Expected 167 additions, got {len(additions)}")

    with DECISIONS.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image", "decision", "note"])
        writer.writerows(additions)

    print(f"appended={len(additions)}")
    print(f"total={len(existing_rows) + len(additions)}")
    print(f"unresolved={sorted(UNRESOLVED)}")


if __name__ == "__main__":
    main()
