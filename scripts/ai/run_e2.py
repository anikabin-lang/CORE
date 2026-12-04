"""CLI for experiment E2 (frozen DINOv2-S + linear head, CDW-Seg v1, train/val only).

    python scripts/ai/run_e2.py fetch-weights     # download + verify pinned DINOv2-S files (only these)
    python scripts/ai/run_e2.py verify-weights    # re-verify hashes, no network
    python scripts/ai/run_e2.py smoke             # load checkpoint, synthetic forward pass, layout probe
    python scripts/ai/run_e2.py dry-run           # split/manifest metadata counts; opens no image or mask
    python scripts/ai/run_e2.py run [--seed N]    # FULL E2 on train/val (not executed during implementation)

There is deliberately no option to select a split: the runner can only read train and val.
Requires CORE_DATA_ROOT outside the repository. Do not run with `python -I`.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from experiments import e2  # noqa: E402
from experiments.weights import download, verify_all  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["fetch-weights", "verify-weights", "smoke", "dry-run", "run"])
    ap.add_argument("--seed", type=int, default=None, help="training seed for `run` (default: config seed 0)")
    ap.add_argument("--experiment", default="E2", help="experiment id (runs go to runs/<id>): E2, E3, E4")
    ap.add_argument("--long-side", type=int, default=None, help="preprocessing long side (E3: 588)")
    ap.add_argument("--cache-name", default=None, help="feature-cache directory name (default: e2)")
    ap.add_argument("--class-weighting", default=None, choices=["inv_sqrt_freq"], help="E4 class-weighted loss")
    a = ap.parse_args(argv)
    if a.command == "fetch-weights":
        out = download()
    elif a.command == "verify-weights":
        out = verify_all()
    elif a.command == "smoke":
        out = e2.smoke()
    elif a.command == "dry-run":
        out = e2.dry_run()
    else:
        from dataclasses import replace
        cfg = e2.E2Config(experiment_id=a.experiment, cache_name=a.cache_name or "e2")
        if a.seed is not None:
            cfg = replace(cfg, train=replace(cfg.train, seed=a.seed))
        if a.long_side is not None:
            cfg = replace(cfg, preprocess=replace(cfg.preprocess, long_side=a.long_side))
        if a.class_weighting is not None:
            cfg = replace(cfg, train=replace(cfg.train, class_weighting=a.class_weighting))
        rec = e2.run_e2(cfg, extra_code_files=(Path(__file__).resolve(),))
        out = {"run_id": rec["run_id"], "record": rec["record_path"], "test_split_accessed": rec["test_split_accessed"]}
    print(json.dumps(out, indent=1, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
