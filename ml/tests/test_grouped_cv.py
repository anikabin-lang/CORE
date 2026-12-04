"""Grouped cross-validation: fold rules and the fixed-epoch training claim (synthetic data only)."""
from __future__ import annotations

import sys
import unittest
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments import e2, grouped_cv  # noqa: E402


def fake_groups():
    sizes = {"g00": 40, "g01": 30, **{f"g{i:02d}": 1 + i % 5 for i in range(2, 30)}}
    rng = np.random.default_rng(0)
    return sizes, {g: Counter({c: int(rng.integers(0, n + 1)) for c in grouped_cv.MATERIALS}) for g, n in sizes.items()}


def rec(group, sha):
    return {"source_group_id": group, "image_sha256": sha}


class GroupedCvTests(unittest.TestCase):
    def test_folds_are_deterministic_group_level_and_cover_classes(self):
        sizes, classes = fake_groups()
        a = grouped_cv.assign_folds(sizes, classes)
        self.assertEqual(a, grouped_cv.assign_folds(dict(reversed(list(sizes.items()))), classes))
        self.assertEqual((set(a), set(a.values())), (set(sizes), set(range(5))))
        for c in grouped_cv.MATERIALS:
            self.assertEqual({a[g] for g in sizes if classes[g][c]}, set(range(5)))

    def test_related_images_in_different_groups_are_refused(self):
        far = {"2022_1": (0, 0), "2022_2": ((1 << 64) - 1, (1 << 64) - 1)}
        ok = {"2022_1": rec("a", "x"), "2022_2": rec("b", "y")}
        self.assertEqual(grouped_cv.grouping_checks(ok, far, [])["duplicate_sets_crossing_groups"], 0)
        with self.assertRaises(ValueError):
            grouped_cv.grouping_checks({"2022_1": rec("a", "x"), "2022_2": rec("b", "x")}, far, [])
        with self.assertRaises(ValueError):
            grouped_cv.grouping_checks(ok, {"2022_1": (0, 0), "2022_2": (1, 1)}, [])
        with self.assertRaises(ValueError):
            grouped_cv.grouping_checks(ok, far, [{"a": "2022_1", "b": "2022_2"}])
        # a reviewed pair with an id outside the development set is skipped
        outside = grouped_cv.grouping_checks(ok, far, [{"a": "2022_1", "b": "outside"}])
        self.assertEqual(outside["reviewed_same_scene_pairs_checked"], 0)

    def test_evaluating_only_at_the_end_does_not_change_the_weights(self):
        rng = np.random.default_rng(1)
        items = [(rng.standard_normal((8, 4, 4)).astype(np.float32), rng.integers(0, 3, (4, 4))) for _ in range(11)]
        base = e2.TrainConfig(seed=123, epochs=10, batch_images=4, num_threads=1)
        sel = e2.SelectionConfig(exclude_classes=())

        def evaluate(head):
            with torch.no_grad():
                head(torch.from_numpy(items[0][0])[None])
            return {"summary": {}, "per_class": {"a": {"role": "material", "status": "present", "iou": 0.5}}}

        every5 = e2.train_head(items, 3, replace(base, eval_every=5), evaluate, sel)
        at_end = e2.train_head(items, 3, replace(base, eval_every=10), evaluate, sel)
        self.assertEqual([h["epoch"] for h in at_end["history"]], [10])
        self.assertEqual(at_end["selected_epoch"], 10)
        self.assertTrue(all(torch.equal(every5["last_state"][k], at_end["last_state"][k]) for k in at_end["last_state"]))
        self.assertEqual(every5["train_log"], at_end["train_log"])

    def test_only_seed_and_evaluation_schedule_differ_from_e2_defaults(self):
        base, cv = asdict(e2.E2Config())["train"], asdict(grouped_cv.config())["train"]
        self.assertEqual({k for k in base if base[k] != cv[k]}, {"seed", "eval_every"})
        self.assertEqual((cv["seed"], cv["eval_every"], cv["epochs"]), (123, 30, 30))


if __name__ == "__main__":
    unittest.main()
