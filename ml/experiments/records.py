"""Experiment run records: identity, provenance, environment and code/content hashes.

HEAD alone does not reproduce a run while work is uncommitted, so the record also stores the
sha256 of every code file the run imports and of every data-definition file it reads, plus a
dirty-tree hash that covers tracked changes AND untracked files.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .paths import REPO_ROOT

REQUIRED_KEYS = (
    "run_id", "utc_started", "utc_finished", "duration_seconds", "experiment_id", "dataset", "split", "taxonomy_version",
    "model", "preprocessing", "feature_cache", "training", "selection_rule", "environment", "device", "metrics",
    "artifacts", "git", "code_hashes", "input_hashes", "test_split_accessed", "test_access_log", "status",
)


def new_run_id(experiment_id: str) -> str:
    return f"{experiment_id.lower()}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def file_hashes(paths: list[Path], base: Path = REPO_ROOT) -> dict[str, str]:
    out = {}
    for p in sorted(Path(x) for x in paths):
        try:
            key = p.resolve().relative_to(base).as_posix()
        except ValueError:
            key = p.name
        out[key] = sha256_bytes(p.read_bytes())
    return out


def _git(*args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, timeout=60)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def git_state() -> dict[str, Any]:
    head = (_git("rev-parse", "HEAD") or "").strip() or None
    status = _git("status", "--porcelain", "--untracked-files=all") or ""
    diff = _git("diff", "HEAD", "--binary") or ""
    untracked = sorted(l[3:] for l in status.splitlines() if l.startswith("?? ") and "__pycache__" not in l)
    h = hashlib.sha256(diff.encode())
    for rel in untracked:
        p = REPO_ROOT / rel
        if p.is_file():
            h.update(rel.encode() + b"\0" + p.read_bytes())
    return {"commit": head, "dirty": bool(status.strip()), "dirty_tree_sha256": h.hexdigest(),
            "untracked_files": len(untracked), "modified_files": sum(1 for l in status.splitlines() if not l.startswith("??"))}


def environment() -> dict[str, Any]:
    import numpy
    import PIL
    import torch
    import torchvision
    import transformers
    return {"python": sys.version.split()[0], "platform": platform.platform(),
            "torch": torch.__version__, "torchvision": torchvision.__version__, "numpy": numpy.__version__,
            "pillow": PIL.__version__, "transformers": transformers.__version__,
            "torch_num_threads": torch.get_num_threads(), "cuda_available": torch.cuda.is_available(),
            "deterministic_algorithms": torch.are_deterministic_algorithms_enabled()}


def make_run_dir(root: Path, run_id: str) -> Path:
    d = Path(root) / run_id
    d.mkdir(parents=True, exist_ok=False)  # never overwrite a previous run
    return d


def write_record(run_dir: Path, record: dict[str, Any]) -> Path:
    missing = [k for k in REQUIRED_KEYS if k not in record]
    if missing:
        raise ValueError(f"run record missing keys: {missing}")
    if record["test_split_accessed"] is not False:
        raise ValueError("E2 run records must state test_split_accessed: false")
    p = Path(run_dir) / "run.json"
    if p.exists():
        raise FileExistsError(p)
    tmp = p.with_suffix(".json.part")
    tmp.write_text(json.dumps(record, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return p
