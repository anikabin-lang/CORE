"""Audit CDW-Seg v1 (train/val only) and freeze CORE_CDW_SEGMENTATION_v1.0.

    python scripts/ai/build_cdw_snapshot.py audit                 # read-only; prints findings
    python scripts/ai/build_cdw_snapshot.py freeze                # audit, then write the snapshot
    python scripts/ai/build_cdw_snapshot.py freeze --dest DIR     # e.g. a second build to test reproducibility
    python scripts/ai/build_cdw_snapshot.py verify [--path DIR]   # re-hash a frozen snapshot

Requires CORE_DATA_ROOT outside the repository. Exit 1 if there is a blocking finding.
A Python audit hook records every file and archive member opened and fails the run if one belongs to a
test image.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from experiments.e2 import read_jsonl  # noqa: E402
from experiments.paths import core_data_root  # noqa: E402
from segdata import build, loader  # noqa: E402

DOCS = REPO / "docs" / "03-ai-and-data"
OPENED: set[str] = set()


def _hook(event: str, args) -> None:
    if event == "open" and args and isinstance(args[0], (str, bytes)):
        OPENED.add(Path(args[0] if isinstance(args[0], str) else args[0].decode()).stem)


def _track_zip_members() -> None:
    real_get = zipfile.ZipFile.getinfo

    def getinfo(self, name):
        OPENED.add(Path(name).stem)
        return real_get(self, name)

    zipfile.ZipFile.getinfo = getinfo


def _table(header: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def documents(mapping_labels: list[dict]):
    def make(s: dict, issues: list[dict], sid: str, released: bool) -> tuple[str, str]:
        names = [(l["source_label"], l.get("source_id"), l.get("core_candidate")) for l in mapping_labels
                 if l.get("source_id") is not None]
        total = {p: sum(s["pixels"][p].values()) for p in ("train", "val")}
        class_rows = []
        for label, value, cand in names:
            row = [label, value, cand or "unresolved (ignored)"]
            for p in ("train", "val"):
                px = s["pixels"][p].get(label, 0)
                row += [f"{px:,}", f"{100 * px / total[p]:.2f}%", s["images_with_label"][p].get(label, 0),
                        s["instances"][p].get(label, "-")]
            class_rows.append(row)
        classes = _table(["Source", "Value", "CORE class", "Train px", "Train %", "Train images", "Train instances",
                          "Val px", "Val %", "Val images", "Val instances"], class_rows)
        patches = sorted(set(s["patch_targets"]["train"]) | set(s["patch_targets"]["val"]))
        patch_table = _table(["Patch target", "Train", "Val"], [[k, f"{s['patch_targets']['train'].get(k, 0):,}",
                                                                 f"{s['patch_targets']['val'].get(k, 0):,}"]
                                                                for k in patches])
        status = "frozen release" if released else "**CANDIDATE, blocked**"
        lic = s["licence"]
        card = f"""# Dataset card: CORE CDW Segmentation v1.0

**Snapshot ID:** `{sid}` · **Status:** {status} · **Location:** `$CORE_DATA_ROOT/datasets/{build.SNAPSHOT_NAME}/` (outside Git)

## Summary
| Item | Value |
|---|---|
| Task | Semantic segmentation of C&D materials and visible-area composition |
| Source | CDW-Seg v1 only (Figshare 10.6084/m9.figshare.28573229.v1) |
| Training images | **{s['images']['train']}** ({s['inferred_groups']['train']} inferred groups) |
| Validation images | **{s['images']['val']}** ({s['inferred_groups']['val']} inferred groups) |
| Test images | {s['test_images_sealed']}, sealed; **not in the snapshot** |
| Split | `cdw-seg-v1-inferred-groups-v0`, unchanged from E2 |
| Annotations | Published VOC class masks, copied byte for byte |
| Licence | {lic['declared_spdx']} (evidence: Figshare API record, licence `{lic.get('evidence_licence_name')}`) |

## Classes and pixel counts
{classes}
Roles: eight materials; `BIN` is trained and scored as `ignore_container` but left out of material mIoU and
composition; `_background_` (unlabelled) and `CP` (unresolved) are ignored. `GL` exists only in the Labelme
files ({s['labelme_shapes'].get('GL', 0)} train/val polygons) and is class 0 in the published masks.

## Patch targets (518 px long side, 14 px patches, E2 rule)
{patch_table}
## Excluded sources
{_table(['Source', 'Reason'], [list(x) for x in build.EXCLUDED_SOURCES])}
## Intended use and limits
- Training and validation of CORE's segmentation baseline. Results are **validation-only**.
- Splits use **inferred** groups. They do not show generalisation to unseen sites.
- Melbourne skip-bin scenes. No claim about Indian C&D waste or field accuracy.
- Visible-area fractions only. **No mass, volume or density can be inferred from pixels.**
- Unannotated debris is unlabelled, not background: it is neither rewarded nor penalised.
- Validation coverage is thin for `soil_fines` (FD) and `gypsum_plasterboard` (PB); both are excluded from model
  selection, not from the dataset.
- Class expansions (for example CB = concrete) are partly inferred; see `datasets/mappings/cdw-seg-v1.yaml`.
- CC0 covers the authors' rights, not privacy. Images may show people and vehicles. EXIF GPS: derived JPEGs used
  here {s['exif_gps_images']['derived_jpeg']}, original files {s['exif_gps_images']['original']} (train/val).
"""
        by_code = _table(["Code", "Count"], sorted([list(kv) for kv in s["issue_counts"].items()]))
        issue_rows = [[i["image_id"] or "-", i["severity"], i["code"], i["detail"].replace("|", "/")[:160],
                       i["disposition"]] for i in issues]
        dup_rows = [[", ".join(d["ids"]), ", ".join(d["splits"]), d["mask_agreement_on_labelled_union"]]
                    for d in s["exact_duplicate_groups"]]
        e2m = s["e2_input_match"] or {}
        report = f"""# Quality audit: CORE CDW Segmentation v1.0

**Snapshot ID:** `{sid}` · **Blocking findings:** {s['blockers']} · Scope: **train and val only**

## Checks
| Check | Result |
|---|---|
| Images and masks present, decodable, same size | {s['images']['train'] + s['images']['val']} of {s['images']['train'] + s['images']['val']} audited |
| Archive SHA-256 equals `dataset.yaml` | {sum(a['match'] for a in s['archives'])} of {len(s['archives'])} |
| Extracted images and masks equal their archive members (size, CRC-32) | {'failed' if s['issue_counts'].get('extracted_file_differs_from_archive') else 'all'} |
| Image bytes equal the E2 input checksum list | {e2m.get('identical')} ({e2m.get('snapshot_unique')} unique files) |
| Mask values inside the taxonomy | {'failed' if s['issue_counts'].get('invalid_mask_values') else 'all'} |
| Empty masks | {s['issue_counts'].get('empty_mask', 0)} |
| VOC mask against rasterised Labelme polygons | {s['mask_polygon_agreement']} |
| Inferred groups spanning splits (whole split file) | {s['groups_spanning_splits']} |
| Exact duplicate groups | {len(s['exact_duplicate_groups'])}; crossing train/val: {sum(len(d['splits']) > 1 for d in s['exact_duplicate_groups'])} |
| Near-duplicate pairs across train/val (pHash ≤ 6 and dHash ≤ 10) | {len(s['near_duplicate_cross_split'])} |
| Weaker hash candidates across train/val (pHash ≤ 12 or dHash ≤ 16) | {len(s['uncertain_cross_split'])} |
| Smallest capture-time gap between a train and a val image | {s['min_capture_gap_train_val_minutes']} min (times known: {s['images_with_capture_time']}) |
| Licence | declared and evidence agree: {s['licence']['verified']} |

Leakage involving **test** images was not recomputed, because test is sealed. It is inherited from the split's
build-time checks (`splits/cdw-seg-v1-inferred-groups-v0.summary.json`: 0 exact, near or uncertain pairs
crossing). No site identifiers exist, so different views of one site may still cross splits.

## Exact duplicates
{_table(['Images', 'Split', 'Mask agreement'], dup_rows) if dup_rows else 'None.'}
## Findings by code
{by_code}
## Every record
{_table(['Image', 'Severity', 'Code', 'Detail', 'Disposition'], issue_rows)}"""
        return card, report

    return make


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["audit", "freeze", "verify"])
    ap.add_argument("--dest", type=Path, help="parent directory of the snapshot (default: $CORE_DATA_ROOT/datasets)")
    ap.add_argument("--path", type=Path, help="snapshot to verify")
    ap.add_argument("--publish-docs", action="store_true", help="also write the card and audit into docs/")
    a = ap.parse_args(argv)
    root = core_data_root()
    dest = a.dest or root / "datasets"
    if a.command == "verify":
        print(json.dumps(loader.verify_snapshot(a.path or dest / build.SNAPSHOT_NAME), indent=1))
        return 0
    paths = build.BuildPaths(REPO / "datasets" / "manifests" / "public" / "cdw-seg" / "v1",
                             REPO / "datasets" / "mappings" / "cdw-seg-v1.yaml", root)
    split_file = paths.manifest_dir / "splits" / f"{paths.split_id}.jsonl"
    sealed = {r["source_image_id"] for r in read_jsonl(split_file) if r["split"] not in build.SPLITS}
    _track_zip_members()
    sys.addaudithook(_hook)
    result = build.audit(paths, expected_counts={"train": 301, "val": 65, "test": 64},
                         e2_checksums=root / "runs" / "e2" / "expected_trainval_checksums.txt")
    out = {"summary": result["summary"], "blockers": result["blockers"]}
    if a.command == "freeze":
        extra = {"code": {p.relative_to(REPO).as_posix(): build.sha256_file(p) for p in sorted(
            [*(REPO / "ml" / "segdata").glob("*.py"), REPO / "ml" / "experiments" / "e2.py",
             REPO / "ml" / "evaluation" / "labels.py", REPO / "ml" / "evaluation" / "semseg.py",
             Path(__file__).resolve()])}}
        frozen = build.freeze(result, dest, documents=documents(result["mapping"]["labels"]), provenance_extra=extra)
        card, report = frozen.pop("card"), frozen.pop("report")
        out["snapshot"] = frozen
        if a.publish_docs:
            for name, text in (("CORE_CDW_SEGMENTATION_DATASET_CARD_v1.0.md", card),
                               ("CORE_CDW_SEGMENTATION_QUALITY_AUDIT_v1.0.md", report)):
                (DOCS / name).write_text(text, encoding="utf-8", newline="\n")
    touched = sorted(OPENED & sealed)
    out["sealed_test_files_opened"] = len(touched)
    print(json.dumps(out, indent=1, sort_keys=True, default=str))
    if touched:
        print("FATAL: a sealed test file was opened", file=sys.stderr)
        return 3
    return 1 if result["blockers"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
