"""Inter-annotator agreement between independent passes (ANNOTATION_GUIDE.md §9.3; PILOT_CALIBRATION_PROCEDURE.md §5).

    python datasets/tools/field/agreement.py --annotations DIR --manifest M.jsonl [--out REPORT.json]

For every image that has a primary and an independent pass by different annotators, using each annotator's ORIGINAL
draft submission (agreement is measured BEFORE review changes anything), computes on the rasterised label maps:
  - per-label pixel IoU (pixels either annotator gave that label);
  - instance-count difference per label (objects, is_region=false);
  - mixed/unknown agreement: share of pixels labelled mixed or unknown by either annotator on which both agree;
  - hazard-flag disagreement: images where the set of flags used differs (always goes to adjudication).
Aggregates per label and per site. Thresholds are the guide's PROVISIONAL values (IoU 0.70; mixed/unknown
disagreement 20%) and are reported as "flag for review", never as a pass/fail of an annotator. With no pairs, the
report says so and contains no numbers: agreement is never claimed without real independent annotations.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fieldlib as fl  # noqa: E402

PROVISIONAL = {"min_class_iou": 0.70, "max_mixed_unknown_disagreement": 0.20}
LABELS = list(fl.REGION_LABELS)


def latest_passes(anns: list[dict]) -> dict[str, dict[str, dict]]:
    """Per image and pass, the annotator's ORIGINAL submission: the earliest draft revision of the chain (falling back
    to the earliest revision). Reviewed revisions contain the reviewer's corrections, so they would no longer be
    independent (found in the CVAT UI acceptance test, CVAT_ACCEPTANCE_REPORT.md section 3)."""
    out: dict[str, dict[str, dict]] = defaultdict(dict)
    for a in anns:
        p = a.get("annotation_pass")
        if p not in ("primary", "independent"):
            continue
        key = (a.get("review_status") != "draft", a["revision"])
        cur = out[a["image_id"]].get(p)
        if cur is None or key < (cur.get("review_status") != "draft", cur["revision"]):
            out[a["image_id"]][p] = a
    return out


def pair_stats(a: dict, b: dict) -> dict:
    w, h = a["image_width"], a["image_height"]
    la, _ = fl.rasterize(a["regions"], w, h, LABELS)
    lb, _ = fl.rasterize(b["regions"], w, h, LABELS)
    per = {}
    for k, name in enumerate(LABELS, start=1):
        ma, mb = la == k, lb == k
        union = int((ma | mb).sum())
        if union:
            per[name] = {"intersection": int((ma & mb).sum()), "union": union}
    mu = [LABELS.index("mixed") + 1, LABELS.index("unknown") + 1]
    either = np.isin(la, mu) | np.isin(lb, mu)
    agree = either & (la == lb)
    inst = {}
    for name in LABELS:
        ca = len({r.get("instance_id") or r["region_id"] for r in a["regions"] if r["label"] == name and r.get("is_region") is False})
        cb = len({r.get("instance_id") or r["region_id"] for r in b["regions"] if r["label"] == name and r.get("is_region") is False})
        if ca or cb:
            inst[name] = ca - cb
    flags_a = sorted({f for r in a["regions"] for f in r.get("hazard_flags") or []})
    flags_b = sorted({f for r in b["regions"] for f in r.get("hazard_flags") or []})
    return {"per_label": per, "mixed_unknown_pixels": int(either.sum()), "mixed_unknown_agree": int(agree.sum()),
            "instance_count_difference": inst, "hazard_flags": [flags_a, flags_b],
            "hazard_disagreement": flags_a != flags_b}


def agreement(anns: list[dict], rows: list[dict]) -> dict:
    site = {r["image_id"]: r.get("site_id") for r in rows}
    pairs = []
    for iid, ps in sorted(latest_passes(anns).items()):
        if "primary" in ps and "independent" in ps and ps["primary"]["annotator_id"] != ps["independent"]["annotator_id"]:
            st = pair_stats(ps["primary"], ps["independent"])
            st["submissions"] = [(ps[k].get("submission") or {}).get("submission_id") or f"{ps[k]['annotation_id']}.r{ps[k]['revision']}"
                                 for k in ("primary", "independent")]
            pairs.append((iid, st))
    if not pairs:
        return {"pairs": 0, "status": "no independent double annotations; no agreement can be reported",
                "thresholds_provisional": PROVISIONAL}
    tot: dict[str, Counter] = defaultdict(Counter)
    by_site: dict[str, Counter] = defaultdict(Counter)
    mu = Counter()
    for iid, s in pairs:
        for name, c in s["per_label"].items():
            tot[name].update(c)
            by_site[str(site.get(iid))].update(c)
        mu.update({"pixels": s["mixed_unknown_pixels"], "agree": s["mixed_unknown_agree"]})
    per_label = {n: {"iou": round(c["intersection"] / c["union"], 4), "images": sum(n in s["per_label"] for _, s in pairs),
                     "flag_for_review": c["intersection"] / c["union"] < PROVISIONAL["min_class_iou"]}
                 for n, c in sorted(tot.items())}
    mud = None if not mu["pixels"] else round(1 - mu["agree"] / mu["pixels"], 4)
    return {"pairs": len(pairs), "sites": len({site.get(i) for i, _ in pairs}),
            "per_label": per_label,
            "per_site_pixel_iou_all_labels": {k: round(c["intersection"] / c["union"], 4) for k, c in sorted(by_site.items())},
            "mixed_unknown_disagreement": mud,
            "mixed_unknown_flag_for_review": mud is not None and mud > PROVISIONAL["max_mixed_unknown_disagreement"],
            "hazard_disagreement_images": [i for i, s in pairs if s["hazard_disagreement"]],
            "pairs_used": {i: s["submissions"] for i, s in pairs},
            "instance_count_difference": {i: s["instance_count_difference"] for i, s in pairs
                                          if any(s["instance_count_difference"].values())},
            "thresholds_provisional": PROVISIONAL,
            "caveat": "pilot calibration only; small samples; thresholds are provisional (guide §9.4)"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--annotations", required=True, type=Path)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    anns = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(a.annotations.rglob("*.json"))]
    rep = agreement(anns, list(fl.read_jsonl(a.manifest)))
    text = json.dumps(rep, indent=1, sort_keys=True) + "\n"
    if a.out:
        fl.write_new(a.out, text)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
