"""Local inference for a packaged CORE material-segmentation model (frozen DINOv2 + linear head).

Uses exactly the E2 preprocessing / feature / upsampling geometry (ml/experiments/e2.py) and adds a
per-pixel max-softmax confidence map. FP32, CPU. Never trains.

IMPORTANT LIMITATION: the head has no background class. Every pixel (sky, ground, buildings, people)
is assigned one of the trained classes (8 materials + skip-bin/container). Composition fractions over
all pixels are therefore contaminated by non-debris scene content; use an ROI mask where possible.
Confidence is UNCALIBRATED max softmax; low confidence does not mean "unknown material".
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image, ImageOps

from experiments.e2 import (ExtractionConfig, FrozenDinov2, LinearHead, PreprocessConfig, preprocess,
                            set_determinism)
from experiments.paths import core_data_root
from experiments.weights import PinnedFile, PinnedModel, sha256_file

SUPPORTED = {".jpg", ".jpeg", ".png", ".webp"}
MAX_PIXELS = 25_000_000


class InputRefused(ValueError):
    pass


class PackageError(RuntimeError):
    pass


def load_package_dir(root: Path | None = None) -> Path:
    base = Path(root) if root else core_data_root() / "models" / "core-material-segmentation"
    if (base / "model.json").exists():
        return base
    cur = base / "CURRENT.json"
    if not cur.exists():
        raise PackageError(f"no model.json or CURRENT.json under {base}")
    return base / json.loads(cur.read_text("utf-8"))["version"]


def verify_package(pkg: Path) -> dict:
    sums = {}
    for line in (pkg / "SHA256SUMS").read_text("utf-8").splitlines():
        if line.strip():
            h, name = line.split(None, 1)
            sums[name.strip().lstrip("*")] = h
    for name, h in sums.items():
        if sha256_file(pkg / name) != h:
            raise PackageError(f"package file {name} fails SHA256SUMS")
    return sums


def backbone_dir(backbone: dict) -> Path:
    """Where the pinned weights are: CORE_BACKBONE_DIR, else the package's path under CORE_DATA_ROOT
    (portable), else the absolute path older packages recorded. The files are hash-checked either way."""
    if os.environ.get("CORE_BACKBONE_DIR"):
        return Path(os.environ["CORE_BACKBONE_DIR"])
    if backbone.get("local_dir_relative"):
        return core_data_root() / backbone["local_dir_relative"]
    return Path(backbone["local_dir"])


class Predictor:
    def __init__(self, package_dir: Path | None = None, threads: int = 6) -> None:
        self.pkg = load_package_dir(package_dir)
        self.sums = verify_package(self.pkg)
        self.meta = json.loads((self.pkg / "model.json").read_text("utf-8"))
        bb = self.meta["backbone"]
        spec = PinnedModel(repo=bb["repo"], revision=bb["revision"], licence=bb.get("licence", {}),
                           files=tuple(PinnedFile(**f) for f in bb["files"]))
        self.pre = PreprocessConfig(**{k: tuple(v) if isinstance(v, list) else v for k, v in self.meta["preprocessing"].items()})
        self.ext = ExtractionConfig(**self.meta["extraction"])
        set_determinism(0, threads)
        self.backbone = FrozenDinov2(spec, backbone_dir(bb), self.ext, self.pre)  # verifies hashes
        if self.backbone.checkpoint_sha256 != bb["checkpoint_sha256"]:
            raise PackageError("backbone checkpoint hash differs from package")
        from safetensors.torch import load_file
        head_file = self.pkg / self.meta["head"]["file"]
        if sha256_file(head_file) != self.meta["head"]["sha256"]:
            raise PackageError("head checkpoint hash differs from package")
        self.classes = self.meta["classes"]  # list of {index, source_id, name, role, colour}
        self.head = LinearHead(self.backbone.channels, len(self.classes))
        self.head.load_state_dict(load_file(str(head_file)))
        self.head.eval()
        self.scored_ids = np.array([c["source_id"] for c in self.classes], dtype=np.int64)

    # ------------------------------------------------------------------ core
    def _check_input(self, path: Path) -> None:
        p = Path(path).resolve()
        if p.suffix.lower() not in SUPPORTED:
            raise InputRefused(f"unsupported format {p.suffix} (supported: {sorted(SUPPORTED)})")
        try:
            pub = (core_data_root() / "public").resolve()
        except Exception:  # CORE_DATA_ROOT unset: no dataset storage to protect
            pub = None
        if pub is not None and (p == pub or pub in p.parents):
            raise InputRefused("refusing to run on files under $CORE_DATA_ROOT/public (dataset storage may "
                               "contain blocked test images); copy approved images elsewhere first")

    def predict_arrays(self, img: Image.Image) -> dict[str, Any]:
        x, geom = preprocess(img, self.pre)
        t0 = time.perf_counter()
        f = self.backbone.features(x)
        with torch.no_grad():
            logits = self.head(torch.from_numpy(f)[None])[0]
            gh, gw = logits.shape[-2:]
            nw, nh = geom["content_wh"]
            W, H = geom["original_wh"]
            p = self.backbone.patch
            z = torch.nn.functional.interpolate(logits[None].float(), size=(gh * p, gw * p), mode="bilinear",
                                                align_corners=False)[:, :, :nh, :nw]
            z = torch.nn.functional.interpolate(z, size=(H, W), mode="bilinear", align_corners=False)[0]
            idx = z.argmax(0)
            conf = torch.softmax(z, dim=0).max(0).values
            del z
        return {"mask": self.scored_ids[idx.numpy()], "confidence": conf.numpy().astype(np.float32),
                "geometry": geom, "model_seconds": time.perf_counter() - t0}

    def predict_file(self, path: Path, out_dir: Path, *, alpha: float = 0.5, low_conf: float = 0.5,
                     roi: Path | None = None) -> dict[str, Any]:
        from . import render
        path = Path(path)
        self._check_input(path)
        raw = path.read_bytes()
        t0 = time.perf_counter()
        with Image.open(path) as im0:
            orientation = im0.getexif().get(0x0112)
            if im0.width * im0.height > MAX_PIXELS:
                raise InputRefused(f"image has {im0.width * im0.height:,} pixels > limit {MAX_PIXELS:,}")
            img = ImageOps.exif_transpose(im0).convert("RGB")
        out = self.predict_arrays(img)
        mask, conf = out["mask"], out["confidence"]
        H, W = mask.shape
        roi_mask = None
        if roi is not None:
            r = np.asarray(Image.open(roi).convert("L"))
            if r.shape != (H, W):
                raise InputRefused(f"ROI size {r.shape[::-1]} != image size {(W, H)} (after EXIF orientation)")
            roi_mask = r > 0
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = path.stem
        paths = {"mask_png": out_dir / f"{stem}_mask.png", "overlay_png": out_dir / f"{stem}_overlay.png",
                 "confidence_png": out_dir / f"{stem}_confidence.png", "report_json": out_dir / f"{stem}_prediction.json"}
        for p in paths.values():
            if p.exists():
                raise FileExistsError(f"{p} exists; choose an empty output directory (outputs are never overwritten)")
        Image.fromarray(mask.astype(np.uint8), mode="L").save(paths["mask_png"])
        render.overlay(img, mask, self.classes, alpha).save(paths["overlay_png"])
        render.confidence_map(conf, low_conf).save(paths["confidence_png"])
        report = self._report(path, raw, img, mask, conf, out, low_conf, roi_mask, orientation, paths,
                              time.perf_counter() - t0)
        paths["report_json"].write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return report

    def _report(self, path, raw, img, mask, conf, out, low_conf, roi_mask, orientation, paths, seconds) -> dict:
        H, W = mask.shape
        region = np.ones_like(mask, dtype=bool) if roi_mask is None else roi_mask
        n = int(region.sum())
        counts = {c["name"]: int(((mask == c["source_id"]) & region).sum()) for c in self.classes}
        mat = [c["name"] for c in self.classes if c["role"] == "material"]
        mat_total = sum(counts[m] for m in mat)
        cr = conf[region]
        return {
            "input": {"file": path.name, "sha256": hashlib.sha256(raw).hexdigest(), "original_wh": [W, H],
                      "exif_orientation": orientation, "exif_transpose_applied": orientation not in (None, 1)},
            "model": {"name": self.meta["name"], "version": self.meta["version"],
                      "backbone": {k: self.meta["backbone"][k] for k in ("repo", "revision", "checkpoint_sha256")},
                      "head_sha256": self.meta["head"]["sha256"], "taxonomy_version": self.meta["taxonomy_version"],
                      "trained_on": self.meta["training"]["dataset"], "training_run": self.meta["training"]["run_id"]},
            "processing": {"geometry": out["geometry"], "device": "cpu", "dtype": "float32",
                           "model_seconds": round(out["model_seconds"], 3), "total_seconds": round(seconds, 3)},
            "region": {"roi_used": roi_mask is not None, "pixels": n},
            "class_pixel_counts": counts,
            "visible_area_fraction_of_region": {k: round(v / n, 6) if n else None for k, v in counts.items()},
            "visible_area_fraction_of_predicted_material": {m: round(counts[m] / mat_total, 6) if mat_total else None for m in mat},
            "confidence": {"kind": "max softmax over 9 trained classes (UNCALIBRATED; not a probability of correctness)",
                           "mean": round(float(cr.mean()), 6) if n else None,
                           "median": round(float(np.median(cr)), 6) if n else None,
                           "p10": round(float(np.percentile(cr, 10)), 6) if n else None,
                           "low_confidence_threshold": low_conf,
                           "low_confidence_threshold_source": self.meta["inference_defaults"]["low_confidence_threshold_source"],
                           "low_confidence_share": round(float((cr < low_conf).mean()), 6) if n else None},
            "outputs": {k: str(v) for k, v in paths.items()},
            "class_mapping": [{"source_id": c["source_id"], "name": c["name"], "role": c["role"], "colour": c["colour"]}
                              for c in self.classes],
            "warnings": [
                "Fractions are PREDICTED VISIBLE IMAGE AREA only; never mass, volume, density or tonnage.",
                "The model has no background class: sky, ground, buildings and people are forced into a trained class. "
                "Fractions over the whole image include such areas unless an ROI mask is supplied.",
                "Confidence is uncalibrated max softmax; low confidence does not identify unknown materials and "
                "no hazard (e.g. asbestos) can be inferred from this output.",
                "Trained on 301 public images of Melbourne skip bins; not validated on Indian C&D sites. "
                "Human review is required for every use.",
            ] + ([] if roi_mask is not None else ["No ROI supplied: fractions cover the entire image."]),
        }
