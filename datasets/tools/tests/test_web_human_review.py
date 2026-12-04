"""Offline tests for the human-review workspace and approval gate (synthetic noise images only)."""
from __future__ import annotations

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
import fieldlib as fl  # noqa: E402
import human_review as hr  # noqa: E402
import licence as lc  # noqa: E402
import wa_common as wa  # noqa: E402

CONFLICT = "web-b5cfa52e25a16861"


class HumanReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wa-hr-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        old = os.environ.get("CORE_DATA_ROOT")
        os.environ["CORE_DATA_ROOT"] = str(self.tmp)
        self.addCleanup(lambda: os.environ.__setitem__("CORE_DATA_ROOT", old) if old else os.environ.pop("CORE_DATA_ROOT", None))
        self.root = wa.acq_root()
        rng = np.random.default_rng(5)
        specs = [("web-0000000000000001", lc.ELIGIBLE, ["search:concrete rubble", "search:construction debris"], ""),
                 ("web-0000000000000002", lc.ELIGIBLE, ["category:Dumpsters"], ""),
                 ("web-0000000000000003", lc.ELIGIBLE, ["category:Waste in India"], "https://www.facebook.com/photo"),
                 ("web-0000000000000004", lc.REVIEW, ["search:construction debris"], ""),
                 ("web-0000000000000005", lc.ELIGIBLE, ["search:construction debris"], ""),   # reclassified later
                 (CONFLICT, lc.ELIGIBLE, ["search:construction debris"], "")]
        for iid, cat, queries, credit in specs:
            folder = "quarantine/files" if cat == lc.REVIEW else "originals"
            p = self.root / folder / f"{iid}.png"
            p.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray((rng.random((60, 80, 3)) * 255).astype("uint8")).save(p)
            rec = {"image_id": iid, "licence_category": cat, "relative_path": f"{folder}/{iid}.png",
                   "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "search_queries": queries, "credit": credit,
                   "categories": [], "source_page_url": "https://commons.wikimedia.org/wiki/File:x", "licence_id": "CC0-1.0",
                   "licence_url": None, "author": "a", "india_evidence": [], "title": "brick timber glass"}
            wa.write_new(self.root / "metadata" / "records" / f"{iid}.json", json.dumps(rec))
        wa.write_new(self.root / "licenses" / "reclassified.jsonl", json.dumps(
            {"image_id": "web-0000000000000005", "new_category": lc.REVIEW, "reasons": ["x"]}) + "\n")
        wa.write_new(self.root / "manifests" / "review_manifest.csv",
                     "image_id,agent_triage,similarity_group,grouping_key\nweb-0000000000000001,unsuitable,,k\n")
        wa.write_new(self.root / "manifests" / "candidates.jsonl", "{}\n")
        self.report = hr.prepare(self.root)
        self.ws = hr.workspace(self.root)

    def rows(self):
        return hr.read_csv(self.ws / "human_review.csv")

    def submit(self, edits: dict, extra: list | None = None):
        rows = self.rows()
        for r in rows:
            r.update(edits.get(r["image_id"], {}))
        buf = io.StringIO()
        w = csv.DictWriter(buf, hr.HUMAN_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows + (extra or []))
        p = self.tmp / f"filled{len(list(self.tmp.glob('filled*')))}.csv"
        p.write_text(buf.getvalue(), encoding="utf-8")
        return hr.approve(self.root, p)

    @staticmethod
    def accept(**kw):
        return {"human_decision": "accept", "primary_scene_type": "concrete_and_reinforcement",
                "visible_materials": "concrete+metal_ferrous", "polygon_annotation_suitable": "yes",
                "image_level_suitable": "yes", "component_detection_suitable": "no", "reviewer": "rev-R1",
                "review_timestamp": "2026-12-05T10:00:00+05:30", **kw}

    def test_pool_uses_effective_category_and_exclusions(self):
        self.assertTrue(self.report["all_checks_pass"], self.report["checks"])
        self.assertEqual(self.report["pool"], 3)
        self.assertEqual({r["image_id"][-1] for r in self.rows()}, {"1", "2", "3"})
        excluded = {x["image_id"] for x in wa.read_jsonl(self.ws / "pool_exclusions.jsonl")}
        self.assertEqual(excluded, {"web-0000000000000004", "web-0000000000000005", CONFLICT})
        self.assertTrue(self.report["sources_unchanged_by_prepare"])

    def test_blank_manifest_and_grouping_by_query_only(self):
        rows = self.rows()
        self.assertEqual(list(rows[0]), hr.HUMAN_FIELDS)
        self.assertTrue(all(not r[f] for r in rows for f in hr.HUMAN_FIELDS if f not in hr.PREFILLED))
        self.assertNotIn("triage", (self.ws / "human_review.csv").read_text(encoding="utf-8"))
        idx = {x["image_id"][-1]: x for x in wa.read_jsonl(self.ws / "review_index.jsonl")}
        self.assertEqual(idx["1"]["retrieval_group"], "concrete_and_reinforcement")    # title says brick/timber: ignored
        self.assertEqual(idx["2"]["retrieval_group"], "incoming_loads_and_skips")
        self.assertEqual(idx["3"]["retrieval_group"], "uncertain_or_miscellaneous")
        self.assertEqual(idx["1"]["automated_triage_unverified"], "unsuitable")        # kept apart, still in the pool
        self.assertEqual(self.report["groups"]["timber"], 0)
        with self.assertRaises(SystemExit):
            hr.prepare(self.root)

    def test_vocabulary_matches_the_annotation_guide(self):
        self.assertEqual(set(hr.MATERIAL_IDS), set(fl.MATERIALS) | set(fl.REVIEW_LABELS))

    def test_unreviewed_template_writes_nothing(self):
        res = self.submit({})
        self.assertEqual((res["problems"], res["approved"], res["decisions"]), ([], 0, {"pending": 3}))
        self.assertFalse((self.ws / "approved").exists())

    def test_approval_accepts_only_valid_rows(self):
        res = self.submit({"web-0000000000000001": self.accept()})
        self.assertEqual((res["problems"], res["approved"]), ([], 1))
        self.assertEqual(res["decisions"]["pending"], 2)

    def test_quarantined_excluded_and_unknown_ids_are_refused(self):
        for iid in ("web-0000000000000004", "web-0000000000000005", CONFLICT, "web-ffffffffffffffff"):
            rec = self.root / "metadata" / "records" / f"{iid}.json"
            sha = json.loads(rec.read_text())["sha256"] if rec.exists() else "0" * 64
            res = self.submit({}, extra=[{**self.accept(), "image_id": iid, "sha256": sha, "relevance_notes": ""}])
            self.assertEqual(res["approved"], 0, iid)
            self.assertTrue(any(iid in p and "not in the review pool" in p for p in res["problems"]), iid)
        self.assertFalse((self.ws / "approved").exists())

    def test_later_reclassification_blocks_approval(self):
        (self.root / "licenses" / "reclassified.jsonl").write_text(json.dumps(
            {"image_id": "web-0000000000000001", "new_category": lc.REVIEW, "reasons": ["later"]}) + "\n", encoding="utf-8")
        res = self.submit({"web-0000000000000001": self.accept()})
        self.assertEqual(res["approved"], 0)
        self.assertTrue(res["problems"])

    def test_sha_mismatch_duplicates_and_bad_values(self):
        self.assertTrue(self.submit({"web-0000000000000001": self.accept(sha256="0" * 64)})["problems"])
        self.assertTrue(self.submit({}, extra=[self.rows()[0]])["problems"])
        for bad in ({"reviewer": "Priya"}, {"review_timestamp": "yesterday"}, {"visible_materials": "brick"},
                    {"primary_scene_type": "rubble"}, {"polygon_annotation_suitable": "maybe"},
                    {"visible_materials": ""}, {"human_decision": "ok"},
                    {"polygon_annotation_suitable": "no", "image_level_suitable": "no"}):
            res = self.submit({"web-0000000000000001": self.accept(**bad)})
            self.assertTrue(res["problems"], bad)
            self.assertEqual(res["approved"], 0)
        self.assertTrue(self.submit({"web-0000000000000001": {"relevance_notes": "half done"}})["problems"])

    def test_flagged_image_needs_a_recorded_clearance(self):
        res = self.submit({"web-0000000000000003": self.accept()})
        self.assertEqual((res["approved"], res["accepted_but_flag_open"], res["problems"]), (0, 1, []))
        with (self.ws / "flag_clearances.csv").open("a", encoding="utf-8") as f:
            f.write("web-0000000000000003,reupload_from_social_media,rev-R1,2026-12-05T10:00:00Z,\n")      # no basis
        self.assertEqual(self.submit({"web-0000000000000003": self.accept()})["approved"], 0)
        with (self.ws / "flag_clearances.csv").open("a", encoding="utf-8") as f:
            f.write("web-0000000000000003,reupload_from_social_media,rev-R1,2026-12-05T10:00:00Z,agency licence page seen\n")
        self.assertEqual(self.submit({"web-0000000000000003": self.accept()})["approved"], 1)

    def test_check_detects_tampering(self):
        p = self.root / "originals" / "web-0000000000000001.png"
        p.write_bytes(p.read_bytes() + b"x")
        self.assertFalse(hr.check(self.root)["all_checks_pass"])


if __name__ == "__main__":
    unittest.main()
