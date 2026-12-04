"""Relevance-review manifest and contact sheets. Thumbnails are made locally from the originals (derived copies).

    python datasets/tools/web_acquisition/review.py manifest   # manifests/review_manifest.csv (never overwritten)
    python datasets/tools/web_acquisition/review.py sheets     # contact-sheets/<set>_<topic>_NN.jpg
Human columns are left blank. Topic groups come from search metadata (agent_suggested_topics), not from the pixels.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
import download as dl  # noqa: E402
import licence  # noqa: E402
import wa_common as wa  # noqa: E402

HUMAN_COLUMNS = ["relevance_decision", "annotation_suitability", "material_tags", "stage", "people_or_plates",
                 "watermark_or_overlay", "reviewer_notes", "reviewer_id", "reviewed_utc"]
COLUMNS = ["image_id", "relative_path", "licence_category", "licence_id", "author", "source_page_url", "title",
           "width", "height", "india_evidence", "agent_suggested_topics", "grouping_key", "grouping_basis",
           "similarity_group", "quality_flags", "agent_triage", "relevance_review_status", *HUMAN_COLUMNS]
PRIMARY = ["incoming_loads", "recycling_facility", "aac_flyash_block", "tiles_ceramics", "reusable_component",
           "brick_masonry", "concrete", "timber", "metal", "glass", "plastic", "soil_fines_plaster", "stone",
           "mixed_debris"]


def records(root: Path) -> list[dict]:
    """Acquisition records with any later licence reclassification applied (licenses/reclassified.jsonl). The record
    files and the stored images are never edited or moved; the override is what counts."""
    path = root / "licenses" / "reclassified.jsonl"
    over = {x["image_id"]: x for x in wa.read_jsonl(path)} if path.is_file() else {}
    out = []
    for p in sorted((root / "metadata" / "records").glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        if r["image_id"] in over:
            r.update(licence_category=over[r["image_id"]]["new_category"],
                     licence_reasons=over[r["image_id"]]["reasons"])
        out.append(r)
    return out


def primary_topic(rec: dict) -> str:
    t = rec["stage1"]["topics"]
    return next((x for x in PRIMARY if x in t), "other")


def rows(root: Path) -> list[dict]:
    dup = json.loads((root / "manifests" / "duplicates.json").read_text(encoding="utf-8"))
    sim = {i: f"sim-{n:03d}" for n, g in enumerate(dup["similarity_groups"]) for i in g}
    q = {x["image_id"]: x for x in wa.read_jsonl(root / "manifests" / "quality.jsonl")}
    out = []
    for r in records(root):
        x = q.get(r["image_id"], {})
        flags = [k for k in ("low_sharpness", "near_monochrome", "dark") if x.get(k)] + \
                (["corrupt"] if x.get("corrupt") else []) + (["disaster_or_conflict"] if r["stage1"]["disaster"] else []) + \
                (["people_mentioned"] if r["stage1"]["mentions_people"] else [])
        out.append({**{c: "" for c in COLUMNS}, "image_id": r["image_id"], "relative_path": r["relative_path"],
                    "licence_category": r["licence_category"], "licence_id": r["licence_id"],
                    "author": r.get("author") or "", "source_page_url": r["source_page_url"], "title": r["title"],
                    "width": r["decoded_width"], "height": r["decoded_height"],
                    "india_evidence": "+".join(r["india_evidence"]), "agent_suggested_topics": "+".join(r["stage1"]["topics"]),
                    "grouping_key": dl.series_key(r), "grouping_basis": "inferred: author + numbered title series",
                    "similarity_group": sim.get(r["image_id"], ""), "quality_flags": "+".join(flags),
                    "relevance_review_status": "pending_human_review"})
    return out


def write_manifest(root: Path) -> Path:
    path = root / "manifests" / "review_manifest.csv"
    if path.exists():
        raise SystemExit(f"{path} exists; it may hold human decisions and is never overwritten")
    buf = io.StringIO()
    w = csv.DictWriter(buf, COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows(root))
    wa.write_new(path, buf.getvalue())
    return path


def sheets(root: Path, per_sheet: int = 30, cols: int = 6, cell: int = 320) -> list[str]:
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in records(root):
        kind = "eligible" if r["licence_category"] == licence.ELIGIBLE else "quarantine"
        topic = "india" if r["india_evidence"] else primary_topic(r)
        groups.setdefault((kind, topic), []).append(r)
    written, index = [], []
    for (kind, topic), rs in sorted(groups.items()):
        for n in range(0, len(rs), per_sheet):
            part = rs[n:n + per_sheet]
            h = ((len(part) - 1) // cols + 1) * (cell * 3 // 4 + 18)
            sheet = Image.new("RGB", (cols * cell, h), "white")
            d = ImageDraw.Draw(sheet)
            name = f"{kind}_{topic}_{n // per_sheet + 1:02d}.jpg"
            for k, r in enumerate(part):
                x, y = (k % cols) * cell, (k // cols) * (cell * 3 // 4 + 18)
                try:
                    with Image.open(root / r["relative_path"]) as im:
                        im.draft("RGB", (cell, cell))
                        th = ImageOps.contain(ImageOps.exif_transpose(im).convert("RGB"), (cell - 4, cell * 3 // 4))
                    sheet.paste(th, (x + 2, y))
                except Exception:  # noqa: BLE001
                    d.text((x + 8, y + 40), "unreadable", fill="red")
                d.text((x + 4, y + cell * 3 // 4 + 3), f"{k + 1:02d}  {r['image_id']}", fill="black")
                index.append({"sheet": name, "position": k + 1, "image_id": r["image_id"]})
            path = root / "contact-sheets" / name
            sheet.save(path, quality=85)
            written.append(name)
    wa.write_jsonl(root / "contact-sheets" / "index.jsonl", index)
    return written


def main(argv: list[str] | None = None) -> int:
    cmd = (sys.argv[1:] if argv is None else argv)[0]
    root = wa.acq_root()
    if cmd == "manifest":
        print(write_manifest(root))
    else:
        print("\n".join(sheets(root)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
