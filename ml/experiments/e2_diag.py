"""E2.1: group-aware bootstrap intervals and unannotated-area diagnostics for completed E2 runs.

Stage 1 `infer`: re-applies the SAVED selected heads of the E2 runs to CACHED validation features
(no training, no backbone load, val split only) and appends compact per-image statistics to
`per_image.jsonl` (confusion matrices, composition rows, ignored-region prediction counts). A
reproduction gate then requires the summed per-image confusion matrices and per-image composition
rows to equal the saved E2 results EXACTLY.
Stage 2 `analyse`: cluster bootstrap over inferred groups (see ml/evaluation/bootstrap.py).
Outputs go to $CORE_DATA_ROOT/runs/e2/diagnostics/<id>/ (created with exist_ok=False).
"""
from __future__ import annotations

import json
import os
import statistics
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import torch

from evaluation import SemSegEvaluator
from evaluation.bootstrap import (group_index_matrix, image_weights, index_matrix_sha256, interval,
                                  metrics_from_confusion, paired_interval, segmentation_bootstrap,
                                  weighted_image_mean)
from evaluation.diagnostics import ignored_region_predictions, summarise_ignored

from . import records
from .cache import FeatureCache
from .e2 import (E2Config, E2Paths, LinearHead, _cache_inputs, load_image, load_label_space, load_mask,
                 logits_to_mask, preprocess, read_jsonl, read_manifest_allowed, set_determinism)
from .guard import AccessLog, GuardedSplit
from .paths import REPO_ROOT
from .weights import DINOV2_SMALL, sha256_file

VAL_ONLY = frozenset({"val"})
DIAG_VERSION = "e2.1-diagnostics-0.1"


class ReproductionError(RuntimeError):
    pass


def _log(msg: str) -> None:
    import sys
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def open_val_guard(cfg: E2Config, paths: E2Paths, run_id: str) -> tuple[GuardedSplit, Path, dict]:
    import yaml
    ds_yaml = yaml.safe_load((paths.manifest_dir / "dataset.yaml").read_text("utf-8"))
    split_rows = list(read_jsonl(paths.manifest_dir / "splits" / f"{cfg.split_id}.jsonl"))
    allowed_ids = {r["source_image_id"] for r in split_rows if r["split"] in VAL_ONLY}
    guard = GuardedSplit(split_rows, read_manifest_allowed(paths.manifest_dir / "manifest.jsonl", allowed_ids),
                         AccessLog(paths.access_log), run_id=run_id, allowed=VAL_ONLY)
    return guard, paths.data_root / ds_yaml["extraction"]["files_root"], ds_yaml


def load_run(paths: E2Paths, run_id: str) -> dict:
    rec = json.loads((paths.runs_root / run_id / "run.json").read_text("utf-8"))
    if rec.get("status") != "completed" or rec.get("test_split_accessed") is not False:
        raise ValueError(f"{run_id}: not a completed, test-isolated run")
    return rec


def load_head(rec: dict, channels: int, classes: int) -> LinearHead:
    from safetensors.torch import load_file
    art = rec["artifacts"]["head_selected"]
    if sha256_file(Path(art["path"])) != art["sha256"]:
        raise ValueError(f"{rec['run_id']}: head_selected sha256 differs from run record")
    head = LinearHead(channels, classes)
    head.load_state_dict(load_file(art["path"]))
    head.eval()
    return head


def _append(path: Path, obj: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())


def infer(run_ids: list[str], cfg: E2Config = E2Config(), paths: E2Paths | None = None) -> Path:
    paths = paths or E2Paths.default(cfg)
    out_id = f"e21-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
    out_dir = paths.runs_root / "diagnostics" / out_id
    out_dir.mkdir(parents=True, exist_ok=False)
    set_determinism(0, cfg.train.num_threads)
    space = load_label_space(paths.mapping_path)
    scored_ids = np.array([c.id for c in space.scored], dtype=np.int64)
    runs = {rid: load_run(paths, rid) for rid in run_ids}
    for rid, r in runs.items():
        if r["model"]["checkpoint_sha256"] != DINOV2_SMALL.checkpoint.sha256 or r["model"]["revision"] != DINOV2_SMALL.revision:
            raise ValueError(f"{rid}: model differs from the pinned canonical checkpoint")
    heads = {rid: load_head(r, 384, len(scored_ids)) for rid, r in runs.items()}
    maj_name = next(iter(runs.values()))["metrics"]["baseline_majority_val"]["chosen"]["chosen"]
    maj_id = next(c.id for c in space.scored if c.name == maj_name)
    guard, files_root, _ = open_val_guard(cfg, paths, out_id)
    split_rows = {r["source_image_id"]: r for r in read_jsonl(paths.manifest_dir / "splits" / f"{cfg.split_id}.jsonl")
                  if r["split"] in VAL_ONLY}
    cache = FeatureCache(paths.cache_root)
    stand_in = SimpleNamespace(spec=DINOV2_SMALL, checkpoint_sha256=DINOV2_SMALL.checkpoint.sha256)
    per_image = out_dir / "per_image.jsonl"
    ids = guard.ids("val")
    for n, sid in enumerate(ids, 1):
        rec = guard.record(sid)
        img = load_image(rec, files_root)
        _, geom = preprocess(img, cfg.preprocess)
        del img
        f = cache.get(_cache_inputs(cfg, stand_in, rec["checksum_sha256"], geom, space))
        if f is None:
            raise ReproductionError(f"{sid}: cache miss; features would differ from E2")
        gt = load_mask(rec, files_root, tuple(geom["original_wh"]))
        line: dict[str, Any] = {"image_id": sid, "inferred_group": split_rows[sid]["inferred_group"], "runs": {}}
        for rid, head in heads.items():
            with torch.no_grad():
                pred = logits_to_mask(head(torch.from_numpy(f)[None])[0], geom, 14, scored_ids)
            ev = SemSegEvaluator(space)
            ev.add(sid, gt, pred)
            res = ev.result()
            comp = res["composition"]["per_image"]
            line["runs"][rid] = {"cm": res["confusion_matrix"]["counts"], "comp": comp[0] if comp else None,
                                 "ignored": ignored_region_predictions(space, gt, pred)}
            del pred, ev, res
        ev = SemSegEvaluator(space)
        ev.add(sid, gt, np.full(gt.shape, maj_id, dtype=np.int64))
        res = ev.result()
        comp = res["composition"]["per_image"]
        line["majority"] = {"cm": res["confusion_matrix"]["counts"], "comp": comp[0] if comp else None}
        _append(per_image, line)
        if n % 10 == 0 or n == len(ids):
            _log(f"val {n}/{len(ids)} (cache hits {cache.hits}, misses {cache.misses})")
    gate = reproduction_gate(per_image, runs)
    (out_dir / "reproduction_gate.json").write_text(json.dumps(gate, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    meta = {"diag_id": out_id, "version": DIAG_VERSION, "runs": run_ids, "val_images": len(ids),
            "cache": cache.stats(), "majority_class": maj_name, "guard_counts": guard.counts(),
            "guard_rejections": guard.rejections, "test_split_accessed": False, "utc": records.utc_now()}
    (out_dir / "infer_meta.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    if not gate["passed"]:
        raise ReproductionError(f"reproduction gate failed: {gate['problems'][:5]}")
    return out_dir


def reproduction_gate(per_image: Path, runs: dict[str, dict]) -> dict:
    rows = [json.loads(l) for l in per_image.read_text("utf-8").splitlines() if l.strip()]
    problems = []
    for rid, r in runs.items():
        saved = json.loads(Path(r["artifacts"]["val_result_selected"]["path"]).read_text("utf-8"))
        total = np.sum([np.array(x["runs"][rid]["cm"], dtype=np.int64) for x in rows], axis=0)
        if total.tolist() != saved["confusion_matrix"]["counts"]:
            problems.append(f"{rid}: summed confusion matrix differs from saved E2 result")
        saved_comp = {p["image_id"]: p for p in saved["composition"]["per_image"]}
        mine = {x["image_id"]: x["runs"][rid]["comp"] for x in rows if x["runs"][rid]["comp"]}
        if set(mine) != set(saved_comp):
            problems.append(f"{rid}: composition image set differs")
        for i, c in mine.items():
            s = saved_comp.get(i)
            if s and (c["tvd"] != s["tvd"] or c["mae"] != s["mae"] or c["pred_fraction"] != s["pred_fraction"]):
                problems.append(f"{rid}/{i}: composition row differs")
    maj_saved = json.loads(Path(next(iter(runs.values()))["artifacts"]["baseline_majority_val"]["path"]).read_text("utf-8"))
    maj_total = np.sum([np.array(x["majority"]["cm"], dtype=np.int64) for x in rows], axis=0)
    if maj_total.tolist() != maj_saved["confusion_matrix"]["counts"]:
        problems.append("majority: summed confusion matrix differs from saved E2 baseline")
    return {"passed": not problems, "problems": problems, "images": len(rows),
            "checks": "per-seed summed confusion matrix == saved; per-image composition tvd/mae/pred_fraction == saved; "
                      "majority summed confusion matrix == saved"}


# ============================================================================ analysis

def analyse(diag_dir: Path, replicates: int = 10000, seed: int = 20261203, cfg: E2Config = E2Config(),
            paths: E2Paths | None = None) -> dict:
    paths = paths or E2Paths.default(cfg)
    diag_dir = Path(diag_dir)
    gate = json.loads((diag_dir / "reproduction_gate.json").read_text("utf-8"))
    if not gate["passed"]:
        raise ReproductionError("refusing to analyse: reproduction gate did not pass")
    meta = json.loads((diag_dir / "infer_meta.json").read_text("utf-8"))
    rows = [json.loads(l) for l in (diag_dir / "per_image.jsonl").read_text("utf-8").splitlines() if l.strip()]
    rows.sort(key=lambda x: x["image_id"])
    space = load_label_space(paths.mapping_path)
    names = [c.name for c in space.scored]
    runs = {rid: load_run(paths, rid) for rid in meta["runs"]}
    group_names = sorted({x["inferred_group"] for x in rows})
    gidx = [group_names.index(x["inferred_group"]) for x in rows]
    idx = group_index_matrix(len(group_names), replicates, seed)
    w = image_weights(idx, gidx, len(group_names))
    n = len(rows)

    # fixed class sets from full-val GT support
    any_rid = meta["runs"][0]
    gt_tot = np.sum([np.array(x["runs"][any_rid]["cm"]).sum(axis=1) for x in rows], axis=0)
    mats_present = [nm for i, nm in enumerate(names) if space.scored[i].role == "material" and gt_tot[i] > 0]
    sel_set = [m for m in mats_present if m not in cfg.selection.exclude_classes]
    class_sets = {"material_all_present": mats_present, "material_selection_set": sel_set}
    group_support = {nm: sum(1 for g in group_names if any(np.array(x["runs"][any_rid]["cm"])[i].sum() > 0
                                                           for x in rows if x["inferred_group"] == g))
                     for i, nm in enumerate(names)}

    def comp_vec(get) -> tuple[np.ndarray, np.ndarray]:
        t = np.array([get(x)["tvd"] if get(x) else np.nan for x in rows], dtype=np.float64)
        m = np.array([get(x)["mae"] if get(x) else np.nan for x in rows], dtype=np.float64)
        return t, m

    # baselines
    base_avg = json.loads(Path(runs[any_rid]["artifacts"]["baseline_composition_val"]["path"]).read_text("utf-8"))
    avg_rows = {p["image_id"]: p for p in base_avg["composition"]["per_image"]}
    avg_tvd, avg_mae = comp_vec(lambda x: avg_rows.get(x["image_id"]))
    maj_tvd, maj_mae = comp_vec(lambda x: x["majority"]["comp"])
    maj_cms = np.array([x["majority"]["cm"] for x in rows], dtype=np.int64)
    maj_seg, maj_reps = segmentation_bootstrap(maj_cms, w, space, class_sets)
    full = np.ones(n)
    avg_tvd_b, avg_mae_b = weighted_image_mean(avg_tvd, w), weighted_image_mean(avg_mae, w)
    maj_tvd_b, maj_mae_b = weighted_image_mean(maj_tvd, w), weighted_image_mean(maj_mae, w)
    pt = lambda v: float(weighted_image_mean(v, full[None])[0])  # noqa: E731

    per_seed: dict[str, Any] = {}
    seed_reps: dict[str, dict[str, np.ndarray]] = {}
    seed_points: dict[str, dict[str, float]] = {}
    for rid in meta["runs"]:
        cms = np.array([x["runs"][rid]["cm"] for x in rows], dtype=np.int64)
        seg, reps = segmentation_bootstrap(cms, w, space, class_sets)
        tvd, mae = comp_vec(lambda x, rid=rid: x["runs"][rid]["comp"])
        tvd_b, mae_b = weighted_image_mean(tvd, w), weighted_image_mean(mae, w)
        reps["composition_tvd_mean"], reps["composition_mae_mean"] = tvd_b, mae_b
        pts = {k: v["point"] for k, v in seg.items() if k != "per_class_iou"}
        pts.update({"composition_tvd_mean": pt(tvd), "composition_mae_mean": pt(mae)})
        full_metrics = metrics_from_confusion(cms.sum(axis=0), space)
        paired = {
            "tvd_vs_training_average": paired_interval(tvd_b, avg_tvd_b, pt(tvd), pt(avg_tvd)),
            "mae_vs_training_average": paired_interval(mae_b, avg_mae_b, pt(mae), pt(avg_mae)),
            "tvd_vs_majority": paired_interval(tvd_b, maj_tvd_b, pt(tvd), pt(maj_tvd)),
            "mae_vs_majority": paired_interval(mae_b, maj_mae_b, pt(mae), pt(maj_mae)),
        }
        for k in ("miou_material_all_present", "miou_material_selection_set", "mdice_material_all_present",
                  "pixel_accuracy_material_rows"):
            paired[f"{k}_vs_majority"] = paired_interval(reps[k], maj_reps[k], seg[k]["point"], maj_seg[k]["point"])
        both = ~np.isnan(tvd) & ~np.isnan(avg_tvd)
        per_seed[rid] = {
            "seed": runs[rid]["training"]["seed"], "selected_epoch": runs[rid]["selection"]["selected_epoch"],
            "head_sha256": runs[rid]["artifacts"]["head_selected"]["sha256"],
            "segmentation": seg,
            "composition": {"tvd_mean": interval(tvd_b, pt(tvd)), "mae_mean": interval(mae_b, pt(mae))},
            "paired": paired,
            "images_head_better_than_training_average": int((tvd[both] < avg_tvd[both]).sum()),
            "images_compared": int(both.sum()),
            "harness_equivalence_check": full_metrics["summary"]["miou_material_present"],
        }
        seed_reps[rid], seed_points[rid] = reps, pts

    # seed-mean of metrics (metrics averaged, NOT predictions); dataset uncertainty via same resamples
    keys = ["miou_material_all_present", "miou_material_selection_set", "mdice_material_all_present",
            "pixel_accuracy_scored", "pixel_accuracy_material_rows", "composition_tvd_mean", "composition_mae_mean"]
    aggregate = {}
    for k in keys:
        stack = np.stack([seed_reps[r][k] for r in meta["runs"]])
        mean_b = np.where(np.isnan(stack).any(axis=0), np.nan, stack.mean(axis=0))
        pts = [seed_points[r][k] for r in meta["runs"]]
        aggregate[k] = {**interval(mean_b, statistics.fmean(pts)),
                        "seed_points": [round(p, 6) for p in pts],
                        "seed_sd_ddof1": round(statistics.stdev(pts), 6) if len(pts) > 1 else None}
    agg_tvd = np.stack([seed_reps[r]["composition_tvd_mean"] for r in meta["runs"]]).mean(axis=0)
    aggregate["paired_tvd_seedmean_vs_training_average"] = paired_interval(
        agg_tvd, avg_tvd_b, statistics.fmean(seed_points[r]["composition_tvd_mean"] for r in meta["runs"]), pt(avg_tvd))
    agg_miou = np.stack([seed_reps[r]["miou_material_all_present"] for r in meta["runs"]]).mean(axis=0)
    aggregate["paired_miou_all_seedmean_vs_majority"] = paired_interval(
        agg_miou, maj_reps["miou_material_all_present"],
        statistics.fmean(seed_points[r]["miou_material_all_present"] for r in meta["runs"]),
        maj_seg["miou_material_all_present"]["point"])

    # leave-one-large-group-out sensitivity (point estimates, seed mean)
    sizes = {g: sum(1 for x in rows if x["inferred_group"] == g) for g in group_names}
    large = sorted(sizes, key=lambda g: (-sizes[g], g))[:2]
    sens = {}
    for g in large:
        wl = np.array([[0 if x["inferred_group"] == g else 1 for x in rows]])
        vals = {}
        for k in ("miou_material_all_present", "miou_material_selection_set"):
            per = []
            for rid in meta["runs"]:
                cms = np.array([x["runs"][rid]["cm"] for x in rows], dtype=np.int64)
                _, reps_l = segmentation_bootstrap(cms, wl, space, class_sets)
                v = float(reps_l[k][0])  # the single "replicate" = the data with group g removed
                per.append(None if np.isnan(v) else v)
            vals[k] = None if any(p is None for p in per) else round(statistics.fmean(per), 6)
        tv = [float(weighted_image_mean(comp_vec(lambda x, rid=rid: x["runs"][rid]["comp"])[0], wl)[0]) for rid in meta["runs"]]
        vals["composition_tvd_mean"] = round(statistics.fmean(tv), 6)
        vals["training_average_tvd_mean"] = round(float(weighted_image_mean(avg_tvd, wl)[0]), 6)
        sens[f"without_{g}"] = {"images_removed": sizes[g], **vals}

    ignored = {rid: summarise_ignored([x["runs"][rid]["ignored"] for x in rows], space) for rid in meta["runs"]}

    code_files = sorted({*(REPO_ROOT / "ml" / "evaluation").glob("*.py"), *(REPO_ROOT / "ml" / "experiments").glob("*.py")})
    report = {
        "diag_id": meta["diag_id"], "version": DIAG_VERSION, "utc": records.utc_now(),
        "basis": "VALIDATION only (65 images); test split never accessed; visible-area fractions only",
        "dataset": {"id": cfg.dataset_id, "version": cfg.dataset_version, "split_id": cfg.split_id,
                    "taxonomy_version": space.version},
        "input_hashes": runs[any_rid]["input_hashes"],
        "model": {"repo": DINOV2_SMALL.repo, "revision": DINOV2_SMALL.revision, "checkpoint_sha256": DINOV2_SMALL.checkpoint.sha256},
        "runs": {rid: {"seed": runs[rid]["training"]["seed"], "selected_epoch": runs[rid]["selection"]["selected_epoch"],
                       "head_sha256": runs[rid]["artifacts"]["head_selected"]["sha256"]} for rid in meta["runs"]},
        "bootstrap": {"method": "cluster (group) bootstrap, percentile 95% CI", "replicates": replicates, "rng": "numpy PCG64",
                      "seed": seed, "index_matrix_sha256": index_matrix_sha256(idx),
                      "grouping": f"inferred_group from {cfg.split_id}", "groups": len(group_names), "images": n,
                      "group_sizes_desc": sorted(sizes.values(), reverse=True),
                      "class_group_support": group_support, "class_sets": class_sets,
                      "missing_class_policy": "fixed class sets; replicates lacking GT support for any class of a set are "
                                              "class-incomplete for that metric, excluded from its CI and counted"},
        "reproduction_gate": gate,
        "per_seed": per_seed,
        "aggregate_seed_mean": aggregate,
        "aggregate_note": "For each bootstrap replicate the metric is computed for each seed's predictions on the same "
                          "resampled groups and the three metric values are averaged; the percentile interval of that "
                          "average is the dataset uncertainty of the seed-mean metric. Seed-to-seed variation is reported "
                          "separately as an SD; seeds are never pooled as extra samples and predictions are never averaged.",
        "baselines": {"majority": {"class": meta["majority_class"], "segmentation": maj_seg,
                                   "composition": {"tvd_mean": interval(maj_tvd_b, pt(maj_tvd)), "mae_mean": interval(maj_mae_b, pt(maj_mae))}},
                      "training_average": {"composition": {"tvd_mean": interval(avg_tvd_b, pt(avg_tvd)),
                                                           "mae_mean": interval(avg_mae_b, pt(avg_mae))},
                                           "segmentation": "not_applicable (fractions only)"}},
        "sensitivity_leave_one_large_group_out": sens,
        "unannotated_area_diagnostic": ignored,
        "code_hashes": records.file_hashes(code_files),
        "test_split_accessed": False,
    }
    out = diag_dir / "report.json"
    if out.exists():  # never overwrite an earlier report
        out = diag_dir / f"report-{report['utc'].replace(':', '').replace('-', '')}.json"
    report["report_path"] = str(out)
    with out.open("x", encoding="utf-8") as fh:
        fh.write(json.dumps(report, indent=1, sort_keys=True) + "\n")
    return report


# ============================================================================ cross-experiment paired comparison

def _diag_runs(diag_dir: Path) -> tuple[list[dict], dict[str, dict]]:
    rows = [json.loads(l) for l in (Path(diag_dir) / "per_image.jsonl").read_text("utf-8").splitlines() if l.strip()]
    rows.sort(key=lambda x: x["image_id"])
    meta = json.loads((Path(diag_dir) / "infer_meta.json").read_text("utf-8"))
    gate = json.loads((Path(diag_dir) / "reproduction_gate.json").read_text("utf-8"))
    if not gate["passed"]:
        raise ReproductionError(f"{diag_dir}: reproduction gate did not pass")
    runs_root = Path(diag_dir).parent.parent
    runs = {rid: json.loads((runs_root / rid / "run.json").read_text("utf-8")) for rid in meta["runs"]}
    return rows, runs


def paired_compare(ref_dir: Path, new_dir: Path, replicates: int = 10000, seed: int = 20261203,
                   cfg: E2Config = E2Config(), paths: E2Paths | None = None) -> dict:
    """Seed-mean paired difference NEW - REF on identical group resamples (same 65 val images)."""
    paths = paths or E2Paths.default(cfg)
    space = load_label_space(paths.mapping_path)
    names = [c.name for c in space.scored]
    ref_rows, ref_runs = _diag_runs(ref_dir)
    new_rows, new_runs = _diag_runs(new_dir)
    if [r["image_id"] for r in ref_rows] != [r["image_id"] for r in new_rows] or \
       [r["inferred_group"] for r in ref_rows] != [r["inferred_group"] for r in new_rows]:
        raise ValueError("experiments were not evaluated on the same images / groups")
    groups = sorted({x["inferred_group"] for x in ref_rows})
    gidx = [groups.index(x["inferred_group"]) for x in ref_rows]
    idx = group_index_matrix(len(groups), replicates, seed)
    w = image_weights(idx, gidx, len(groups))
    first = next(iter(ref_runs))
    gt_tot = np.sum([np.array(x["runs"][first]["cm"]).sum(axis=1) for x in ref_rows], axis=0)
    mats = [n for i, n in enumerate(names) if space.scored[i].role == "material" and gt_tot[i] > 0]
    sel = [m for m in mats if m not in cfg.selection.exclude_classes]
    focus = tuple(c for c in ("concrete", "plastic_rigid", "metal_ferrous", "timber") if c in mats)
    sets = {"material_all_present": mats, "material_selection_set": sel, **{c: [c] for c in focus}}

    def by_seed(rows, runs) -> dict[int, dict]:
        out = {}
        for rid, r in runs.items():
            cms = np.array([x["runs"][rid]["cm"] for x in rows], dtype=np.int64)
            seg, reps = segmentation_bootstrap(cms, w, space, sets)
            tvd = np.array([x["runs"][rid]["comp"]["tvd"] if x["runs"][rid]["comp"] else np.nan for x in rows])
            reps["tvd"] = weighted_image_mean(tvd, w)
            pts = {k: seg[k]["point"] for k in seg if k != "per_class_iou"}
            pts["tvd"] = float(weighted_image_mean(tvd, np.ones((1, len(rows))))[0])
            full = metrics_from_confusion(cms.sum(axis=0), space)["per_class"]
            pts.update({f"recall_{c}": full[c]["recall"] for c in focus})
            pts.update({f"precision_{c}": full[c]["precision"] for c in focus})
            out[r["training"]["seed"]] = {"run_id": rid, "reps": reps, "points": pts,
                                          "selected_epoch": r["selection"]["selected_epoch"]}
        return out

    ref, new = by_seed(ref_rows, ref_runs), by_seed(new_rows, new_runs)
    seeds = sorted(set(ref) & set(new))
    if len(seeds) < len(ref) or len(seeds) < len(new):
        raise ValueError(f"seed sets differ: {sorted(ref)} vs {sorted(new)}")
    metrics = ["miou_material_all_present", "miou_material_selection_set", "mdice_material_all_present",
               *[f"miou_{c}" for c in focus], "tvd"]
    result = {}
    for k in metrics:
        a = np.stack([new[s]["reps"][k] for s in seeds]).mean(axis=0)
        b = np.stack([ref[s]["reps"][k] for s in seeds]).mean(axis=0)
        pa = statistics.fmean(new[s]["points"][k] for s in seeds)
        pb = statistics.fmean(ref[s]["points"][k] for s in seeds)
        result[k] = {"ref_seed_mean": round(pb, 6), "new_seed_mean": round(pa, 6),
                     "paired_diff_new_minus_ref": paired_interval(a, b, pa, pb),
                     "seed_paired_point_diffs": {str(s): round(new[s]["points"][k] - ref[s]["points"][k], 6) for s in seeds}}
    extras = {f"{m}_{c}": {"ref": {str(s): ref[s]["points"][f"{m}_{c}"] for s in seeds},
                           "new": {str(s): new[s]["points"][f"{m}_{c}"] for s in seeds}}
              for m in ("recall", "precision") for c in focus}
    return {"ref_diag": str(ref_dir), "new_diag": str(new_dir), "seeds": seeds, "replicates": replicates, "seed": seed,
            "index_matrix_sha256": index_matrix_sha256(idx), "groups": len(groups),
            "ref_runs": {str(s): ref[s]["run_id"] for s in seeds}, "new_runs": {str(s): new[s]["run_id"] for s in seeds},
            "selected_epochs": {"ref": {str(s): ref[s]["selected_epoch"] for s in seeds},
                                "new": {str(s): new[s]["selected_epoch"] for s in seeds}},
            "metrics": result, "per_class_points": extras,
            "note": "seed-mean metric differences on identical group resamples; seeds paired by seed value; "
                    "validation only; test split never accessed", "test_split_accessed": False}
