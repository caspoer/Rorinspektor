# Python mirror of the WRc/EN13508-2 taxonomy in src/constants/observations.js and
# server/main.py's CLASS_MAP. Kept in sync manually (same duplication pattern the
# Python server already uses) so training/ stays self-contained.

CLASS_MAP = {
    "sprekk_lang":      ("CRL", "Sprekk (langsgående)"),
    "sprekk_tverr":     ("CRC", "Sprekk (tverrgående)"),
    "rorbrudd":         ("BAB", "Rørbrudd"),
    "hull":             ("BAH", "Hull i rørvegg"),
    "avskalling":       ("BGA", "Avskalling/betongfall"),
    "gjengroing":       ("BAC", "Gjengroing"),
    "rotinntrenging":   ("RSA", "Rotinntrenging"),
    "deformasjon":      ("DAF", "Deformasjon"),
    "deformasjon_v":    ("DAG", "Deformasjon (vertikal)"),
    "deformasjon_h":    ("DAH", "Deformasjon (horisontal)"),
    "svanke":           ("SAA", "Svanke (hengende rør)"),
    "feilstilling":     ("MSA", "Feilstilling"),
    "korrugering":      ("CCG", "Korrugering"),
    "korrosjon":        ("CCF", "Korrosjon"),
    "overflateskade":   ("CCB", "Overflateskade/forvitring"),
    "avleiring":        ("DEB", "Avleiring (løs)"),
    "avleiring_fast":   ("DEH", "Avleiring (fast)"),
    "cement_utstikk":   ("DBC", "Sement/mørtelutstikk"),
    "hinder_fast":      ("OBA", "Hinder (fastsittende)"),
    "hinder_avleiret":  ("OBB", "Hinder (avleiret)"),
    "fremmedlegeme":    ("OBC", "Fremmedlegeme"),
    "skjot_forsk":      ("DJO", "Forskjøvet skjøt"),
    "apen_skjot":       ("DJL", "Åpen skjøt"),
    "mangelfull_skjot": ("JAB", "Skjøt (pakning mangler)"),
    "pakning_synlig":   ("BAJ", "Synlig/innstikkende pakning"),
    "skjot_infiltr":    ("JAC", "Skjøt (infiltrasjon)"),
    "stikkledning":     ("LCA", "Stikkledning (tilkobling)"),
    "stikkl_forsk":     ("LCB", "Stikkledning (forskjøvet)"),
    "stikkl_skadet":    ("LCD", "Stikkledning (skadet)"),
    "innfiltrasjon":    ("IAA", "Innfiltrasjon/lekkasje"),
    "vannlinje":        ("VAA", "Vannlinje/oppstuvning"),
    "retningsendring":  ("BDB", "Retningsendring"),
    "materialendring":  ("BCA", "Materialendring"),
}

KODE_TO_ID = {kode: id_ for id_, (kode, _navn) in CLASS_MAP.items()}
