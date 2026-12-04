"""E5: non-linear segmentation head against the E2 linear head (E5_NONLINEAR_HEAD_EXPERIMENT_v0.1).

Training, evaluation and fold handling are `e2.train_head` and `grouped_cv.run_fold`, unmodified. The
only substitution is the head class they construct (`e2.LinearHead`), swapped inside `head_class` for
the E5 arm. Features are read from the grouped-CV run's cache and never written.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import time
import traceback
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import torch

from . import e2, grouped_cv, records
from .cache import FeatureCache, cache_key

EXPERIMENT_DIR = "e5-nonlinear-head-v0.1"
CV_RUN = "cv-20261204T121102Z-d65daefb"
FOLDS_SHA256 = "104d9e940f7fa0ae1d12d6116d8367cb5d7b9acd4bc3aece5a3f7165388b88d0"
SEEDS = (42, 123, 2026)
HIDDEN = 256
ARMS = {"e2": {"head": "linear", "epochs": 30}, "e5": {"head": "nonlinear", "epochs": 30},
        "control90": {"head": "linear", "epochs": 90}}
# execution order; (e2, 123) is not run: it is the grouped-CV run, reused after verification
UNITS = (("e5", 123), ("control90", 123), ("e2", 42), ("e5", 42), ("control90", 42), ("e2", 2026), ("e5", 2026),
         ("control90", 2026))
ENV_KEYS = ("python", "torch", "transformers", "numpy", "pillow", "cuda_available")


class NonLinearHead(torch.nn.Module):
    """1x1 conv C->256, exact GELU, 1x1 conv 256->K. Torch default initialisation under the run seed."""

    def __init__(self, channels: int, classes: int) -> None:
        super().__init__()
        self.proj = torch.nn.Sequential(torch.nn.Conv2d(channels, HIDDEN, kernel_size=1),
                                        torch.nn.GELU(approximate="none"),
                                        torch.nn.Conv2d(HIDDEN, classes, kernel_size=1))

    def forward(self, f: torch.Tensor) -> torch.Tensor:
        return self.proj(f)


LINEAR = e2.LinearHead
HEADS = {"linear": LINEAR, "nonlinear": NonLinearHead}


@contextlib.contextmanager
def head_class(cls: type):
    """Make `e2.train_head` and `grouped_cv.run_fold` build `cls`; always restored."""
    previous = e2.LinearHead
    e2.LinearHead = cls
    try:
        yield
    finally:
        e2.LinearHead = previous


def config(arm: str, seed: int) -> e2.E2Config:
    base = grouped_cv.config()
    epochs = ARMS[arm]["epochs"]
    return replace(base, experiment_id=f"E5-{arm}", train=replace(base.train, seed=seed, epochs=epochs, eval_every=epochs))


def cv_run_dir(data_root: Path) -> Path:
    return data_root / "runs" / grouped_cv.EXPERIMENT_DIR / CV_RUN


def folds_plan(data_root: Path) -> dict:
    path = data_root / "runs" / grouped_cv.EXPERIMENT_DIR / "folds.json"
    if e2.sha256_file(path) != FOLDS_SHA256:
        raise RuntimeError("folds.json differs from the preregistered folds")
    return json.loads(path.read_text("utf-8"))


def check_environment(data_root: Path) -> dict:
    env = records.environment()
    want = json.loads((cv_run_dir(data_root) / "run.json").read_text("utf-8"))
    drift = {k: [env[k], want["environment"][k]] for k in ENV_KEYS if env[k] != want["environment"][k]}
    if drift or want["device"] != "cpu" or want["folds_sha256"] != FOLDS_SHA256:
        raise RuntimeError(f"environment or provenance differs from the feature run: {drift}")
    return env


def load_features(data: grouped_cv.Data, cfg: e2.E2Config, data_root: Path) -> tuple[dict, dict]:
    """Read-only: every feature must be a verified hit in the grouped-CV cache; nothing is ever written."""
    backbone = e2.FrozenDinov2(cfg=cfg.extraction, pre=cfg.preprocess)
    cache = FeatureCache(cv_run_dir(data_root) / "feature-cache")
    feats, manifest = {}, {}
    for sid in data.ids:
        img, _ = data.raw(sid)
        _, geom = e2.preprocess(img, cfg.preprocess)
        inputs = e2._cache_inputs(cfg, backbone, data.rec[sid]["image_sha256"], geom, data.space)
        f = cache.get(inputs)
        if f is None:
            raise RuntimeError(f"{sid}: no verified cached feature ({cache.invalid[-1:] or 'missing'}); not recomputing")
        if list(f.shape) != [backbone.channels, *geom["grid_hw"]] or f.dtype != np.float32:
            raise RuntimeError(f"{sid}: unexpected feature {f.shape} {f.dtype}")
        feats[sid] = {"f": f, "geom": geom}
        manifest[sid] = {"key": cache_key(inputs), "npy_sha256": hashlib.sha256(
            (cache._paths(cache_key(inputs))[0]).read_bytes()).hexdigest()}
    if cache.invalid or cache.misses or cache.hits != len(data.ids):
        raise RuntimeError("feature cache is not clean")
    return feats, manifest


def prepare(data_root: Path, cfg: e2.E2Config) -> tuple:
    e2.set_determinism(cfg.train.seed, cfg.train.num_threads)
    data = grouped_cv.Data(data_root / "datasets" / "CORE_CDW_SEGMENTATION_v1.0")
    feats, manifest = load_features(data, cfg, data_root)
    targets = {s: grouped_cv.targets_for(data, s, feats[s]["geom"], cfg) for s in data.ids}
    return data, feats, targets, manifest


def run_unit(data_root: Path, arm: str, seed: int, out: Path, code_files: list[Path], repo: Path) -> dict:
    """One arm and seed: five folds. `run.json` is written throughout; completion is `status: completed`."""
    t0 = time.perf_counter()
    cfg = config(arm, seed)
    head = HEADS[ARMS[arm]["head"]]
    out.mkdir(parents=True)
    record = {"experiment": "E5", "arm": arm, "seed": seed, "utc_started": records.utc_now(), "status": "running",
              "config": asdict(cfg), "head": {"class": head.__name__, "hidden": HIDDEN if head is NonLinearHead else None,
                                               "parameters": sum(p.numel() for p in head(384, 9).parameters())},
              "folds_sha256": FOLDS_SHA256, "test_split_accessed": False, "device": "cpu", "folds": []}

    def save() -> None:
        (out / "run.json").write_text(grouped_cv.dumps(record), encoding="utf-8")

    save()
    try:
        record["environment"] = check_environment(data_root)
        record["code_hashes"] = records.file_hashes(code_files, base=repo)
        data, feats, targets, manifest = prepare(data_root, cfg)
        record["snapshot"] = {**data.verified, "checksums_sha256": e2.sha256_file(data.root / "checksums.sha256")}
        (out / "feature_manifest.json").write_text(grouped_cv.dumps(manifest), encoding="utf-8")
        record["feature_manifest_sha256"] = e2.sha256_file(out / "feature_manifest.json")
        with head_class(head):
            for fold in folds_plan(data_root)["folds"]:
                k = fold["fold"]
                grouped_cv.log(f"{arm} seed {seed} fold {k}: train {len(fold['train_ids'])}, held out {len(fold['held_out_ids'])}")
                d = out / f"fold{k}"
                meta = grouped_cv.run_fold(data, fold, feats, targets, cfg, d)
                (d / "head_epoch30.safetensors").rename(d / "head_final.safetensors")  # run_fold's fixed names
                (d / "result_epoch30.json").rename(d / "result_final.json")
                record["folds"].append({x: meta[x] for x in ("fold", "status", "head_sha256", "seconds", "epochs")})
                save()
                grouped_cv.log(f"{arm} seed {seed} fold {k}: done in {meta['seconds']}s, "
                               f"final train loss {meta['train_log'][-1]['loss']:.4f}")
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


def gate(data_root: Path) -> dict:
    """Before the arms: verify the reused E2 seed-123 run, and retrain its five folds through the same
    substitution mechanism (linear head) to show features, fold handling and training give identical weights."""
    from safetensors.torch import load_file

    cfg = config("e2", 123)
    run_dir = cv_run_dir(data_root)
    cv = json.loads((run_dir / "run.json").read_text("utf-8"))
    train = cv["config"]["train"]
    reuse = {"status_completed": cv["status"] == "completed",
             "train_config_equal": train == json.loads(json.dumps(asdict(cfg)["train"])),
             "folds_sha256_equal": cv["folds_sha256"] == FOLDS_SHA256,
             "environment_equal": check_environment(data_root) is not None}
    data, feats, targets, _ = prepare(data_root, cfg)
    folds = []
    for fold in folds_plan(data_root)["folds"]:
        d = run_dir / f"fold{fold['fold']}"
        meta = json.loads((d / "fold.json").read_text("utf-8"))
        per_image = json.loads((d / "per_image.json").read_text("utf-8"))
        result = json.loads((d / "result_epoch30.json").read_text("utf-8"))
        total = np.sum([v["confusion_matrix"] for v in per_image.values()], axis=0)
        stub = {"summary": {}, "per_class": {"x": {"role": "material", "status": "present", "iou": 0.0}}}
        with head_class(LINEAR):
            trained = e2.train_head([(feats[s]["f"], targets[s]) for s in fold["train_ids"]], len(data.space.scored),
                                    cfg.train, lambda head: stub, cfg.selection)
        saved = load_file(str(d / "head_epoch30.safetensors"))
        folds.append({"fold": fold["fold"],
                      "saved_head_file_matches_record": e2.sha256_file(d / "head_epoch30.safetensors") == meta["head_sha256"],
                      "per_image_matrices_sum_to_fold_result": total.tolist() == result["confusion_matrix"]["counts"],
                      "held_out_ids_equal": sorted(per_image) == fold["held_out_ids"],
                      "retrained_weights_bit_identical": all(torch.equal(saved[k], trained["last_state"][k]) for k in saved),
                      "train_log_identical": trained["train_log"] == meta["train_log"]})
        grouped_cv.log(f"gate fold {fold['fold']}: {folds[-1]}")
    ok = all(reuse.values()) and all(v for f in folds for k, v in f.items() if k != "fold")
    return {"passed": ok, "reuse_of_e2_seed123": reuse, "folds": folds, "utc": records.utc_now()}
