"""Object-level re-occurrence detection for CODD v3.

CODD images share a fixed camera and conveyor background, so whole-image perceptual hashes
cannot separate images. This tool looks for the *same physical object left in place across
frames*: same class, bounding-box IoU >= IOU_MIN, and a perceptual hash of the box crop within
CROP_P (pHash) / CROP_D (dHash). Matches are evidence of shared capture sequences.

Re-placed / rotated objects (the same object photographed again in a new pose) are NOT
detectable this way; that limitation is reported.

Usage:  python datasets/tools/object_matches_codd.py
Writes: $CORE_DATA_ROOT/work/codd/v3/object_matches.json
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

from common import data_root, dhash, hamming, phash, read_jsonl, work_dir

DS, VER = "codd", "v3"
IOU_MIN = 0.80
CROP_P, CROP_D = 8, 12   # strong match
UNC_P, UNC_D = 14, 20    # reported as uncertain


def load_objects(args: tuple[str, str, str]) -> list[dict]:
    xml_path, img_path, key = args
    out = []
    a = ET.parse(xml_path).getroot()
    with Image.open(img_path) as im:
        im.load()
        for k, o in enumerate(a.findall("object")):
            b = [float(o.findtext(f"bndbox/{t}")) for t in ("xmin", "ymin", "xmax", "ymax")]
            b = [max(0, b[0]), max(0, b[1]), min(im.width, b[2]), min(im.height, b[3])]
            if b[2] - b[0] < 8 or b[3] - b[1] < 8:
                continue
            crop = im.crop(tuple(int(round(v)) for v in b))
            out.append({"img": key, "obj": k, "cls": o.findtext("name").strip(), "box": b,
                        "p": phash(crop), "d": dhash(crop)})
    return out


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    ix = np.clip(np.minimum(a[:, None, 2], b[None, :, 2]) - np.maximum(a[:, None, 0], b[None, :, 0]), 0, None)
    iy = np.clip(np.minimum(a[:, None, 3], b[None, :, 3]) - np.maximum(a[:, None, 1], b[None, :, 1]), 0, None)
    inter = ix * iy
    area = lambda x: (x[:, 2] - x[:, 0]) * (x[:, 3] - x[:, 1])
    return inter / (area(a)[:, None] + area(b)[None, :] - inter)


def main() -> None:
    root = data_root() / "public" / DS / VER / "original" / "extracted"
    ext = next(root.glob("*/*"))
    wd = work_dir(DS, VER)
    imgs = [r for r in read_jsonl(wd / "images.jsonl") if r["image"] and r["annotation"]]
    jobs = [(str(root / r["annotation"]), str(root / r["image"]), f'{r["split"]}/{r["stem"]}') for r in imgs]
    with ProcessPoolExecutor(max_workers=6) as ex:
        objs = [o for lst in ex.map(load_objects, jobs, chunksize=16) for o in lst]

    by_cls: dict[str, list[dict]] = defaultdict(list)
    for o in objs:
        by_cls[o["cls"]].append(o)

    strong, unc = [], []
    for cls, lst in by_cls.items():
        boxes = np.array([o["box"] for o in lst])
        for s in range(0, len(lst), 500):
            m = iou_matrix(boxes[s:s + 500], boxes)
            for i_local, j in zip(*np.nonzero(m >= IOU_MIN)):
                i = s + int(i_local)
                j = int(j)
                if j <= i or lst[i]["img"] == lst[j]["img"]:
                    continue
                dp, dd = hamming(lst[i]["p"], lst[j]["p"]), hamming(lst[i]["d"], lst[j]["d"])
                rec = {"cls": cls, "a": lst[i]["img"], "b": lst[j]["img"], "iou": round(float(m[i_local, j]), 3),
                       "crop_phash": dp, "crop_dhash": dd}
                if dp <= CROP_P and dd <= CROP_D:
                    strong.append(rec)
                elif dp <= UNC_P and dd <= UNC_D:
                    unc.append(rec)

    split = lambda k: k.split("/")[0]
    cross = [r for r in strong if split(r["a"]) != split(r["b"])]
    pairs_split = Counter(tuple(sorted((split(r["a"]), split(r["b"])))) for r in strong)
    # image-level connected components over strong matches
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for r in strong:
        parent[find(r["a"])] = find(r["b"])
    comps: dict[str, list[str]] = defaultdict(list)
    for x in list(parent):
        comps[find(x)].append(x)
    comps_l = sorted((sorted(v) for v in comps.values()), key=len, reverse=True)
    multi_split = [c for c in comps_l if len({split(x) for x in c}) > 1]

    out = {
        "objects_hashed": len(objs),
        "params": {"iou_min": IOU_MIN, "strong": {"phash": CROP_P, "dhash": CROP_D}, "uncertain": {"phash": UNC_P, "dhash": UNC_D}},
        "strong_pairs": len(strong),
        "strong_pairs_by_split_pair": {f"{a}|{b}": n for (a, b), n in sorted(pairs_split.items())},
        "cross_split_strong_pairs": len(cross),
        "uncertain_pairs": len(unc),
        "image_components": len(comps_l),
        "images_in_components": sum(len(c) for c in comps_l),
        "components_spanning_splits": len(multi_split),
        "images_in_cross_split_components": sum(len(c) for c in multi_split),
        "largest_components": [c[:40] for c in comps_l[:5]],
        "strong_pairs_list": sorted(strong, key=lambda r: (r["crop_phash"], -r["iou"])),
        "uncertain_pairs_list": sorted(unc, key=lambda r: (r["crop_phash"], -r["iou"]))[:2000],
        "components": comps_l,
    }
    (wd / "object_matches.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if not k.endswith("_list") and k not in ("components", "largest_components")}, indent=1))


if __name__ == "__main__":
    main()
