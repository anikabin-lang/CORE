"""Synthetic tests for E2.1: cluster bootstrap and ignored-region diagnostics (no real data).

Run:  python -m unittest discover -s ml/tests -v      (do not use `python -I`)
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from evaluation import LabelSpace, SemSegEvaluator  # noqa: E402
from evaluation.bootstrap import (class_set_metric, group_index_matrix, image_weights, index_matrix_sha256,  # noqa: E402
                                  interval, metrics_from_confusion, paired_interval, replicate_class_stats,
                                  segmentation_bootstrap, weighted_image_mean)
from evaluation.diagnostics import ignored_region_predictions, summarise_ignored  # noqa: E402
from experiments.e2_diag import reproduction_gate  # noqa: E402

SPACE = LabelSpace.from_specs([
    (0, "_background_", "ignore", "ignore_unlabelled"),
    (1, "container", "non_material_scored"),
    (2, "concrete", "material"),
    (3, "timber", "material"),
    (4, "steel", "material"),
    (9, "CP", "ignore", "unresolved mapping"),
], version="test")
A = lambda r: np.array(r, dtype=np.int64)  # noqa: E731


def cm_of(gt, pred) -> np.ndarray:
    ev = SemSegEvaluator(SPACE, composition=False)
    ev.add("x", A(gt), A(pred))
    return np.array(ev.result()["confusion_matrix"]["counts"], dtype=np.int64)


class HarnessEquivalence(unittest.TestCase):
    def test_metrics_from_confusion_matches_evaluator(self):
        rng = np.random.default_rng(7)
        for trial in range(25):
            gt = rng.choice([0, 1, 2, 3, 9] if trial % 3 == 0 else [0, 1, 2, 3, 4, 9], size=(17, 23))
            pred = rng.choice([1, 2, 3, 4, 0, 7], size=(17, 23))
            ev = SemSegEvaluator(SPACE, composition=False)
            ev.add("x", gt, pred)
            res = ev.result()
            mine = metrics_from_confusion(np.array(res["confusion_matrix"]["counts"]), SPACE)
            for name, v in res["per_class"].items():
                for k in ("status", "iou", "dice_f1", "precision", "recall", "tp", "fp", "fn", "out_of_set_pixels"):
                    self.assertEqual(mine["per_class"][name][k], v[k], (trial, name, k))
            for k in ("miou_material_present", "mdice_material_present", "miou_scored_present",
                      "pixel_accuracy_scored", "pixel_accuracy_material_rows", "classes_absent_from_gt",
                      "absent_class_false_positive_pixels", "material_classes_in_mean"):
                self.assertEqual(mine["summary"][k], res["summary"][k], (trial, k))

    def test_vectorised_fixed_set_equals_single_matrix_metric(self):
        cms = np.stack([cm_of([[2, 2, 3, 3]], [[2, 3, 3, 3]]), cm_of([[3, 4, 4, 1]], [[3, 4, 2, 1]])])
        stats = replicate_class_stats(cms, np.ones((1, 2)))
        v, comp = class_set_metric(stats, [1, 2, 3], "iou")  # concrete, timber, steel (scored order: container, concrete, timber, steel)
        ref = metrics_from_confusion(cms.sum(axis=0), SPACE)["summary"]["miou_material_present"]
        self.assertTrue(comp[0])
        self.assertAlmostEqual(float(v[0]), ref, places=6)


class Resampling(unittest.TestCase):
    def test_groups_not_images_and_membership_preserved(self):
        groups = [0, 0, 0, 1, 2, 2]               # 6 images, 3 groups
        idx = group_index_matrix(3, 500, seed=1)
        self.assertEqual(idx.shape, (500, 3))     # draws are groups, one per group slot
        w = image_weights(idx, groups, 3)
        self.assertEqual(w.shape, (500, 6))
        # all images of a group share the group's multiplicity
        self.assertTrue((w[:, 0] == w[:, 1]).all() and (w[:, 1] == w[:, 2]).all() and (w[:, 4] == w[:, 5]).all())
        # number of group draws per replicate is always the number of groups
        self.assertTrue((np.stack([np.bincount(r, minlength=3) for r in idx]).sum(axis=1) == 3).all())

    def test_repeated_group_draws_keep_multiplicity(self):
        idx = np.array([[0, 0, 1]])               # group 0 drawn twice, group 1 once, group 2 never
        w = image_weights(idx, [0, 1, 2, 2], 3)
        np.testing.assert_array_equal(w, [[2, 1, 0, 0]])
        cms = np.stack([cm_of([[2, 3]], [[2, 2]]), cm_of([[3, 3]], [[3, 3]]), cm_of([[4]], [[4]]), cm_of([[4]], [[2]])])
        stats = replicate_class_stats(cms, w)
        explicit = metrics_from_confusion(cms[0] * 2 + cms[1], SPACE)
        v, _ = class_set_metric(stats, [1, 2], "iou")
        expect = np.mean([explicit["per_class"]["concrete"]["iou"], explicit["per_class"]["timber"]["iou"]])
        self.assertAlmostEqual(float(v[0]), expect, places=6)

    def test_determinism_with_fixed_seed(self):
        a, b = group_index_matrix(23, 2000, 42), group_index_matrix(23, 2000, 42)
        np.testing.assert_array_equal(a, b)
        self.assertEqual(index_matrix_sha256(a), index_matrix_sha256(b))
        self.assertNotEqual(index_matrix_sha256(a), index_matrix_sha256(group_index_matrix(23, 2000, 43)))
        with self.assertRaises(ValueError):
            group_index_matrix(1, 10, 0)


class PairedAndMissing(unittest.TestCase):
    def setUp(self):
        # 4 images in 4 groups; steel only appears in image 3 (group 3)
        self.cms_a = np.stack([cm_of([[2, 2, 3]], [[2, 2, 3]]), cm_of([[3, 3, 2]], [[3, 2, 2]]),
                               cm_of([[2, 3, 3]], [[2, 3, 3]]), cm_of([[4, 4, 2]], [[4, 2, 2]])])
        self.cms_b = np.stack([cm_of([[2, 2, 3]], [[3, 3, 3]])] + [self.cms_a[i] for i in (1, 2, 3)])
        self.groups = [0, 1, 2, 3]
        self.idx = group_index_matrix(4, 3000, seed=5)
        self.w = image_weights(self.idx, self.groups, 4)

    def test_paired_comparison_uses_identical_resamples(self):
        sets = {"all": ["concrete", "timber", "steel"], "two": ["concrete", "timber"]}
        sa, ra = segmentation_bootstrap(self.cms_a, self.w, SPACE, sets)
        sb, rb = segmentation_bootstrap(self.cms_a, self.w, SPACE, sets)
        p = paired_interval(ra["miou_two"], rb["miou_two"], sa["miou_two"]["point"], sb["miou_two"]["point"])
        self.assertEqual(p["ci95"], [0.0, 0.0])          # same predictor, same resamples -> zero difference
        sc, rc = segmentation_bootstrap(self.cms_b, self.w, SPACE, sets)
        p2 = paired_interval(ra["miou_two"], rc["miou_two"], sa["miou_two"]["point"], sc["miou_two"]["point"])
        self.assertGreater(p2["point"], 0)                 # a is better on image 0 only
        self.assertEqual(p2["share_of_replicates_diff_ge_0"], 1.0)

    def test_missing_class_replicates_are_counted_not_rescored(self):
        sets = {"all": ["concrete", "timber", "steel"]}
        s, r = segmentation_bootstrap(self.cms_a, self.w, SPACE, sets)
        drawn = np.stack([np.bincount(row, minlength=4) > 0 for row in self.idx])  # (B, groups)
        has_steel = drawn[:, 3]                       # steel only in group 3
        has_timber = drawn[:, [0, 1, 2]].any(axis=1)  # timber in groups 0-2; concrete in all groups
        incomplete = int((~(has_steel & has_timber)).sum())
        self.assertEqual(s["miou_all"]["class_incomplete_replicates"], incomplete)
        self.assertEqual(s["miou_all"]["replicates_used"], 3000 - incomplete)
        self.assertTrue(np.isnan(r["miou_all"]).sum() == incomplete)
        self.assertGreater(int((~has_steel).sum()), 0)
        self.assertGreater(int((has_steel & ~has_timber).sum()), 0)   # the "only group 3 drawn" case occurs
        self.assertEqual(s["miou_all"]["classes"], sets["all"])   # set never changes

    def test_invalid_replicates_reported(self):
        # composition: only image 2 has a domain; replicates that never draw group 2 are invalid
        tvd = np.array([np.nan, np.nan, 0.3, np.nan])
        v = weighted_image_mean(tvd, self.w)
        invalid = int(np.isnan(v).sum())
        self.assertEqual(invalid, int((self.w[:, 2] == 0).sum()))
        iv = interval(v, 0.3)
        self.assertEqual(iv["replicates_excluded"], invalid)
        self.assertEqual(iv["replicates_used"] + iv["replicates_excluded"], 3000)
        # pixel metrics: a replicate made only of container pixels has no material -> invalid
        cms = np.stack([cm_of([[1, 1]], [[1, 1]]), cm_of([[2, 2]], [[2, 2]])])
        s, _ = segmentation_bootstrap(cms, np.array([[2, 0], [1, 1]]), SPACE, {"c": ["concrete"]})
        self.assertEqual(s["pixel_accuracy_material_rows"]["invalid_replicates"], 1)


class IgnoredRegionDiagnostics(unittest.TestCase):
    def test_counts_and_separation_of_background_and_cp(self):
        gt = A([[0, 0, 0, 9, 9, 2]])
        pred = A([[2, 1, 7, 3, 3, 2]])          # 7 = undeclared -> out_of_set
        d = ignored_region_predictions(SPACE, gt, pred)
        self.assertEqual(d["_background_"]["pixels"], 3)
        self.assertEqual(d["CP"]["pixels"], 2)
        self.assertEqual(d["_background_"]["predicted_counts"]["concrete"], 1)
        self.assertEqual(d["_background_"]["predicted_counts"]["container"], 1)
        self.assertEqual(d["_background_"]["predicted_counts"]["out_of_set"], 1)
        self.assertEqual(d["CP"]["predicted_counts"]["timber"], 2)
        self.assertEqual(d["CP"]["predicted_counts"]["concrete"], 0)   # the concrete GT pixel is not in CP
        self.assertAlmostEqual(d["_background_"]["predicted_fraction"]["concrete"], 1 / 3, places=6)

    def test_summary_pooled_vs_macro(self):
        a = ignored_region_predictions(SPACE, A([[0, 0, 0, 0]]), A([[2, 2, 2, 2]]))   # 4 px, all concrete
        b = ignored_region_predictions(SPACE, A([[0, 2]]), A([[1, 2]]))               # 1 px, container
        s = summarise_ignored([a, b], SPACE)["_background_"]
        self.assertEqual(s["pixels"], 5)
        self.assertAlmostEqual(s["pooled_fraction"]["concrete"], 0.8)
        self.assertAlmostEqual(s["image_macro_fraction"]["concrete"], 0.5)
        self.assertAlmostEqual(s["pooled_fraction_non_material_scored"], 0.2)
        self.assertEqual(summarise_ignored([a, b], SPACE)["CP"]["images_with_region"], 0)

    def test_no_false_positive_attribution_and_no_effect_on_primary_metrics(self):
        gt = A([[0, 0, 9, 2, 3, 1]])
        p1 = A([[1, 1, 1, 2, 3, 1]])
        p2 = A([[2, 4, 3, 2, 3, 1]])            # differs ONLY on ignored pixels
        r1, r2 = SemSegEvaluator(SPACE), SemSegEvaluator(SPACE)
        r1.add("x", gt, p1)
        r2.add("x", gt, p2)
        a, b = r1.result(), r2.result()
        self.assertEqual(a["confusion_matrix"], b["confusion_matrix"])
        self.assertEqual(b["per_class"]["steel"]["fp"], 0)     # steel predicted only on background: not an FP
        self.assertEqual(a["composition"]["per_image"][0]["domain_pixels"], 2)
        self.assertEqual(b["composition"]["per_image"][0], a["composition"]["per_image"][0])  # denominator unchanged
        before = (gt.copy(), p2.copy())
        ignored_region_predictions(SPACE, gt, p2)
        np.testing.assert_array_equal(gt, before[0])
        np.testing.assert_array_equal(p2, before[1])
        r3 = SemSegEvaluator(SPACE)
        r3.add("x", gt, p2)
        self.assertEqual(json.dumps(r3.result(), sort_keys=True), json.dumps(b, sort_keys=True))


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="core-e21-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _setup(self, tamper: bool) -> tuple[Path, dict]:
        cm1, cm2 = cm_of([[2, 3]], [[2, 2]]), cm_of([[3, 3]], [[3, 3]])
        comp = {"image_id": "a", "tvd": 0.5, "mae": 0.25, "pred_fraction": {"x": 1.0}}
        saved = {"confusion_matrix": {"counts": (cm1 + cm2 + (1 if tamper else 0)).tolist()},
                 "composition": {"per_image": [comp]}}
        (self.tmp / "sel.json").write_text(json.dumps(saved))
        (self.tmp / "maj.json").write_text(json.dumps({"confusion_matrix": {"counts": (cm1 + cm2).tolist()}}))
        rows = [{"image_id": "a", "runs": {"r": {"cm": cm1.tolist(), "comp": comp}}, "majority": {"cm": cm1.tolist()}},
                {"image_id": "b", "runs": {"r": {"cm": cm2.tolist(), "comp": None}}, "majority": {"cm": cm2.tolist()}}]
        p = self.tmp / "per_image.jsonl"
        p.write_text("".join(json.dumps(r) + "\n" for r in rows))
        runs = {"r": {"artifacts": {"val_result_selected": {"path": str(self.tmp / "sel.json")},
                                    "baseline_majority_val": {"path": str(self.tmp / "maj.json")}}}}
        return p, runs

    def test_gate_passes_on_exact_match_and_fails_on_difference(self):
        p, runs = self._setup(tamper=False)
        self.assertTrue(reproduction_gate(p, runs)["passed"])
        p, runs = self._setup(tamper=True)
        g = reproduction_gate(p, runs)
        self.assertFalse(g["passed"])
        self.assertTrue(any("confusion matrix differs" in x for x in g["problems"]))


if __name__ == "__main__":
    unittest.main()


class SensitivityRegression(unittest.TestCase):
    def test_leave_out_weights_change_the_metric(self):
        # regression: leave-one-group-out must use the weighted replicate, not the full-sample point
        cms = np.stack([cm_of([[2, 2, 3]], [[2, 2, 3]]), cm_of([[2, 3, 3]], [[3, 3, 3]])])
        full, _ = segmentation_bootstrap(cms, np.ones((1, 2)), SPACE, {"s": ["concrete", "timber"]})
        _, reps = segmentation_bootstrap(cms, np.array([[1, 0]]), SPACE, {"s": ["concrete", "timber"]})
        self.assertEqual(float(reps["miou_s"][0]), 1.0)          # only the perfect image remains
        self.assertLess(full["miou_s"]["point"], 1.0)
