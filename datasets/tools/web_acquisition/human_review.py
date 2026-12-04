"""Human relevance-review workspace for the web-acquired images (v0.2). Offline; downloads and edits nothing.

    python datasets/tools/web_acquisition/human_review.py prepare            # build the workspace (once)
    python datasets/tools/web_acquisition/human_review.py check              # re-verify the workspace
    python datasets/tools/web_acquisition/human_review.py approve --csv F    # validate decisions, write approved pool

Workspace: <data>/web-acquisition/v0.1/human-review/v0.2/ (outside Git). Source records, manifests, the automated
triage and the photographs are only read. Sheets are grouped by the SEARCH QUERY that retrieved each image (a fixed
mapping below), never by file name, description, keyword topics or pixels, and show only a position and image_id.
The approved pool is the only output meant for later use, and `approve` is the gate: see
docs/03-ai-and-data/WEB_DATASET_HUMAN_REVIEW_PROTOCOL.md.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
import licence  # noqa: E402
import review  # noqa: E402
import wa_common as wa  # noqa: E402

HUMAN_FIELDS = ["image_id", "sha256", "human_decision", "primary_scene_type", "visible_materials",
                "polygon_annotation_suitable", "image_level_suitable", "component_detection_suitable",
                "relevance_notes", "reviewer", "review_timestamp"]
PREFILLED = ("image_id", "sha256")
DECISIONS = ("accept", "reject", "unsure")
YES_NO = ("yes", "no")
GROUPS = ("mixed_demolition_debris", "concrete_and_reinforcement", "brick_and_masonry", "timber", "metals",
          "plastics", "glass_and_ceramics", "incoming_loads_and_skips", "recycling_facilities",
          "uncertain_or_miscellaneous")
# candidates-0.1 material ids plus the two review labels (ANNOTATION_GUIDE.md section 4)
MATERIAL_IDS = ("concrete", "masonry_brick", "masonry_block_other", "tile_ceramic", "natural_stone", "soil_fines",
                "timber", "metal_ferrous", "metal_nonferrous", "metal_unspecified", "plastic_rigid", "plastic_film",
                "plastic_unspecified", "gypsum_plasterboard", "insulation", "paper_cardboard", "textile", "glass",
                "bituminous", "mixed", "unknown")
REVIEWER = re.compile(r"^rev-[A-Z0-9]{2,12}$")
AI_REVIEWER_PREFIX = "rev-AI"                    # reserved for machine screening; never a person
AI_NOTE_MARKER = "ai-assisted screening"
REPO_ROOT = Path(__file__).resolve().parents[3]

# Retrieval query -> sheet group. Order of GROUP_PRIORITY resolves images found by several queries.
QUERY_GROUPS = {
    "incoming_loads_and_skips": ("category:Skips (containers)", "category:Dumpsters", "category:Crane skips (containers)",
                                 "search:truck load rubble", "search:dumpster construction debris"),
    "recycling_facilities": ("category:Materials recovery facilities", "category:Sunset Park Material Recovery Facility",
                             "category:Recycling centres", "category:Scrapyards", "category:Recycling in India",
                             "category:Waste Plastic Recycling Factory (Ilaya, Las Piñas City)",
                             "search:recycling facility construction", "search:construction waste sorting"),
    "brick_and_masonry": ("category:Bricks in India", "category:Autoclaved aerated concrete",
                          "category:Autoclaved aerated concrete in Germany", "category:Ytong", "search:brick rubble",
                          "search:brick kiln India bricks stack"),
    "concrete_and_reinforcement": ("search:concrete rubble", "search:broken concrete pile",
                                   "search:demolished reinforced concrete", "search:rebar demolished concrete",
                                   "category:Rebar on site", "category:Rebar"),
    "glass_and_ceramics": ("search:broken tiles pile", "search:broken glass demolition"),
    "timber": ("category:Wood waste", "search:wood waste demolition"),
    "metals": ("category:Scrap metal", "category:Scrap metal treatment", "search:scrap metal demolition"),
    "plastics": ("category:Plastic waste",),
    "mixed_demolition_debris": ("search:demolition site debris", "search:construction debris", "search:C&D waste",
                                "search:building demolition rubble", "search:construction waste",
                                "search:demolition rubble", "search:demolition waste", "category:Debris",
                                "category:Rubble", "category:Rubble Pile", "category:Demolition",
                                "category:Building demolition", "category:Construction waste"),
}
GROUP_PRIORITY = tuple(QUERY_GROUPS)

# Individually examined licence conflicts: kept out of the review pool until a person resolves them.
EXCLUDE = {
    "web-b5cfa52e25a16861": "labelled public domain, but the source description states a copyright with all rights "
                            "reserved (explicit conflict)",
    "web-445c4df12fbbb26e": "four-panel figure from a journal article, possibly containing third-party images; not a "
                            "photograph",
}


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def is_ai_reviewer(pseudonym: str) -> bool:
    return (pseudonym or "").strip().upper().startswith(AI_REVIEWER_PREFIX.upper())


def ai_marks(row: dict) -> bool:
    """True for a decided row that still carries an AI screening mark. This catches an unedited copy; it cannot
    prove that a person really looked at an image."""
    return bool((row.get("human_decision") or "").strip()) and (
        is_ai_reviewer(row.get("reviewer") or "") or AI_NOTE_MARKER in (row.get("relevance_notes") or "").lower())


def inside_repository(path: Path) -> bool:
    return Path(path).resolve().is_relative_to(REPO_ROOT)


def provenance_flags(r: dict) -> list[str]:
    """Open provenance questions. A flagged image may be reviewed, but needs a recorded clearance to be approved."""
    cats = [c.lower() for c in r.get("categories") or []]
    credit = (r.get("credit") or "").lower()
    out = []
    if "netwerk oorlogsbronnen" in credit and "cc-pd-mark" in cats:
        out.append("pd_mark_statement_from_collection")
    if "pd-author-flickrpdm" in cats:
        out.append("pd_mark_applied_by_flickr_uploader")
    if "facebook.com" in credit:
        out.append("reupload_from_social_media")
    if "allgaeu-erleben" in credit:
        out.append("own_work_claim_cites_third_party_website")
    if "justice.gov/epstein" in credit:
        out.append("sensitive_justice_department_release")
    return out


def group_of(r: dict) -> str:
    found = {g for g, qs in QUERY_GROUPS.items() if set(qs) & set(r.get("search_queries") or [])}
    return next((g for g in GROUP_PRIORITY if g in found), "uncertain_or_miscellaneous")


def workspace(root: Path) -> Path:
    return root / "human-review" / "v0.2"


def source_hashes(root: Path) -> dict[str, str]:
    files = [root / "manifests" / "review_manifest.csv", root / "manifests" / "candidates.jsonl",
             root / "licenses" / "reclassified.jsonl", *sorted((root / "metadata" / "records").glob("*.json"))]
    return {p.relative_to(root).as_posix(): wa.sha256_file(p) for p in files if p.is_file()}


def pool(root: Path) -> tuple[list[dict], list[dict], list[dict]]:
    """(pool records, exclusions, all records) from effective licence categories - never from folders."""
    recs = review.records(root)
    keep, excluded = [], []
    for r in recs:
        why = None
        if r["licence_category"] != licence.ELIGIBLE:
            why = "effective licence category is " + r["licence_category"]
        elif r["image_id"] in EXCLUDE:
            why = EXCLUDE[r["image_id"]]
        elif not (root / r["relative_path"]).is_file():
            why = "file missing"
        elif wa.sha256_file(root / r["relative_path"]) != r["sha256"]:
            why = "file does not match its record"
        (excluded.append({"image_id": r["image_id"], "category": r["licence_category"], "reason": why,
                          "relative_path": r["relative_path"]}) if why else keep.append(r))
    return sorted(keep, key=lambda r: r["image_id"]), excluded, recs


def make_sheet(root: Path, group: str, n: int, total: int, part: list[dict], cols: int = 5, cell: int = 380) -> Image.Image:
    th_h, label_h, head = cell * 3 // 4, 20, 34
    sheet = Image.new("RGB", (cols * cell, head + ((len(part) - 1) // cols + 1) * (th_h + label_h)), "white")
    d = ImageDraw.Draw(sheet)
    d.text((8, 6), f"{group}  sheet {n}/{total}   GROUPED BY SEARCH QUERY, NOT BY CONTENT - not a material label",
           fill="black")
    d.text((8, 19), "Open the original before deciding. Record decisions in human_review.csv by image_id.", fill="black")
    for k, r in enumerate(part):
        x, y = (k % cols) * cell, head + (k // cols) * (th_h + label_h)
        with Image.open(root / r["relative_path"]) as im:
            im.draft("RGB", (cell, cell))
            th = ImageOps.contain(ImageOps.exif_transpose(im).convert("RGB"), (cell - 6, th_h - 2))
        sheet.paste(th, (x + 3, y + 1))
        d.text((x + 6, y + th_h + 4), f"{k + 1:02d}   {r['image_id']}", fill="black")
    return sheet


def prepare(root: Path, per_sheet: int = 25) -> dict:
    ws = workspace(root)
    if ws.exists():
        raise SystemExit(f"{ws} already exists; it is never overwritten (use a new version)")
    before = source_hashes(root)
    keep, excluded, _ = pool(root)
    (ws / "sheets").mkdir(parents=True)

    triage_path = root / "manifests" / "review_manifest.csv"
    triage = {r["image_id"]: r for r in read_csv(triage_path)} if triage_path.is_file() else {}
    by_group: dict[str, list[dict]] = {g: [] for g in GROUPS}
    for r in keep:
        by_group[group_of(r)].append(r)
    index = []
    for gi, g in enumerate(GROUPS, 1):
        rs = by_group[g]
        total = (len(rs) + per_sheet - 1) // per_sheet
        for n in range(total):
            part = rs[n * per_sheet:(n + 1) * per_sheet]
            name = f"{gi:02d}_{g}_{n + 1:02d}.jpg"
            make_sheet(root, g, n + 1, total, part).save(ws / "sheets" / name, quality=88)
            for k, r in enumerate(part):
                t = triage.get(r["image_id"], {})
                index.append({"image_id": r["image_id"], "sha256": r["sha256"], "sheet": name, "position": k + 1,
                              "retrieval_group": g, "search_queries": r["search_queries"],
                              "record_path": f"metadata/records/{r['image_id']}.json",
                              "image_path": r["relative_path"], "source_page_url": r["source_page_url"],
                              "licence_id": r["licence_id"], "licence_url": r["licence_url"], "author": r["author"],
                              "attribution": r.get("attribution"), "provenance_flags": provenance_flags(r),
                              "similarity_group": t.get("similarity_group") or None,
                              "grouping_key": t.get("grouping_key") or None,
                              "automated_triage_unverified": t.get("agent_triage") or None,
                              "location_hint_source_stated_unverified": r.get("india_evidence") or []})
    index.sort(key=lambda x: (x["sheet"], x["position"]))

    buf = io.StringIO()
    w = csv.DictWriter(buf, HUMAN_FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows({**{f: "" for f in HUMAN_FIELDS}, "image_id": x["image_id"], "sha256": x["sha256"]} for x in index)
    wa.write_new(ws / "human_review.csv", buf.getvalue())
    wa.write_new(ws / "review_index.jsonl", "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in index))
    wa.write_new(ws / "pool_exclusions.jsonl", "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in excluded))
    wa.write_new(ws / "flag_clearances.csv", "image_id,provenance_flag,cleared_by,cleared_utc,basis\n")
    wa.write_new(ws / "source_hashes.json", json.dumps(before, indent=1, sort_keys=True))
    report = check(root)
    report["sources_unchanged_by_prepare"] = source_hashes(root) == before
    wa.write_new(ws / "validation_report.json", json.dumps(report, indent=1))
    return report


def check(root: Path) -> dict:
    """Re-verify the workspace against the current records and files."""
    ws = workspace(root)
    keep, excluded, recs = pool(root)
    index = list(wa.read_jsonl(ws / "review_index.jsonl"))
    rows = read_csv(ws / "human_review.csv")
    ids = [x["image_id"] for x in index]
    quarantined = {r["image_id"] for r in recs if r["licence_category"] != licence.ELIGIBLE}
    over_path = root / "licenses" / "reclassified.jsonl"
    reclassified = {x["image_id"] for x in wa.read_jsonl(over_path)} if over_path.is_file() else set()
    q_files = {p.stem for p in (root / "quarantine" / "files").glob("*")}
    sheets = sorted(p.name for p in (ws / "sheets").glob("*.jpg"))
    flags = Counter(f for x in index for f in x["provenance_flags"])
    checks = {
        "pool_ids_unique": len(ids) == len(set(ids)),
        "pool_matches_current_eligible_records": set(ids) == {r["image_id"] for r in keep},
        "no_quarantined_category_in_pool": not set(ids) & quarantined,
        "no_reclassified_id_in_pool": not set(ids) & reclassified,
        "no_quarantine_folder_file_in_pool": not set(ids) & q_files,
        "no_excluded_id_in_pool": not set(ids) & set(EXCLUDE),
        "every_pool_file_matches_its_sha256": all((root / x["image_path"]).is_file() and
                                                 wa.sha256_file(root / x["image_path"]) == x["sha256"] for x in index),
        "csv_has_same_images_in_same_order_as_index": [r["image_id"] for r in rows] == ids,
        "csv_columns_exact": bool(rows) and list(rows[0]) == HUMAN_FIELDS,
        "csv_human_cells_blank": all(not r[f] for r in rows for f in HUMAN_FIELDS if f not in PREFILLED),
        "every_pool_image_on_exactly_one_sheet": len({(x["sheet"], x["position"]) for x in index}) == len(ids)
        and sorted({x["sheet"] for x in index}) == sheets,
        "source_files_unchanged_since_prepare": source_hashes(root) == json.loads(
            (ws / "source_hashes.json").read_text(encoding="utf-8")),
    }
    return {"utc": wa.utc_now(), "records": len(recs),
            "effective_categories": dict(Counter(r["licence_category"] for r in recs)),
            "reclassified_after_download": len(reclassified), "pool": len(ids),
            "excluded": dict(Counter(("licence category" if x["category"] != licence.ELIGIBLE else "individual conflict or file problem")
                                     for x in excluded)),
            "excluded_total": len(excluded), "groups": {g: sum(x["retrieval_group"] == g for x in index) for g in GROUPS},
            "sheets": len(sheets), "images_with_provenance_flags": sum(bool(x["provenance_flags"]) for x in index),
            "provenance_flags": dict(flags), "checks": checks, "all_checks_pass": all(checks.values())}


def _stamp_ok(s: str) -> bool:
    try:
        return datetime.fromisoformat(s.strip().replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False


def row_problems(r: dict) -> list[str]:
    """Format rules for one decided row (blank human_decision = still pending, and then nothing else may be set)."""
    v = {k: (r.get(k) or "").strip() for k in HUMAN_FIELDS}
    if not v["human_decision"]:
        return ["fields filled but human_decision is blank"] if any(v[f] for f in HUMAN_FIELDS if f not in PREFILLED) else []
    out = []
    if v["human_decision"] not in DECISIONS:
        out.append(f"human_decision must be one of {DECISIONS}")
    if not REVIEWER.match(v["reviewer"]):
        out.append("reviewer must be a pseudonym rev-XX")
    if not _stamp_ok(v["review_timestamp"]):
        out.append("review_timestamp must be ISO 8601 with a time zone")
    if v["primary_scene_type"] and v["primary_scene_type"] not in GROUPS:
        out.append("primary_scene_type is not in the list")
    mats = [m.strip() for m in v["visible_materials"].split("+") if m.strip()]
    if any(m not in MATERIAL_IDS for m in mats):
        out.append("visible_materials must be guide ids joined with '+'")
    suit = [v[k] for k in ("polygon_annotation_suitable", "image_level_suitable", "component_detection_suitable")]
    if any(s and s not in YES_NO for s in suit):
        out.append("suitability fields must be yes or no")
    if v["human_decision"] == "accept":
        if not v["primary_scene_type"] or not all(suit):
            out.append("accept needs primary_scene_type and all three suitability fields")
        elif "yes" not in suit:
            out.append("accept with no suitable use")
        if (suit[0] == "yes" or suit[1] == "yes") and not mats:
            out.append("polygon or image-level suitability needs visible_materials")
    return out


def approve(root: Path, csv_path: Path) -> dict:
    """The only route into the approved pool. Any problem at all means nothing is written."""
    ws = workspace(root)
    index = {x["image_id"]: x for x in wa.read_jsonl(ws / "review_index.jsonl")}
    keep, _, _ = pool(root)                        # re-derived now: a later reclassification blocks approval
    current = {r["image_id"]: r for r in keep}
    cleared: dict[str, set[str]] = {}
    for c in read_csv(ws / "flag_clearances.csv"):
        if REVIEWER.match((c.get("cleared_by") or "").strip()) \
                and not is_ai_reviewer(c["cleared_by"]) and _stamp_ok(c.get("cleared_utc") or "") \
                and (c.get("basis") or "").strip():
            cleared.setdefault(c["image_id"], set()).add(c["provenance_flag"])
    rows = read_csv(csv_path)
    problems, approved, waiting = [], [], []
    if not rows or list(rows[0]) != HUMAN_FIELDS:
        problems.append("columns must be exactly: " + ",".join(HUMAN_FIELDS))
        rows = []
    seen: Counter = Counter(r["image_id"] for r in rows)
    problems += [f"{i}: listed {n} times" for i, n in seen.items() if n > 1]
    for r in rows:
        iid = r["image_id"]
        if iid not in index or iid not in current:
            problems.append(f"{iid}: not in the review pool (unknown, excluded, quarantined or reclassified)")
            continue
        if r["sha256"].strip() != current[iid]["sha256"]:
            problems.append(f"{iid}: sha256 does not match the record")
            continue
        problems += [f"{iid}: {p}" for p in row_problems(r)]
        if ai_marks(r):
            problems.append(f"{iid}: AI screening decision, not a human review")
        if r["human_decision"].strip() != "accept":
            continue
        open_flags = sorted(set(provenance_flags(current[iid])) - cleared.get(iid, set()))
        if open_flags:
            waiting.append({"image_id": iid, "open_provenance_flags": open_flags})
        else:
            approved.append({**{k: r[k].strip() for k in HUMAN_FIELDS}, "image_path": current[iid]["relative_path"],
                             "licence_id": current[iid]["licence_id"], "author": current[iid]["author"],
                             "source_page_url": current[iid]["source_page_url"]})
    result = {"problems": problems, "approved": len(approved), "accepted_but_flag_open": len(waiting),
              "decisions": dict(Counter((r.get("human_decision") or "").strip() or "pending" for r in rows)),
              "rows": len(rows), "pool": len(index)}
    if problems:
        result["approved"] = 0
        return result
    if all(not (r.get("human_decision") or "").strip() for r in rows):
        return result                          # nothing reviewed yet: write no pool
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S%f")
    wa.write_new(ws / "approved" / f"approved_pool_{stamp}.jsonl",
                 "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in approved))
    declined = sorted(r["image_id"] for r in rows if (r.get("human_decision") or "").strip() in ("reject", "unsure"))
    wa.write_new(ws / "approved" / f"approval_report_{stamp}.json",
                 json.dumps({**result, "waiting_on_flags": waiting, "declined_ids": declined,
                             "input_sha256": wa.sha256_file(csv_path)}, indent=1))
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["prepare", "check", "approve"])
    ap.add_argument("--csv", type=Path)
    a = ap.parse_args(argv)
    root = wa.acq_root(create=False)
    if a.cmd == "approve":
        res = approve(root, a.csv)
        print(json.dumps(res, indent=1))
        return 1 if res["problems"] else 0
    res = prepare(root) if a.cmd == "prepare" else check(root)
    print(json.dumps(res, indent=1))
    return 0 if res["all_checks_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
