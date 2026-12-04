"""Grouped 5-fold cross-validation of the E2 configuration (GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1).

Reads only the frozen train/validation snapshot, which holds no test data. E2's own functions do the
preprocessing, targets, training and evaluation (`experiments.e2` is imported, not changed). The one
configuration difference is `eval_every = 30`: the held-out fold is evaluated once, after the last
epoch, and never selects anything. Every output goes under `runs/grouped-cv-e2-v0.1/`.
"""
from __future__ import annotations

import io
import json
import re
import time
import traceback
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from evaluation.baselines import Sample, TrainingCompositionBaseline
from evaluation.semseg import SemSegEvaluator, evaluate_fraction_predictions, to_json
from segdata import loader

from . import e2, records
from .cache import FeatureCache, cache_key

EXPERIMENT_DIR = "grouped-cv-e2-v0.1"
SNAPSHOT_ID = "core-cdw-seg-v1.0-97fac8e5448ccca4"
HISTORICAL_RUN = "e2-20261202T212405Z-ebcbb5aa"
FOLDS = 5
SEED = 123
MATERIALS = ("concrete", "soil_fines", "timber", "plastic_rigid", "plastic_film", "metal_ferrous", "textile",
             "gypsum_plasterboard")
PRIORITY = ("soil_fines", "concrete", "gypsum_plasterboard")  # fewest supporting groups


def config() -> e2.E2Config:
    base = e2.E2Config()
    return replace(base, experiment_id="CV-E2", train=replace(base.train, seed=SEED, eval_every=base.train.epochs))


def dumps(obj) -> str:
    return json.dumps(obj, indent=1, sort_keys=True) + "\n"


# ============================================================================ data

class Data:
    """Train + validation of the snapshot as one development set (checksum-verified reads)."""

    def __init__(self, snapshot: Path) -> None:
        self.root = Path(snapshot)
        self.verified = loader.verify_snapshot(self.root, SNAPSHOT_ID)
        parts = [loader.SnapshotDataset(self.root, s) for s in ("train", "val")]
        self.space = parts[0].space
        self.where = {r["source_image_id"]: (ds, i) for ds in parts for i, r in enumerate(ds.records)}
        self.ids = sorted(self.where)
        self.rec = {sid: ds.records[i] for sid, (ds, i) in self.where.items()}

    def raw(self, sid: str) -> tuple[Image.Image, np.ndarray]:
        ds, i = self.where[sid]
        img, mask, _ = ds.raw(i)
        return img, mask

    def mask(self, sid: str) -> np.ndarray:
        ds, i = self.where[sid]
        with Image.open(io.BytesIO(ds._read(self.rec[sid]["annotation_path"]))) as m:
            return np.asarray(m, dtype=np.uint8).copy()


# ============================================================================ folds

def duplicate_sets(rec: dict[str, dict]) -> list[list[str]]:
    by_sha = defaultdict(list)
    for sid, r in rec.items():
        by_sha[r["image_sha256"]].append(sid)
    return sorted(sorted(v) for v in by_sha.values() if len(v) > 1)


def grouping_checks(rec: dict[str, dict], hashes: dict[str, tuple[int, int]], same_scene: list[dict]) -> dict:
    """Fails if any known relationship crosses `source_group_id`. `hashes`: id -> (pHash, dHash)."""
    group = {s: r["source_group_id"] for s, r in rec.items()}
    if not all(group.values()):
        raise ValueError("an image has no inferred group")
    dups = duplicate_sets(rec)
    split_dups = [d for d in dups if len({group[s] for s in d}) > 1]
    ids = sorted(rec)
    pairs = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if group[a] != group[b]:
                p, d = (hashes[a][0] ^ hashes[b][0]).bit_count(), (hashes[a][1] ^ hashes[b][1]).bit_count()
                if p <= 12 and d <= 16:
                    pairs.append([a, b, p, d])
    reviewed = [(p["a"], p["b"]) for p in same_scene if p["a"] in rec and p["b"] in rec]
    split_reviewed = [p for p in reviewed if group[p[0]] != group[p[1]]]
    if split_dups or pairs or split_reviewed:
        raise ValueError(f"related images in different groups: duplicates {split_dups}, look-alikes {pairs[:5]}, "
                         f"reviewed pairs {split_reviewed}")
    return {"exact_duplicate_sets": len(dups), "duplicate_sets_crossing_groups": 0,
            "cross_group_lookalike_pairs_phash12_dhash16": 0, "reviewed_same_scene_pairs_checked": len(reviewed),
            "reviewed_pairs_crossing_groups": 0}


def assign_folds(group_images: dict[str, int], group_classes: dict[str, Counter], n_folds: int = FOLDS,
                 seed: int = SEED) -> dict[str, int]:
    """Deterministic: largest group first into the smallest fold (ties broken by a seeded permutation of
    the groups), then the best single move or swap until none improves. Objective, lexicographic:
    (fold, class) cells with support in the fold and outside it, priority classes first; then all
    materials; then image balance; then per-class image balance."""
    names = sorted(group_images)
    rank = {names[i]: k for k, i in enumerate(np.random.Generator(np.random.PCG64(seed)).permutation(len(names)))}
    order = sorted(names, key=lambda g: (-group_images[g], rank[g]))
    classes = sorted({c for v in group_classes.values() for c in v})
    total_groups = {c: sum(1 for g in names if group_classes[g][c]) for c in classes}
    fold: dict[str, int] = {}
    sizes = [0] * n_folds
    for g in order:
        f = min(range(n_folds), key=lambda i: (sizes[i], i))
        fold[g] = f
        sizes[f] += group_images[g]

    mean_size = sum(group_images.values()) / n_folds
    totals = {c: sum(group_classes[g][c] for g in names) for c in classes}

    def objective() -> tuple:
        size = [0] * n_folds
        img = {c: [0] * n_folds for c in classes}
        grp = {c: [0] * n_folds for c in classes}
        for g, f in fold.items():
            size[f] += group_images[g]
            for c, n in group_classes[g].items():
                img[c][f] += n
                grp[c][f] += 1 if n else 0

        def cells(cs) -> int:
            return sum(1 for c in cs for f in range(n_folds) if grp[c][f] and total_groups[c] - grp[c][f] > 0)

        return (cells([c for c in PRIORITY if c in totals]), cells(classes),
                -round(sum((s - mean_size) ** 2 for s in size), 6),
                -round(sum(((img[c][f] - totals[c] / n_folds) / totals[c]) ** 2
                           for c in classes for f in range(n_folds)), 9))

    best = objective()
    while True:
        move = None
        for i, g in enumerate(order):
            for f in range(n_folds):
                old = fold[g]
                if f != old:
                    fold[g] = f
                    score = objective()
                    fold[g] = old
                    if score > best:
                        best, move = score, [(g, f)]
            for h in order[i + 1:]:
                a, b = fold[g], fold[h]
                if a != b:
                    fold[g], fold[h] = b, a
                    score = objective()
                    fold[g], fold[h] = a, b
                    if score > best:
                        best, move = score, [(g, b), (h, a)]
        if move is None:
            return fold
        for g, f in move:
            fold[g] = f


def adjacent_filename_pairs(ids: list[str], fold_of: dict[str, int]) -> dict:
    """Diagnostic only: same filename series, number differing by at most 2, in different folds."""
    parsed = sorted((s.split("_", 1)[0], int(re.sub(r"\D", "", s.split("_", 1)[1])), s) for s in ids)
    near = [(a, b) for i, a in enumerate(parsed) for b in parsed[i + 1:i + 6] if a[0] == b[0] and b[1] - a[1] <= 2]
    return {"adjacent_pairs": len(near), "in_different_folds": sum(fold_of[a[2]] != fold_of[b[2]] for a, b in near)}


def build_folds(data: Data, hashes: dict[str, tuple[int, int]], same_scene: list[dict]) -> dict:
    checks = grouping_checks(data.rec, hashes, same_scene)
    names = {c.id: c.name for c in data.space.scored}
    present = {sid: {names[v] for v in np.unique(data.mask(sid)).tolist() if v in names} for sid in data.ids}
    group = {sid: data.rec[sid]["source_group_id"] for sid in data.ids}
    group_images = Counter(group.values())
    group_classes: dict[str, Counter] = {g: Counter() for g in group_images}
    for sid in data.ids:
        group_classes[group[sid]].update(c for c in present[sid] if c in MATERIALS)
    assignment = assign_folds(dict(group_images), group_classes)
    fold_of = {sid: assignment[group[sid]] for sid in data.ids}

    def support(ids: list[str]) -> dict:
        return {c: {"images": sum(c in present[s] for s in ids), "groups": len({group[s] for s in ids if c in present[s]})}
                for c in (*MATERIALS, "ignore_container")}

    folds = []
    for f in range(FOLDS):
        held = [s for s in data.ids if fold_of[s] == f]
        train = [s for s in data.ids if fold_of[s] != f]
        if {group[s] for s in held} & {group[s] for s in train}:
            raise AssertionError("a group is on both sides")
        folds.append({"fold": f, "held_out_ids": held, "train_ids": train, "groups": sorted({group[s] for s in held}),
                      "held_out_support": support(held), "train_support": support(train),
                      "duplicate_pairs": [d for d in duplicate_sets(data.rec) if fold_of[d[0]] == f]})
    if sorted(s for f in folds for s in f["held_out_ids"]) != data.ids:
        raise AssertionError("not every image is held out exactly once")
    for d in duplicate_sets(data.rec):
        if len({fold_of[s] for s in d}) != 1:
            raise AssertionError(f"duplicate set split across folds: {d}")
    return {"schema": "grouped-cv-folds-0.1", "snapshot_id": SNAPSHOT_ID, "seed": SEED, "images": len(data.ids),
            "groups": len(group_images), "grouping_field": "source_group_id (CDW-Seg inferred_group)",
            "checks": checks, "diagnostic_filename_adjacency": adjacent_filename_pairs(data.ids, fold_of),
            "group_fold": assignment, "folds": folds}


# ============================================================================ run

def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def extract(data: Data, backbone: e2.FrozenDinov2, cache: FeatureCache, old: FeatureCache, cfg: e2.E2Config) -> tuple[dict, dict]:
    """Recompute every feature into a new cache; compare with the old E2 cache (read only)."""
    feats, compared = {}, {"old_entry_found": 0, "bit_identical": 0, "differing": []}
    for n, sid in enumerate(data.ids, 1):
        img, _ = data.raw(sid)
        x, geom = e2.preprocess(img, cfg.preprocess)
        inputs = e2._cache_inputs(cfg, backbone, data.rec[sid]["image_sha256"], geom, data.space)
        f = cache.get(inputs)
        if f is None:
            f = backbone.features(x)
            cache.put(inputs, f)
        if list(f.shape) != [backbone.channels, *geom["grid_hw"]] or f.dtype != np.float32:
            raise ValueError(f"{sid}: unexpected feature {f.shape} {f.dtype}")
        before = old.get(inputs)
        if before is not None:
            compared["old_entry_found"] += 1
            if np.array_equal(before, f):
                compared["bit_identical"] += 1
            else:
                compared["differing"].append(sid)
        feats[sid] = {"f": f, "geom": geom, "key": cache_key(inputs)}
        if n % 50 == 0 or n == len(data.ids):
            log(f"features {n}/{len(data.ids)} (new cache hits {cache.hits}, misses {cache.misses})")
    return feats, compared


def targets_for(data: Data, sid: str, geom: dict, cfg: e2.E2Config) -> np.ndarray:
    return e2.patch_targets(data.mask(sid), data.space, tuple(geom["content_wh"][::-1]), tuple(geom["grid_hw"]),
                            loader.PATCH, cfg.targets)


def predict(head: torch.nn.Module, fe: dict, scored_ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    with torch.no_grad():
        logits = head(torch.from_numpy(fe["f"])[None])[0]
        return logits.numpy(), e2.logits_to_mask(logits, fe["geom"], loader.PATCH, scored_ids)


def harness_check(data: Data, feats: dict, data_root: Path) -> dict:
    """The historical E2 head, scored with this code on the historical validation ids and the recomputed
    features, must give the historical confusion matrix exactly. No training."""
    from safetensors.torch import load_file
    old_dir = data_root / "runs" / "e2" / HISTORICAL_RUN
    head = e2.LinearHead(384, len(data.space.scored))
    head.load_state_dict(load_file(str(old_dir / "head_selected.safetensors")))
    head.eval()
    scored_ids = np.array([c.id for c in data.space.scored], dtype=np.int64)
    ev = SemSegEvaluator(data.space)
    val = [s for s in data.ids if data.rec[s]["split"] == "val"]
    for sid in val:
        ev.add(sid, data.mask(sid), predict(head, feats[sid], scored_ids)[1])
    want = json.loads((old_dir / "val_result_selected.json").read_text("utf-8"))["confusion_matrix"]["counts"]
    same = ev.result()["confusion_matrix"]["counts"] == want
    if not same:
        raise RuntimeError("historical head does not reproduce the historical confusion matrix")
    return {"images": len(val), "confusion_matrix_identical": same}


def patch_confusion(head: torch.nn.Module, ids: list[str], feats: dict, targets: dict, k: int) -> list[list[int]]:
    cm = np.zeros((k, k), dtype=np.int64)
    with torch.no_grad():
        for sid in ids:
            pred = head(torch.from_numpy(feats[sid]["f"])[None])[0].argmax(0).numpy()
            t = targets[sid]
            ok = t != e2.IGNORE_INDEX
            cm += np.bincount(t[ok] * k + pred[ok], minlength=k * k).reshape(k, k)
    return cm.tolist()


def run_fold(data: Data, fold: dict, feats: dict, targets: dict, cfg: e2.E2Config, out: Path) -> dict:
    from safetensors.torch import save_file
    t0 = time.perf_counter()
    train_ids, held = fold["train_ids"], fold["held_out_ids"]
    group = {s: data.rec[s]["source_group_id"] for s in data.ids}
    assert not {group[s] for s in train_ids} & {group[s] for s in held}
    assert not set(train_ids) & set(held) and len(train_ids) + len(held) == len(data.ids)
    dup_of = {data.rec[s]["image_sha256"] for s in held}
    assert not any(data.rec[s]["image_sha256"] in dup_of for s in train_ids)
    (out / "predictions").mkdir(parents=True)
    (out / "logits").mkdir()
    (out / "ids.json").write_text(dumps({"train_ids": train_ids, "held_out_ids": held}), encoding="utf-8")
    scored_ids = np.array([c.id for c in data.space.scored], dtype=np.int64)
    per_image: dict[str, dict] = {}

    def evaluate(head) -> dict:  # called once, after the final epoch
        ev = SemSegEvaluator(data.space)
        for sid in held:
            logits, pred = predict(head, feats[sid], scored_ids)
            gt = data.mask(sid)
            ev.add(sid, gt, pred)
            one = SemSegEvaluator(data.space)
            one.add(sid, gt, pred)
            r = one.result()
            per_image[sid] = {"fold": fold["fold"], "group": group[sid],
                              "confusion_matrix": r["confusion_matrix"]["counts"], "composition": r.get("composition")}
            Image.fromarray(pred.astype(np.uint8)).save(out / "predictions" / f"{sid}.png")
            np.save(out / "logits" / f"{sid}.npy", logits, allow_pickle=False)
        return ev.result()

    items = [(feats[s]["f"], targets[s]) for s in train_ids]
    trained = e2.train_head(items, len(scored_ids), cfg.train, evaluate, cfg.selection)
    if trained["selected_epoch"] != cfg.train.epochs or [h["epoch"] for h in trained["history"]] != [cfg.train.epochs]:
        raise AssertionError("the held-out fold was evaluated before the final epoch")
    result = trained["last_result"]
    total = np.sum([per_image[s]["confusion_matrix"] for s in held], axis=0)
    if total.tolist() != result["confusion_matrix"]["counts"]:
        raise AssertionError("per-image confusion matrices do not add up to the fold result")
    head = e2.LinearHead(items[0][0].shape[0], len(scored_ids))
    head.load_state_dict(trained["last_state"])
    head.eval()
    save_file({k: v.contiguous() for k, v in trained["last_state"].items()}, str(out / "head_epoch30.safetensors"))

    def train_samples():
        for s in train_ids:
            yield Sample(s, "train", data.mask(s))

    comp = TrainingCompositionBaseline(data.space).fit(train_samples())
    baseline = evaluate_fraction_predictions(data.space, ((s, data.mask(s), None) for s in held), comp.predict_fractions())
    t = np.concatenate([targets[s].ravel() for s in train_ids])
    shares = {c.name: int((t == i).sum()) for i, c in enumerate(data.space.scored)}
    (out / "per_image.json").write_text(dumps(per_image), encoding="utf-8")
    (out / "result_epoch30.json").write_text(to_json(result), encoding="utf-8")
    (out / "baseline_composition.json").write_text(to_json(baseline), encoding="utf-8")
    meta = {"fold": fold["fold"], "status": "completed", "epochs": cfg.train.epochs, "train_images": len(train_ids),
            "held_out_images": len(held), "head_sha256": e2.sha256_file(out / "head_epoch30.safetensors"),
            "train_log": trained["train_log"], "train_target_patches": shares,
            "patch_confusion_train": patch_confusion(head, train_ids, feats, targets, len(scored_ids)),
            "patch_confusion_held_out": patch_confusion(head, held, feats, targets, len(scored_ids)),
            "selection_score_epoch30_report_only": trained["selected_score"],
            "seconds": round(time.perf_counter() - t0, 1)}
    (out / "fold.json").write_text(dumps(meta), encoding="utf-8")
    return meta


def run(data_root: Path, folds_file: Path, run_dir: Path) -> dict:
    t0 = time.perf_counter()
    cfg = config()
    e2.set_determinism(cfg.train.seed, cfg.train.num_threads)
    plan = json.loads(folds_file.read_text("utf-8"))
    data = Data(data_root / "datasets" / "CORE_CDW_SEGMENTATION_v1.0")
    backbone = e2.FrozenDinov2(cfg=cfg.extraction, pre=cfg.preprocess)
    record = {"experiment": "CV-E2", "utc_started": records.utc_now(), "snapshot": data.verified,
              "folds_sha256": e2.sha256_file(folds_file), "config": asdict(cfg),
              "environment": records.environment(), "device": "cpu",
              "model": {"repo": backbone.spec.repo, "revision": backbone.spec.revision,
                        "checkpoint_sha256": backbone.checkpoint_sha256},
              "test_split_accessed": False, "status": "running", "folds": []}

    def save() -> None:
        (run_dir / "run.json").write_text(dumps(record), encoding="utf-8")

    save()
    try:
        cache = FeatureCache(run_dir / "feature-cache")
        old = FeatureCache(data_root / "cache" / "core" / cfg.cache_name)
        feats, compared = extract(data, backbone, cache, old, cfg)
        backbone.assert_frozen()
        record["features"] = {"recomputed": cache.misses, "reused": cache.hits, "invalid": cache.invalid,
                              "compared_with_old_cache": compared, "device": "cpu",
                              "threads": torch.get_num_threads()}
        save()
        log("harness check: historical head on historical validation images")
        record["harness_check"] = harness_check(data, feats, data_root)
        save()
        log("building patch targets")
        targets = {s: targets_for(data, s, feats[s]["geom"], cfg) for s in data.ids}
        for fold in plan["folds"]:
            k = fold["fold"]
            log(f"fold {k}: train {len(fold['train_ids'])}, held out {len(fold['held_out_ids'])}")
            meta = run_fold(data, fold, feats, targets, cfg, run_dir / f"fold{k}")
            record["folds"].append({x: meta[x] for x in ("fold", "status", "head_sha256", "seconds",
                                                          "train_images", "held_out_images")})
            save()
            log(f"fold {k}: done in {meta['seconds']}s, final train loss {meta['train_log'][-1]['loss']:.4f}")
        record["status"] = "completed"
    except BaseException as exc:
        record.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()})
        raise
    finally:
        record["utc_finished"] = records.utc_now()
        record["duration_seconds"] = round(time.perf_counter() - t0, 1)
        record["resources"] = e2._memory()
        save()
    return record
