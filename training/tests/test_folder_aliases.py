"""Tester at lesbare råmappenavn blir oversatt uten å svekke fail-closed-regelen."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from prepare_dataset_v3 import (  # noqa: E402
    EXCLUDED_SOURCE_FOLDERS, SOURCE_FOLDER_ALIASES, kildekode_for_mappe,
)


def test_kjente_lesbare_mapper_har_kanonisk_kode():
    assert SOURCE_FOLDER_ALIASES == {
        "Deformasjon": "DF",
        "Forskjøvet_skjøt": "FS",
        "Hindring": "HI",
        "ME-Materialendring": "ME",
        "Rust_Korrosjon": "KS",
    }


def test_ukjent_mappe_blir_ikke_stille_omtolket():
    assert EXCLUDED_SOURCE_FOLDERS == {"Tilfeldige bilder fra rapporter", "Usikkerkategori"}
    assert kildekode_for_mappe("En annen ukjent mappe") == "En annen ukjent mappe"
    assert kildekode_for_mappe("DF") == "DF"


if __name__ == "__main__":
    test_kjente_lesbare_mapper_har_kanonisk_kode()
    test_ukjent_mappe_blir_ikke_stille_omtolket()
    print("2 mappealias-tester OK")
