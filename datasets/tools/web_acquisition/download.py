"""Download originals for stage-1 relevant candidates according to licence category.

    python datasets/tools/web_acquisition/download.py plan                # what would be downloaded
    python datasets/tools/web_acquisition/download.py fetch --limit 20    # small sample first
    python datasets/tools/web_acquisition/download.py fetch
eligible_for_research_training -> originals/ ; requires_legal_review -> quarantine/files/ (capped);
prohibited_or_unverified -> never downloaded. Originals are stored byte-for-byte, verified against the source SHA-1,
and described by an immutable acquisition record metadata/records/<image_id>.json (never rewritten).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import licence  # noqa: E402
import wa_common as wa  # noqa: E402

CAP_ELIGIBLE, CAP_REVIEW = 500, 120
PER_AUTHOR, PER_SERIES, PER_QUERY, PER_DISASTER_FRACTION = 25, 8, 60, 0.10
MIN_FREE = 15 << 30
BUDGET_BYTES = 4 << 30
EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def series_key(rec: dict) -> str:
    """Files from one author whose titles differ only by numbers are treated as one capture series (inferred)."""
    import re
    stem = re.sub(r"\d+", "#", rec["title"].rsplit(".", 1)[0].lower())
    stem = re.sub(r"[\s_\-#()\[\].,]+", " ", stem).strip()
    return f"{(rec.get('author') or 'unknown').lower()}|{stem}"


def priority(rec: dict) -> tuple:
    s = rec["stage1"]
    rare = bool(set(s["topics"]) & {"aac_flyash_block", "tiles_ceramics", "incoming_loads", "recycling_facility",
                                    "reusable_component"})
    return (s["disaster"], not rec["india_evidence"], s["tier"], not rare,
            hashlib.sha256(rec["image_id"].encode()).hexdigest())        # deterministic, not alphabetical


def select(rows: list[dict], category: str, cap: int, per_author: int = PER_AUTHOR) -> list[dict]:
    pool = sorted((r for r in rows if r["licence_category"] == category and r["stage1"]["pass"]), key=priority)
    authors, series, queries, shas = Counter(), Counter(), Counter(), set()
    out, disasters = [], 0
    for r in pool:
        if len(out) >= cap:
            break
        a, s, q = (r.get("author") or "unknown").lower(), series_key(r), r["search_queries"][0]
        if r["source_sha1"] in shas or authors[a] >= per_author or series[s] >= PER_SERIES or queries[q] >= PER_QUERY:
            continue
        if r["stage1"]["disaster"]:
            if disasters >= cap * PER_DISASTER_FRACTION:
                continue
            disasters += 1
        authors[a] += 1
        series[s] += 1
        queries[q] += 1
        shas.add(r["source_sha1"])
        out.append(r)
    return out


def plan(rows: list[dict]) -> dict[str, list[dict]]:
    return {licence.ELIGIBLE: select(rows, licence.ELIGIBLE, CAP_ELIGIBLE),
            licence.REVIEW: select(rows, licence.REVIEW, CAP_REVIEW)}


def target_dir(root: Path, category: str) -> Path:
    if category == licence.ELIGIBLE:
        return root / "originals"
    if category == licence.REVIEW:
        return root / "quarantine" / "files"
    raise ValueError(f"downloads are not permitted for category {category}")


def acquire(client: wa.Client, root: Path, rec: dict) -> tuple[str, str]:
    """-> (status, detail). status: downloaded | exists | failed"""
    record = root / "metadata" / "records" / f"{rec['image_id']}.json"
    if record.exists():
        return "exists", ""
    out = target_dir(root, rec["licence_category"]) / (rec["image_id"] + EXT[rec["mime"]])
    t0 = time.monotonic()
    data = client.get(rec["direct_file_url"], headers={"Accept-Encoding": "identity"}).content
    spare = len(data) / wa.MAX_BYTES_PER_SECOND - (time.monotonic() - t0)
    if spare > 0:
        client.sleep(spare)
    if hashlib.sha1(data).hexdigest() != rec["source_sha1"]:
        return "failed", "SHA-1 differs from the source record"
    if rec.get("file_size") and len(data) != rec["file_size"]:
        return "failed", "size differs from the source record"
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt, size = im.format, im.size
            im.load()
    except Exception as e:  # noqa: BLE001 - any decode failure rejects the file
        return "failed", f"does not decode: {type(e).__name__}"
    if fmt not in ("JPEG", "PNG", "WEBP", "MPO"):
        return "failed", f"unexpected format {fmt}"
    if out.exists():
        if out.read_bytes() != data:
            return "failed", "a different file already exists at the target"
    else:
        wa.write_new(out, data)
    keep = {k: v for k, v in rec.items() if k != "stage1"}
    keep.update(relative_path=out.relative_to(root).as_posix(), sha256=hashlib.sha256(data).hexdigest(),
                file_size=len(data), decoded_format=fmt, decoded_width=size[0], decoded_height=size[1],
                retrieved_utc=wa.utc_now(), stage1=rec["stage1"])
    wa.write_new(record, json.dumps(keep, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    return "downloaded", out.name


def fetch(rows: list[dict], root: Path, limit: int | None, client: wa.Client | None = None) -> Counter:
    client = client or wa.Client(root / "logs" / "requests.jsonl")
    chosen = plan(rows)
    queue = chosen[licence.ELIGIBLE] + chosen[licence.REVIEW]
    if limit:
        queue = chosen[licence.ELIGIBLE][: limit * 3 // 4] + chosen[licence.REVIEW][: limit - limit * 3 // 4]
    stats: Counter = Counter()
    used = sum(p.stat().st_size for d in ("originals", "quarantine") for p in (root / d).rglob("*") if p.is_file())
    streak = 0
    for i, rec in enumerate(queue):
        if shutil.disk_usage(root).free < MIN_FREE or used + (rec.get("file_size") or 0) > BUDGET_BYTES:
            print("stopping: disk or download budget reached")
            break
        try:
            status, detail = acquire(client, root, rec)
        except wa.Refused as e:
            status, detail = "failed", str(e)
            if "401" in detail or "403" in detail or "asks to wait" in detail:
                print("server refusal; stopping:", detail)
                stats["refused"] += 1
                break
        stats[status] += 1
        streak = streak + 1 if status == "failed" else 0
        if status == "downloaded":
            used += rec.get("file_size") or 0
        if status == "failed":
            with (root / "rejected" / "download_failures.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"image_id": rec["image_id"], "reason": detail, "utc": wa.utc_now()}) + "\n")
        if streak >= 8:
            print("stopping: 8 consecutive failures; last:", detail)
            break
        if i % 25 == 0:
            print(f"{i + 1}/{len(queue)} {dict(stats)} {used / 1e6:.0f} MB", flush=True)
    print("done", dict(stats), f"{used / 1e6:.0f} MB")
    return stats


def verify(root: Path) -> list[str]:
    """Re-hash every acquired file against its record."""
    bad = []
    for p in sorted((root / "metadata" / "records").glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        f = root / r["relative_path"]
        if not f.is_file() or wa.sha256_file(f) != r["sha256"]:
            bad.append(r["image_id"])
    return bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["plan", "fetch", "verify"])
    ap.add_argument("--limit", type=int)
    a = ap.parse_args(argv)
    root = wa.acq_root()
    if a.cmd == "verify":
        bad = verify(root)
        print(f"verified {len(list((root / 'metadata' / 'records').glob('*.json')))} records; mismatches: {len(bad)}", bad[:5])
        return 1 if bad else 0
    rows = list(wa.read_jsonl(root / "manifests" / "candidates.jsonl"))
    if a.cmd == "plan":
        for cat, sel in plan(rows).items():
            print(cat, len(sel), f"{sum(r['file_size'] for r in sel) / 1e6:.0f} MB",
                  "india", sum(bool(r["india_evidence"]) for r in sel))
        return 0
    fetch(rows, root, a.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
