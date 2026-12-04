"""Applies the preregistered E5 comparisons and adoption rule to the completed runs.

    python scripts/ai/decide_e5.py          # needs all nine arm/seed results

Reads saved per-image results only (E2 seed 123 from the grouped-CV run); trains nothing. Writes
`runs/e5-nonlinear-head-v0.1/results/` and refuses to overwrite it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))
sys.path.insert(0, str(REPO / "scripts" / "ai"))

from evaluation import bootstrap as bs  # noqa: E402
from experiments import e5, e5_decision as dc, grouped_cv  # noqa: E402
from experiments.paths import core_data_root  # noqa: E402
from run_e5 import completed, frozen  # noqa: E402


def load_json(p: Path):
    return json.loads(p.read_text("utf-8"))


def unit_dirs(root: Path, out: Path) -> dict:
    units = {("e2", 123): e5.cv_run_dir(root)}
    for arm, seed in e5.UNITS:
        done = completed(out, arm, seed)
        if len(done) != 1:
            raise SystemExit(f"{arm} seed {seed}: {len(done)} completed runs; the rule needs exactly one (not adopted if missing)")
        units[(arm, seed)] = done[0]
    return units


def read_unit(path: Path, ids: list[str], names: list[str]) -> dict:
    rows, folds = {}, []
    for k in range(grouped_cv.FOLDS):
        meta = load_json(path / f"fold{k}" / "fold.json")
        per = load_json(path / f"fold{k}" / "per_image.json")
        if set(per) & set(rows):
            raise ValueError("an image has two out-of-fold predictions")
        rows.update(per)
        folds.append(meta)
    if sorted(rows) != ids:
        raise ValueError("out-of-fold predictions do not cover the development set exactly once")
    cms = np.array([rows[s]["confusion_matrix"] for s in ids], dtype=np.int64)
    comp = {s: (rows[s]["composition"] or {}).get("per_image") for s in ids}
    tvd = np.array([comp[s][0]["tvd"] if comp[s] else np.nan for s in ids])
    patch = {x: np.sum([f[f"patch_confusion_{x}"] for f in folds], axis=0) for x in ("train", "held_out")}
    return {"rows": rows, "folds": folds, "cms": cms, "tvd": tvd,
            "patch_recall": {x: dc.patch_recall(patch[x], names) for x in patch}}


def main() -> int:
    root = core_data_root()
    out = root / "runs" / e5.EXPERIMENT_DIR
    frozen(out)
    data = grouped_cv.Data(root / "datasets" / "CORE_CDW_SEGMENTATION_v1.0")
    space, ids = data.space, data.ids
    names = [c.name for c in space.scored]
    dirs = unit_dirs(root, out)
    units = {key: read_unit(path, ids, names) for key, path in dirs.items()}
    results = out / "results"
    results.mkdir()

    groups = sorted({data.rec[s]["source_group_id"] for s in ids})
    gidx = np.array([groups.index(data.rec[s]["source_group_id"]) for s in ids])
    idx = bs.group_index_matrix(len(groups), dc.REPLICATES, dc.BOOT_SEED)
    w = bs.image_weights(idx, gidx, len(groups))
    fold_of = np.array([units[("e2", 123)]["rows"][s]["fold"] for s in ids])
    for key, u in units.items():
        if any(u["rows"][s]["fold"] != f for s, f in zip(ids, fold_of)):
            raise ValueError(f"{key}: fold assignment differs")
    support = {n: len({gidx[j] for j in range(len(ids)) if units[("e2", 123)]["cms"][j, i].sum() > 0})
               for i, n in enumerate(names)}

    per_unit = {}
    for (arm, seed), u in units.items():
        m = dc.pooled_metrics(u["cms"], u["tvd"], space)
        folds = {}
        for k in range(grouped_cv.FOLDS):
            sel = fold_of == k
            folds[k] = dc.pooled_metrics(u["cms"][sel], u["tvd"][sel], space) if sel.any() else None
        subsets = {"folds_2_to_4": fold_of >= 2, "without_fold_0": fold_of != 0, "without_fold_1": fold_of != 1,
                   "historical_val_65": np.array([data.rec[s]["split"] == "val" for s in ids])}
        run = load_json(dirs[(arm, seed)] / "run.json")
        per_unit[f"{arm}-s{seed}"] = {
            "arm": arm, "seed": seed, "pooled": m, "patch_recall": u["patch_recall"], "folds": folds,
            "subsets": {k: {"images": int(v.sum()), **dc.pooled_metrics(u["cms"][v], u["tvd"][v], space)} for k, v in subsets.items()},
            "confusion_matrix": u["cms"].sum(axis=0).tolist(),
            "final_train_loss": {f["fold"]: f["train_log"][-1]["loss"] for f in u["folds"]},
            "head_sha256": {f["fold"]: f["head_sha256"] for f in u["folds"]},
            "run_dir": str(dirs[(arm, seed)]), "duration_seconds": run["duration_seconds"],
            "peak_working_set_mib": run["resources"]["peak_working_set_mib"]}

    def arm_values(arm: str, images=None) -> dict:
        sel = np.ones(len(ids), bool) if images is None else images
        ms = {s: dc.pooled_metrics(units[(arm, s)]["cms"][sel], units[(arm, s)]["tvd"][sel], space) for s in e5.SEEDS}
        mean = lambda f: dc.mean_over_seeds({s: f(s) for s in e5.SEEDS})
        return {"miou_six": mean(lambda s: ms[s]["miou_six"]), "miou_materials8": mean(lambda s: ms[s]["miou_materials8"]),
                "tvd_mean": mean(lambda s: ms[s]["tvd_mean"]),
                "iou": {c: mean(lambda s: ms[s]["per_class"][c]["iou"]) for c in names},
                "rigid_train_recall": mean(lambda s: units[(arm, s)]["patch_recall"]["train"]["plastic_rigid"]["recall"]),
                "rigid_held_recall": mean(lambda s: units[(arm, s)]["patch_recall"]["held_out"]["plastic_rigid"]["recall"]),
                "seed_values": {k: {s: ms[s][k] for s in e5.SEEDS} for k in ("miou_six", "miou_materials8", "tvd_mean")},
                "seed_sd": {k: float(np.std([ms[s][k] for s in e5.SEEDS], ddof=1)) for k in ("miou_six", "miou_materials8", "tvd_mean")}}

    arms = {a: arm_values(a) for a in e5.ARMS}
    cms = {a: {s: units[(a, s)]["cms"] for s in e5.SEEDS} for a in e5.ARMS}
    tvds = {a: {s: units[(a, s)]["tvd"] for s in e5.SEEDS} for a in e5.ARMS}
    boot = {name: dc.paired_bootstrap(cms[a], cms[b], tvds[a], tvds[b], w, space)
            for name, a, b in (("e5_minus_e2", "e2", "e5"), ("control90_minus_e2", "e2", "control90"),
                               ("e5_minus_control90", "control90", "e5"))}
    peak = max(per_unit[f"e5-s{s}"]["peak_working_set_mib"] for s in e5.SEEDS)
    decision = dc.decide(arms["e2"], arms["e5"], arms["control90"], boot["e5_minus_e2"], boot["control90_minus_e2"],
                         support, peak)

    # dependence on the two single-group folds: criteria 1 and 3 recomputed (descriptive; decides nothing)
    dependence = {}
    for name, sel in (("folds_2_to_4", fold_of >= 2), ("without_fold_0", fold_of != 0), ("without_fold_1", fold_of != 1)):
        a, b = arm_values("e2", sel), arm_values("e5", sel)
        six, rigid = b["miou_six"] - a["miou_six"], b["iou"]["plastic_rigid"] - a["iou"]["plastic_rigid"]
        dependence[name] = {"six_gain": six, "rigid_iou_gain": rigid, "criterion_1": bool(six >= 0.010),
                            "criterion_3": bool(rigid >= 0.05)}

    # control check: its first 30 epochs must repeat the 30-epoch linear run of the same seed and fold
    prefix = {s: all(units[("control90", s)]["folds"][k]["train_log"][:30] == units[("e2", s)]["folds"][k]["train_log"]
                     for k in range(grouped_cv.FOLDS)) for s in e5.SEEDS}
    manifests = {load_json(dirs[k] / "run.json").get("feature_manifest_sha256") for k in dirs if k != ("e2", 123)}

    def dump(name: str, obj) -> None:
        (results / name).write_text(grouped_cv.dumps(obj), encoding="utf-8")

    dump("per_unit.json", per_unit)
    dump("arms.json", arms)
    dump("bootstrap.json", {"replicates": dc.REPLICATES, "seed": dc.BOOT_SEED, "groups": len(groups),
                            "index_matrix_sha256": bs.index_matrix_sha256(idx), "comparisons": boot})
    dump("decision.json", {**decision, "groups_per_class": support, "dependence_on_single_group_folds": dependence,
                           "control_first_30_epochs_equal_e2": prefix, "feature_manifests_identical": len(manifests) == 1})
    lines = ["image_id,fold,group," + ",".join(f"tvd_{a}_s{s}" for a in e5.ARMS for s in e5.SEEDS)]
    for j, sid in enumerate(ids):
        cells = ["" if np.isnan(units[(a, s)]["tvd"][j]) else f"{units[(a, s)]['tvd'][j]:.6f}" for a in e5.ARMS for s in e5.SEEDS]
        lines.append(",".join([sid, str(fold_of[j]), data.rec[sid]["source_group_id"], *cells]))
    (results / "per_image_tvd.csv").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"e5_candidate": decision["e5_candidate"],
                      "criteria": {r["criterion"]: r["passed"] for r in decision["criteria"]},
                      "under_training_finding": decision["under_training_finding"],
                      "control_prefix_ok": prefix}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
