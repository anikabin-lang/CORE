"""Pooled metrics and the preregistered diagnostics for one grouped cross-validation run.

    python scripts/ai/analyse_grouped_cv.py <run dir>

Reads the run's saved predictions and the snapshot's train/validation masks; trains nothing. Writes
`<run dir>/analysis/` (refuses to overwrite). Definitions: GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))
sys.path.insert(0, str(REPO / "scripts" / "ai"))

from evaluation import bootstrap as bs  # noqa: E402
from evaluation.semseg import SemSegEvaluator, aggregate_composition, map_to_scored  # noqa: E402
from experiments import e2, grouped_cv  # noqa: E402
from experiments.paths import core_data_root  # noqa: E402
from run_grouped_cv import seal  # noqa: E402

SIX = [m for m in grouped_cv.MATERIALS if m not in ("soil_fines", "gypsum_plasterboard")]
BINS = (("<1", 0, 1), ("1-4", 1, 4), ("4-16", 4, 16), (">16", 16, np.inf))
BOOT_REPLICATES, BOOT_SEED = 10000, 20261204
COLOURS = {1: (90, 90, 90), 2: (230, 25, 75), 3: (170, 110, 40), 4: (255, 165, 0), 5: (0, 130, 200),
           6: (70, 240, 240), 7: (145, 30, 180), 8: (240, 50, 230), 10: (255, 255, 25)}


def load_json(p: Path):
    return json.loads(p.read_text("utf-8"))


def dump(p: Path, obj) -> None:
    p.write_text(json.dumps(obj, indent=1) + "\n", encoding="utf-8")


def metrics(cm: np.ndarray, space) -> dict:
    m = bs.metrics_from_confusion(cm, space)
    iou = [m["per_class"][c]["iou"] for c in SIX if m["per_class"][c]["status"] == "present"]
    m["selection_miou_six"] = float(np.mean(iou)) if len(iou) == len(SIX) else None
    return m


def geometry(w: int, h: int) -> dict:
    nw, nh = e2.resize_dims(w, h, 518)
    return {"original_wh": [w, h], "content_wh": [nw, nh], "grid_hw": [e2.padded(nh, 14) // 14, e2.padded(nw, 14) // 14]}


def overlay(img: Image.Image, mask: np.ndarray, size: tuple[int, int]) -> Image.Image:
    small = np.asarray(img.resize(size, Image.BILINEAR), dtype=np.float32)
    m = np.asarray(Image.fromarray(mask).resize(size, Image.NEAREST))
    for cid, colour in COLOURS.items():
        sel = m == cid
        small[sel] = 0.45 * small[sel] + 0.55 * np.array(colour, dtype=np.float32)
    return Image.fromarray(small.astype(np.uint8))


def sheet(data, preds: dict[str, Path], ids: list[str], captions: dict[str, str], path: Path, names: dict[int, str]) -> None:
    cell = (360, 270)
    out = Image.new("RGB", (cell[0] * 3, (cell[1] + 18) * len(ids) + 40), "white")
    d = ImageDraw.Draw(out)
    x = 5
    for cid, colour in COLOURS.items():
        d.rectangle([x, 8, x + 10, 18], fill=colour)
        d.text((x + 13, 7), names[cid][:11], fill="black")
        x += 118
    d.text((5, 24), "image | annotation | prediction", fill="black")
    for row, sid in enumerate(ids):
        img, gt = data.raw(sid)
        pred = np.asarray(Image.open(preds[sid]))
        y = 40 + row * (cell[1] + 18)
        d.text((5, y + 3), captions[sid], fill="black")
        size = cell if img.width >= img.height else (round(cell[1] * img.width / img.height), cell[1])
        for col, tile in enumerate((img.resize(size), overlay(img, gt, size), overlay(img, pred, size))):
            out.paste(tile, (col * cell[0], y + 18))
    out.save(path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", type=Path)
    run_dir = ap.parse_args(argv).run_dir.resolve()
    root = core_data_root()
    seal(root, set())
    run = load_json(run_dir / "run.json")
    if run["status"] != "completed" or len(run["folds"]) != grouped_cv.FOLDS:
        print("the run is not complete", file=sys.stderr)
        return 2
    out = run_dir / "analysis"
    out.mkdir()
    folds_file = root / "runs" / grouped_cv.EXPERIMENT_DIR / "folds.json"
    assert e2.sha256_file(folds_file) == run["folds_sha256"]
    plan = load_json(folds_file)
    data = grouped_cv.Data(root / "datasets" / "CORE_CDW_SEGMENTATION_v1.0")
    space = data.space
    scored = space.scored
    names = [c.name for c in scored]
    cname = {c.id: c.name for c in scored}
    k = len(scored)
    mats = [i for i, c in enumerate(scored) if c.role == "material"]

    # ------------------------------------------------------------ folds
    per_image, preds, fold_meta, fold_reports = {}, {}, [], []
    for f in plan["folds"]:
        d = run_dir / f"fold{f['fold']}"
        meta, res = load_json(d / "fold.json"), load_json(d / "result_epoch30.json")
        rows = load_json(d / "per_image.json")
        assert sorted(rows) == f["held_out_ids"] and not set(rows) & set(per_image)
        assert e2.sha256_file(d / "head_epoch30.safetensors") == meta["head_sha256"]
        per_image.update(rows)
        preds.update({s: d / "predictions" / f"{s}.png" for s in rows})
        fold_meta.append(meta)
        m = metrics(np.array(res["confusion_matrix"]["counts"]), space)
        classes = {}
        for n in names:
            v = dict(res["per_class"][n])
            if v["gt_pixels"] == 0:
                v.update({"status": "not_evaluable", "iou": None, "dice_f1": None, "precision": None, "recall": None,
                          "false_positive_pixels": v["pred_pixels"]})
            s = f["held_out_support"][n]
            classes[n] = {**v, "images": s["images"], "groups": s["groups"]}
        comp = {x: y for x, y in res["composition"].items() if x != "per_image"}
        base = load_json(d / "baseline_composition.json")["composition"]["image_macro"]["tvd"]
        report = {"fold": f["fold"], "train_images": len(f["train_ids"]), "held_out_images": len(f["held_out_ids"]),
                  "held_out_groups": len(f["groups"]), "selection_miou_six": m["selection_miou_six"],
                  "summary": res["summary"], "per_class": classes, "composition": comp, "baseline_composition_tvd": base,
                  "final_train_loss": meta["train_log"][-1]["loss"], "head_sha256": meta["head_sha256"]}
        fold_reports.append(report)
        dump(out / f"fold{f['fold']}_metrics.json", report)
    assert sorted(per_image) == data.ids
    ids = data.ids
    cms = np.array([per_image[s]["confusion_matrix"] for s in ids], dtype=np.int64)
    total = cms.sum(axis=0)
    assert total.tolist() == np.sum([load_json(run_dir / f"fold{i}" / "result_epoch30.json")["confusion_matrix"]["counts"]
                                     for i in range(grouped_cv.FOLDS)], axis=0).tolist()

    # ------------------------------------------------------------ pooled
    comp_rows = [r for s in ids for r in (per_image[s]["composition"] or {}).get("per_image", [])]
    excluded = [s for s in ids if not (per_image[s]["composition"] or {}).get("per_image")]
    bins = [names[i] for i in mats] + ["other_pred"]
    comp = aggregate_composition(comp_rows, bins, excluded)
    pooled = metrics(total, space)
    groups = sorted({data.rec[s]["source_group_id"] for s in ids})
    gidx = [groups.index(data.rec[s]["source_group_id"]) for s in ids]
    w = bs.image_weights(bs.group_index_matrix(len(groups), BOOT_REPLICATES, BOOT_SEED), gidx, len(groups))
    boot, _ = bs.segmentation_bootstrap(cms, w, space, {"six": SIX, "materials8": list(grouped_cv.MATERIALS)})
    tvd = {r["image_id"]: r["tvd"] for r in comp_rows}
    tvd_vec = np.array([tvd.get(s, np.nan) for s in ids])
    boot["tvd_mean"] = bs.interval(bs.weighted_image_mean(tvd_vec, w), float(np.nanmean(tvd_vec)))
    base_rows = []
    for i in range(grouped_cv.FOLDS):
        base_rows += load_json(run_dir / f"fold{i}" / "baseline_composition.json")["composition"]["per_image"]
    support = {n: {"images": sum(int(cms[j, i].sum() > 0) for j in range(len(ids))),
                   "groups": len({gidx[j] for j in range(len(ids)) if cms[j, i].sum() > 0})} for i, n in enumerate(names)}
    dump(out / "pooled_metrics.json", {
        "images": len(ids), "groups": len(groups), "selection_miou_six": pooled["selection_miou_six"],
        "summary": pooled["summary"], "per_class": pooled["per_class"], "support": support,
        "composition": {x: y for x, y in comp.items() if x != "per_image"},
        "baseline_composition_tvd": aggregate_composition(base_rows, bins, excluded)["image_macro"]["tvd"],
        "bootstrap": {"replicates": BOOT_REPLICATES, "seed": BOOT_SEED, "unit": "inferred group", **boot}})
    for name, cm in [("pooled", total)] + [(f"fold{i}", np.array(load_json(
            run_dir / f"fold{i}" / "result_epoch30.json")["confusion_matrix"]["counts"])) for i in range(grouped_cv.FOLDS)]:
        with (out / f"confusion_{name}.csv").open("w", newline="", encoding="utf-8") as fh:
            wr = csv.writer(fh, lineterminator="\n")
            wr.writerow(["gt \\ pred", *names, "out_of_set"])
            wr.writerows([[n, *row] for n, row in zip(names, cm.tolist())])

    # ------------------------------------------------------------ duplicate pairs
    dups = grouped_cv.duplicate_sets(data.rec)
    first, second = {d[0] for d in dups}, {d[1] for d in dups}
    variants = {"both_copies_primary": set(), "first_copy_only": second, "second_copy_only": first,
                "neither_copy": first | second}
    sens = {}
    for name, drop in variants.items():
        keep = [j for j, s in enumerate(ids) if s not in drop]
        m = metrics(cms[keep].sum(axis=0), space)
        sens[name] = {"images": len(keep), "selection_miou_six": m["selection_miou_six"],
                      "miou_materials8": m["summary"]["miou_material_present"],
                      "pixel_accuracy_scored": m["summary"]["pixel_accuracy_scored"],
                      "pixel_accuracy_material_rows": m["summary"]["pixel_accuracy_material_rows"],
                      "tvd_mean": float(np.nanmean(tvd_vec[keep])),
                      "per_class_iou": {n: m["per_class"][n]["iou"] for n in names}}
    pairs = []
    for a, b in dups:
        ga, gb = data.mask(a), data.mask(b)
        pa, pb = np.asarray(Image.open(preds[a])), np.asarray(Image.open(preds[b]))
        assert np.array_equal(pa, pb), "identical images must give identical predictions"
        both = (map_to_scored(space, ga) < k) & (map_to_scored(space, gb) < k)
        entry = {"ids": [a, b], "fold": per_image[a]["fold"],
                 "annotation_agreement_both_scored": float((ga[both] == gb[both]).mean()) if both.any() else None}
        for label, s, gt in (("first", a, ga), ("second", b, gb)):
            ev = SemSegEvaluator(space)
            ev.add(s, gt, pa)
            r = ev.result()
            entry[label] = {"pixel_accuracy_scored": r["summary"]["pixel_accuracy_scored"], "tvd": tvd.get(s)}
        pairs.append(entry)
    dump(out / "duplicate_sensitivity.json", {"variants": sens, "pairs": pairs})

    # ------------------------------------------------------------ per-pixel diagnostics
    oracle = np.zeros_like(total)
    size_px = {n: {b[0]: [0, 0, 0] for b in BINS} for n in names}   # tp, pixels, components
    bound = {n: {"boundary": [0, 0], "interior": [0, 0]} for n in names}  # wrong, pixels
    for j, sid in enumerate(ids, 1):
        gt = data.mask(sid)
        pred = np.asarray(Image.open(preds[sid]))
        H, W = gt.shape
        geom = geometry(W, H)
        gh, gw = geom["grid_hw"]
        assert (gh, gw) == np.load(run_dir / f"fold{per_image[sid]['fold']}" / "logits" / f"{sid}.npy").shape[1:]
        nw, nh = geom["content_wh"]
        t = e2.patch_targets(gt, space, (nh, nw), (gh, gw), 14, e2.TargetConfig(min_scored_fraction=1e-12))
        onehot = np.zeros((k, gh, gw), dtype=np.float32)
        for c in range(k):
            onehot[c][t == c] = 1.0
        ev = SemSegEvaluator(space, composition=False)
        ids_lut = np.array([c.id for c in scored], dtype=np.int64)
        ev.add(sid, gt, e2.logits_to_mask(e2.torch.from_numpy(onehot), geom, 14, ids_lut).astype(np.uint8))
        oracle += np.array(ev.result()["confusion_matrix"]["counts"])
        side_y, side_x = 14 * H / nh, 14 * W / nw
        change = np.zeros(gt.shape, dtype=bool)
        change[:, :-1] |= gt[:, :-1] != gt[:, 1:]
        change[:-1, :] |= gt[:-1, :] != gt[1:, :]
        near = (ndimage.distance_transform_edt(~change) <= (side_x + side_y) / 2) if change.any() else change
        for i, c in enumerate(scored):
            sel = gt == c.id
            if not sel.any():
                continue
            hit = pred == c.id
            for key, region in (("boundary", sel & near), ("interior", sel & ~near)):
                bound[c.name][key][0] += int((region & ~hit).sum())
                bound[c.name][key][1] += int(region.sum())
            lab, n = ndimage.label(sel, structure=np.ones((3, 3)))
            px = np.bincount(lab.ravel(), minlength=n + 1)[1:]
            tp = np.bincount(lab[hit], minlength=n + 1)[1:]
            area = px / (side_x * side_y)
            for label, lo, hi in BINS:
                m = (area >= lo) & (area < hi)
                for pos, val in enumerate((tp[m].sum(), px[m].sum(), m.sum())):
                    size_px[c.name][label][pos] += int(val)
        if j % 50 == 0 or j == len(ids):
            print(f"diagnostics {j}/{len(ids)}", flush=True)

    # ------------------------------------------------------------ assemble
    patch = {x: np.sum([m[f"patch_confusion_{x}"] for m in fold_meta], axis=0) for x in ("train", "held_out")}

    def pr(cm: np.ndarray, i: int) -> dict:
        gt_n, pred_n = cm[i].sum(), cm[:, i].sum()
        return {"recall": float(cm[i, i] / gt_n) if gt_n else None, "precision": float(cm[i, i] / pred_n) if pred_n else None}

    oracle_m = metrics(oracle, space)
    diag = {"grid_ceiling": {"selection_miou_six": oracle_m["selection_miou_six"],
                             "per_class": {n: {x: oracle_m["per_class"][n][x] for x in ("iou", "recall", "precision")}
                                           for n in names}},
            "per_class": {}}
    for i, n in enumerate(names):
        row, col = total[i], total[:, i]
        by_group = defaultdict(lambda: [0, 0])
        per_img_ratio = []
        for j, s in enumerate(ids):
            if cms[j, i].sum():
                by_group[groups[gidx[j]]][0] += int(cms[j, i, i])
                by_group[groups[gidx[j]]][1] += int(cms[j, i].sum())
                per_img_ratio.append(cms[j, :, i].sum() / cms[j, i].sum())
        gpx = sorted((v[1] for v in by_group.values()), reverse=True)
        diag["per_class"][n] = {
            "true_pixels_go_to": {names[x] if x < k else "out_of_set": float(row[x] / row.sum()) for x in np.argsort(-row) if row[x]},
            "predicted_pixels_come_from": {names[x]: float(col[x] / col.sum()) for x in np.argsort(-col) if col[x]} if col.sum() else {},
            "patch_train": pr(patch["train"], i), "patch_held_out": pr(patch["held_out"], i),
            "area_ratio_pooled": float(col.sum() / row.sum()),
            "area_ratio_per_image_median": float(np.median(per_img_ratio)),
            "recall_by_component_size_patches": {b: {"recall": (v[0] / v[1]) if v[1] else None, "share_of_pixels": v[1] / row.sum(),
                                                     "components": v[2]} for b, v in size_px[n].items()},
            "error_rate": {x: (v[0] / v[1]) if v[1] else None for x, v in bound[n].items()},
            "boundary_share_of_pixels": bound[n]["boundary"][1] / max(bound[n]["boundary"][1] + bound[n]["interior"][1], 1),
            "largest_group_share_of_pixels": gpx[0] / sum(gpx), "top3_group_share_of_pixels": sum(gpx[:3]) / sum(gpx),
            "recall_by_group": {g: {"recall": v[0] / v[1], "pixels": v[1]} for g, v in sorted(by_group.items(), key=lambda x: -x[1][1])},
            "recall_by_fold": {r["fold"]: r["per_class"][n]["recall"] for r in fold_reports},
            "train_patch_share_by_fold": {m["fold"]: m["train_target_patches"][n] / sum(m["train_target_patches"].values())
                                          for m in fold_meta},
        }
    dump(out / "error_analysis.json", diag)

    # ------------------------------------------------------------ weaknesses and composition
    wrong = sum(int(total[i].sum() - total[i, i]) for i in mats)
    flows = sorted(((int(total[i, x]), names[i], names[x] if x < k else "out_of_set") for i in mats for x in range(k + 1)
                    if x != i and total[i, x]), reverse=True)
    under = {b: 0.0 for b in bins}
    over = {b: 0.0 for b in bins}
    for r in comp_rows:
        for b in bins:
            diff = r["gt_fraction"][b] - r["pred_fraction"][b]
            under[b] += max(diff, 0.0)
            over[b] += max(-diff, 0.0)
    total_tvd = sum(r["tvd"] for r in comp_rows)
    by_group_tvd = defaultdict(lambda: [0.0, 0])
    for r in comp_rows:
        g = data.rec[r["image_id"]]["source_group_id"]
        by_group_tvd[g][0] += r["tvd"]
        by_group_tvd[g][1] += 1
    worst = sorted(comp_rows, key=lambda r: (-r["tvd"], r["image_id"]))[:10]
    worst_rows = []
    for r in worst:
        j = ids.index(r["image_id"])
        dom = cms[j][mats]
        top = sorted(((int(cms[j, i, x]), names[i], names[x] if x < k else "out_of_set") for i in mats for x in range(k + 1)
                      if x != i and cms[j, i, x]), reverse=True)[:3]
        worst_rows.append({"image_id": r["image_id"], "fold": per_image[r["image_id"]]["fold"],
                           "group": data.rec[r["image_id"]]["source_group_id"], "tvd": r["tvd"],
                           "material_pixels": r["domain_pixels"],
                           "differences_pred_minus_true": {b: round(r["pred_fraction"][b] - r["gt_fraction"][b], 3) for b in bins
                                                           if abs(r["pred_fraction"][b] - r["gt_fraction"][b]) >= 0.05},
                           "largest_confusions_share_of_material_pixels": [
                               [g, p, round(n / dom.sum(), 3)] for n, g, p in top]})
    dump(out / "weaknesses.json", {
        "misclassified_material_pixels": wrong,
        "top_confusions": [{"true": g, "predicted": p, "share_of_misclassified": n / wrong} for n, g, p in flows[:12]],
        "share_of_summed_tvd_by_underpredicted_class": {b: v / total_tvd for b, v in under.items()},
        "share_of_summed_tvd_by_overpredicted_class": {b: v / total_tvd for b, v in over.items()},
        "tvd_by_group": {g: {"share_of_summed_tvd": v[0] / total_tvd, "images": v[1], "mean_tvd": v[0] / v[1]}
                         for g, v in sorted(by_group_tvd.items(), key=lambda x: -x[1][0])[:8]},
        "worst_images": worst_rows})
    with (out / "per_image.csv").open("w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh, lineterminator="\n")
        wr.writerow(["image_id", "fold", "group", "scored_pixels", "pixel_accuracy_scored", "material_pixels",
                     "pixel_accuracy_material", "tvd", "mae"])
        comp_by = {r["image_id"]: r for r in comp_rows}
        for j, s in enumerate(ids):
            cm = cms[j]
            mat_n = int(cm[mats].sum())
            wr.writerow([s, per_image[s]["fold"], data.rec[s]["source_group_id"], int(cm.sum()),
                         round(float(np.trace(cm[:, :k]) / cm.sum()), 6) if cm.sum() else "", mat_n,
                         round(float(sum(cm[i, i] for i in mats) / mat_n), 6) if mat_n else "",
                         tvd.get(s, ""), comp_by.get(s, {}).get("mae", "")])
    sheet(data, preds, [r["image_id"] for r in worst_rows[:6]],
          {r["image_id"]: f"{r['image_id']}  TVD {r['tvd']:.3f}  fold {r['fold']}" for r in worst_rows}, out / "worst_tvd.png", cname)
    for target in ("concrete", "plastic_rigid"):
        i = names.index(target)
        missed = sorted(((int(cms[j, i].sum() - cms[j, i, i]), s) for j, s in enumerate(ids)), reverse=True)
        chosen, seen = [], set()
        for n, s in missed:  # most missed pixels, one image per group
            g = data.rec[s]["source_group_id"]
            if g not in seen:
                chosen.append((s, n))
                seen.add(g)
            if len(chosen) == 5:
                break
        sheet(data, preds, [s for s, _ in chosen],
              {s: f"{s}  missed {target} pixels {n:,}  fold {per_image[s]['fold']}" for s, n in chosen},
              out / f"missed_{target}.png", cname)
    print(f"analysis written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
