"""Build a versioned, checksummed model package from a completed experiment run (outside Git).

Layout: $CORE_DATA_ROOT/models/core-material-segmentation/<version>/
    head.safetensors        copied selected linear head (verified against the run record)
    model.json              identity, backbone reference (path + hashes, not copied), preprocessing,
                            extraction, class mapping + colours, training provenance, selection rationale,
                            inference defaults, validation confidence coverage
    SHA256SUMS              checksums of the files above
and <root>/CURRENT.json -> {"version": ...}. Version directories are created with exist_ok=False.
"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import torch

from experiments.e2 import (E2Config, E2Paths, LinearHead, _cache_inputs, load_image, load_label_space,
                            load_mask, preprocess, set_determinism)
from experiments.e2_diag import load_head, load_run, open_val_guard
from experiments.cache import FeatureCache
from experiments.paths import core_data_root
from experiments.weights import DINOV2_SMALL, model_dir, sha256_file, verify_all

from .render import PALETTE

NAME = "core-material-segmentation"


def validation_confidence_coverage(run_id: str, thresholds=(0.3, 0.4, 0.5, 0.6, 0.7), cfg: E2Config = E2Config(),
                                   paths: E2Paths | None = None, cache_root: Path | None = None) -> dict[str, Any]:
    """Share of scored validation pixels below each max-softmax threshold, and pixel accuracy above/below.
    Uses cached validation features only (val-only guard); descriptive, not a calibration."""
    paths = paths or E2Paths.default(cfg)
    set_determinism(0, cfg.train.num_threads)
    space = load_label_space(paths.mapping_path)
    scored_ids = np.array([c.id for c in space.scored], dtype=np.int64)
    run = load_run(paths, run_id)
    head = load_head(run, 384, len(scored_ids))
    guard, files_root, _ = open_val_guard(cfg, paths, f"pkg-{run_id}")
    cache = FeatureCache(cache_root or paths.cache_root)
    stand_in = SimpleNamespace(spec=DINOV2_SMALL, checkpoint_sha256=DINOV2_SMALL.checkpoint.sha256)
    th = np.array(thresholds, dtype=np.float64)
    below = np.zeros(len(th), np.int64)
    below_ok = np.zeros(len(th), np.int64)
    above_ok = np.zeros(len(th), np.int64)
    total = total_ok = 0
    from evaluation.semseg import map_to_scored
    for sid in guard.ids("val"):
        rec = guard.record(sid)
        img = load_image(rec, files_root)
        _, geom = preprocess(img, cfg.preprocess)
        f = cache.get(_cache_inputs(cfg, stand_in, rec["checksum_sha256"], geom, space))
        if f is None:
            raise RuntimeError(f"{sid}: cache miss")
        gt = load_mask(rec, files_root, tuple(geom["original_wh"]))
        with torch.no_grad():
            lg = head(torch.from_numpy(f)[None])[0]
            gh, gw = lg.shape[-2:]
            nw, nh = geom["content_wh"]
            W, H = geom["original_wh"]
            z = torch.nn.functional.interpolate(lg[None], size=(gh * 14, gw * 14), mode="bilinear", align_corners=False)[:, :, :nh, :nw]
            z = torch.nn.functional.interpolate(z, size=(H, W), mode="bilinear", align_corners=False)[0]
            idx = z.argmax(0).numpy()
            conf = torch.softmax(z, 0).max(0).values.numpy()
            del z
        g = map_to_scored(space, gt)
        sc = g < len(scored_ids)
        ok = (idx == g) & sc
        c = conf[sc]
        o = ok[sc]
        total += c.size
        total_ok += int(o.sum())
        for i, t in enumerate(th):
            lo = c < t
            below[i] += int(lo.sum())
            below_ok[i] += int(o[lo].sum())
            above_ok[i] += int(o[~lo].sum())
    rows = []
    for i, t in enumerate(th):
        nb, na = int(below[i]), total - int(below[i])
        rows.append({"threshold": float(t), "share_of_scored_val_pixels_below": round(nb / total, 6),
                     "pixel_accuracy_below": round(below_ok[i] / nb, 6) if nb else None,
                     "pixel_accuracy_at_or_above": round(above_ok[i] / na, 6) if na else None})
    return {"run_id": run_id, "scored_val_pixels": total, "overall_pixel_accuracy": round(total_ok / total, 6),
            "thresholds": rows, "basis": "65 CDW-Seg validation images, scored pixels only (incl. skip bin); "
                                         "descriptive coverage, not a calibration", "test_split_accessed": False}


def build_package(run_id: str, version: str, rationale: str, coverage: dict[str, Any], low_conf_default: float = 0.5,
                  cfg: E2Config = E2Config(), paths: E2Paths | None = None) -> Path:
    paths = paths or E2Paths.default(cfg)
    run = load_run(paths, run_id)
    root = core_data_root() / "models" / NAME
    out = root / version
    out.mkdir(parents=True, exist_ok=False)
    art = run["artifacts"]["head_selected"]
    if sha256_file(Path(art["path"])) != art["sha256"]:
        raise RuntimeError("selected head hash differs from run record")
    shutil.copy2(art["path"], out / "head.safetensors")
    files = verify_all(DINOV2_SMALL)
    space = load_label_space(paths.mapping_path)
    classes = [{"index": i, "source_id": c.id, "name": c.name, "role": c.role, "colour": list(PALETTE.get(c.name, (90, 90, 90)))}
               for i, c in enumerate(space.scored)]
    meta = {
        "name": NAME, "version": version, "status": "research prototype / development candidate (validation-selected; not test-evaluated; not field-validated)",
        "architecture": "frozen DINOv2 ViT-S/14 (last_hidden_state patch tokens) + strictly linear 1x1-conv head (384 -> 9)",
        "backbone": {"repo": DINOV2_SMALL.repo, "revision": DINOV2_SMALL.revision, "storage_revision": DINOV2_SMALL.storage_revision,
                     "checkpoint_sha256": DINOV2_SMALL.checkpoint.sha256, "local_dir": str(model_dir(DINOV2_SMALL)),
                     "files": [asdict(f) for f in DINOV2_SMALL.files], "verified_files": files, "licence": DINOV2_SMALL.licence},
        "head": {"file": "head.safetensors", "sha256": art["sha256"], "parameters": 384 * 9 + 9},
        "preprocessing": run["preprocessing"], "extraction": run["extraction"],
        "taxonomy_version": run["taxonomy_version"], "classes": classes,
        "ignored_labels_not_predictable": run["label_space"]["ignored"],
        "training": {"dataset": f"{run['dataset']['id']}@{run['dataset']['version']}", "split": run["split"]["id"],
                     "run_id": run_id, "experiment_id": run["experiment_id"], "seed": run["training"]["seed"],
                     "selected_epoch": run["selection"]["selected_epoch"], "selection_score": run["selection"]["selected_score"],
                     "selection_rule": run["selection_rule"], "hyperparameters": {k: run["training"][k] for k in
                     ("optimizer", "lr", "betas", "weight_decay", "epochs", "batch_images", "loss")},
                     "code_hashes": run["code_hashes"], "input_hashes": run["input_hashes"]},
        "selection_rationale": rationale,
        "inference_defaults": {"device": "cpu", "dtype": "float32", "overlay_alpha": 0.5,
                               "low_confidence_threshold": low_conf_default,
                               "low_confidence_threshold_source": "arbitrary default (0.5); NOT tuned. Validation coverage at "
                                                                  "several thresholds is in validation_confidence_coverage",
                               "max_pixels": 25_000_000, "supported_formats": [".jpg", ".jpeg", ".png", ".webp"]},
        "validation_confidence_coverage": coverage,
        "test_split_accessed": False,
    }
    (out / "model.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    with (out / "SHA256SUMS").open("w", encoding="utf-8", newline="\n") as f:
        for name in ("head.safetensors", "model.json"):
            f.write(f"{sha256_file(out / name)}  {name}\n")
    tmp = root / "CURRENT.json.part"
    tmp.write_text(json.dumps({"version": version}) + "\n", encoding="utf-8")
    os.replace(tmp, root / "CURRENT.json")
    return out
