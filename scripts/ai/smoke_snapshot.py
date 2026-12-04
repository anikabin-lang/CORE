"""Smoke tests on the frozen snapshot (train and val only). Trains nothing and saves no weights.

    python scripts/ai/smoke_snapshot.py --device cpu --equivalence   # loader vs E2 code, all 366 images
    <venv>/python scripts/ai/smoke_snapshot.py --device cuda         # one batch-1 step per split on the GPU

One forward pass, loss and backward pass on the largest-grid train and val images; the head is E2's
untrained linear head and the backbone stays frozen. No optimiser step is taken.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")  # needed for deterministic CUDA

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

import numpy as np  # noqa: E402
import torch  # noqa: E402

from experiments import e2  # noqa: E402
from experiments.paths import core_data_root  # noqa: E402
from segdata import build, loader  # noqa: E402


def equivalence(root: Path, data_root: Path) -> dict:
    """Every snapshot sample against E2's own path over the ORIGINAL manifest and files: bit-identical."""
    cfg = e2.E2Config()
    paths = e2.E2Paths(REPO / "datasets/manifests/public/cdw-seg/v1", REPO / cfg.mapping_file, data_root, "e2")
    import tempfile
    paths_log = Path(tempfile.mkdtemp()) / "access.jsonl"
    split_rows = list(e2.read_jsonl(paths.manifest_dir / "splits" / f"{cfg.split_id}.jsonl"))
    allowed = {r["source_image_id"] for r in split_rows if r["split"] in ("train", "val")}
    guard = e2.GuardedSplit(split_rows, e2.read_manifest_allowed(paths.manifest_dir / "manifest.jsonl", allowed),
                            e2.AccessLog(paths_log), run_id="equivalence")
    ds_yaml = e2.yaml.safe_load((paths.manifest_dir / "dataset.yaml").read_text("utf-8"))
    files_root = data_root / ds_yaml["extraction"]["files_root"]
    space = e2.load_label_space(paths.mapping_path)
    out = {}
    for split in ("train", "val"):
        ds = loader.SnapshotDataset(root, split)
        if [r["source_image_id"] for r in ds.records] != guard.ids(split):
            raise SystemExit(f"{split}: ids differ from E2")
        for i in range(len(ds)):
            s = ds[i]
            rec = guard.record(s["id"])
            x, geom = e2.preprocess(e2.load_image(rec, files_root), cfg.preprocess)
            mask = e2.load_mask(rec, files_root, tuple(geom["original_wh"]))
            t = e2.patch_targets(mask, space, tuple(geom["content_wh"][::-1]), tuple(geom["grid_hw"]), 14,
                                 cfg.targets)
            if not (torch.equal(s["image"], x) and np.array_equal(s["mask"], mask) and s["geom"] == geom
                    and np.array_equal(s["target"].numpy(), t)):
                raise SystemExit(f"{s['id']}: snapshot sample differs from E2")
        out[split] = len(ds)
    return {"identical_to_e2": True, "images": out}


def step(root: Path, device: str) -> dict:
    cfg = e2.E2Config()
    e2.set_determinism(123, cfg.train.num_threads)
    backbone = e2.FrozenDinov2()
    backbone.model.to(device)
    out = {}
    if device == "cuda":
        # E2's strict mode fails here: CUDA has no deterministic 2-D cross-entropy. Warn instead and record it.
        torch.use_deterministic_algorithms(True, warn_only=True)
        out["determinism"] = "warn_only: 2-D cross-entropy has no deterministic CUDA implementation"
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    for split in ("train", "val"):
        ds = loader.SnapshotDataset(root, split)
        pre = cfg.preprocess
        area = []
        for r in ds.records:
            w, h = e2.resize_dims(r["width"], r["height"], pre.long_side)
            area.append(e2.padded(w, 14) * e2.padded(h, 14))
        s = ds[int(np.argmax(area))]  # worst case for memory
        x, t = s["image"], s["target"]
        gh, gw = s["geom"]["grid_hw"]
        assert x.dtype == torch.float32 and x.shape == (3, gh * 14, gw * 14)
        assert t.dtype == torch.int64 and t.shape == (gh, gw)
        values = sorted(torch.unique(t).tolist())
        assert all(v == e2.IGNORE_INDEX or 0 <= v < len(ds.space.scored) for v in values)
        head = e2.LinearHead(backbone.channels, len(ds.space.scored)).to(device)
        tic = time.perf_counter()
        with torch.no_grad():
            tokens = backbone.model(pixel_values=x[None].to(device)).last_hidden_state
        feats = tokens[:, 1:].reshape(1, gh, gw, backbone.channels).permute(0, 3, 1, 2).contiguous()
        logits = head(feats)
        loss = torch.nn.functional.cross_entropy(logits, t[None].to(device), ignore_index=e2.IGNORE_INDEX)
        loss.backward()
        if device == "cuda":
            torch.cuda.synchronize()
        grads = [p.grad for p in head.parameters()]
        finite = bool(torch.isfinite(loss) and all(g is not None and torch.isfinite(g).all() for g in grads))
        nonzero = bool(any(g.abs().sum() > 0 for g in grads))
        backbone.assert_frozen()
        out[split] = {"id": s["id"], "image": [list(x.shape), str(x.dtype)], "target": [list(t.shape), str(t.dtype)],
                      "target_values": values, "logits": list(logits.shape), "loss": round(float(loss.detach()), 6),
                      "finite_loss_and_gradients": finite, "nonzero_gradient": nonzero,
                      "backbone_has_gradients": any(p.grad is not None for p in backbone.model.parameters()),
                      "seconds": round(time.perf_counter() - tic, 2)}
        if not (finite and nonzero):
            raise SystemExit(f"{split}: smoke step failed: {out[split]}")
    if device == "cuda":
        out["vram_mib"] = {"peak_allocated": round(torch.cuda.max_memory_allocated() / 2**20, 1),
                           "peak_reserved": round(torch.cuda.max_memory_reserved() / 2**20, 1),
                           "total": round(torch.cuda.get_device_properties(0).total_memory / 2**20, 1)}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--equivalence", action="store_true")
    ap.add_argument("--snapshot", type=Path)
    a = ap.parse_args()
    data_root = core_data_root()
    root = a.snapshot or data_root / "datasets" / build.SNAPSHOT_NAME
    out = {"snapshot": loader.verify_snapshot(root), "device": a.device, "torch": torch.__version__}
    if a.device == "cuda":
        if not torch.cuda.is_available():
            raise SystemExit("CUDA is not available to this interpreter")
        m = torch.rand(512, 512, device="cuda")
        out["gpu"] = {"name": torch.cuda.get_device_name(0), "cuda_build": torch.version.cuda,
                      "arch_list": torch.cuda.get_arch_list(),
                      "matmul_matches_cpu": bool(torch.allclose((m @ m).cpu(), m.cpu() @ m.cpu(), rtol=1e-4))}
        if not out["gpu"]["matmul_matches_cpu"]:
            raise SystemExit("CUDA matrix product disagrees with the CPU")
    if a.equivalence:
        out["equivalence"] = equivalence(root, data_root)
    out["step"] = step(root, a.device)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
