"""Make ML-002's package importable for direct unittest discovery.

`python -m unittest discover -s experiments/ml002_transfer_learning/tests`
starts from the repository root, while the package itself intentionally lives
inside the isolated experiment directory.  Tests import this tiny bootstrap
before the package so both that command and discovery from the experiment
directory are supported without changing the repository's global import path.
"""

from __future__ import annotations

import sys
from pathlib import Path


EXPERIMENT_ROOT = Path(__file__).resolve().parents[1]
if str(EXPERIMENT_ROOT) not in sys.path:
    sys.path.insert(0, str(EXPERIMENT_ROOT))
