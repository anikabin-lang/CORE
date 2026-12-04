"""Exact and perceptual duplicate detection over an inventory.jsonl.

Usage:
    python datasets/tools/duplicates.py <dataset_id> <version> [--path-glob PATTERN]

Exact duplicates: identical SHA-256.
Perceptual candidates: 64-bit pHash and dHash Hamming distances.
  near_duplicate : phash <= NEAR_P and dhash <= NEAR_D
  uncertain      : not near, but phash <= UNC_P or dhash <= UNC_D
Thresholds are deliberately conservative and reported with every pair so they can be revisited.

Writes $CORE_DATA_ROOT/work/<id>/<version>/duplicates.json
"""
from __future__ import annotations

import argparse
import fnmatch
import json
from collections import defaultdict

import numpy as np

from common import read_jsonl, work_dir

NEAR_P, NEAR_D = 6, 10
UNC_P, UNC_D = 12, 16


def popcount64(x: np.ndarray) -> np.ndarray:
    x = x.astype(np.uint64)
    out = np.zeros(x.shape, dtype=np.uint8)
    for shift in range(0, 64, 8):
        out += _POP8[((x >> np.uint64(shift)) & np.uint64(0xFF)).astype(np.uint8)]
    return out


_POP8 = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def components(n: int, edges: list[tuple[int, int]]) -> list[list[int]]:
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    return [g for g in groups.values() if len(g) > 1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset_id")
    ap.add_argument("version")
    ap.add_argument("--path-glob", default="*", help="only consider images whose path matches")
    a = ap.parse_args()
    wd = work_dir(a.dataset_id, a.version)

    imgs = [
        r for r in read_jsonl(wd / "inventory.jsonl")
        if r.get("is_image") and r.get("decode_ok") and fnmatch.fnmatch(r["path"], a.path_glob)
    ]
    paths = [r["path"] for r in imgs]

    by_sha: dict[str, list[str]] = defaultdict(list)
    for r in imgs:
        by_sha[r["sha256"]].append(r["path"])
    exact = [sorted(v) for v in by_sha.values() if len(v) > 1]

    ph = np.array([int(r["phash"], 16) for r in imgs], dtype=np.uint64)
    dh = np.array([int(r["dhash"], 16) for r in imgs], dtype=np.uint64)
    near, uncertain = [], []
    near_edges = []
    for i in range(len(imgs) - 1):
        dp = popcount64(ph[i] ^ ph[i + 1:])
        dd = popcount64(dh[i] ^ dh[i + 1:])
        cand = np.nonzero((dp <= UNC_P) | (dd <= UNC_D))[0]
        for k in cand:
            j = i + 1 + int(k)
            if imgs[i]["sha256"] == imgs[j]["sha256"]:
                continue
            rec = {"a": paths[i], "b": paths[j], "phash_dist": int(dp[k]), "dhash_dist": int(dd[k])}
            if dp[k] <= NEAR_P and dd[k] <= NEAR_D:
                near.append(rec)
                near_edges.append((i, j))
            else:
                uncertain.append(rec)

    clusters = [[paths[i] for i in sorted(c)] for c in components(len(imgs), near_edges)]
    out = {
        "dataset_id": a.dataset_id,
        "version": a.version,
        "images_considered": len(imgs),
        "path_glob": a.path_glob,
        "thresholds": {"near": {"phash": NEAR_P, "dhash": NEAR_D}, "uncertain": {"phash": UNC_P, "dhash": UNC_D}},
        "exact_duplicate_groups": exact,
        "near_duplicate_pairs": sorted(near, key=lambda r: (r["phash_dist"], r["dhash_dist"])),
        "near_duplicate_clusters": clusters,
        "uncertain_pairs": sorted(uncertain, key=lambda r: (r["phash_dist"], r["dhash_dist"])),
    }
    (wd / "duplicates.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(
        f"{len(imgs)} images | exact groups {len(exact)} | near pairs {len(near)} "
        f"in {len(clusters)} clusters | uncertain pairs {len(uncertain)}"
    )


if __name__ == "__main__":
    main()
