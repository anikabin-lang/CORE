"""E2.1 diagnostics CLI (validation only; no training; no test access).

    python scripts/ai/run_e2_diag.py infer RUN_ID [RUN_ID ...]     # re-apply saved heads to cached val features
    python scripts/ai/run_e2_diag.py analyse DIAG_DIR [--replicates N] [--seed S]
    python scripts/ai/run_e2_diag.py compare REF_DIAG NEW_DIAG [--replicates N] [--seed S]
  Common options: --experiment E2|E3|E4  --long-side N  --cache-name NAME (must match the runs analysed)

Requires CORE_DATA_ROOT outside the repository. Do not run with `python -I`.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from experiments import e2_diag  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    def common(p):
        p.add_argument("--experiment", default="E2")
        p.add_argument("--long-side", type=int, default=None)
        p.add_argument("--cache-name", default=None)
    a1 = sub.add_parser("infer")
    a1.add_argument("run_ids", nargs="+")
    common(a1)
    a2 = sub.add_parser("analyse")
    a2.add_argument("diag_dir")
    a2.add_argument("--replicates", type=int, default=10000)
    a2.add_argument("--seed", type=int, default=20261203)
    common(a2)
    a3 = sub.add_parser("compare")
    a3.add_argument("ref_dir")
    a3.add_argument("new_dir")
    a3.add_argument("--replicates", type=int, default=10000)
    a3.add_argument("--seed", type=int, default=20261203)
    common(a3)
    a = ap.parse_args(argv)
    from dataclasses import replace
    cfg = e2_diag.E2Config(experiment_id=a.experiment, cache_name=a.cache_name or "e2")
    if a.long_side is not None:
        cfg = replace(cfg, preprocess=replace(cfg.preprocess, long_side=a.long_side))
    if a.cmd == "infer":
        print(json.dumps({"diag_dir": str(e2_diag.infer(a.run_ids, cfg))}))
    elif a.cmd == "analyse":
        r = e2_diag.analyse(Path(a.diag_dir), a.replicates, a.seed, cfg)
        print(json.dumps({"report": r.get("report_path"), "gate": r["reproduction_gate"]["passed"]}))
    else:
        import time
        res = e2_diag.paired_compare(Path(a.ref_dir), Path(a.new_dir), a.replicates, a.seed, cfg)
        out = Path(a.new_dir) / f"compare-vs-ref-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.json"
        with out.open("x", encoding="utf-8") as fh:
            fh.write(json.dumps(res, indent=1, sort_keys=True) + "\n")
        print(json.dumps({"comparison": str(out)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
