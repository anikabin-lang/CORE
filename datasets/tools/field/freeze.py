"""Freeze records for the blind field evaluation (FIELD_VALIDATION_PROTOCOL.md §11, steps 3, 4 and 7).

    python datasets/tools/field/freeze.py dataset --manifest M.jsonl --annotations DIR --split S.jsonl
           --mapping evaluation_mapping.yaml [--field-root DIR] [--out-dir DIR]
    python datasets/tools/field/freeze.py predictions --dataset-freeze F.json --pred-dir DIR --package PKG
    python datasets/tools/field/freeze.py verify FREEZE.json

``dataset`` re-runs the validator and refuses to freeze if it reports any error. The record holds the SHA-256 of the
manifest, every annotation file, the split file and the evaluation mapping, plus one order-independent digest.
``predictions`` hashes every file the blind inference run wrote together with the model package hashes, and records
the dataset-freeze digest it was produced against. ``verify`` recomputes every hash. Records are never overwritten.
Default location: <field-root>/provenance/freezes/ (outside Git).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fieldlib as fl  # noqa: E402
import validate as fv  # noqa: E402


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def dataset_freeze(manifest: Path, ann_dir: Path, split: Path, mapping: Path, field_root: Path) -> dict[str, Any]:
    rows = list(fl.read_jsonl(manifest))
    val = fv.validate(rows, field_root / "original" / "images", field_root, ann_dir, split)
    if val["summary"]["error"]:
        raise SystemExit(f"validation reports {val['summary']['error']} error(s); fix them before freezing")
    files = {"manifest": manifest, "split": split, "evaluation_mapping": mapping}
    files.update({f"annotations/{p.relative_to(ann_dir).as_posix()}": p for p in sorted(ann_dir.rglob("*.json"))})
    digest, hashes = fl.digest_files(files)
    split_rows = list(fl.read_jsonl(split))
    return {"kind": "dataset_freeze", "format": "field-freeze-0.1", "utc": _utc(), "digest": digest,
            "files": {k: {"path": str(Path(files[k]).resolve()), "sha256": h} for k, h in hashes.items()},
            "split_id": split_rows[0]["split_id"] if split_rows else None,
            "counts": {s: sum(r["split"] == s for r in split_rows) for s in fl.SPLITS},
            "validation_summary": val["summary"], "coverage": val["coverage"],
            "rule": "nothing listed here may change after this record; any change needs a new freeze and must be "
                    "reported, and a freeze made after predictions were inspected is not blind"}


def prediction_freeze(dataset_freeze_path: Path, pred_dir: Path, package: Path) -> dict[str, Any]:
    ds = json.loads(dataset_freeze_path.read_text(encoding="utf-8"))
    problems = verify_record(ds)
    if problems:
        raise SystemExit(f"dataset freeze no longer matches: {problems[:5]}")
    check_predictions(ds, pred_dir, package)
    files = {f"predictions/{p.relative_to(pred_dir).as_posix()}": p for p in sorted(pred_dir.rglob("*")) if p.is_file()}
    files.update({f"package/{n}": package / n for n in ("SHA256SUMS", "model.json", "head.safetensors")})
    files["dataset_freeze"] = dataset_freeze_path
    digest, hashes = fl.digest_files(files)
    return {"kind": "prediction_freeze", "format": "field-freeze-0.1", "utc": _utc(), "digest": digest,
            "dataset_freeze_digest": ds["digest"], "dataset_freeze_utc": ds["utc"],
            "files": {k: {"path": str(Path(files[k]).resolve()), "sha256": h} for k, h in hashes.items()}}


def pinned_model(ds: dict) -> dict:
    import yaml
    return yaml.safe_load(Path(ds["files"]["evaluation_mapping"]["path"]).read_text(encoding="utf-8"))["model"]


def check_predictions(ds: dict, pred_dir: Path, package: Path) -> None:
    """Refuse unless the package and every prediction are from the pinned model and the run was blind."""
    pin = pinned_model(ds)
    if fl.sha256_file(package / "head.safetensors") != pin["head_sha256"]:
        raise SystemExit("package head.safetensors is not the pinned model head")
    run_p = pred_dir / "run.json"
    if not run_p.is_file():
        raise SystemExit("run.json missing from the prediction directory")
    run = json.loads(run_p.read_text(encoding="utf-8"))
    if run.get("roi_used") is not False or run.get("annotations_opened") is not False or \
            run.get("dataset_freeze_digest") != ds["digest"]:
        raise SystemExit("run record is not a blind, ROI-free run against this dataset freeze")
    reports = sorted(pred_dir.rglob("*_prediction.json"))
    if len(reports) != len(run.get("images", [])):
        raise SystemExit("number of prediction reports differs from the run record")
    for p in reports:
        m = json.loads(p.read_text(encoding="utf-8")).get("model", {})
        if m.get("head_sha256") != pin["head_sha256"] or \
                m.get("backbone", {}).get("checkpoint_sha256") != pin["backbone_checkpoint_sha256"]:
            raise SystemExit(f"{p.name}: produced by a different model")


def verify_record(rec: dict) -> list[str]:
    probs = []
    for k, v in rec["files"].items():
        p = Path(v["path"])
        if not p.is_file():
            probs.append(f"{k}: missing")
        elif fl.sha256_file(p) != v["sha256"]:
            probs.append(f"{k}: changed")
    return probs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dataset")
    d.add_argument("--manifest", required=True, type=Path)
    d.add_argument("--annotations", required=True, type=Path)
    d.add_argument("--split", required=True, type=Path)
    d.add_argument("--mapping", required=True, type=Path)
    d.add_argument("--field-root")
    d.add_argument("--out-dir", type=Path)
    p = sub.add_parser("predictions")
    p.add_argument("--dataset-freeze", required=True, type=Path)
    p.add_argument("--pred-dir", required=True, type=Path)
    p.add_argument("--package", required=True, type=Path)
    p.add_argument("--field-root")
    p.add_argument("--out-dir", type=Path)
    v = sub.add_parser("verify")
    v.add_argument("record", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "verify":
        probs = verify_record(json.loads(a.record.read_text(encoding="utf-8")))
        print(json.dumps({"verified": not probs, "problems": probs}, indent=1))
        return 1 if probs else 0
    root = fl.field_root(a.field_root)
    out_dir = a.out_dir or root / "provenance" / "freezes"
    rec = dataset_freeze(a.manifest, a.annotations, a.split, a.mapping, root) if a.cmd == "dataset" else \
        prediction_freeze(a.dataset_freeze, a.pred_dir, a.package)
    dest = out_dir / f"{rec['kind'].replace('_', '-')}-{rec['utc']}.json"
    fl.write_new(dest, json.dumps(rec, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"record": str(dest), "digest": rec["digest"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
