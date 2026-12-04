"""Exact and perceptual duplicate detection plus quality checks for acquired web images. Nothing is deleted.

    python datasets/tools/web_acquisition/dedup.py
Compares web images with each other and with the existing CODD and CDW-Seg inventories (SHA-256 and the same
pHash/dHash thresholds as datasets/tools/duplicates.py). Writes manifests/duplicates.json and manifests/quality.jsonl.
Existing inventories are hashed without EXIF transposition, so web images are hashed the same way.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wa_common as wa  # noqa: E402
from common import dhash, phash  # noqa: E402
from duplicates import NEAR_D, NEAR_P, UNC_D, UNC_P, components, popcount64  # noqa: E402

REFERENCE = {"cdw-seg/v1": "cdw-seg/v1/inventory.jsonl", "codd/v3": "codd/v3/inventory.jsonl"}


def describe(path: Path) -> dict:
    with Image.open(path) as im:
        im.load()
        rgb = im.convert("RGB")
    small = rgb.copy()
    small.thumbnail((640, 640))
    a = np.asarray(small.convert("L"), dtype=np.float64)
    lap = (-4 * a[1:-1, 1:-1] + a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:])
    arr = np.asarray(small, dtype=np.float64)
    colourfulness = float(np.mean(np.abs(arr - arr.mean(axis=2, keepdims=True))))
    return {"phash": phash(rgb), "dhash": dhash(rgb), "width": rgb.width, "height": rgb.height,
            "blur_laplacian_var": round(float(lap.var()), 1), "near_monochrome": colourfulness < 3.0,
            "mean_luma": round(float(a.mean()), 1)}


def near_pairs(a: list[tuple[str, int, int]], b: list[tuple[str, int, int]] | None = None) -> list[dict]:
    """Pairs within the uncertain threshold; band 'near' or 'uncertain'. b=None compares a with itself."""
    other = a if b is None else b
    if not a or not other:
        return []
    op = np.array([x[1] for x in other], dtype=np.uint64)
    od = np.array([x[2] for x in other], dtype=np.uint64)
    out = []
    for i, (name, p, d) in enumerate(a):
        dp = popcount64(op ^ np.uint64(p)).astype(int)
        dd = popcount64(od ^ np.uint64(d)).astype(int)
        for j in np.nonzero((dp <= UNC_P) & (dd <= UNC_D))[0]:
            if b is None and j <= i:
                continue
            band = "near" if dp[j] <= NEAR_P and dd[j] <= NEAR_D else "uncertain"
            out.append({"a": name, "b": other[j][0], "phash_distance": int(dp[j]), "dhash_distance": int(dd[j]), "band": band})
    return out


def run(root: Path, work: Path) -> dict:
    records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((root / "metadata" / "records").glob("*.json"))]
    quality, hashes = [], []
    for r in records:
        try:
            q = describe(root / r["relative_path"])
        except Exception as e:  # noqa: BLE001
            quality.append({"image_id": r["image_id"], "corrupt": f"{type(e).__name__}: {e}"})
            continue
        hashes.append((r["image_id"], q["phash"], q["dhash"]))
        quality.append({"image_id": r["image_id"], **{k: v for k, v in q.items() if k not in ("phash", "dhash")},
                        "phash": f"{q['phash']:016x}", "dhash": f"{q['dhash']:016x}",
                        "low_sharpness": q["blur_laplacian_var"] < 60, "dark": q["mean_luma"] < 40})
    by_sha = defaultdict(list)
    for r in records:
        by_sha[r["sha256"]].append(r["image_id"])
    internal = near_pairs(hashes)
    idx = {h[0]: i for i, h in enumerate(hashes)}
    groups = components(len(hashes), [(idx[x["a"]], idx[x["b"]]) for x in internal if x["band"] == "near"])
    result = {"images": len(records), "exact_duplicate_groups": [v for v in by_sha.values() if len(v) > 1],
              "near_pairs": internal, "similarity_groups": [[hashes[i][0] for i in g] for g in groups],
              "thresholds": {"near": [NEAR_P, NEAR_D], "uncertain": [UNC_P, UNC_D]}, "against_existing": {}}
    for name, rel in REFERENCE.items():
        inv = work / rel
        if not inv.is_file():
            result["against_existing"][name] = {"status": "inventory not found; not checked"}
            continue
        ref = [x for x in wa.read_jsonl(inv) if x.get("is_image") and x.get("decode_ok")]
        shas = {x["sha256"]: x["path"] for x in ref}
        refh = [(x["path"], int(x["phash"], 16), int(x["dhash"], 16)) for x in ref if x.get("phash") and x.get("dhash")]
        result["against_existing"][name] = {"reference_images": len(ref),
                                            "exact": [{"a": r["image_id"], "b": shas[r["sha256"]]} for r in records if r["sha256"] in shas],
                                            "pairs": near_pairs(hashes, refh)}
    (root / "manifests" / "duplicates.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    wa.write_jsonl(root / "manifests" / "quality.jsonl", quality)
    return result


def main() -> int:
    root = wa.acq_root()
    r = run(root, wa.data_root() / "work")
    print("images", r["images"], "exact groups", len(r["exact_duplicate_groups"]),
          "near pairs", sum(p["band"] == "near" for p in r["near_pairs"]),
          "uncertain", sum(p["band"] == "uncertain" for p in r["near_pairs"]),
          "similarity groups", len(r["similarity_groups"]))
    for k, v in r["against_existing"].items():
        print(k, {"reference": v.get("reference_images"), "exact": len(v.get("exact", [])),
                  "near": sum(p["band"] == "near" for p in v.get("pairs", [])),
                  "uncertain": sum(p["band"] == "uncertain" for p in v.get("pairs", []))})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
