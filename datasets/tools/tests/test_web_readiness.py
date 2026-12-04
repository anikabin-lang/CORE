"""Offline tests for the web training-readiness gate. Synthetic noise images and invented pseudonyms only."""
from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web_acquisition"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "field"))
import human_review as hr  # noqa: E402
import licence as lc  # noqa: E402
import training_readiness as tr  # noqa: E402
import wa_common as wa  # noqa: E402

A, B, C = "web-000000000000000a", "web-000000000000000b", "web-000000000000000c"
FLAGGED, QUARANTINED = "web-000000000000000f", "web-000000000000000e"
STAMP = "2026-01-02T10:00:00+00:00"
SPECS = {A: {"group": "g1"}, B: {"group": "g2"}, C: {"group": "g3"},
         FLAGGED: {"group": "g4", "credit": "https://www.facebook.com/x"},
         QUARANTINED: {"group": "g5", "category": lc.REVIEW}}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wa-ready-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        old = os.environ.get("CORE_DATA_ROOT")
        os.environ["CORE_DATA_ROOT"] = str(self.tmp)
        self.addCleanup(lambda: os.environ.__setitem__("CORE_DATA_ROOT", old) if old else os.environ.pop("CORE_DATA_ROOT", None))
        self.root = wa.acq_root()
        self.groups = {i: s["group"] for i, s in SPECS.items()}
        rng = np.random.default_rng(7)
        for iid, spec in SPECS.items():
            category = spec.get("category", lc.ELIGIBLE)
            rel = f"{'quarantine/files' if category == lc.REVIEW else 'originals'}/{iid}.png"
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray((rng.random((60, 80, 3)) * 255).astype("uint8")).save(p)
            rec = {"image_id": iid, "licence_category": category, "relative_path": rel, "sha256": sha(p),
                   "search_queries": ["search:concrete rubble"], "credit": spec.get("credit", ""), "categories": [],
                   "source_page_url": "https://commons.wikimedia.org/wiki/File:x", "licence_id": "CC0-1.0",
                   "licence_url": None, "author": "a", "india_evidence": [], "title": "t"}
            wa.write_new(self.root / "metadata" / "records" / f"{iid}.json", json.dumps(rec))
        wa.write_new(self.root / "licenses" / "reclassified.jsonl", "")
        wa.write_new(self.root / "manifests" / "candidates.jsonl", "{}\n")
        wa.write_new(self.root / "manifests" / "review_manifest.csv", "image_id,similarity_group,grouping_key\n")
        wa.write_new(self.root / "manifests" / "duplicates.json", json.dumps(
            {"near_pairs": [], "against_existing": {"x/v1": {"exact": [], "pairs": []}}}))
        hr.prepare(self.root)
        self.ws = hr.workspace(self.root)
        self.training = self.root / "training"
        self.write_index()

    # ------------------------------------------------------------ fixtures
    def write_index(self):
        rows = list(wa.read_jsonl(self.ws / "review_index.jsonl"))
        for r in rows:
            r["grouping_key"], r["similarity_group"] = self.groups[r["image_id"]], ""
        wa.write_jsonl(self.ws / "review_index.jsonl", rows)

    def record(self, iid):
        return json.loads((self.root / "metadata" / "records" / f"{iid}.json").read_text("utf-8"))

    def csv_file(self, path: Path, fields, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fields, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        return path

    def review_rows(self, decisions: dict, reviewer="rev-TESTER"):
        rows = hr.read_csv(self.ws / "human_review.csv")
        for r in rows:
            if r["image_id"] in decisions:
                r.update({"human_decision": "accept", "primary_scene_type": "concrete_and_reinforcement",
                          "visible_materials": "concrete", "polygon_annotation_suitable": "yes",
                          "image_level_suitable": "yes", "component_detection_suitable": "no",
                          "reviewer": reviewer, "review_timestamp": STAMP, **decisions[r["image_id"]]})
        return rows

    def approve(self, decisions: dict, reviewer="rev-TESTER", name="human_review_rev-TESTER.csv"):
        return hr.approve(self.root, self.csv_file(self.ws / name, hr.HUMAN_FIELDS, self.review_rows(decisions, reviewer)))

    def clearances(self, *ids, **over):
        self.csv_file(self.training / "image_clearances.csv", tr.CLEARANCE_FIELDS, [
            {"image_id": i, "sha256": self.record(i)["sha256"], "licence_id_seen": "CC0-1.0", "people_or_plates": "none",
             "privacy_decision": "", "checked_by": "rev-TESTER", "checked_utc": STAMP, **over} for i in ids])

    def labels(self, *ids, materials="concrete", **over):
        self.csv_file(self.training / "image_labels.csv", tr.LABEL_FIELDS, [
            {"image_id": i, "sha256": self.record(i)["sha256"], "materials": materials, "labels_complete": "yes",
             "verified_by": "rev-TESTER", "verified_utc": STAMP, **over} for i in ids])

    def splits(self, assignment):
        pairs = assignment.items() if isinstance(assignment, dict) else assignment
        self.csv_file(self.training / "splits.csv", tr.SPLIT_FIELDS, [{"image_id": i, "split": s} for i, s in pairs])

    def mask(self, iid, folder="annotations", values=None, size=(80, 60), **over):
        d = self.training / folder
        d.mkdir(parents=True, exist_ok=True)
        m = np.zeros((size[1], size[0]), np.uint8)
        m[5:30, 5:40] = tr.MASK_CLASSES["concrete"] if values is None else values
        Image.fromarray(m).save(d / f"{iid}.png")
        side = {"schema": tr.SEG_SCHEMA, "image_id": iid, "image_sha256": self.record(iid)["sha256"],
                "class_table": tr.MASK_TABLE_VERSION, "taxonomy_version": tr.taxonomy()[0], "mask_file": f"{iid}.png",
                "mask_sha256": sha(d / f"{iid}.png"), "annotator": "ann-01", "reviewer": "rev-TESTER",
                "verified_utc": STAMP, **over}
        (d / f"{iid}.json").write_text(json.dumps(side), encoding="utf-8")

    def ready_pair(self, task_files=("mask", "labels")):
        """A and B fully ready: approved, checked, annotated, split train/val."""
        self.assertEqual(self.approve({A: {}, B: {}})["approved"], 2)
        self.clearances(A, B)
        if "labels" in task_files:
            self.labels(A, B)
        if "mask" in task_files:
            self.mask(A)
            self.mask(B)
        self.splits({A: "train", B: "val"})

    def run_gate(self):
        return tr.evaluate(self.root)

    def counts(self, res):
        return {t: res["tasks"][t]["eligible"] for t in tr.TASKS}

    NOTHING = {"segmentation": 0, "classification": 0, "component_detection": 0}

    # ------------------------------------------------------------ the 15 required cases
    def test_01_blank_template(self):
        res = hr.approve(self.root, self.ws / "human_review.csv")
        self.assertEqual(res["approved"], 0)
        out = self.run_gate()
        self.assertEqual(self.counts(out), self.NOTHING)
        self.assertIn("no_human_approval", out["records"][A]["segmentation"])

    def test_02_ai_only_decisions(self):
        notes = {"relevance_notes": "AI-assisted screening of supplied shortlist; not human review."}
        res = self.approve({A: notes, B: notes}, reviewer="rev-AISCREEN01", name="screening.csv")
        self.assertEqual(res["approved"], 0)
        self.assertTrue(any("AI screening" in p for p in res["problems"]))
        self.assertFalse((self.ws / "approved").exists())
        # renaming only the reviewer, or only removing the note, is still refused
        self.assertTrue(self.approve({A: notes}, name="x.csv")["problems"])
        self.assertTrue(self.approve({A: {}}, reviewer="rev-AIX1", name="y.csv")["problems"])
        self.clearances(A, B)
        self.labels(A, B)
        self.mask(A)
        self.mask(B)
        self.splits({A: "train", B: "val"})
        self.assertEqual(self.counts(self.run_gate()), self.NOTHING)

    def test_02b_hand_made_pool_from_ai_file_zeroes_everything(self):
        self.ready_pair()
        pool = next((self.ws / "approved").glob("approved_pool_*.jsonl"))
        rows = list(wa.read_jsonl(pool))
        rows[0]["reviewer"] = "rev-AISCREEN01"
        wa.write_jsonl(pool, rows)
        out = self.run_gate()
        self.assertEqual(self.counts(out), self.NOTHING)
        self.assertTrue(out["dataset_problems"])

    def test_02c_pool_without_report_or_from_screening_hash(self):
        self.ready_pair()
        report = next((self.ws / "approved").glob("approval_report_*.json"))
        source = self.ws / "human_review_rev-TESTER.csv"
        (self.ws / "ai-screening").mkdir()
        shutil.copy(source, self.ws / "ai-screening" / "screening_decisions.csv")
        self.assertEqual(self.counts(self.run_gate()), self.NOTHING)
        shutil.rmtree(self.ws / "ai-screening")
        report.unlink()
        self.assertEqual(self.counts(self.run_gate()), self.NOTHING)

    def test_03_approved_without_mask(self):
        self.ready_pair(task_files=("labels",))
        out = self.run_gate()
        self.assertEqual(out["tasks"]["segmentation"]["eligible"], 0)
        self.assertIn("missing_annotation", out["records"][A]["segmentation"])

    def test_04_approved_with_valid_mask(self):
        self.ready_pair(task_files=("mask",))
        out = self.run_gate()
        self.assertEqual(out["records"][A]["segmentation"], [])
        self.assertEqual(out["tasks"]["classification"]["eligible"], 0)

    def test_05_unresolved_provenance_flag(self):
        res = self.approve({FLAGGED: {}})
        self.assertEqual((res["approved"], res["accepted_but_flag_open"]), (0, 1))
        self.clearances(FLAGGED)
        self.labels(FLAGGED)
        self.splits({FLAGGED: "train"})
        self.assertIn("unresolved_provenance_flag", self.run_gate()["records"][FLAGGED]["classification"])
        # a clearance signed with the AI namespace does not count; a person's does
        clearance = {"image_id": FLAGGED, "provenance_flag": "reupload_from_social_media", "cleared_utc": STAMP,
                     "basis": "synthetic"}
        fields = ["image_id", "provenance_flag", "cleared_by", "cleared_utc", "basis"]
        self.csv_file(self.ws / "flag_clearances.csv", fields, [{**clearance, "cleared_by": "rev-AISCREEN01"}])
        self.assertEqual(self.approve({FLAGGED: {}}, name="f2.csv")["approved"], 0)
        self.csv_file(self.ws / "flag_clearances.csv", fields, [{**clearance, "cleared_by": "rev-TESTER"}])
        self.assertEqual(self.approve({FLAGGED: {}}, name="f3.csv")["approved"], 1)
        self.assertEqual(self.run_gate()["records"][FLAGGED]["classification"], [])

    def test_06_quarantined(self):
        self.ready_pair()
        pool = next((self.ws / "approved").glob("approved_pool_*.jsonl"))
        rows = list(wa.read_jsonl(pool))
        wa.write_jsonl(pool, rows + [{**rows[0], "image_id": QUARANTINED, "sha256": self.record(QUARANTINED)["sha256"]}])
        out = self.run_gate()
        for task in ("segmentation", "classification"):
            self.assertIn("quarantined_or_licence_not_eligible", out["records"][QUARANTINED][task])
            self.assertNotIn(QUARANTINED, out["tasks"][task]["train"] + out["tasks"][task]["val"])

    def test_07_hash_mismatch(self):
        self.ready_pair()
        p = self.root / "originals" / f"{A}.png"
        Image.new("RGB", (80, 60), "red").save(p)
        out = self.run_gate()
        self.assertIn("hash_mismatch", out["records"][A]["segmentation"])
        self.assertIn("hash_mismatch", out["records"][A]["classification"])
        self.assertEqual(out["records"][B]["segmentation"], [])

    def test_08_missing_original(self):
        self.ready_pair()
        (self.root / "originals" / f"{A}.png").unlink()
        out = self.run_gate()
        self.assertIn("original_missing", out["records"][A]["classification"])
        self.assertFalse(out["tasks"]["classification"]["ready"])

    def test_09_invalid_taxonomy_label(self):
        self.ready_pair()
        self.labels(A, materials="concrete+unobtainium")
        self.mask(A, values=200)
        out = self.run_gate()
        self.assertIn("invalid_taxonomy_label", out["records"][A]["segmentation"])
        self.assertIn("invalid_taxonomy_label", out["records"][A]["classification"])
        self.labels(A, materials="mixed")
        self.mask(A, values=tr.MASK_CLASSES["unknown"])
        out = self.run_gate()
        self.assertIn("unknown_or_unverified_label", out["records"][A]["classification"])
        self.assertIn("mask_has_no_verified_material", out["records"][A]["segmentation"])

    def test_09b_invalid_masks(self):
        self.ready_pair()
        cases = [(dict(size=(40, 30)), "invalid_mask_size"), (dict(values=0), "mask_has_no_verified_material"),
                 (dict(mask_sha256="0" * 64), "mask_hash_mismatch"), (dict(image_sha256="0" * 64), "annotation_for_a_different_image"),
                 (dict(reviewer="ann-01"), "annotation_not_independently_verified"),
                 (dict(reviewer="rev-AISCREEN01"), "annotation_not_independently_verified"),
                 (dict(class_table="other"), "invalid_taxonomy_mapping"), (dict(mask_file="../x.png"), "missing_mask")]
        for kwargs, reason in cases:
            with self.subTest(reason=reason, case=kwargs):
                self.mask(A, **kwargs)
                self.assertIn(reason, self.run_gate()["records"][A]["segmentation"])
        self.mask(A)
        Image.new("RGB", (80, 60)).save(self.training / "annotations" / f"{A}.png")
        self.assertIn("invalid_mask_not_8bit_single_channel_png", self.run_gate()["records"][A]["segmentation"])

    def test_10_source_group_leakage_and_duplicate_splits(self):
        self.groups[B] = self.groups[A]
        self.write_index()
        self.ready_pair()
        out = self.run_gate()
        for i in (A, B):
            self.assertIn("split_leakage", out["records"][i]["segmentation"])
        self.assertEqual(self.counts(out), self.NOTHING)
        self.splits({A: "train", B: "train"})
        self.assertEqual(self.run_gate()["records"][A]["segmentation"], [])
        self.splits([(A, "train"), (A, "val"), (B, "train")])
        out = self.run_gate()
        self.assertIn("invalid_split_assignment", out["records"][A]["segmentation"])
        self.assertIn("split_leakage", out["records"][B]["segmentation"])
        self.splits({A: "test", B: "train"})
        self.assertIn("invalid_split_assignment", self.run_gate()["records"][A]["segmentation"])

    def test_10b_near_pair_leakage_and_missing_group(self):
        self.ready_pair()
        (self.root / "manifests" / "duplicates.json").write_text(json.dumps(
            {"near_pairs": [{"a": A, "b": B}], "against_existing": {"x/v1": {"exact": [], "pairs": []}}}), encoding="utf-8")
        self.assertIn("split_leakage", self.run_gate()["records"][A]["classification"])
        self.groups[A] = ""
        self.write_index()
        self.assertIn("no_source_group", self.run_gate()["records"][A]["classification"])
        (self.root / "manifests" / "duplicates.json").unlink()
        out = self.run_gate()
        self.assertTrue(out["dataset_problems"])
        self.assertEqual(self.counts(out), self.NOTHING)

    def test_11_image_level_only_never_enters_segmentation(self):
        self.approve({A: {"polygon_annotation_suitable": "no"}})
        self.clearances(A)
        self.labels(A)
        self.mask(A)
        self.splits({A: "train"})
        out = self.run_gate()
        self.assertEqual(out["records"][A]["segmentation"], ["not_approved_for_segmentation"])
        self.assertEqual(out["records"][A]["classification"], [])

    def test_12_component_task_ignores_unrelated_annotation(self):
        self.approve({A: {"component_detection_suitable": "yes"}})
        self.clearances(A)
        self.labels(A)
        self.mask(A)
        self.splits({A: "train"})
        self.assertIn("missing_component_annotation", self.run_gate()["records"][A]["component_detection"])
        self.mask(A, folder="components")          # a segmentation sidecar dropped into the component folder
        out = self.run_gate()
        self.assertIn("unrelated_annotation_type", out["records"][A]["component_detection"])
        (self.training / "components" / f"{A}.json").write_text(json.dumps(
            {"schema": tr.COMPONENT_SCHEMA, "image_id": A, "image_sha256": self.record(A)["sha256"],
             "boxes": [{"x0": 1, "y0": 1, "x1": 20, "y1": 20}]}), encoding="utf-8")
        out = self.run_gate()
        self.assertEqual(out["records"][A]["component_detection"], ["component_taxonomy_not_defined"])

    def test_13_rejected_image_cannot_enter(self):
        res = self.approve({A: {}, B: {"human_decision": "reject"}})
        self.assertEqual(res["approved"], 1)
        self.clearances(A, B)
        self.labels(A, B)
        self.mask(B)
        self.splits({A: "train", B: "val"})
        self.assertIn("no_human_approval", self.run_gate()["records"][B]["segmentation"])
        pool = next((self.ws / "approved").glob("approved_pool_*.jsonl"))
        rows = list(wa.read_jsonl(pool))
        wa.write_jsonl(pool, rows + [{**rows[0], "image_id": B, "sha256": self.record(B)["sha256"],
                                      "human_decision": "reject"}])
        out = self.run_gate()
        self.assertIn("approval_row_is_not_a_valid_accept", out["records"][B]["classification"])
        self.assertNotIn(B, out["tasks"]["classification"]["val"])

    def test_13b_newest_pool_wins(self):
        self.ready_pair()
        self.approve({A: {}, B: {"human_decision": "reject"}}, name="later.csv")
        out = self.run_gate()
        self.assertEqual(out["records"][A]["classification"], [])
        self.assertIn("no_human_approval", out["records"][B]["classification"])

    def test_14_valid_classification_only(self):
        self.ready_pair(task_files=("labels",))
        out = self.run_gate()
        self.assertEqual(self.counts(out), {"segmentation": 0, "classification": 2, "component_detection": 0})
        self.assertTrue(out["tasks"]["classification"]["ready"])
        self.assertEqual(out["tasks"]["classification"]["train"], [A])
        self.assertEqual(out["tasks"]["classification"]["val"], [B])

    def test_15_valid_segmentation_ready(self):
        self.ready_pair()
        out = self.run_gate()
        self.assertEqual(self.counts(out), {"segmentation": 2, "classification": 2, "component_detection": 0})
        self.assertTrue(out["tasks"]["segmentation"]["ready"])
        self.assertEqual(out["dataset_problems"], [])

    # ------------------------------------------------------------ further holds
    def test_licence_check_and_privacy(self):
        self.ready_pair()
        for over, reason in ((dict(licence_id_seen="CC-BY-4.0"), "licence_source_page_not_verified"),
                             (dict(checked_by="rev-AISCREEN01"), "licence_source_page_not_verified"),
                             (dict(people_or_plates=""), "privacy_not_decided"),
                             (dict(people_or_plates="present"), "privacy_not_decided")):
            with self.subTest(over=over):
                self.clearances(A, B, **over)
                self.assertIn(reason, self.run_gate()["records"][A]["classification"])
        self.clearances(A, B, people_or_plates="present", privacy_decision="use")
        self.assertEqual(self.run_gate()["records"][A]["classification"], [])

    def test_unresolved_identity(self):
        self.ready_pair()
        self.splits({A: "train", B: "val", "web-ffffffffffffffff": "train"})
        out = self.run_gate()
        self.assertIn("unresolved_image_identity", out["records"]["web-ffffffffffffffff"]["classification"])
        self.assertEqual(self.counts(out), self.NOTHING)

    def test_read_only_deterministic_and_exit_codes(self):
        self.ready_pair()
        snapshot = lambda: {p.relative_to(self.root).as_posix(): sha(p) for p in self.root.rglob("*") if p.is_file()}
        before = snapshot()
        self.assertEqual(self.run_gate(), self.run_gate())
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
            self.assertEqual(tr.main(["--require", "segmentation"]), 0)
            self.assertEqual(tr.main(["--require", "component_detection"]), 1)
            self.assertEqual(tr.main(["--out", str(hr.REPO_ROOT / "datasets" / "never.json")]), 2)
        self.assertFalse((hr.REPO_ROOT / "datasets" / "never.json").exists())
        self.assertEqual(snapshot(), before)

    def test_material_ids_match_the_taxonomy_file(self):
        self.assertEqual(set(hr.MATERIAL_IDS) - {"mixed", "unknown"}, set(tr.taxonomy()[1]))


if __name__ == "__main__":
    unittest.main()
