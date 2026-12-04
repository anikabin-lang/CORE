"""Training-readiness gate for web-sourced images. Read-only: it approves, labels, groups and splits nothing.

    set CORE_DATA_ROOT=C:\\core-data
    python datasets/tools/web_acquisition/training_readiness.py [--out REPORT.json] [--require TASK]

Three independent tasks: segmentation, classification (image-level) and component detection. Every
requirement must be met by a record a person wrote; anything missing is a reason to hold the image.

Inputs under $CORE_DATA_ROOT/web-acquisition/v0.1/ (formats: docs/03-ai-and-data/TRAINING_READINESS_AUDIT.md):
    human-review/v0.2/approved/approved_pool_<time>.jsonl + approval_report_<time>.json   written by `approve`
    human-review/v0.2/{review_index.jsonl, flag_clearances.csv}, manifests/duplicates.json
    training/image_clearances.csv   source-page licence check and privacy decision, per image
    training/image_labels.csv       verified image-level labels
    training/splits.csv             train/val assignment
    training/annotations/<image_id>.json + mask PNG        segmentation (PROPOSED web-segmentation-0.1)
    training/components/<image_id>.json                    component boxes (no component taxonomy exists yet)

Visual approval comes from the newest approved pool, or from the newest verified user-adoption record
(`adoption.py`, D-045), which is reported separately and replaces nothing else: licence check, privacy decision,
labels or mask, split and leakage are still required. Contact sheets, `visible_materials` and AI screening output
are never labels, and AI screening output on its own is never an approval.

Exit code: 0 evaluated; 1 with --require when that task has no usable train and val data; 2 unreadable input.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "field"))
import adoption  # noqa: E402
import human_review as hr  # noqa: E402
import licence  # noqa: E402
import review  # noqa: E402
import wa_common as wa  # noqa: E402
from make_masks import MASK_CLASSES, MASK_TABLE_VERSION  # noqa: E402  (read-only reuse of the class table)

TAXONOMY_FILE = HERE.parents[1] / "mappings" / "core_candidate_categories.yaml"
TASKS = ("segmentation", "classification", "component_detection")
SPLITS = ("train", "val")                  # web images never enter a test or locked evaluation split
SEG_SCHEMA, COMPONENT_SCHEMA = "web-segmentation-0.1", "web-components-0.1"
CLEARANCE_FIELDS = ["image_id", "sha256", "licence_id_seen", "people_or_plates", "privacy_decision",
                    "checked_by", "checked_utc"]
LABEL_FIELDS = ["image_id", "sha256", "materials", "labels_complete", "verified_by", "verified_utc"]
SPLIT_FIELDS = ["image_id", "split"]


def taxonomy() -> tuple[str, frozenset[str]]:
    t = yaml.safe_load(TAXONOMY_FILE.read_text(encoding="utf-8"))
    return t["version"], frozenset(m["id"] for m in t["materials"])


def person(pseudonym: str) -> bool:
    """A well-formed reviewer pseudonym that is not in the namespace reserved for AI output."""
    p = (pseudonym or "").strip()
    return bool(hr.REVIEWER.match(p)) and not hr.is_ai_reviewer(p)


class Table:
    """A CSV keyed by image_id. A wrong header is a dataset problem; a repeated id holds that image."""

    def __init__(self, path: Path, fields: list[str], problems: list[str]):
        self.rows: dict[str, dict] = {}
        self.values: dict[str, set[str]] = defaultdict(set)     # every split ever listed for an id
        self.repeated: set[str] = set()
        if not path.is_file():
            return
        rows = hr.read_csv(path)
        if rows and list(rows[0]) != fields:
            problems.append(f"{path.name}: columns must be exactly {','.join(fields)}")
            return
        for r in rows:
            r = {k: (v or "").strip() for k, v in r.items()}
            if r["image_id"] in self.rows:
                self.repeated.add(r["image_id"])
            self.rows[r["image_id"]] = r
            self.values[r["image_id"]].add(r.get("split", ""))


def latest_approvals(ws: Path, screening_hashes: set[str], problems: list[str]) -> dict[str, list[dict]]:
    """Rows of the newest approved pool only (a later review that drops an image must win)."""
    pools = sorted((ws / "approved").glob("approved_pool_*.jsonl"))
    if not pools:
        return {}
    pool_file = pools[-1]
    report = pool_file.with_name(pool_file.name.replace("approved_pool_", "approval_report_")).with_suffix(".json")
    if not report.is_file():
        problems.append(f"{pool_file.name}: no matching approval report, so it was not written by `approve`")
        return {}
    meta = json.loads(report.read_text(encoding="utf-8"))
    if meta.get("problems") or not meta.get("input_sha256"):
        problems.append(f"{report.name}: approval report is incomplete or records problems")
        return {}
    if meta["input_sha256"] in screening_hashes:
        problems.append(f"{pool_file.name}: built from an AI screening file")
        return {}
    out: dict[str, list[dict]] = defaultdict(list)
    for row in wa.read_jsonl(pool_file):
        out[row.get("image_id", "")].append(row)
    if any(hr.ai_marks(r) for rows in out.values() for r in rows):
        problems.append(f"{pool_file.name}: contains AI screening decisions; the whole approved pool is refused")
        return {}
    return dict(out)


def annotator(pseudonym: str) -> bool:
    p = (pseudonym or "").strip()
    return person(p) or (p.startswith("ann-") and 6 <= len(p) <= 16 and p[4:].isalnum())


def open_image(path: Path) -> tuple[int, int] | None:
    """(width, height) after EXIF orientation, or None if the file does not decode completely."""
    try:
        with Image.open(path) as im:
            im.load()
            return ImageOps.exif_transpose(im).size
    except Exception:  # noqa: BLE001
        return None


def mask_reasons(folder: Path, iid: str, sha: str, size: tuple[int, int], materials: frozenset[str],
                 taxonomy_version: str) -> list[str]:
    side = folder / f"{iid}.json"
    if not side.is_file():
        return ["missing_annotation"]
    try:
        a = json.loads(side.read_text(encoding="utf-8"))
        if a.get("schema") != SEG_SCHEMA:
            return ["annotation_wrong_schema"]
        out = []
        if a.get("image_id") != iid or a.get("image_sha256") != sha:
            out.append("annotation_for_a_different_image")
        if a.get("class_table") != MASK_TABLE_VERSION or a.get("taxonomy_version") != taxonomy_version:
            out.append("invalid_taxonomy_mapping")
        who, check = a.get("annotator", ""), a.get("reviewer", "")
        if not annotator(who) or not person(check) or who == check \
                or not hr._stamp_ok(a.get("verified_utc", "")):
            out.append("annotation_not_independently_verified")
        name = a.get("mask_file", "")
        mask_path = folder / name
        if not name or Path(name).name != name or not mask_path.is_file():
            return out + ["missing_mask"]
        if wa.sha256_file(mask_path) != a.get("mask_sha256"):
            out.append("mask_hash_mismatch")
        with Image.open(mask_path) as im:
            if im.format != "PNG" or im.mode not in ("L", "P"):
                return out + ["invalid_mask_not_8bit_single_channel_png"]
            if im.size != size:
                return out + ["invalid_mask_size"]
            values = {int(v) for v in np.unique(np.asarray(im))}
    except Exception:  # noqa: BLE001
        return ["unreadable_annotation_or_mask"]
    names = {v: k for k, v in MASK_CLASSES.items()}
    if values - set(names):
        out.append("invalid_taxonomy_label")
    if not any(names.get(v) in materials for v in values):
        out.append("mask_has_no_verified_material")
    return out


def label_reasons(t: Table, iid: str, sha: str, materials: frozenset[str]) -> list[str]:
    r = t.rows.get(iid)
    if r is None:
        return ["missing_verified_image_labels"]
    out = ["duplicate_label_rows"] if iid in t.repeated else []
    if r["sha256"] != sha:
        out.append("labels_for_a_different_file")
    if not person(r["verified_by"]) or not hr._stamp_ok(r["verified_utc"]) or r["labels_complete"] != "yes":
        out.append("labels_not_verified")
    values = [m.strip() for m in r["materials"].split("+") if m.strip()]
    if not values:
        out.append("missing_verified_image_labels")
    if any(v in ("mixed", "unknown") for v in values):
        out.append("unknown_or_unverified_label")
    if any(v not in materials and v not in ("mixed", "unknown") for v in values):
        out.append("invalid_taxonomy_label")
    return out


def component_reasons(folder: Path, iid: str, sha: str, size: tuple[int, int]) -> list[str]:
    path = folder / f"{iid}.json"
    if not path.is_file():
        return ["missing_component_annotation"]
    try:
        a = json.loads(path.read_text(encoding="utf-8"))
        if a.get("schema") != COMPONENT_SCHEMA:
            return ["unrelated_annotation_type"]
        out = [] if a.get("image_id") == iid and a.get("image_sha256") == sha else ["annotation_for_a_different_image"]
        boxes = a.get("boxes") or []
        w, h = size
        if not boxes or any(not (0 <= b["x0"] < b["x1"] <= w and 0 <= b["y0"] < b["y1"] <= h) for b in boxes):
            out.append("invalid_component_boxes")
    except Exception:  # noqa: BLE001
        return ["unreadable_annotation_or_mask"]
    return out


def evaluate(root: Path) -> dict:
    ws, training = hr.workspace(root), root / "training"
    problems: list[str] = []
    version, materials = taxonomy()
    recs = {r["image_id"]: r for r in review.records(root)}
    index = {x["image_id"]: x for x in wa.read_jsonl(ws / "review_index.jsonl")} \
        if (ws / "review_index.jsonl").is_file() else {}
    screening = {wa.sha256_file(p) for p in ws.glob("ai-screening/*.csv")}
    approvals = latest_approvals(ws, screening, problems)
    adopted = adoption.load(root, recs, problems)

    flags_cleared: dict[str, set[str]] = defaultdict(set)
    if (ws / "flag_clearances.csv").is_file():
        for c in hr.read_csv(ws / "flag_clearances.csv"):
            if person(c.get("cleared_by", "")) and hr._stamp_ok(c.get("cleared_utc") or "") \
                    and (c.get("basis") or "").strip():
                flags_cleared[c["image_id"]].add(c["provenance_flag"])
    clear = Table(training / "image_clearances.csv", CLEARANCE_FIELDS, problems)
    labels = Table(training / "image_labels.csv", LABEL_FIELDS, problems)
    splits = Table(training / "splits.csv", SPLIT_FIELDS, problems)

    known = set(recs)
    named = set(approvals) | set(adopted) | set(clear.rows) | set(labels.rows) | set(splits.rows)
    for sub in ("annotations", "components"):
        named |= {p.stem for p in (training / sub).glob("*.json")}
    unresolved = sorted(named - known)
    if unresolved:
        problems.append(f"{len(unresolved)} id(s) in training inputs match no acquisition record")

    # ---- leakage: images that must share a side. Existing records only; nothing is derived from pixels here.
    links: dict[str, set[str]] = defaultdict(set)
    for field in ("grouping_key", "similarity_group", "sha256"):
        members: dict[str, list[str]] = defaultdict(list)
        for iid in known:
            value = recs[iid]["sha256"] if field == "sha256" else (index.get(iid) or {}).get(field)
            if value:
                members[value].append(iid)
        for group in members.values():
            for iid in group:
                links[iid].update(group)
    sequences = ws / adoption.SPLIT_GROUPS_FILE          # visual sequences recorded at screening
    if sequences.is_file():
        for groups in json.loads(sequences.read_text(encoding="utf-8")).get("never_split_across_train_val", {}).values():
            for members in groups.values():
                for iid in members:
                    links[iid].update(m for m in members if m in known)
    external: set[str] = set()
    dup_file = root / "manifests" / "duplicates.json"
    if not dup_file.is_file():
        problems.append("manifests/duplicates.json is missing: leakage cannot be checked")
    else:
        dup = json.loads(dup_file.read_text(encoding="utf-8"))
        for pair in dup.get("near_pairs", []):
            links[pair["a"]].add(pair["b"])
            links[pair["b"]].add(pair["a"])
        if not dup.get("against_existing") or any("status" in v for v in dup["against_existing"].values()):
            problems.append("overlap with the existing public datasets has not been checked")
        for ref in dup.get("against_existing", {}).values():
            for hit in [*ref.get("exact", []), *ref.get("pairs", [])]:
                external |= {v for v in (hit.values() if isinstance(hit, dict) else hit) if v in known}
    leaking: set[str] = set()
    seen: set[str] = set()
    for iid in sorted(known):
        if iid in seen:
            continue
        stack, component = [iid], set()
        while stack:                                   # connected component over all links
            x = stack.pop()
            if x not in component:
                component.add(x)
                stack.extend(links[x] - component)
        seen |= component
        if len(set().union(*(splits.values.get(x, set()) for x in component))) > 1:
            leaking |= component

    records, by_task = {}, {t: {s: [] for s in SPLITS} for t in TASKS}
    reason_counts = {t: Counter() for t in TASKS}
    for iid in sorted(known | set(unresolved)):
        rec, common, per_task = recs.get(iid), [], {t: [] for t in TASKS}
        if rec is None:
            common.append("unresolved_image_identity")
            row = None
        else:
            path = root / rec["relative_path"]
            size = None
            if rec["licence_category"] != licence.ELIGIBLE:
                common.append("quarantined_or_licence_not_eligible")
            if iid in hr.EXCLUDE:
                common.append("excluded_licence_conflict")
            if rec["relative_path"].startswith("quarantine/"):
                common.append("quarantined_or_licence_not_eligible")
            if not path.is_file():
                common.append("original_missing")
            elif wa.sha256_file(path) != rec["sha256"]:
                common.append("hash_mismatch")
            else:
                size = open_image(path)
                if size is None:
                    common.append("original_does_not_decode")
            if set(hr.provenance_flags(rec)) - flags_cleared.get(iid, set()):
                common.append("unresolved_provenance_flag")

            rows = approvals.get(iid, [])
            row = rows[0] if len(rows) == 1 else None
            adopt = adopted.get(iid) if not rows else None      # a person's own review supersedes adoption
            if not rows:
                if adopt is None:
                    common.append("no_human_approval")
            elif len(rows) > 1:
                common.append("duplicate_approval_rows")
            else:
                if row.get("human_decision") != "accept" or hr.row_problems(row):
                    common.append("approval_row_is_not_a_valid_accept")
                    row = None
                elif row["sha256"] != rec["sha256"]:
                    common.append("hash_mismatch")

            c = clear.rows.get(iid)
            if c is None or iid in clear.repeated or c["sha256"] != rec["sha256"] or not person(c["checked_by"]) \
                    or not hr._stamp_ok(c["checked_utc"]) or c["licence_id_seen"] != rec["licence_id"]:
                common.append("licence_source_page_not_verified")
            notes = ((row or {}).get("relevance_notes") or "").lower()
            seen_people = "people" in notes or "plates" in notes or (c or {}).get("people_or_plates") == "present"                 or bool(adopt and adopt["privacy_noted"])
            if c is None or c["people_or_plates"] not in ("none", "present") \
                    or (seen_people and c["privacy_decision"] != "use"):
                common.append("privacy_not_decided")

            group = index.get(iid) or {}
            if not (group.get("grouping_key") or group.get("similarity_group")):
                common.append("no_source_group")
            s = splits.rows.get(iid)
            if s is None:
                common.append("no_split_assignment")
            elif iid in splits.repeated or s["split"] not in SPLITS:
                common.append("invalid_split_assignment")
            if iid in leaking:
                common.append("split_leakage")
            if iid in external:
                common.append("matches_another_dataset")

            if size is not None:
                use = adopt["use"] if adopt else None
                if use != adoption.SEGMENTATION and (row is None or row.get("polygon_annotation_suitable") != "yes"):
                    per_task["segmentation"].append("not_approved_for_segmentation")
                per_task["segmentation"] += mask_reasons(training / "annotations", iid, rec["sha256"], size,
                                                         materials, version)
                if use is None and (row is None or row.get("image_level_suitable") != "yes"):
                    per_task["classification"].append("not_approved_for_classification")
                per_task["classification"] += label_reasons(labels, iid, rec["sha256"], materials)
                if row is None or row.get("component_detection_suitable") != "yes":
                    per_task["component_detection"].append("not_approved_for_component_detection")
                per_task["component_detection"] += component_reasons(training / "components", iid, rec["sha256"], size)
            per_task["component_detection"].append("component_taxonomy_not_defined")

        entry = {}
        for t in TASKS:
            reasons = sorted(set(common + per_task[t]))
            entry[t] = reasons
            reason_counts[t].update(reasons)
            if not reasons:
                by_task[t][splits.rows[iid]["split"]].append(iid)
        records[iid] = entry

    # A problem with an input file makes the whole dataset untrustworthy: nothing is eligible.
    if problems:
        by_task = {t: {s: [] for s in SPLITS} for t in TASKS}
    tasks = {t: {"eligible": sum(len(v) for v in by_task[t].values()),
                 "train": by_task[t]["train"], "val": by_task[t]["val"],
                 "ready": all(by_task[t][s] for s in SPLITS),
                 "blocked_reason_counts": dict(sorted(reason_counts[t].items()))} for t in TASKS}
    return {"schema": "web-training-readiness-0.1", "taxonomy_version": version,
            "class_table": MASK_TABLE_VERSION, "records_evaluated": len(records),
            "human_approved_rows": sum(len(v) for v in approvals.values()),
            "user_adopted_rows": len(adopted),
            "dataset_problems": problems, "tasks": tasks, "records": records}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, help="write the full per-image report here (new file, outside Git)")
    ap.add_argument("--require", choices=TASKS, help="exit 1 unless this task has eligible train and val images")
    a = ap.parse_args(argv)
    try:
        result = evaluate(wa.acq_root(create=False))
    except Exception as e:  # noqa: BLE001  - an input that cannot be read must never look like a pass
        print(f"input error: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if a.out:
        if hr.inside_repository(a.out):
            print("refusing to write a report inside the repository (it lists image ids)", file=sys.stderr)
            return 2
        stamped = {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **result}
        wa.write_new(a.out, json.dumps(stamped, indent=1, sort_keys=True))
    summary = {k: v for k, v in result.items() if k != "records"}
    summary["tasks"] = {t: {k: v for k, v in d.items() if k not in SPLITS} for t, d in result["tasks"].items()}
    print(json.dumps(summary, indent=1, sort_keys=True))
    return 1 if a.require and not result["tasks"][a.require]["ready"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
