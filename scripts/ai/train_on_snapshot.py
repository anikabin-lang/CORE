"""Run the unchanged E2 experiment on the frozen snapshot.

    python scripts/ai/train_on_snapshot.py check --snapshot-id <id>             # verifies; trains nothing
    python scripts/ai/train_on_snapshot.py run --snapshot-id <id> --seed 123    # needs approval first

Same code, configuration and CPU environment as E2 (`experiments.e2.run_e2`); only the data location
differs: every id, image and mask comes from the snapshot, which contains no test data. Records go to
`$CORE_DATA_ROOT/runs/e2-reproduction-v1.0/<new run id>/`; earlier runs and the packaged model are not touched.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from experiments import e2, records  # noqa: E402
from experiments.paths import core_data_root  # noqa: E402
from segdata import build, loader  # noqa: E402

EXPERIMENT_DIR = "e2-reproduction-v1.0"
SEEDS = (42, 123, 2026)
E2_ENVIRONMENT = {"torch": "2.14.0+cpu", "transformers": "5.17.0", "numpy": "2.5.3", "pillow": "12.3.0"}


def snapshot_paths(snapshot: Path, data_root: Path) -> e2.E2Paths:
    view = snapshot / "e2_view"
    return e2.E2Paths(view, view / "mapping.yaml", data_root, EXPERIMENT_DIR, "e2")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["check", "run"])
    ap.add_argument("--snapshot-id", required=True, help="expected id; any difference stops the run")
    ap.add_argument("--seed", type=int, choices=SEEDS, default=123)
    ap.add_argument("--snapshot", type=Path, help="default: $CORE_DATA_ROOT/datasets/" + build.SNAPSHOT_NAME)
    a = ap.parse_args(argv)
    root = core_data_root()
    snapshot = a.snapshot or root / "datasets" / build.SNAPSHOT_NAME
    verified = loader.verify_snapshot(snapshot, a.snapshot_id)
    env = records.environment()
    drift = {k: [env[k], v] for k, v in E2_ENVIRONMENT.items() if env[k] != v}
    if drift:
        print(f"environment differs from E2 (found, expected): {drift}", file=sys.stderr)
        return 2
    paths = snapshot_paths(snapshot, root)
    cfg = e2.E2Config()
    cfg = replace(cfg, train=replace(cfg.train, seed=a.seed))
    if a.command == "check":
        d = e2.dry_run(cfg, paths)
        ok = d["train_ids"] == 301 and d["val_ids"] == 65 and not d["geometry_problems"]
        print(json.dumps({"ok": ok, **verified, "counts": d["counts"], "geometry_problems": d["geometry_problems"],
                          "seed": a.seed, "runs_root": str(paths.runs_root)}, indent=1))
        return 0 if ok else 1
    code = (Path(__file__).resolve(), *sorted((REPO / "ml" / "segdata").glob("*.py")))
    rec = e2.run_e2(cfg, paths, extra_code_files=code)
    note = Path(rec["record_path"]).parent / "snapshot.json"
    note.write_text(json.dumps({**verified, "snapshot_path": str(snapshot), "seed": a.seed,
                                "checksums_sha256": e2.sha256_file(snapshot / "checksums.sha256")}, indent=1) + "\n",
                    encoding="utf-8")
    print(json.dumps({"run_id": rec["run_id"], "record": rec["record_path"], **verified,
                      "test_split_accessed": rec["test_split_accessed"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
