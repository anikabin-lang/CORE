"""Synthetic tests for ml/evaluation (no datasets, no weights, no network).

Run from the repository root (do not use `python -I`; packages may be in the user site):
    python -m unittest discover -s ml/tests -v

Label space used throughout (ids as they would appear in a ground-truth map):
    0 unlabelled   ignore (reason: unlabelled)
    1 container    non_material_scored
    2 concrete     material
    3 timber       material
    4 steel        material
    9 CP           ignore (reason: unresolved mapping)
Composition bins: concrete, timber, steel, other_pred  (B = 4)
"""
from __future__ import annotations

import itertools
import sys
import unittest
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from evaluation import (OTHER_PRED, LabelSpace, MajorityClassBaseline, PartitionLeakageError,  # noqa: E402
                        Sample, SemSegEvaluator, ShapeMismatchError, TrainingCompositionBaseline,
                        composition_errors, evaluate_fraction_predictions, label_space_from_mapping, to_json)

SPACE = LabelSpace.from_specs([
    (0, "unlabelled", "ignore", "unlabelled"),
    (1, "container", "non_material_scored"),
    (2, "concrete", "material"),
    (3, "timber", "material"),
    (4, "steel", "material"),
    (9, "CP", "ignore", "unresolved mapping"),
], version="test-0")

A = lambda rows: np.array(rows, dtype=np.int64)  # noqa: E731


def run(*pairs, comp=True, valid=None):
    ev = SemSegEvaluator(SPACE, composition=comp)
    for i, (g, p) in enumerate(pairs):
        ev.add(f"img{i}", A(g), A(p), None if valid is None else valid[i])
    return ev.result()


class SegmentationMetrics(unittest.TestCase):
    def test_perfect_prediction(self):
        r = run(([[2, 2], [3, 3]], [[2, 2], [3, 3]]))
        pc = r["per_class"]
        self.assertEqual(pc["concrete"]["iou"], 1.0)
        self.assertEqual(pc["timber"]["dice_f1"], 1.0)
        self.assertEqual(r["summary"]["miou_material_present"], 1.0)
        self.assertEqual(r["summary"]["pixel_accuracy_scored"], 1.0)
        self.assertEqual(pc["steel"]["status"], "absent_not_predicted")
        self.assertIsNone(pc["steel"]["iou"])

    def test_completely_incorrect(self):
        r = run(([[2, 2], [3, 3]], [[3, 3], [2, 2]]))
        for c in ("concrete", "timber"):
            self.assertEqual(r["per_class"][c]["iou"], 0.0)
            self.assertEqual(r["per_class"][c]["precision"], 0.0)
            self.assertEqual(r["per_class"][c]["recall"], 0.0)
        self.assertEqual(r["summary"]["miou_material_present"], 0.0)
        self.assertEqual(r["summary"]["pixel_accuracy_scored"], 0.0)

    def test_partial_overlap_hand_calculated(self):
        # gt  = c c c t ; pred = c c t t
        # concrete TP2 FP0 FN1 -> IoU 2/3, Dice 4/5, P 1, R 2/3
        # timber   TP1 FP1 FN0 -> IoU 1/2, Dice 2/3, P 1/2, R 1
        r = run(([[2, 2, 2, 3]], [[2, 2, 3, 3]]))
        c, t = r["per_class"]["concrete"], r["per_class"]["timber"]
        self.assertAlmostEqual(c["iou"], 2 / 3, places=6)
        self.assertAlmostEqual(c["dice_f1"], 0.8, places=6)
        self.assertEqual(c["precision"], 1.0)
        self.assertAlmostEqual(c["recall"], 2 / 3, places=6)
        self.assertAlmostEqual(t["iou"], 0.5, places=6)
        self.assertAlmostEqual(t["dice_f1"], 2 / 3, places=6)
        self.assertAlmostEqual(t["precision"], 0.5, places=6)
        self.assertEqual(t["recall"], 1.0)
        self.assertAlmostEqual(r["summary"]["miou_material_present"], 7 / 12, places=6)
        self.assertAlmostEqual(r["summary"]["pixel_accuracy_scored"], 0.75, places=6)
        # columns: container, concrete, timber, steel, out_of_set; row 1 = concrete
        self.assertEqual(r["confusion_matrix"]["cols_pred"], ["container", "concrete", "timber", "steel", "out_of_set"])
        self.assertEqual(r["confusion_matrix"]["counts"][1], [0, 2, 1, 0, 0])

    def test_class_absent_from_ground_truth(self):
        r = run(([[2, 2]], [[2, 2]]))
        st = r["per_class"]["steel"]
        self.assertEqual(st["status"], "absent_not_predicted")
        for k in ("iou", "dice_f1", "precision", "recall"):
            self.assertIsNone(st[k], k)
        self.assertNotIn("steel", r["summary"]["material_classes_in_mean"])
        self.assertIn("steel", r["summary"]["classes_absent_from_gt"])

    def test_false_positives_for_absent_class(self):
        # gt all concrete (4 px); pred has one steel pixel
        r = run(([[2, 2], [2, 2]], [[2, 4], [2, 2]]))
        st = r["per_class"]["steel"]
        self.assertEqual(st["status"], "absent_with_false_positives")
        self.assertEqual((st["iou"], st["dice_f1"], st["precision"]), (0.0, 0.0, 0.0))
        self.assertIsNone(st["recall"])
        self.assertEqual(r["summary"]["absent_class_false_positive_pixels"], {"steel": 1})
        # mean only over present classes: concrete TP3 FN1 -> 3/4
        self.assertAlmostEqual(r["summary"]["miou_material_present"], 0.75, places=6)

    def test_ignored_pixels(self):
        # gt: [unlabelled, concrete; CP, concrete]; predictions on ignored pixels never count
        r = run(([[0, 2], [9, 2]], [[3, 2], [3, 3]]))
        self.assertEqual(r["pixels"]["scored"], 2)
        self.assertEqual(r["pixels"]["ignored_by_label"], {"CP": 1, "unlabelled": 1})
        c, t = r["per_class"]["concrete"], r["per_class"]["timber"]
        self.assertEqual((c["tp"], c["fn"], c["fp"]), (1, 1, 0))
        self.assertEqual(t["fp"], 1)  # only the pixel where gt=concrete, not the ignored ones
        self.assertEqual(t["status"], "absent_with_false_positives")

    def test_valid_mask_excludes_pixels(self):
        v = np.array([[True, False]])
        r = run(([[2, 3]], [[2, 2]]), valid=[v])
        self.assertEqual(r["pixels"]["scored"], 1)
        self.assertEqual(r["pixels"]["invalid_mask"], 1)
        self.assertEqual(r["per_class"]["concrete"]["iou"], 1.0)

    def test_unmapped_labels(self):
        # gt value 7 is not declared -> unmapped (counted, not scored);
        # pred values 7 and 0 on scored pixels -> out_of_set errors for the gt row
        r = run(([[7, 7, 2, 3]], [[2, 2, 7, 0]]))
        self.assertEqual(r["pixels"]["unmapped_by_value"], {"7": 2})
        self.assertEqual(r["pixels"]["scored"], 2)
        self.assertEqual(r["pixels"]["predicted_out_of_set"], 2)
        self.assertEqual(r["per_class"]["concrete"]["out_of_set_pixels"], 1)
        self.assertEqual(r["per_class"]["concrete"]["fp"], 0)  # predictions on unmapped gt are not FPs
        self.assertEqual(r["per_class"]["concrete"]["recall"], 0.0)

    def test_negative_and_out_of_range_predictions_are_out_of_set(self):
        # Regression: label space whose HIGHEST id is a material (as in CDW-Seg, where 10 = PB).
        # A prediction of -1 must not wrap around to the last class; 999 must not allocate or score.
        top = LabelSpace.from_specs([(0, "unlabelled", "ignore"), (1, "concrete", "material"),
                                     (10, "plasterboard", "material")])
        ev = SemSegEvaluator(top)
        # image "neg": every prediction is within the declared range except -1, so a naive
        # data-sized lookup table would wrap -1 onto id 10 (plasterboard) and score a false TP
        ev.add("neg", A([[10, 1]]), A([[-1, 1]]))
        ev.add("big", A([[10, 1, 1_000_000]]), A([[999, -5, 10]]))
        r = ev.result()
        self.assertEqual(r["per_class"]["plasterboard"]["tp"], 0)
        self.assertEqual(r["per_class"]["plasterboard"]["out_of_set_pixels"], 2)
        self.assertEqual(r["per_class"]["plasterboard"]["fp"], 0)  # the 10 on an unmapped gt pixel is not scored
        self.assertEqual(r["per_class"]["concrete"]["out_of_set_pixels"], 1)
        self.assertEqual(r["per_class"]["concrete"]["tp"], 1)
        self.assertEqual(r["pixels"]["predicted_out_of_set"], 3)
        self.assertEqual(r["pixels"]["unmapped_by_value"], {"1000000": 1})

    def test_non_material_scored_penalises_paint_over(self):
        # container painted as concrete: concrete FP 2 -> IoU 2/4; container IoU 0
        r = run(([[1, 1], [2, 2]], [[2, 2], [2, 2]]))
        self.assertAlmostEqual(r["per_class"]["concrete"]["iou"], 0.5, places=6)
        self.assertEqual(r["per_class"]["container"]["iou"], 0.0)
        self.assertAlmostEqual(r["summary"]["miou_material_present"], 0.5, places=6)
        self.assertAlmostEqual(r["summary"]["miou_scored_present"], 0.25, places=6)
        self.assertEqual(r["composition"]["per_image"][0]["tvd"], 0.0)  # container not in composition domain

    def test_unequal_image_dimensions(self):
        r = run(([[2, 2], [3, 3]], [[2, 2], [3, 3]]), ([[4, 4, 4]], [[4, 4, 4]]))
        self.assertEqual(r["images"], 2)
        self.assertEqual(r["pixels"]["scored"], 7)
        ev = SemSegEvaluator(SPACE)
        with self.assertRaises(ShapeMismatchError):
            ev.add("bad", A([[2, 2]]), A([[2], [2]]))
        with self.assertRaises(ShapeMismatchError):
            ev.add("badmask", A([[2, 2]]), A([[2, 2]]), np.ones((2, 1), dtype=bool))

    def test_label_space_validation(self):
        with self.assertRaises(ValueError):
            LabelSpace.from_specs([(1, "a", "material"), (1, "b", "material")])
        with self.assertRaises(ValueError):
            LabelSpace.from_specs([(1, "a", "ignore")])
        with self.assertRaises(ValueError):
            LabelSpace.from_specs([(1, "a", "materiel")])


class Composition(unittest.TestCase):
    def test_hand_calculated_errors_and_macro_aggregation(self):
        # Image A (4 px): gt c c c t -> q=(.75,.25,0,0); pred c c t t -> p=(.5,.5,0,0)
        #   abs err (.25,.25,0,0): MAE = .5/4 = .125, TVD = .25
        # Image B (100 px): perfect -> MAE 0, TVD 0
        # Image-macro mean TVD = .125 (B does not dominate). Pixel-weighted diagnostic:
        #   q=(103/104, 1/104), p=(102/104, 2/104) -> TVD = 1/104
        r = run(([[2, 2, 2, 3]], [[2, 2, 3, 3]]), (np.full((10, 10), 2).tolist(), np.full((10, 10), 2).tolist()))
        comp = r["composition"]
        a = comp["per_image"][0]
        self.assertEqual(a["gt_fraction"], {"concrete": 0.75, "timber": 0.25, "steel": 0.0, OTHER_PRED: 0.0})
        self.assertEqual(a["abs_error"]["concrete"], 0.25)
        self.assertEqual(a["mae"], 0.125)
        self.assertEqual(a["tvd"], 0.25)
        self.assertEqual(comp["image_macro"]["tvd"]["mean"], 0.125)
        self.assertEqual(comp["image_macro"]["mae"]["mean"], 0.0625)
        self.assertAlmostEqual(comp["pixel_weighted_diagnostic"]["tvd"], 1 / 104, places=6)
        self.assertEqual(comp["basis"], "visible_area_fraction")

    def test_fractions_sum_to_one_over_valid_pixels(self):
        rng = np.random.default_rng(0)
        gt = rng.choice([0, 1, 2, 3, 4, 9], size=(37, 53))
        pred = rng.choice([0, 1, 2, 3, 4, 7, 9], size=(37, 53))
        valid = rng.random((37, 53)) > 0.2
        ev = SemSegEvaluator(SPACE)
        ev.add("r", gt, pred, valid)
        row = ev.result()["composition"]["per_image"][0]
        self.assertAlmostEqual(sum(row["gt_fraction"].values()), 1.0, places=5)
        self.assertAlmostEqual(sum(row["pred_fraction"].values()), 1.0, places=5)
        dom = valid & np.isin(gt, [2, 3, 4])
        self.assertEqual(row["domain_pixels"], int(dom.sum()))
        self.assertAlmostEqual(row["tvd"], 2 * row["mae"], places=5)  # B=4 -> TVD = (B/2) * MAE

    def test_non_material_predictions_go_to_other_bin(self):
        # gt concrete x2; pred unlabelled + container -> p = (0,0,0,1); errs (1,0,0,1): MAE .5, TVD 1
        r = run(([[2, 2]], [[0, 1]]))
        row = r["composition"]["per_image"][0]
        self.assertEqual(row["pred_fraction"][OTHER_PRED], 1.0)
        self.assertEqual((row["mae"], row["tvd"]), (0.5, 1.0))

    def test_ignored_and_unannotated_pixels_not_in_denominator(self):
        # 6 pixels: unlabelled, CP, container, unmapped 7, concrete, timber -> domain = 2 pixels
        r = run(([[0, 9, 1, 7, 2, 3]], [[2, 2, 2, 2, 2, 3]]))
        row = r["composition"]["per_image"][0]
        self.assertEqual(row["domain_pixels"], 2)
        self.assertEqual(row["gt_fraction"]["concrete"], 0.5)
        self.assertEqual(row["tvd"], 0.0)

    def test_empty_domain_images_are_excluded_not_zero(self):
        r = run(([[1, 1]], [[2, 2]]), ([[2]], [[2]]))
        comp = r["composition"]
        self.assertEqual(comp["images_excluded_empty_domain"], ["img0"])
        self.assertEqual(comp["images_scored"], 1)

    def test_composition_errors_validates_inputs(self):
        with self.assertRaises(ValueError):
            composition_errors(np.array([0.5, 0.4]), np.array([0.5, 0.5]), ["a", "b"], "x", 1)


class Baselines(unittest.TestCase):
    def train(self):
        return [Sample("t1", "train", A([[2, 2, 3, 3]])),          # concrete 2, timber 2
                Sample("t2", "train", A([[1, 1, 1, 1, 1, 1, 3]]))]  # container 6, timber 1

    def test_majority_class_uses_materials_only(self):
        b = MajorityClassBaseline(SPACE).fit(self.train())
        self.assertEqual(b.class_id, 3)  # timber 3 > concrete 2; container (6 px) never chosen
        self.assertEqual(b.provenance["chosen"], "timber")
        np.testing.assert_array_equal(b.predict((2, 3)), np.full((2, 3), 3))

    def test_majority_tie_breaks_to_lowest_id(self):
        b = MajorityClassBaseline(SPACE).fit([Sample("t", "train", A([[3, 2, 3, 2]]))])
        self.assertEqual(b.class_id, 2)

    def test_training_composition_is_image_macro(self):
        # per-image fractions: t1 (.5,.5,0), t2 (0,1,0) -> mean (.25,.75,0); pixel-pooled would be (.4,.6)
        b = TrainingCompositionBaseline(SPACE).fit(self.train())
        f = b.predict_fractions()
        self.assertAlmostEqual(f["concrete"], 0.25)
        self.assertAlmostEqual(f["timber"], 0.75)
        self.assertEqual(f["steel"], 0.0)
        self.assertEqual(f[OTHER_PRED], 0.0)
        self.assertAlmostEqual(sum(f.values()), 1.0)
        # evaluated against a val image (labels used ONLY for scoring)
        res = evaluate_fraction_predictions(SPACE, [("v1", A([[2, 2, 2, 3]]), None)], f)
        row = res["composition"]["per_image"][0]
        self.assertEqual(row["tvd"], 0.5)  # q=(.75,.25,0,0) p=(.25,.75,0,0)
        self.assertTrue(res["semantic_metrics"].startswith("not_applicable"))

    def test_fit_rejects_non_train_partitions(self):
        for part in ("val", "test", "excluded_buffer", "training"):
            with self.subTest(part=part), self.assertRaises(PartitionLeakageError):
                MajorityClassBaseline(SPACE).fit(self.train() + [Sample("x", part, A([[4]]))])
            with self.subTest(part=part), self.assertRaises(PartitionLeakageError):
                TrainingCompositionBaseline(SPACE).fit([Sample("x", part, A([[4]]))])

    def test_prediction_api_takes_no_labels(self):
        # Prediction isolation is structural: predict() needs only a shape, predict_fractions() nothing.
        import inspect
        self.assertEqual(list(inspect.signature(MajorityClassBaseline.predict).parameters), ["self", "shape"])
        self.assertEqual(list(inspect.signature(TrainingCompositionBaseline.predict_fractions).parameters), ["self"])
        b = MajorityClassBaseline(SPACE).fit(self.train())
        before = b.provenance.copy()
        b.predict((4, 4))
        self.assertEqual(b.provenance, before)  # predicting does not change fitted state

    def test_non_train_labels_are_never_read(self):
        # The partition check happens before the label is touched: gt=None would crash if read.
        leaky = Sample.__new__(Sample)
        object.__setattr__(leaky, "image_id", "v")
        object.__setattr__(leaky, "partition", "val")
        object.__setattr__(leaky, "valid", None)
        object.__setattr__(leaky, "gt", None)  # would crash if read before the partition check
        with self.assertRaises(PartitionLeakageError):
            MajorityClassBaseline(SPACE).fit([leaky])


class Determinism(unittest.TestCase):
    def test_repeated_and_order_invariant(self):
        rng = np.random.default_rng(42)
        imgs = [(f"i{k}", rng.choice([0, 1, 2, 3, 4, 9], size=(5 + k, 7)), rng.choice([1, 2, 3, 4], size=(5 + k, 7)))
                for k in range(5)]
        outs = []
        for order in (imgs, list(reversed(imgs)), imgs):
            ev = SemSegEvaluator(SPACE)
            for i, g, p in order:
                ev.add(i, g, p)
            outs.append(to_json(ev.result()))
        self.assertEqual(outs[0], outs[2])
        self.assertEqual(outs[0], outs[1])

    def test_duplicate_image_id_rejected(self):
        ev = SemSegEvaluator(SPACE)
        ev.add("a", A([[2]]), A([[2]]))
        with self.assertRaises(ValueError):
            ev.add("a", A([[2]]), A([[2]]))


class MappingIntegration(unittest.TestCase):
    def test_cdw_seg_mapping_roles(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed")
        m = yaml.safe_load((REPO / "datasets" / "mappings" / "cdw-seg-v1.yaml").read_text("utf-8"))
        idx = {"_background_": 0, "BIN": 1, "CB": 2, "FD": 3, "WT": 4, "HP": 5, "SP": 6, "ST": 7, "FB": 8, "CP": 9, "PB": 10}
        s = label_space_from_mapping(m, idx)
        roles = {c.id: (c.name, c.role) for c in s.classes}
        self.assertEqual(roles[0][1], "ignore")
        self.assertEqual(roles[1], ("ignore_container", "non_material_scored"))
        self.assertEqual(roles[9][1], "ignore")
        self.assertEqual(s.get(9).reason, "unresolved mapping")
        self.assertEqual(roles[2], ("concrete", "material"))
        self.assertEqual(len(s.materials), 8)
        self.assertEqual(s.version, "candidates-0.1")
        # GL is declared in the mapping as unresolved -> ignore, never reinterpreted as a material
        s_gl = label_space_from_mapping(m, {**idx, "GL": 11})
        self.assertEqual((s_gl.get(11).role, s_gl.get(11).reason), ("ignore", "unresolved mapping"))

    def test_unknown_source_label_raises(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed")
        m = yaml.safe_load((REPO / "datasets" / "mappings" / "cdw-seg-v1.yaml").read_text("utf-8"))
        with self.assertRaises(ValueError):
            label_space_from_mapping(m, {"CB": 2, "NOT_A_LABEL": 12})


if __name__ == "__main__":
    unittest.main()
