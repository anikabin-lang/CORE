"""Offline tests for user-adoption promotion (D-045), the web CVAT route and the web loader.

Synthetic noise images and invented pseudonyms only. The fixture reuses the readiness tests' workspace.
"""
from __future__ import annotations

import csv
import json
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "web_acquisition"))
sys.path.insert(0, str(HERE.parents[2] / "ml"))
import adoption as ad  # noqa: E402
import human_review as hr  # noqa: E402
import promote  # noqa: E402
import test_web_readiness as base  # noqa: E402
import training_readiness as tr  # noqa: E402
import wa_common as wa  # noqa: E402
import web_cvat  # noqa: E402
from segdata.loader import SnapshotError  # noqa: E402
from segdata.web_loader import WebSegmentationDataset  # noqa: E402

A, B, C, FLAGGED, QUARANTINED, STAMP = base.A, base.B, base.C, base.FLAGGED, base.QUARANTINED, base.STAMP
NOTE = "AI-assisted screening of supplied shortlist; not human, source-page or legal review. "


class PromotionTests(base.ReadinessTests):
    def screening(self, **decisions):
        """decisions: id -> (decision, polygon yes/no, note)."""
        rows = hr.read_csv(self.ws / "human_review.csv")
        for r in rows:
            key = r["image_id"]
            if key not in decisions:
                continue
            decision, polygon, note = decisions[key]
            r.update({"human_decision": decision, "reviewer": "rev-AISCREEN01", "review_timestamp": STAMP,
                      "relevance_notes": NOTE + note})
            if decision == "accept":
                r.update({"primary_scene_type": "concrete_and_reinforcement", "visible_materials": "concrete+mixed",
                          "polygon_annotation_suitable": polygon, "image_level_suitable": "yes",
                          "component_detection_suitable": "no"})
        self.csv_file(self.ws / ad.SCREENING_FILE, hr.HUMAN_FIELDS, rows)

    def default_screening(self, **extra):
        self.screening(**{A: ("accept", "yes", "rubble"), B: ("accept", "no", "skip"),
                          C: ("accept", "yes", "workers; people"), FLAGGED: ("accept", "yes", "old photo"), **extra})

    def pools(self):
        return {r["image_id"]: r["pool"] for r in promote.plan(self.root)["rows"]}

    def do_promote(self):
        return promote.promote(self.root, "Test Owner", log=lambda *_: None)

    # ------------------------------------------------------------ selection
    def test_pools_from_decisions_flags_privacy_and_licence(self):
        self.default_screening()
        self.assertEqual(self.pools(), {A: "segmentation_candidates", B: "classification_candidates",
                                        C: "held_privacy", FLAGGED: "held_provenance",
                                        QUARANTINED: "held_provenance"})

    def test_reject_unsure_and_pending_are_never_adopted(self):
        self.screening(**{A: ("reject", "", "x"), B: ("unsure", "", "x")})
        pools = self.pools()
        self.assertEqual((pools[A], pools[B], pools[C]), ("excluded", "held_review", "held_review"))

    def test_mandatory_exclusion_beats_accept(self):
        old = dict(ad.MANDATORY_EXCLUDE)
        ad.MANDATORY_EXCLUDE[A] = "test"
        self.addCleanup(lambda: (ad.MANDATORY_EXCLUDE.clear(), ad.MANDATORY_EXCLUDE.update(old)))
        self.default_screening()
        self.assertEqual(self.pools()[A], "excluded")

    def test_brief_ids_are_the_ones_listed(self):
        self.assertIn("web-3189c7276fe84a4a", ad.MANDATORY_EXCLUDE)
        self.assertIn("web-b3064c7f13d40478", ad.MANDATORY_EXCLUDE)
        self.assertIn("web-3f90f83792236e31", ad.MANDATORY_PROVENANCE_HOLD)
        self.assertIn("web-9e9077bd9d69ca86", ad.MANDATORY_PRIVACY_HOLD)

    # ------------------------------------------------------------ promotion
    def test_promotion_copies_bytes_keeps_originals_and_makes_nothing_eligible(self):
        self.default_screening()
        before = {p: base.sha(p) for p in [*self.root.glob("originals/*"), *self.ws.glob("ai-screening/*"),
                                           self.ws / "human_review.csv", self.ws / "flag_clearances.csv"]}
        audit = self.do_promote()
        self.assertEqual({p: base.sha(p) for p in before}, before)
        out = promote.dataset_dir(self.root)
        self.assertEqual(base.sha(out / "segmentation_candidates" / "images" / f"{A}.png"),
                         self.record(A)["sha256"])
        self.assertEqual([p.stem for p in (out / "segmentation_candidates" / "cvat_staging").iterdir()], [A])
        self.assertFalse(list((out / "held_privacy").glob("**/*.png")))
        self.assertFalse(list(wa.read_jsonl(out / "manifests" / "segmentation_training.jsonl")))
        self.assertEqual(audit["readiness"]["eligible"], self.NOTHING)
        self.assertEqual(audit["readiness"]["user_adopted_rows"], 2)
        self.assertEqual(audit["readiness"]["human_approved_rows"], 0)
        self.assertEqual(promote.verify(self.root)["problems"], [])
        self.assertTrue(hr.check(self.root)["all_checks_pass"])
        gate = self.run_gate()
        self.assertNotIn("no_human_approval", gate["records"][A]["segmentation"])
        for reason in ("licence_source_page_not_verified", "privacy_not_decided", "missing_annotation",
                       "no_split_assignment"):
            self.assertIn(reason, gate["records"][A]["segmentation"])
        self.assertIn("not_approved_for_segmentation", gate["records"][B]["segmentation"])
        self.assertIn("no_human_approval", gate["records"][C]["segmentation"])
        with self.assertRaises(SystemExit):
            self.do_promote()

    def test_needs_an_authoriser(self):
        self.default_screening()
        with self.assertRaises(SystemExit):
            promote.promote(self.root, "  ")

    def adopted_and_complete(self):
        """A adopted for segmentation and B for classification, then every human step done."""
        self.default_screening()
        self.do_promote()
        self.clearances(A, B)
        self.labels(A, B)
        self.splits({A: "train", B: "val"})

    def test_adoption_plus_human_steps_becomes_eligible(self):
        self.adopted_and_complete()
        out = self.run_gate()
        self.assertEqual(out["tasks"]["classification"]["eligible"], 2)
        self.assertEqual(out["tasks"]["segmentation"]["eligible"], 0)
        self.mask(A)
        self.mask(B)  # B was adopted for image-level use only: a mask does not make it segmentation data
        out = self.run_gate()
        self.assertEqual(out["tasks"]["segmentation"]["train"], [A])
        self.assertEqual(out["tasks"]["segmentation"]["val"], [])

    def test_tampered_adoption_zeroes_everything(self):
        self.adopted_and_complete()
        folder = next((self.ws / "adoptions").iterdir())
        original = (folder / "adoption.json").read_text("utf-8")
        auth = folder / ad.AUTHORISATION_NAME
        text = auth.read_bytes()

        def refused():
            out = self.run_gate()
            self.assertTrue(out["dataset_problems"])
            self.assertEqual(self.counts(out), self.NOTHING)
            self.assertEqual(out["user_adopted_rows"], 0)

        auth.write_bytes(text + b"more scope\n")
        refused()
        auth.write_bytes(text)
        doc = json.loads(original)
        for change in ({"image_id": C, "sha256": self.record(C)["sha256"]},          # privacy hold
                       {"image_id": FLAGGED, "sha256": self.record(FLAGGED)["sha256"]}):
            bad = {**doc, "rows": [*doc["rows"], {**change, "use": ad.SEGMENTATION}]}
            (folder / "adoption.json").write_text(json.dumps(bad), "utf-8")
            refused()
        bad = {**doc, "rows": [{**r, "use": ad.SEGMENTATION} for r in doc["rows"]]}  # B is image-level only
        (folder / "adoption.json").write_text(json.dumps(bad), "utf-8")
        refused()
        (folder / "adoption.json").write_text(original, "utf-8")
        self.screening(**{A: ("accept", "yes", "edited later")})
        refused()

    def test_revocation_withdraws_one_image(self):
        self.adopted_and_complete()
        self.csv_file(self.training / "adoption_revocations.csv", ad.REVOCATION_FIELDS,
                      [{"image_id": B, "revoked_by": "rev-TESTER", "revoked_utc": STAMP, "reason": "x"}])
        out = self.run_gate()
        self.assertEqual(out["user_adopted_rows"], 1)
        self.assertIn("no_human_approval", out["records"][B]["classification"])

    def test_later_human_rejection_withdraws_adoption(self):
        self.adopted_and_complete()
        self.approve({A: {}, B: {"human_decision": "reject", "primary_scene_type": "", "visible_materials": "",
                                 "polygon_annotation_suitable": "", "image_level_suitable": "",
                                 "component_detection_suitable": ""}})
        out = self.run_gate()
        self.assertEqual(out["user_adopted_rows"], 1)
        self.assertIn("no_human_approval", out["records"][B]["classification"])

    def test_screening_file_still_cannot_be_approved(self):
        self.default_screening()
        self.do_promote()
        res = hr.approve(self.root, self.ws / ad.SCREENING_FILE)
        self.assertEqual(res["approved"], 0)
        self.assertTrue(res["problems"])

    # ------------------------------------------------------------ CVAT import and loader
    def export(self, name: str, shapes: str, size=(80, 60)) -> Path:
        path = self.tmp / "export.xml"
        path.write_text(f'<annotations><version>1.1</version><image id="0" name="{name}" width="{size[0]}" '
                        f'height="{size[1]}">{shapes}</image></annotations>', "utf-8")
        return path

    POLY = '<polygon label="concrete" points="2,2;40,2;40,30;2,30" z_order="0"/>'

    def register(self):
        return list(wa.read_jsonl(promote.dataset_dir(self.root) / "manifests" / "cvat_import.jsonl"))

    def convert(self, export, annotator="ann-01", reviewer="rev-TESTER"):
        return web_cvat.convert(export, self.register(), annotator, reviewer, STAMP, tr.taxonomy()[0])

    def test_import_refuses_bad_input(self):
        self.adopted_and_complete()
        good = self.export(f"{A}.png", self.POLY)
        for annotator, reviewer in (("ann-01", "rev-AIX1"), ("rev-TESTER", "rev-TESTER")):
            self.assertTrue(self.convert(good, annotator, reviewer)[1])
        for name, shapes, size in ((f"{B}.png", self.POLY, (80, 60)), (f"{A}.png", self.POLY, (60, 80)),
                                   (f"{A}.png", self.POLY.replace("concrete", "gold"), (80, 60)),
                                   (f"{A}.png", '<box label="concrete"/>', (80, 60))):
            self.assertTrue(self.convert(self.export(name, shapes, size))[1], (name, shapes, size))
        converted, problems = self.convert(self.export(f"{A}.png", ""))
        self.assertEqual((converted, problems), ([], []))   # no polygons: stays unannotated

    def test_annotated_web_image_reaches_the_loader_with_provenance(self):
        self.adopted_and_complete()
        converted, problems = self.convert(self.export(f"{A}.png", self.POLY))
        self.assertEqual(problems, [])
        self.assertEqual(web_cvat.write(self.root, converted), 1)
        with self.assertRaises(FileExistsError):
            web_cvat.write(self.root, converted)
        side = json.loads((self.training / "annotations" / f"{A}.json").read_text("utf-8"))
        self.assertEqual(side["provenance"]["licence_id"], "CC0-1.0")
        made = promote.training_manifest(self.root)
        self.assertEqual((made["train"], made["val"]), (1, 0))
        ds = WebSegmentationDataset(self.root, Path(made["manifest"]), "train", tr.MASK_CLASSES)
        _, mask, _ = ds.raw(0)
        self.assertEqual(set(np.unique(mask).tolist()), {0, tr.MASK_CLASSES["concrete"]})
        self.assertEqual(set(np.unique(ds.head_mask(0, {"concrete": 1})).tolist()), {1, 255})
        with self.assertRaises(SnapshotError):
            ds.head_mask(0, {})                              # no silent class mapping
        with self.assertRaises(SnapshotError):
            WebSegmentationDataset(self.root, Path(made["manifest"]), "test", tr.MASK_CLASSES)

    def test_loader_rejects_unannotated_rows(self):
        self.adopted_and_complete()
        manifest = self.tmp / "m.jsonl"
        wa.write_jsonl(manifest, [{"image_id": A, "split": "train", "image_path": f"originals/{A}.png",
                                   "image_sha256": self.record(A)["sha256"]}])
        with self.assertRaises(SnapshotError):
            WebSegmentationDataset(self.root, manifest, "train", tr.MASK_CLASSES).raw(0)


# The readiness cases are the parent class's job; do not run them twice.
for _name in [n for n in dir(base.ReadinessTests) if n.startswith("test_")]:
    if _name not in PromotionTests.__dict__:
        setattr(PromotionTests, _name, None)


if __name__ == "__main__":
    unittest.main()
