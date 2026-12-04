"""Build leakage-aware ("inferred-group") splits from a committed manifest + audit evidence.

Usage:
    python datasets/tools/make_splits.py codd
    python datasets/tools/make_splits.py cdw-seg

Neither source provides site / pile / sequence identifiers, so groups are INFERRED and labelled
as such (`inferred_group`). They are never written to `group_id`.

codd    : group = union of (a) capture-number blocks of BLOCK consecutive numbers within a
          filename series and (b) connected components of strong object re-occurrence matches.
          Where consecutive capture numbers still land in different splits, the non-train frame
          is marked `excluded_buffer` (not used for training or evaluation).
cdw-seg : group = union of (a) exact-duplicate groups, (b) perceptual near-duplicate clusters,
          (c) uncertain perceptual pairs with consecutive filename numbers (heuristic) and
          (d) EXIF capture-time sessions (gap <= SESSION_GAP_MIN minutes, same device) and
          (e) EXIF GPS proximity (<= GPS_RADIUS_M; coordinates used in memory only) and
          (f) visually confirmed same-scene pairs from manifests/.../review/visual_pair_review.json.

Groups are assigned to train/val/test (70/15/15 by image count) per stratum with a
deterministic SHA-256 ordering, so the output is reproducible.
Writes datasets/manifests/public/<id>/<version>/splits/<split_id>.jsonl and a .summary.json.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from common import REPO_ROOT, data_root, read_jsonl, work_dir, write_jsonl

TARGET = {"train": 0.70, "val": 0.15, "test": 0.15}
BLOCK = int(__import__("os").environ.get("CODD_BLOCK", "20"))
EXCLUDED = "excluded_buffer"
SESSION_GAP_MIN = 30
GPS_RADIUS_M = 250
VERS = {"codd": "v3", "cdw-seg": "v1"}


class DSU:
    def __init__(self) -> None:
        self.p: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: str, b: str) -> None:
        self.p[self.find(a)] = self.find(b)


def gps_latlon(path: Path) -> tuple[float, float] | None:
    """Decimal lat/lon from EXIF GPS, or None. Used in memory only."""
    from PIL import ExifTags, Image
    try:
        with Image.open(path) as im:
            g = im.getexif().get_ifd(ExifTags.IFD.GPSInfo)
    except Exception:
        return None
    try:
        def dec(v, ref):
            d = float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600
            return -d if ref in ("S", "W") else d
        lat, lon = dec(g[2], g[1]), dec(g[4], g[3])
    except (KeyError, TypeError, ValueError, ZeroDivisionError, IndexError):
        return None
    if lat == 0 and lon == 0:
        return None
    return lat, lon


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    from math import asin, cos, radians, sin, sqrt
    la1, lo1, la2, lo2 = map(radians, (*a, *b))
    x = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(x))


def h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def assign(groups: dict[str, list[str]], stratum_of: dict[str, str]) -> dict[str, str]:
    """Greedy deficit assignment per stratum, deterministic order by hash of group key."""
    by_stratum: dict[str, list[str]] = defaultdict(list)
    for g in groups:
        by_stratum[stratum_of[g]].append(g)
    out: dict[str, str] = {}
    for st, gs in sorted(by_stratum.items()):
        total = sum(len(groups[g]) for g in gs)
        have = Counter()
        for g in sorted(gs, key=lambda g: (-len(groups[g]), h(g))):
            split = max(TARGET, key=lambda s: TARGET[s] * total - have[s])
            out[g] = split
            have[split] += len(groups[g])
    return out


def codd(manifest: list[dict]) -> tuple[dict[str, str], dict]:
    wd = work_dir("codd", VERS["codd"])
    om = json.loads((wd / "object_matches.json").read_text("utf-8"))
    dsu = DSU()
    series_of: dict[str, str] = {}
    num_of: dict[str, int] = {}
    for r in manifest:
        sid = r["source_image_id"]
        stem = sid.split("/", 1)[1]
        m = re.match(r"^(?:([A-Za-z_]+)-)?(\d+)$", stem)
        n = int(m.group(2))
        series = m.group(1) or ("numeric_lo" if n <= 500 else "numeric_hi")
        series_of[sid], num_of[sid] = series, n
        dsu.union(sid, f"block:{series}:{n // BLOCK}")
    for r in om["strong_pairs_list"]:
        dsu.union(r["a"], r["b"])
    groups: dict[str, list[str]] = defaultdict(list)
    for r in manifest:
        groups[dsu.find(r["source_image_id"])].append(r["source_image_id"])
    # stratum = majority filename series of the group (series ~ capture session / class family)
    stratum = {g: Counter(series_of[s] for s in m).most_common(1)[0][0] for g, m in groups.items()}
    split_of_group = assign(groups, stratum)
    split = {s: split_of_group[g] for g, m in groups.items() for s in m}
    gid = {s: f"codd-ig-{h(g)[:10]}" for g, m in groups.items() for s in m}

    by_series = defaultdict(list)
    for s in split:
        by_series[series_of[s]].append((num_of[s], s))
    for lst in by_series.values():
        lst.sort()

    def adjacent_pairs():
        for lst in by_series.values():
            for (n1, a), (n2, b) in zip(lst, lst[1:]):
                if n2 - n1 == 1:
                    yield a, b

    # buffer: where consecutive frames fall in different splits, drop the non-train frame from evaluation
    buffered = 0
    for a, b in adjacent_pairs():
        sa, sb = split[a], split[b]
        if sa != sb and EXCLUDED not in (sa, sb):
            victim = b if sb != "train" else a
            split[victim] = EXCLUDED
            buffered += 1

    def live(x: str) -> bool:
        return split[x] != EXCLUDED

    def crosses(pairs: list[dict]) -> int:
        return sum(1 for r in pairs if live(r["a"]) and live(r["b"]) and split[r["a"]] != split[r["b"]])

    adj_total = adj_cross = 0
    for a, b in adjacent_pairs():
        adj_total += 1
        adj_cross += live(a) and live(b) and split[a] != split[b]
    checks = {
        "buffer_excluded_images": buffered,
        "strong_object_matches_crossing_splits": crosses(om["strong_pairs_list"]),
        "uncertain_object_matches_crossing_splits": crosses(om["uncertain_pairs_list"]),
        "adjacent_capture_numbers": adj_total,
        "adjacent_capture_numbers_crossing_splits": adj_cross,
        "source_split_strong_matches_crossing_splits": om["cross_split_strong_pairs"],
    }
    method = {"block_size": BLOCK, "numeric_series_rule": "numeric stems <=500 -> numeric_lo, else numeric_hi",
              "object_match_params": om["params"]}
    return split, {"gid": gid, "checks": checks, "method": method, "groups": len(groups)}


def cdwseg(manifest: list[dict]) -> tuple[dict[str, str], dict]:
    wd = work_dir("cdw-seg", VERS["cdw-seg"])
    dsu = DSU()
    ids = [r["source_image_id"] for r in manifest]
    for i in ids:
        dsu.find(i)
    dup = json.loads((wd / "duplicates.json").read_text("utf-8"))
    for c in dup["near_duplicate_clusters"] + dup["exact_duplicate_groups"]:
        stems = [Path(p).stem for p in c]
        for s in stems[1:]:
            dsu.union(stems[0], s)
    # heuristic: uncertain perceptual pairs whose filename numbers are consecutive (|dn| <= 2)
    num = lambda s: int(re.sub(r"\D", "", s.split("_", 1)[1]))
    heuristic_pairs = 0
    for r in dup["uncertain_pairs"]:
        a, b = Path(r["a"]).stem, Path(r["b"]).stem
        if a[:4] == b[:4] and abs(num(a) - num(b)) <= 2:
            dsu.union(a, b)
            heuristic_pairs += 1
    # human visual review decisions (committed in the manifest folder)
    review_path = REPO_ROOT / "datasets" / "manifests" / "public" / "cdw-seg" / VERS["cdw-seg"] / "review" / "visual_pair_review.json"
    reviewed_same = 0
    if review_path.exists():
        for pr in json.loads(review_path.read_text("utf-8"))["same_scene"]:
            dsu.union(pr["a"], pr["b"])
            reviewed_same += 1
    # GPS site clusters: coordinates are read in memory only and never written anywhere
    files_root = data_root() / "public" / "cdw-seg" / VERS["cdw-seg"] / "original" / "extracted"
    pts = []
    for r in manifest:
        if r.get("original_image_path"):
            ll = gps_latlon(files_root / r["original_image_path"])
            if ll:
                pts.append((r["source_image_id"], ll))
    gps_links = 0
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            if haversine_m(pts[i][1], pts[j][1]) <= GPS_RADIUS_M:
                dsu.union(pts[i][0], pts[j][0])
                gps_links += 1
    # EXIF sessions
    timed = []
    for r in manifest:
        t = r.get("capture_datetime_exif")
        if t:
            try:
                timed.append((r.get("capture_device_exif") or "?", datetime.strptime(t, "%Y:%m:%d %H:%M:%S"), r["source_image_id"]))
            except ValueError:
                pass
    timed.sort()
    sessions = 0
    for (d1, t1, a), (d2, t2, b) in zip(timed, timed[1:]):
        if d1 == d2 and (t2 - t1).total_seconds() <= SESSION_GAP_MIN * 60:
            dsu.union(a, b)
    groups: dict[str, list[str]] = defaultdict(list)
    for i in ids:
        groups[dsu.find(i)].append(i)
    sessions = len(groups)
    stratum = {g: m[0][:4] for g, m in groups.items()}  # filename year prefix (2022/2023)
    split_of_group = assign(groups, stratum)
    split = {s: split_of_group[g] for g, m in groups.items() for s in m}
    gid = {s: f"cdwseg-ig-{h(g)[:10]}" for g, m in groups.items() for s in m}
    near_cross = sum(1 for r in dup["near_duplicate_pairs"] if split[Path(r["a"]).stem] != split[Path(r["b"]).stem])
    unc_cross = sum(1 for r in dup["uncertain_pairs"] if split[Path(r["a"]).stem] != split[Path(r["b"]).stem])
    exact_cross = sum(1 for g in dup["exact_duplicate_groups"] if len({split[Path(p).stem] for p in g}) > 1)
    checks = {"exact_duplicate_groups_crossing_splits": exact_cross,
              "near_duplicate_pairs_crossing_splits": near_cross, "uncertain_pairs_crossing_splits": unc_cross,
              "images_with_exif_time": len(timed), "images_with_usable_gps": len(pts),
              "gps_links_within_radius": gps_links}
    method = {"session_gap_minutes": SESSION_GAP_MIN, "gps_radius_m": GPS_RADIUS_M,
              "near_duplicate_thresholds": dup["thresholds"],
              "heuristic_consecutive_uncertain_pairs_merged": heuristic_pairs,
              "visually_confirmed_same_scene_pairs_merged": reviewed_same}
    return split, {"gid": gid, "checks": checks, "method": method, "groups": sessions}


def main() -> None:
    ds = sys.argv[1]
    data_root()
    ver = VERS[ds]
    mdir = REPO_ROOT / "datasets" / "manifests" / "public" / ds / ver
    manifest = list(read_jsonl(mdir / "manifest.jsonl"))
    split, info = codd(manifest) if ds == "codd" else cdwseg(manifest)
    split_id = f"{ds}-{ver}-inferred-groups-v0"
    rows = [{"source_image_id": r["source_image_id"], "split": split[r["source_image_id"]],
             "inferred_group": info["gid"][r["source_image_id"]]} for r in manifest]
    write_jsonl(mdir / "splits" / f"{split_id}.jsonl", rows)
    counts = Counter(r["split"] for r in rows)
    cls = defaultdict(Counter)
    for r in manifest:
        for c, n in r["source_classes"].items():
            cls[split[r["source_image_id"]]][c] += n
    summary = {
        "split_id": split_id,
        "status": "inferred groups; NOT site-independent",
        "targets": TARGET,
        "images": dict(counts),
        "instances_by_class": {s: dict(sorted(c.items())) for s, c in sorted(cls.items())},
        "inferred_groups": info["groups"],
        "method": info["method"],
        "leakage_checks": info["checks"],
    }
    (mdir / "splits" / f"{split_id}.summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
