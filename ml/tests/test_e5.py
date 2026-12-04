"""E5: head, substitution, schedule and the preregistered decision rule (synthetic data only)."""
from __future__ import annotations

import sys
import unittest
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation import bootstrap as bs  # noqa: E402
from evaluation.labels import LabelSpace  # noqa: E402
from experiments import e2, e5, e5_decision as dc  # noqa: E402

NAMES = ["ignore_container", *dc.MATERIALS]
SPACE = LabelSpace.from_specs([(i + 1, n, "non_material_scored" if n == "ignore_container" else "material")
                               for i, n in enumerate(NAMES)])
STUB = {"summary": {}, "per_class": {"a": {"role": "material", "status": "present", "iou": 0.5}}}


def items():
    rng = np.random.default_rng(1)
    return [(rng.standard_normal((8, 4, 4)).astype(np.float32), rng.integers(0, 3, (4, 4))) for _ in range(11)]


def train(epochs, head, data):
    cfg = e2.TrainConfig(seed=123, epochs=epochs, eval_every=epochs, batch_images=4, num_threads=1)
    with e5.head_class(head):
        return e2.train_head(data, 3, cfg, lambda h: STUB, e2.SelectionConfig(exclude_classes=()))


class HeadTests(unittest.TestCase):
    def test_architecture_and_parameter_counts(self):
        head = e5.NonLinearHead(384, 9)
        layers = list(head.proj)
        self.assertEqual([type(m).__name__ for m in layers], ["Conv2d", "GELU", "Conv2d"])
        self.assertEqual((layers[0].out_channels, layers[0].kernel_size, layers[2].out_channels), (256, (1, 1), 9))
        self.assertEqual(sum(p.numel() for p in head.parameters()), 100_873)
        self.assertEqual(sum(p.numel() for p in e5.LINEAR(384, 9).parameters()), 3_465)

    def test_substitution_is_restored_and_linear_is_unchanged(self):
        data = items()
        cfg = e2.TrainConfig(seed=123, epochs=6, eval_every=6, batch_images=4, num_threads=1)
        plain = e2.train_head(data, 3, cfg, lambda h: STUB, e2.SelectionConfig(exclude_classes=()))
        through = train(6, e5.LINEAR, data)
        self.assertTrue(all(torch.equal(plain["last_state"][k], through["last_state"][k]) for k in plain["last_state"]))
        nonlinear = train(6, e5.NonLinearHead, data)
        self.assertIn("proj.0.weight", nonlinear["last_state"])
        self.assertIs(e2.LinearHead, e5.LINEAR)
        with self.assertRaises(RuntimeError):
            with e5.head_class(e5.NonLinearHead):
                raise RuntimeError
        self.assertIs(e2.LinearHead, e5.LINEAR)

    def test_longer_run_repeats_the_shorter_one_first(self):
        data = items()
        self.assertEqual(train(9, e5.LINEAR, data)["train_log"][:3], train(3, e5.LINEAR, data)["train_log"])

    def test_arms_differ_from_grouped_cv_only_as_registered(self):
        from experiments import grouped_cv
        base = asdict(grouped_cv.config())["train"]
        for arm, epochs in (("e2", 30), ("e5", 30), ("control90", 90)):
            cfg = asdict(e5.config(arm, 123))["train"]
            self.assertEqual({k for k in cfg if cfg[k] != base[k]}, {"epochs", "eval_every"} if epochs == 90 else set())
        self.assertEqual(len(e5.UNITS), 8)
        self.assertNotIn(("e2", 123), e5.UNITS)


def arm(six=0.5, rigid=0.2, train_recall=0.6, held=0.3, tvd=0.25, **iou):
    return {"miou_six": six, "tvd_mean": tvd, "rigid_train_recall": train_recall, "rigid_held_recall": held,
            "iou": {**{c: 0.5 for c in dc.MATERIALS}, "plastic_rigid": rigid, **iou}}


def boot(share):
    return {"miou_six": {"share_positive": share}}


GROUPS = {c: 20 for c in dc.MATERIALS} | {"soil_fines": 9}


class DecisionTests(unittest.TestCase):
    def test_all_eight_must_pass(self):
        good = arm(six=0.53, rigid=0.27, train_recall=0.75, held=0.35, soil_fines=0.1)  # soil_fines is not guarded
        d = dc.decide(arm(), good, arm(six=0.51), boot(0.99), boot(0.5), GROUPS, 2500.0)
        self.assertTrue(d["e5_candidate"])
        self.assertEqual([r["criterion"] for r in d["criteria"]], list(range(1, 9)))
        for change, failed in (({"six": 0.505}, {1, 7}), ({"rigid": 0.24}, {3}), ({"held": 0.3}, {4}),
                               ({"timber": 0.46}, {5}), ({"tvd": 0.27}, {6})):
            new = {**dict(six=0.53, rigid=0.27, train_recall=0.75, held=0.35), **change}
            d = dc.decide(arm(), arm(**new), arm(six=0.51), boot(0.99), boot(0.5), GROUPS, 2500.0)
            self.assertEqual({r["criterion"] for r in d["criteria"] if not r["passed"]}, failed)
        d = dc.decide(arm(), good, arm(six=0.527), boot(0.94), boot(0.5), GROUPS, 4097.0)
        self.assertEqual({r["criterion"] for r in d["criteria"] if not r["passed"]}, {2, 7, 8})
        self.assertFalse(d["e5_candidate"])

    def test_control_and_no_gain_findings(self):
        d = dc.decide(arm(), arm(held=0.3), arm(six=0.52, rigid=0.26, held=0.29), boot(0.5), boot(0.97), GROUPS, 1.0)
        self.assertTrue(d["under_training_finding"])
        self.assertTrue(d["neither_raises_held_out_rigid_recall"])

    def test_patch_recall_definitions(self):
        cm = np.zeros((9, 9), int)
        r = NAMES.index("plastic_rigid")
        cm[r, r], cm[r, 0], cm[r, NAMES.index("metal_ferrous")] = 2, 3, 5
        got = dc.patch_recall(cm, NAMES)["plastic_rigid"]
        self.assertAlmostEqual(got["recall"], 0.2)
        self.assertAlmostEqual(got["material_only_recall"], 2 / 7)

    def test_paired_bootstrap_of_identical_and_better_arms(self):
        rng = np.random.default_rng(0)
        n, k = 12, len(NAMES)
        worse = {s: rng.integers(1, 50, (n, k, k + 1)) for s in (42, 123)}
        better = {s: v + np.eye(k, k + 1, dtype=int)[None] * 100 for s, v in worse.items()}
        tvd = {s: rng.random(n) for s in (42, 123)}
        idx = bs.group_index_matrix(4, 200, 1)
        w = bs.image_weights(idx, [i % 4 for i in range(n)], 4)
        same = dc.paired_bootstrap(worse, worse, tvd, tvd, w, SPACE)
        self.assertEqual((same["miou_six"]["difference"], same["miou_six"]["share_positive"]), (0.0, 0.0))
        up = dc.paired_bootstrap(worse, better, tvd, tvd, w, SPACE)
        self.assertEqual(up["miou_six"]["share_positive"], 1.0)
        self.assertGreater(up["iou_plastic_rigid"]["difference"], 0)


if __name__ == "__main__":
    unittest.main()
