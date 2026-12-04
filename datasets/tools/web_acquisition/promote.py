"""Promote user-adopted web screening candidates into $CORE_DATA_ROOT/datasets/CORE_WEB_v0.3 (D-045).

    python datasets/tools/web_acquisition/promote.py plan                 # read-only: counts and reconciliation
    python datasets/tools/web_acquisition/promote.py promote --authorised-by "<name>"
    python datasets/tools/web_acquisition/promote.py verify               # re-check the promoted dataset
    python datasets/tools/web_acquisition/promote.py training-manifest   # gate-eligible, annotated images only

No network, no annotation, no clearance. Originals and AI screening files are never modified. Segmentation
and classification candidates are copied byte for byte; held and excluded images are only listed.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "field"))
import adoption as ad  # noqa: E402
import human_review as hr  # noqa: E402
import licence  # noqa: E402
import review  # noqa: E402
import training_readiness as tr  # noqa: E402
import wa_common as wa  # noqa: E402
import web_cvat  # noqa: E402

NAME = "CORE_WEB_v0.3"
POOLS = ("segmentation_candidates", "classification_candidates", "held_provenance", "held_privacy", "held_review",
         "excluded")
PROMOTED = {ad.SEGMENTATION: "segmentation_candidates", ad.CLASSIFICATION: "classification_candidates"}
UNRESOLVED_MATERIALS = ("mixed", "unknown")
# Corrections from the task brief, by image id: (scene override, materials that stay unresolved, note)
CORRECTIONS = {
    "web-8e6b93733e4b78c6": (None, ("concrete",), "concrete roof tile, uncertain: original evidence not reviewed"),
    "web-925e534da3ce244c": (None, (), "terracotta/ceramic tile, not concrete"),
    "web-a02d49f12bf37ab1": ("mixed_demolition_debris", ("tile_ceramic",),
                             "glass/ceramic sheet image: mixed demolition debris; neither material independently "
                             "established"),
}


def dataset_dir(web_root: Path) -> Path:
    return web_root.parents[1] / "datasets" / NAME


def plan(root: Path) -> dict:
    """One row per downloaded record, with its pool. Refuses to continue if the workspace does not check out."""
    ws = hr.workspace(root)
    check = hr.check(root)
    if not check["all_checks_pass"]:
        raise SystemExit("workspace check failed: " + ", ".join(k for k, v in check["checks"].items() if not v))
    recs = {r["image_id"]: r for r in review.records(root)}
    index = {x["image_id"]: x for x in wa.read_jsonl(ws / "review_index.jsonl")}
    outside = {x["image_id"]: x for x in wa.read_jsonl(ws / "pool_exclusions.jsonl")}
    screening = ad.screening_rows(ws)
    if set(screening) != set(index) or set(index) & set(outside) or set(index) | set(outside) != set(recs):
        raise SystemExit("screening, review pool, exclusions and records do not reconcile")
    sequences: dict[str, str] = {}
    groups_file = ws / ad.SPLIT_GROUPS_FILE
    if groups_file.is_file():
        for name, members in json.loads(groups_file.read_text("utf-8"))["never_split_across_train_val"].get(
                "visual_sequences", {}).items():
            sequences.update({m: name for m in members})

    rows = []
    for iid in sorted(recs):
        rec, row, x = recs[iid], screening.get(iid), index.get(iid) or {}
        flags = hr.provenance_flags(rec)
        path = root / rec["relative_path"]
        if not path.is_file() or wa.sha256_file(path) != rec["sha256"]:
            raise SystemExit(f"{iid}: file missing or sha256 differs from its record")
        if row is not None and row["sha256"] != rec["sha256"]:
            raise SystemExit(f"{iid}: screening sha256 differs from the record")
        if row is None:
            pool = "excluded" if iid in ad.MANDATORY_EXCLUDE else "held_provenance"
            reason = "outside the review pool: " + outside[iid]["reason"]
        else:
            held = ad.hold_reason(iid, row, flags)
            use = None if held else ad.use_for(row)
            pool, reason = held if held else (PROMOTED[use], "user-adopted screening accept")
            if not held and rec["licence_category"] != licence.ELIGIBLE:
                raise SystemExit(f"{iid}: adopted image is not licence-eligible")
        scene_override, unresolved, note = CORRECTIONS.get(iid, (None, (), None))
        materials = [m for m in ((row or {}).get("visible_materials") or "").split("+") if m]
        rows.append({
            "image_id": iid, "sha256": rec["sha256"], "pool": pool, "reason": reason,
            "original_path": rec["relative_path"], "source_page_url": rec.get("source_page_url"),
            "author": rec.get("author"), "attribution": rec.get("attribution"), "licence_id": rec.get("licence_id"),
            "licence_url": rec.get("licence_url"), "licence_category": rec["licence_category"],
            "licence_status": "machine-readable category only; source page NOT checked by a person",
            "provenance_flags": flags,
            "privacy_status": ("people or plates noted in screening; undecided" if row and ad.privacy_noted(row)
                               else "not checked"),
            "screening_decision": ((row or {}).get("human_decision") or "").strip() or (
                "pending" if row else "not screened"),
            "screening_reviewer": (row or {}).get("reviewer") or None,
            "screening_note": ad.screening_note(row) if row else None,
            "grouping_key": x.get("grouping_key"), "similarity_group": x.get("similarity_group"),
            "visual_sequence": sequences.get(iid),
            "scene_type": scene_override or (row or {}).get("primary_scene_type") or None,
            "materials_observed": [m for m in materials if m not in UNRESOLVED_MATERIALS and m not in unresolved],
            "materials_unresolved": sorted({m for m in materials if m in UNRESOLVED_MATERIALS} | set(unresolved)),
            "label_status": "AI-observed, user-adopted; NOT verified labels",
            "correction": note,
        })
    return {"rows": rows, "reconciliation": reconcile(root, rows, screening, outside, recs),
            "screening_sha256": wa.sha256_file(ws / ad.SCREENING_FILE), "workspace_check": check["checks"]}


def reconcile(root: Path, rows: list[dict], screening: dict, outside: dict, recs: dict) -> dict:
    accepts = {i for i, r in screening.items() if r["human_decision"] == "accept"}
    polygon = {i for i in accepts if screening[i]["polygon_annotation_suitable"] == "yes"}
    by_id = {r["image_id"]: r for r in rows}
    pools = Counter(r["pool"] for r in rows)
    flagged = {i for i in accepts if by_id[i]["provenance_flags"]}
    prov = {i for i in accepts if by_id[i]["pool"] == "held_provenance"}
    priv = {i for i in accepts if by_id[i]["pool"] == "held_privacy"}
    promoted = {i for i, r in by_id.items() if r["pool"] in PROMOTED.values()}
    return {
        "records": len(rows), "review_pool": len(screening), "outside_review_pool": len(outside),
        "outside_by_category": dict(Counter(x["category"] for x in outside.values())),
        "screening_decisions": dict(Counter((r["human_decision"] or "pending") for r in screening.values())),
        "screening_accepts": len(accepts), "screening_polygon": len(polygon),
        "screening_image_level_only": len(accepts - polygon),
        "mandatory_exclusions": {i: {"reason": w, "was": by_id[i]["screening_decision"] if i in by_id else None,
                                     "removed_an_accept": i in accepts} for i, w in ad.MANDATORY_EXCLUDE.items()},
        "accepts_with_open_flag": sorted(flagged), "accepts_held_provenance": sorted(prov),
        "accepts_held_privacy": sorted(priv),
        "accepts_minus_flagged": len(accepts) - len(flagged),
        "user_authorised_candidates": len(promoted),
        "user_authorised_polygon": pools["segmentation_candidates"],
        "user_authorised_image_level_only": pools["classification_candidates"],
        "accepts_blocked": len(accepts) - len(promoted),
        "pools": {p: pools.get(p, 0) for p in POOLS},
        "checks": {
            "pools_partition_every_record": sum(pools.values()) == len(recs) == len(by_id),
            "accepts_equal_promoted_plus_held": len(accepts) == len(promoted) + len(prov) + len(priv)
            + sum(i in ad.MANDATORY_EXCLUDE for i in accepts),
            "only_accepts_promoted": promoted <= accepts,
            "no_flagged_image_promoted": not any(by_id[i]["provenance_flags"] for i in promoted),
            "no_outside_pool_image_promoted": not promoted & set(outside),
            "no_mandatory_exclusion_or_hold_promoted": not promoted & (set(ad.MANDATORY_EXCLUDE)
                                                                      | set(ad.MANDATORY_PROVENANCE_HOLD)
                                                                      | set(ad.MANDATORY_PRIVACY_HOLD)),
            "no_duplicate_sha256_among_promoted": len({by_id[i]["sha256"] for i in promoted}) == len(promoted),
        },
        "group_report": group_report(root, by_id, promoted),
    }


def group_report(root: Path, by_id: dict, promoted: set[str]) -> dict:
    """Groups that must stay on one side of any future split."""
    out: dict[str, dict] = {}
    for field in ("grouping_key", "similarity_group", "visual_sequence"):
        members: dict[str, list[str]] = {}
        for i in sorted(promoted):
            if by_id[i][field]:
                members.setdefault(by_id[i][field], []).append(i)
        multi = {k: v for k, v in members.items() if len(v) > 1}
        out[field] = {"groups_with_two_or_more_promoted": len(multi),
                      "spanning_both_pools": sum(len({by_id[i]["pool"] for i in v}) > 1 for v in multi.values()),
                      "members": multi}
    dup_file = root / "manifests" / "duplicates.json"
    if dup_file.is_file():
        dup = json.loads(dup_file.read_text("utf-8"))
        out["near_pairs_both_promoted"] = [p for p in dup.get("near_pairs", [])
                                           if p["a"] in promoted and p["b"] in promoted]
        hits = []
        for name, ref in dup.get("against_existing", {}).items():
            for hit in [*ref.get("exact", []), *ref.get("pairs", [])]:
                found = promoted & set(hit.values() if isinstance(hit, dict) else hit)
                hits += [{"dataset": name, "image_id": i} for i in sorted(found)]
        out["overlap_with_public_datasets"] = hits
    return out


def authorisation_text(who: str, stamp: str, rec: dict, screening_sha: str) -> str:
    return f"""# User visual adoption authorisation, 4 December 2026

| Item | Value |
|---|---|
| Authorised by | {who} (project owner, AI/ML and data) |
| Instruction | Task brief "CORE: Promote User-Approved Web Images into Training Dataset v0.3", given 4 December 2026 |
| Recorded at (UTC) | {stamp} |
| Recorded by | The coding agent executing that brief |
| Screening file adopted | `human-review/v0.2/{ad.SCREENING_FILE}`, SHA-256 `{screening_sha}` |

## Scope
> The user has explicitly authorised adoption of the selected visual-screening decisions.

- Adopt the selected polygon candidates as visually approved **segmentation candidates**.
- Adopt the selected image-level candidates as visually approved **classification candidates**.
- Do not adopt images classified as rejected, unsure or pending.
- Apply all subsequent explicit exclusions, holds and corrections.

Result: {rec['user_authorised_polygon']} segmentation and {rec['user_authorised_image_level_only']} classification candidates.

## What this is NOT
- Not an independent human review. The visual screening was AI-assisted (`rev-AISCREEN01`).
- Not a statement that the user inspected every original.
- Not a source-page copyright or licence check.
- Not a privacy clearance.
- Not an annotation, a verified label or a mask. No image becomes training-eligible through this record.
"""


def promote(root: Path, who: str, *, log=print) -> dict:
    if not who.strip():
        raise SystemExit("--authorised-by is required")
    p = plan(root)
    rec = p["reconciliation"]
    if not all(rec["checks"].values()):
        raise SystemExit("reconciliation failed: " + ", ".join(k for k, v in rec["checks"].items() if not v))
    ws, out = hr.workspace(root), dataset_dir(root)
    stamp = wa.utc_now()
    folder = ws / "adoptions" / stamp.replace(":", "").replace("-", "")
    if out.exists() or folder.exists():
        raise SystemExit(f"{out} or {folder} already exists; promotions are never overwritten")
    protected = sorted((ws / "ai-screening").glob("*.*")) + [ws / "human_review.csv", ws / "flag_clearances.csv"]
    before = {f.name: wa.sha256_file(f) for f in protected if f.is_file()}

    text = authorisation_text(who, stamp, rec, p["screening_sha256"])
    folder.mkdir(parents=True)
    (folder / ad.AUTHORISATION_NAME).write_text(text, encoding="utf-8", newline="\n")
    adopted = [{"image_id": r["image_id"], "sha256": r["sha256"],
                "use": ad.SEGMENTATION if r["pool"] == "segmentation_candidates" else ad.CLASSIFICATION}
               for r in p["rows"] if r["pool"] in PROMOTED.values()]
    wa.write_new(folder / "adoption.json", json.dumps({
        "schema": ad.SCHEMA, "decision_source": ad.DECISION_SOURCE, "authorised_by": who, "executed_utc": stamp,
        "authorisation_sha256": wa.sha256_file(folder / ad.AUTHORISATION_NAME),
        "screening_sha256": p["screening_sha256"], "rows": adopted}, indent=1, sort_keys=True))

    for pool in POOLS:
        (out / (pool if pool != "held_review" else "manifests")).mkdir(parents=True, exist_ok=True)
    (out / "reports").mkdir()
    shutil.copyfile(folder / ad.AUTHORISATION_NAME, out / "reports" / ad.AUTHORISATION_NAME)
    rows = p["rows"]
    for r in rows:
        if r["pool"] not in PROMOTED.values():
            continue
        dest = out / r["pool"] / "images" / Path(r["original_path"]).name
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(root / r["original_path"], dest)
        if wa.sha256_file(dest) != r["sha256"]:
            raise SystemExit(f"{r['image_id']}: copy differs from the original")
        r["image_path"] = dest.relative_to(out).as_posix()
        size = tr.open_image(dest)
        if size is None:
            raise SystemExit(f"{r['image_id']}: does not decode")
        r["oriented_width"], r["oriented_height"] = size
        r["annotation_status"] = "not_annotated" if r["pool"] == "segmentation_candidates" else "labels_not_verified"
        r["visual_approval"] = {"source": ad.DECISION_SOURCE, "adoption": folder.name}
        r["training_eligible"] = False

    log("staging oriented, metadata-free copies for annotation")
    register = web_cvat.stage(out, [r for r in rows if r["pool"] == "segmentation_candidates"])

    def manifest(path: Path, items: list[dict]) -> None:
        wa.write_jsonl(path, items)

    for pool in POOLS:
        where = out / "manifests" / "held_review.jsonl" if pool == "held_review" else out / pool / "manifest.jsonl"
        manifest(where, [r for r in rows if r["pool"] == pool])
    manifest(out / "manifests" / "all_records.jsonl", rows)
    manifest(out / "manifests" / "cvat_import.jsonl", register)
    manifest(out / "manifests" / "classification_manifest.jsonl",
             [{k: r[k] for k in ("image_id", "sha256", "image_path", "scene_type", "materials_observed",
                                 "materials_unresolved", "label_status", "licence_id", "author", "source_page_url",
                                 "grouping_key", "similarity_group", "visual_sequence", "training_eligible")}
              for r in rows if r["pool"] == "classification_candidates"])
    manifest(out / "manifests" / "segmentation_training.jsonl", [])  # nothing has a verified mask yet
    if {f.name: wa.sha256_file(f) for f in protected if f.is_file()} != before:
        raise SystemExit("a protected screening or review file changed during promotion")

    gate = tr.evaluate(root)
    wa.write_new(out / "reports" / "readiness_after_promotion.json", json.dumps(
        {"generated_utc": wa.utc_now(), **gate}, indent=1, sort_keys=True))
    sums = {f.relative_to(out).as_posix(): wa.sha256_file(f) for f in sorted(out.rglob("*"))
            if f.is_file() and f.parent.name != "reports"}
    wa.write_new(out / "checksums.sha256", "".join(f"{h}  {n}\n" for n, h in sorted(sums.items())))
    audit = {"schema": "core-web-promotion-audit-0.1", "dataset": NAME, "executed_utc": stamp,
             "adoption_record": str(folder), "authorised_by": who, "decision_source": ad.DECISION_SOURCE,
             "reconciliation": rec, "workspace_checks": p["workspace_check"],
             "protected_files_unchanged": before, "checksums_sha256": wa.sha256_file(out / "checksums.sha256"),
             "readiness": {"dataset_problems": gate["dataset_problems"], "user_adopted_rows": gate["user_adopted_rows"],
                           "human_approved_rows": gate["human_approved_rows"],
                           "eligible": {t: gate["tasks"][t]["eligible"] for t in tr.TASKS},
                           "blocked_reason_counts_adopted": dict(Counter(
                               reason for a in adopted for reason in gate["records"][a["image_id"]][
                                   "segmentation" if a["use"] == ad.SEGMENTATION else "classification"]))},
             "annotations_existing": 0, "annotations_needed": rec["user_authorised_polygon"]}
    wa.write_new(out / "reports" / "CORE_WEB_DATASET_PROMOTION_AUDIT.json", json.dumps(audit, indent=1,
                                                                                      sort_keys=True))
    for pool, name, title in (("segmentation_candidates", "CORE_WEB_SEGMENTATION_CANDIDATES_v0.3.md",
                               "segmentation candidates (annotation needed; no masks exist)"),
                              ("classification_candidates", "CORE_WEB_CLASSIFICATION_CANDIDATES_v0.3.md",
                               "classification candidates (image-level; labels not verified)")):
        wa.write_new(out / "reports" / name, candidate_list([r for r in rows if r["pool"] == pool], title, stamp))
    return audit


def candidate_list(rows: list[dict], title: str, stamp: str) -> str:
    def cell(v) -> str:
        return str(v if v not in (None, [], "") else "-").replace("|", "/").replace("\n", " ")

    lines = [f"# CORE web {title}", "", f"Promoted {stamp} by user adoption of AI screening (D-045). **Not** a human "
             "review, licence check or privacy clearance. **No image here is training-eligible.**", "",
             f"Count: **{len(rows)}**", "",
             "| Image | Scene | Materials observed | Unresolved | Licence (unverified) | Author | Group | Note |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| " + " | ".join(cell(x) for x in (
            r["image_id"], r["scene_type"], ", ".join(r["materials_observed"]), ", ".join(r["materials_unresolved"]),
            r["licence_id"], r["author"], r["visual_sequence"] or r["grouping_key"], r["correction"])) + " |")
    lines += ["", "Source page URLs, attribution strings and SHA-256 values are in the pool's `manifest.jsonl`.", ""]
    return "\n".join(lines)


def training_manifest(root: Path) -> dict:
    """A new manifest listing exactly the images the readiness gate finds eligible for segmentation."""
    gate = tr.evaluate(root)
    records = {r["image_id"]: r for r in review.records(root)}
    rows = []
    for split in tr.SPLITS:
        for iid in gate["tasks"]["segmentation"][split]:
            side = root / "training" / "annotations" / f"{iid}.json"
            rows.append({"image_id": iid, "split": split, "image_path": records[iid]["relative_path"],
                         "image_sha256": records[iid]["sha256"],
                         "annotation_path": side.relative_to(root).as_posix(),
                         "annotation_sha256": wa.sha256_file(side)})
    path = dataset_dir(root) / "manifests" / f"segmentation_training_{wa.utc_now().replace(':', '')}.jsonl"
    wa.write_jsonl(path, rows)
    return {"manifest": str(path), "eligible": len(rows), "train": len(gate["tasks"]["segmentation"]["train"]),
            "val": len(gate["tasks"]["segmentation"]["val"]), "dataset_problems": gate["dataset_problems"]}


def verify(root: Path) -> dict:
    out = dataset_dir(root)
    sums = dict(reversed(line.split("  ", 1)) for line in
                (out / "checksums.sha256").read_text("utf-8").splitlines())
    problems = [f"changed or missing: {n}" for n, h in sums.items()
                if not (out / n).is_file() or wa.sha256_file(out / n) != h]
    seen: dict[str, str] = {}
    for pool in POOLS:
        path = out / "manifests" / "held_review.jsonl" if pool == "held_review" else out / pool / "manifest.jsonl"
        for r in wa.read_jsonl(path):
            if r["image_id"] in seen:
                problems.append(f"{r['image_id']}: in two pools")
            seen[r["image_id"]] = pool
            if wa.sha256_file(root / r["original_path"]) != r["sha256"]:
                problems.append(f"{r['image_id']}: original differs")
            if pool in PROMOTED.values() and wa.sha256_file(out / r["image_path"]) != r["sha256"]:
                problems.append(f"{r['image_id']}: pool copy differs")
    records = {r["image_id"]: r for r in review.records(root)}
    if set(seen) != set(records):
        problems.append("pools do not cover every record exactly once")
    gate = tr.evaluate(root)
    adopted = {i for i, p in seen.items() if p in PROMOTED.values()}
    if gate["user_adopted_rows"] != len(adopted):
        problems.append(f"gate sees {gate['user_adopted_rows']} adoptions, manifests list {len(adopted)}")
    return {"records": len(seen), "pools": dict(Counter(seen.values())), "problems": problems + gate["dataset_problems"],
            "eligible": {t: gate["tasks"][t]["eligible"] for t in tr.TASKS}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "promote", "verify", "training-manifest"])
    ap.add_argument("--authorised-by", default="")
    a = ap.parse_args(argv)
    root = wa.acq_root(create=False)
    if a.command == "plan":
        rec = plan(root)["reconciliation"]
        rec["group_report"] = {k: (v if not isinstance(v, dict) else {x: y for x, y in v.items() if x != "members"})
                               for k, v in rec["group_report"].items()}
        print(json.dumps(rec, indent=1))
        return 0 if all(rec["checks"].values()) else 1
    if a.command == "promote":
        audit = promote(root, a.authorised_by)
        print(json.dumps({k: audit[k] for k in ("executed_utc", "adoption_record", "readiness")}, indent=1))
        return 0
    if a.command == "training-manifest":
        print(json.dumps(training_manifest(root), indent=1))
        return 0
    res = verify(root)
    print(json.dumps(res, indent=1))
    return 1 if res["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
