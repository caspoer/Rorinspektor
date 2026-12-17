"""Fingerprint the preprocessing actually used by the benchmark.

The identity is deliberately conservative: changing the implementation or a
relevant runtime version requires a fresh human review and embedding cache.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from pathlib import Path
from typing import Any

from . import dataset
from .core import file_sha256


def preprocessing_identity(preprocessing: dict[str, Any]) -> dict[str, Any]:
    try:
        import numpy
        import PIL
        from PIL import features
        import torch
    except ImportError as exc:
        raise RuntimeError("Kan ikke identifisere preprocessing: torch, NumPy og Pillow må være installert lokalt.") from exc

    implementation = Path(dataset.__file__).resolve()
    identity = {
        "schema": "ml002-preprocessing-identity-v1",
        "config": preprocessing,
        "dataset_py_sha256": file_sha256(implementation),
        "runtime": {
            "python": sys.version,
            "system": platform.system(),
            "machine": platform.machine(),
            "numpy": str(numpy.__version__),
            "pillow": str(PIL.__version__),
            "pillow_jpeg_codec": features.version_codec("jpg"),
            "torch": str(torch.__version__),
        },
    }
    encoded = json.dumps(identity, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {**identity, "fingerprint": hashlib.sha256(encoded).hexdigest()}
