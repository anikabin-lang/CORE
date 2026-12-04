"""Measure E3 resolution-ablation feasibility on SYNTHETIC input (no dataset access, no training).

For each candidate configuration, runs the pinned frozen DINOv2-S on random tensors shaped like a
4000x3000 CDW-Seg image after preprocessing, and records per-image feature time, token count, patch
grid, fp32 feature size and process peak working set. Writes JSON to $CORE_DATA_ROOT/runs/e3/feasibility/.

    python scripts/ai/measure_e3_cost.py [--repeats 3]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

import numpy as np  # noqa: E402
import psutil  # noqa: E402
import torch  # noqa: E402

from experiments.e2 import E2Config, FrozenDinov2, padded, resize_dims, set_determinism  # noqa: E402

P = 14


def tiles_for(h: int, w: int, tile: int = 518) -> list[tuple[int, int]]:
    """Split a content area into a grid of tiles no larger than `tile` per side (sizes multiples of 14)."""
    ny, nx = -(-h // tile), -(-w // tile)
    th, tw = padded(-(-h // ny), P), padded(-(-w // nx), P)
    return [(th, tw)] * (ny * nx)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args()
    cfg = E2Config()
    set_determinism(0, cfg.train.num_threads)
    bb = FrozenDinov2()
    proc = psutil.Process()
    W, H = 4000, 3000
    out = {"image": f"{W}x{H} (largest common CDW-Seg size)", "threads": cfg.train.num_threads,
           "note": "synthetic tensors; timings are order-of-magnitude on a laptop CPU", "configs": {}}
    def g(w: int, h: int, L: int) -> list[tuple[int, int]]:
        nw, nh = resize_dims(w, h, L)
        return [(padded(nh, P), padded(nw, P))]

    configs = {}
    for (w, h) in ((4000, 3000), (3000, 4000), (1080, 1920)):
        for L in (518, 588):
            configs[f"global_{L}_from_{w}x{h}"] = g(w, h, L)
    configs.update({
        "A0_global_518": [(padded(resize_dims(W, H, 518)[1], P), padded(resize_dims(W, H, 518)[0], P))],
        "A1_global_784": [(padded(resize_dims(W, H, 784)[1], P), padded(resize_dims(W, H, 784)[0], P))],
        "A2_global_1036": [(padded(resize_dims(W, H, 1036)[1], P), padded(resize_dims(W, H, 1036)[0], P))],
    })
    nw, nh = resize_dims(W, H, 1036)
    configs["A3_tiled_1036_as_518_tiles"] = tiles_for(nh, nw)
    for name, shapes in configs.items():
        times, tokens = [], 0
        for r in range(a.repeats + 1):
            t0 = time.perf_counter()
            for (h, w) in shapes:
                f = bb.features(torch.randn(3, h, w))
                if r == 0:
                    tokens += (h // P) * (w // P) + 1
            if r > 0:
                times.append(time.perf_counter() - t0)
        grid_cells = sum((h // P) * (w // P) for h, w in shapes)
        out["configs"][name] = {"forward_shapes_hw": shapes, "forward_passes": len(shapes), "tokens_total": tokens,
                                "patch_cells": grid_cells, "seconds_per_image_median": round(float(np.median(times)), 3),
                                "feature_mb_fp32": round(grid_cells * 384 * 4 / 2**20, 2)}
        print(name, out["configs"][name], file=sys.stderr, flush=True)
    mi = proc.memory_info()
    out["peak_working_set_mib"] = round(getattr(mi, "peak_wset", mi.rss) / 2**20, 1)
    root = Path(os.environ["CORE_DATA_ROOT"]) / "runs" / "e3" / "feasibility"
    root.mkdir(parents=True, exist_ok=True)
    p = root / f"cost-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.json"
    with p.open("x", encoding="utf-8") as fh:
        fh.write(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"written": str(p)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
