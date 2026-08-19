"""Smoke-test the local VLM report endpoint without any image generation."""

from __future__ import annotations

import json
import sys
import urllib.request


def main() -> int:
    payload = {
        "job": {
            "kunde": "Testkunde",
            "addr": "Testveien 1",
            "ledId": "L-001",
            "fraKum": "K1",
            "tilKum": "K2",
            "rortype": "PVC",
            "dim": "160",
            "lengde": "24",
            "operatør": "Test",
            "firma": "Rørinspektør",
            "dato": "2026-08-19",
        },
        "confirmedObs": [
            {
                "kode": "DJO",
                "grad": 3,
                "klokke": "3",
                "merknad": "Forskjøvet skjøt",
                "avstand": 12.4,
            }
        ],
    }
    request = urllib.request.Request(
        "http://127.0.0.1:8001/generate-report",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=240) as response:
        data = json.loads(response.read().decode("utf-8"))
    report = data.get("report", "")
    if not isinstance(report, str) or not report.strip():
        raise ValueError(f"Mangler rapporttekst: {data}")
    # Keep the smoke-test log readable in Windows' legacy console encoding.
    print(json.dumps({"report": report}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
