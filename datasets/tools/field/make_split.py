"""Write a group-aware field split (field-split-0.1) from a human-authored split definition.

    python datasets/tools/field/make_split.py --manifest MANIFEST.jsonl --definition SPLIT.yaml --out SPLIT.jsonl

Definition (YAML), written by a person before any model output is looked at:

    format: field-split-definition-0.1
    split_id: field-pilot-v0.1-locked-1
    unit: site_id                 # site_id (preferred) | load_id | capture_session_id
    default: locked_eval          # split for groups not listed below
    assignments: {}               # optional, e.g. {site-P04: dev}
    rationale: <why these groups>

Whole groups are assigned, never single images. Images that are not evaluation-eligible (missing site / session /
sequence, or permission not granted) go to ``excluded`` with the reason. Output is deterministic; never overwritten.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fieldlib as fl  # noqa: E402

UNITS = ("site_id", "load_id", "capture_session_id")


def make_split(rows: list[dict], d: dict) -> list[dict]:
    if d.get("format") != "field-split-definition-0.1" or d.get("unit") not in UNITS or \
            d.get("default") not in fl.SPLITS or not d.get("split_id"):
        raise ValueError("invalid split definition (format, split_id, unit, default)")
    assignments = d.get("assignments") or {}
    if any(v not in fl.SPLITS for v in assignments.values()):
        raise ValueError(f"assignment values must be in {fl.SPLITS}")
    unit = d["unit"]
    out = []
    for r in sorted(rows, key=lambda r: r["image_id"]):
        ok, reasons = fl.eval_eligible(r)
        g = r.get(unit)
        if not ok or g is None:
            out.append({"format": fl.SPLIT_FORMAT, "split_id": d["split_id"], "image_id": r["image_id"],
                        "split": "excluded", "unit": unit, "group": g,
                        "reason": ",".join(reasons) or f"{unit}_missing"})
            continue
        out.append({"format": fl.SPLIT_FORMAT, "split_id": d["split_id"], "image_id": r["image_id"],
                    "split": assignments.get(g, d["default"]), "unit": unit, "group": g})
    unknown = set(assignments) - {r.get(unit) for r in rows}
    if unknown:
        raise ValueError(f"assignments name groups not in the manifest: {sorted(unknown)}")
    return out


def main(argv: list[str] | None = None) -> int:
    import yaml
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--definition", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    rows = list(fl.read_jsonl(a.manifest))
    out = make_split(rows, yaml.safe_load(a.definition.read_text(encoding="utf-8")))
    fl.write_new(a.out, "".join(json.dumps(r, sort_keys=True) + "\n" for r in out))
    counts = {s: sum(r["split"] == s for r in out) for s in fl.SPLITS}
    print(json.dumps({"split": str(a.out), "counts": counts}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
