"""Location rules shared by CORE experiments: all artefacts live under CORE_DATA_ROOT, never in Git."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


class DataRootError(RuntimeError):
    pass


def core_data_root() -> Path:
    raw = os.environ.get("CORE_DATA_ROOT")
    if not raw:
        raise DataRootError("CORE_DATA_ROOT is not set; refusing to choose a location")
    root = Path(raw).resolve()
    try:
        root.relative_to(REPO_ROOT)
    except ValueError:
        return root
    raise DataRootError(f"CORE_DATA_ROOT ({root}) is inside the repository ({REPO_ROOT})")
