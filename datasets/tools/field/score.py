"""Score frozen blind predictions against frozen field annotations (FIELD_VALIDATION_PROTOCOL.md §11 step 8, §13).

    python datasets/tools/field/score.py --dataset-freeze DS.json --prediction-freeze PRED.json [--out REPORT.json]

Refuses to run unless both freeze records still verify, the prediction freeze was made against this dataset freeze,
and it is later than it. Uses only the frozen evaluation mapping (no thresholds, no remapping, no tuning).

Output: a rectangular confusion matrix (ground-truth row x model class, pixels) per image and pooled; per-class
IoU / precision / recall for supported classes in two labelled variants; what the model predicts on out-of-taxonomy,
review and scene rows; visible-area composition TVD with its unavoidable floor; group-bootstrap intervals.
Visible area only; never mass. Says nothing about hazards.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fieldlib as fl  # noqa: E402
import freeze as fz  # noqa: E402
import validate as fv  # noqa: E402

TOOL_VERSION = "field-score-0.1"
NCLS = 11  # mask values 0..10


def row_key(rg: dict) -> str:
    lab, attrs = rg["label"], rg.get("attributes") or {}
    if lab == "concrete":
        return f"concrete|{attrs.get('cementitious_subtype', 'unspecified')}"
    sub = fl.SUBTYPE_ATTRIBUTES.get(lab)
    return f"{lab}|{attrs[sub[0]]}" if sub and sub[0] in attrs else lab


def image_matrix(ref: dict, mask: np.ndarray, excluded: set[str]) -> dict[str, np.ndarray]:
    regions = [{**rg, "label": row_key(rg)} for rg in ref["regions"]]
    keys = sorted({rg["label"] for rg in regions})
    lab, _ = fl.rasterize(regions, ref["image_width"], ref["image_height"], keys)
    out = {}
    for i, k in enumerate(keys, start=1):
        if k.split("|")[0] in excluded:
            continue
        sel = lab == i
        if sel.any():
            out[k] = np.bincount(mask[sel].astype(np.int64), minlength=NCLS)[:NCLS].astype(np.float64)
    return out


class Scorer:
    def __init__(self, mapping: dict, rows: list[str], sufficient: set[str]):
        m = mapping
        self.ids = {name: int(sid) for sid, name in m["model"]["classes"].items()}
        self.material = list(m["supported_material"])
        self.supported = self.material + list(m["supported_non_material"])
        self.scored_primary = set(self.supported + m["partially_supported"] + m["out_of_taxonomy"] + m["review"] +
                                  m["scene_non_material"])
        self.comp_excl = set(m["composition_excludes"])
        self.rows = rows
        self.prim = np.array([r.split("|")[0] for r in rows])
        self.metric_classes = [c for c in self.material if c in sufficient]
        self.mat_ids = [self.ids[c] for c in self.material]

    def rows_of(self, labels) -> np.ndarray:
        return np.isin(self.prim, list(labels))

    def per_class(self, P: np.ndarray) -> dict[str, dict]:
        """P: rows x NCLS pooled pixel counts."""
        out = {}
        sup, scored = self.rows_of(self.supported), self.rows_of(self.scored_primary)
        for c in self.supported:
            rc, j = self.rows_of([c]), self.ids[c]
            gt = P[rc].sum()
            tp = P[rc, j].sum()
            fp_a = P[sup & ~rc, j].sum()
            fp_b = P[scored & ~rc, j].sum()
            out[c] = {"gt_pixels": float(gt), "tp": float(tp),
                      "recall": tp / gt if gt else None,
                      "precision_A": tp / (tp + fp_a) if tp + fp_a else None,
                      "precision_B": tp / (tp + fp_b) if tp + fp_b else None,
                      "iou_A": tp / (gt + fp_a) if gt + fp_a else None,
                      "iou_B": tp / (gt + fp_b) if gt + fp_b else None}
        return out

    def summary(self, P: np.ndarray) -> dict[str, float | None]:
        pc = self.per_class(P)
        out: dict[str, float | None] = {}
        for v in ("A", "B"):
            vals = [pc[c][f"iou_{v}"] for c in self.metric_classes]
            out[f"miou_{v}"] = float(np.mean(vals)) if vals and all(x is not None and pc[c]["gt_pixels"] > 0
                                                                     for x, c in zip(vals, self.metric_classes)) else None
        mat = self.rows_of(self.material)
        gt = P[mat].sum()
        out["material_pixel_accuracy_A"] = sum(pc[c]["tp"] for c in self.material) / gt if gt else None
        bg = self.rows_of(["ignore_background"])
        out["scene_predicted_as_material"] = P[bg][:, self.mat_ids].sum() / P[bg].sum() if P[bg].sum() else None
        oot = self.rows_of(["masonry_brick", "masonry_block_other", "tile_ceramic", "natural_stone", "metal_nonferrous",
                            "insulation", "paper_cardboard", "glass", "bituminous", "mixed", "unknown",
                            "metal_unspecified", "plastic_unspecified"])
        tot = P[self.rows_of(self.scored_primary - {"ignore_background", "ignore_container"})].sum()
        out["share_of_load_pixels_out_of_taxonomy_or_review"] = P[oot].sum() / tot if tot else None
        return out

    def composition(self, M: np.ndarray) -> dict[str, float] | None:
        """One image (rows x NCLS). TVD between GT and predicted visible-area composition in the load region."""
        load = self.rows_of(self.scored_primary - self.comp_excl)
        n = M[load].sum()
        if not n:
            return None
        gt = {c: M[self.rows_of([c]) & load].sum() / n for c in self.material}
        gt["_other_ground_truth"] = 1 - sum(gt.values())
        pr = {c: M[load][:, self.ids[c]].sum() / n for c in self.material}
        pr["_predicted_container"] = M[load][:, self.ids["ignore_container"]].sum() / n
        keys = set(gt) | set(pr)
        tvd = 0.5 * sum(abs(gt.get(k, 0) - pr.get(k, 0)) for k in keys)
        return {"tvd": float(tvd), "unavoidable_floor": float(gt["_other_ground_truth"]), "load_pixels": float(n)}


def bootstrap(sc: Scorer, T: np.ndarray, comp: list[dict | None], groups: list[str], reps: int, seed: int) -> dict:
    ug = sorted(set(groups))
    gi = np.array([ug.index(g) for g in groups])
    rng = np.random.Generator(np.random.PCG64(seed))
    draws = rng.integers(0, len(ug), size=(reps, len(ug)))
    W = np.stack([np.bincount(d, minlength=len(ug)) for d in draws])[:, gi].astype(np.float64)  # reps x images
    tv = np.array([c["tvd"] if c else np.nan for c in comp])
    keys = ["miou_A", "miou_B", "material_pixel_accuracy_A", "scene_predicted_as_material"]
    vals: dict[str, list] = defaultdict(list)
    for w in W:
        s = sc.summary(np.tensordot(w, T, axes=1))
        for k in keys:
            vals[k].append(s[k])
        ok = ~np.isnan(tv) & (w > 0)
        vals["tvd_image_macro"].append(float(np.average(tv[ok], weights=w[ok])) if ok.any() else None)
    out = {}
    for k, v in vals.items():
        a = np.array([x for x in v if x is not None], dtype=float)
        out[k] = {"ci95": [float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))] if len(a) else None,
                  "replicates_used": int(len(a)), "replicates_excluded": int(reps - len(a))}
    return {"unit_groups": len(ug), "replicates": reps, "seed": seed, "metrics": out}


def score(ds: dict, pred: dict) -> dict[str, Any]:
    for rec in (ds, pred):
        probs = fz.verify_record(rec)
        if probs:
            raise SystemExit(f"{rec['kind']} does not verify: {probs[:5]}")
    if pred.get("dataset_freeze_digest") != ds["digest"] or not pred["utc"] > ds["utc"]:
        raise SystemExit("prediction freeze was not made against (and after) this dataset freeze")
    pin = fz.pinned_model(ds)
    if pred["files"].get("package/head.safetensors", {}).get("sha256") != pin["head_sha256"]:
        raise SystemExit("prediction freeze is not for the pinned model")
    run = json.loads(Path(pred["files"]["predictions/run.json"]["path"]).read_text(encoding="utf-8"))
    if run.get("roi_used") is not False or run.get("annotations_opened") is not False:
        raise SystemExit("inference run was not blind and ROI-free")
    f = {k: Path(v["path"]) for k, v in ds["files"].items()}
    mapping = yaml.safe_load(f["evaluation_mapping"].read_text(encoding="utf-8"))
    rows = list(fl.read_jsonl(f["manifest"]))
    by_id = {r["image_id"]: r for r in rows}
    split = {s["image_id"]: s["split"] for s in fl.read_jsonl(f["split"])}
    anns = [(k, json.loads(p.read_text(encoding="utf-8"))) for k, p in f.items() if k.startswith("annotations/")]
    refs = fv.check_annotations(rows, anns, fl.Report())
    masks = {k.split("/")[1]: Path(v["path"]) for k, v in pred["files"].items()
             if k.startswith("predictions/") and k.endswith("_mask.png")}
    excluded = set(mapping["excluded"])
    per_image, missing = {}, []
    for iid in sorted(i for i, s in split.items() if s == "locked_eval"):
        ref = (refs.get(iid) or {}).get("reference")
        if ref is None or iid not in masks:
            missing.append(iid)
            continue
        mask = np.asarray(Image.open(masks[iid]))
        if mask.shape != (ref["image_height"], ref["image_width"]):
            raise SystemExit(f"{iid}: mask {mask.shape} does not match annotation frame")
        per_image[iid] = image_matrix(ref, mask, excluded)
    all_rows = sorted({k for m in per_image.values() for k in m})
    ids = sorted(per_image)
    T = np.zeros((len(ids), len(all_rows), NCLS))
    for a, iid in enumerate(ids):
        for k, v in per_image[iid].items():
            T[a, all_rows.index(k)] = v
    cov = ds["coverage"]["classes"]
    sufficient = {c for c, v in cov.items() if v["status"] == "sufficient_provisional"}
    sc = Scorer(mapping, all_rows, sufficient)
    P = T.sum(0) if len(ids) else np.zeros((0, NCLS))
    comp = [sc.composition(T[a]) for a in range(len(ids))]
    unit = ds["coverage"]["group_unit"]
    groups = [str(by_id[i].get(unit) or by_id[i].get("capture_session_id")) for i in ids]
    bs = mapping["metrics"]["bootstrap"]
    pc = sc.per_class(P) if len(ids) else {}
    for c, v in pc.items():
        v["coverage_status"] = cov.get(c, {}).get("status")
        if c not in sufficient:
            for k in ("recall", "precision_A", "precision_B", "iou_A", "iou_B"):
                v[k] = None                         # counts only below the coverage threshold
    names = {int(k): v for k, v in mapping["model"]["classes"].items()}
    rows_out = {r: {names.get(j, str(j)): float(P[i, j]) for j in range(NCLS) if P[i, j]} for i, r in enumerate(all_rows)}
    tv = [c for c in comp if c]
    return {
        "tool_version": TOOL_VERSION, "utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "dataset_freeze_digest": ds["digest"], "prediction_freeze_digest": pred["digest"],
        "mapping_version": mapping["version"], "images_scored": len(ids), "images_missing_reference_or_mask": missing,
        "group_unit": unit, "site_generalisation_assessable": unit == "site_id",
        "summary": sc.summary(P) if len(ids) else {},
        "per_class": pc, "confusion_rows_pixels": rows_out,
        "composition": {"tvd_image_macro": float(np.mean([c["tvd"] for c in tv])) if tv else None,
                        "unavoidable_floor_image_macro": float(np.mean([c["unavoidable_floor"] for c in tv])) if tv else None,
                        "per_image": dict(zip(ids, comp))},
        "bootstrap": bootstrap(sc, T, comp, groups, bs["replicates"], bs["seed"]) if len(ids) > 1 else None,
        "per_image_rows_pixels": {iid: {k: v.tolist() for k, v in m.items()} for iid, m in per_image.items()},
        "notes": ["visible-area only; never mass, volume or tonnage",
                  "out-of-taxonomy rows show what the model calls unsupported materials; they are not accuracy",
                  "no hazard is detected or excluded by this model",
                  "CDW-Seg test split not used (test_split_accessed: false)"],
        "test_split_accessed": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset-freeze", required=True, type=Path)
    ap.add_argument("--prediction-freeze", required=True, type=Path)
    ap.add_argument("--field-root")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    out = score(json.loads(a.dataset_freeze.read_text("utf-8")), json.loads(a.prediction_freeze.read_text("utf-8")))
    dest = a.out or fl.field_root(a.field_root) / "reports" / f"field-eval-{out['utc']}.json"
    fl.write_new(dest, json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"report": str(dest), "summary": out["summary"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
