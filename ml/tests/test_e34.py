"""Synthetic tests for the E3/E4 extensions: experiment-aware paths, class weighting, paired comparison."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
import torch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from experiments import e2  # noqa: E402
from experiments.e2_diag import paired_compare  # noqa: E402
from test_e2 import SynEnv  # noqa: E402


class ClassWeightTests(unittest.TestCase):
    def test_formula_hand_calculated(self):
        # train patch targets: class0 x6, class1 x3, class2 x1 (255 ignored), class3 never
        t = np.array([[0, 0, 0, 0, 0, 0, 1, 1, 1, 2, 255, 255]])
        cw = e2.class_weights([(None, t)], 4, e2.TrainConfig(class_weighting="inv_sqrt_freq", class_weight_cap=5.0))
        f = np.array([0.6, 0.3, 0.1, 0.0])
        w = np.array([0.6 ** -0.5, 0.3 ** -0.5, 0.1 ** -0.5, 0.0])
        w = w / (f * w).sum()
        np.testing.assert_allclose(cw["weights_before_cap"], np.round(w, 6), atol=1e-6)
        self.assertEqual(cw["train_patch_counts"], [6, 3, 1, 0])
        self.assertEqual(cw["weights"][3], 0.0)
        self.assertAlmostEqual(float((f * np.array(cw["weights_before_cap"])).sum()), 1.0, places=5)
        capped = e2.class_weights([(None, t)], 4, e2.TrainConfig(class_weighting="inv_sqrt_freq", class_weight_cap=1.2))
        self.assertTrue(max(capped["weights"]) <= 1.2)
        self.assertIsNone(e2.class_weights([(None, t)], 4, e2.TrainConfig()))
        with self.assertRaises(ValueError):
            e2.class_weights([(None, t)], 4, e2.TrainConfig(class_weighting="other"))

    def _train(self, cfg: e2.TrainConfig) -> str:
        torch.use_deterministic_algorithms(False)
        rng = np.random.default_rng(0)
        items = [(rng.standard_normal((8, 3, 4)).astype(np.float32), rng.integers(0, 3, (3, 4))) for _ in range(5)]
        res = e2.train_head(items, 3, cfg, lambda h: {"per_class": {"a": {"role": "material", "status": "present", "iou": 0.5}},
                                                       "summary": {}}, e2.SelectionConfig(exclude_classes=()))
        h = e2.LinearHead(8, 3)
        h.load_state_dict(res["last_state"])
        torch.use_deterministic_algorithms(False)
        return e2.head_state_sha(h), res["class_weights"]

    def test_none_is_bit_identical_and_weighting_changes_training(self):
        base = e2.TrainConfig(epochs=3, eval_every=3, batch_images=2, num_threads=1)
        a, cwa = self._train(base)
        b, _ = self._train(replace(base, class_weighting=None))
        c, cwc = self._train(replace(base, class_weighting="inv_sqrt_freq"))
        self.assertEqual(a, b)
        self.assertIsNone(cwa)
        self.assertNotEqual(a, c)
        self.assertEqual(len(cwc["weights"]), 3)


class PathTests(unittest.TestCase):
    def test_experiment_aware_paths(self):
        p = e2.E2Paths(Path("m"), Path("map"), Path("D"), "e3", "e3")
        self.assertEqual(p.runs_root, Path("D") / "runs" / "e3")
        self.assertEqual(p.cache_root, Path("D") / "cache" / "core" / "e3")
        self.assertEqual(p.access_log, Path("D") / "runs" / "e3" / "test_access.jsonl")
        q = e2.E2Paths(Path("m"), Path("map"), Path("D"))  # defaults unchanged (E2)
        self.assertEqual(q.runs_root, Path("D") / "runs" / "e2")


class PairedCompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="core-e34-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        torch.use_deterministic_algorithms(False)

    def test_identical_experiments_give_zero_difference(self):
        env = SynEnv(self.tmp)
        rec = env.run()
        runs_root = env.data_root / "runs" / "e2"
        # build a minimal diag dir from the synthetic run's saved per-image composition + recomputed cms
        diag = runs_root / "diagnostics" / "d1"
        diag.mkdir(parents=True)
        res = json.loads(Path(rec["artifacts"]["val_result_selected"]["path"]).read_text())
        comp = {p["image_id"]: p for p in res["composition"]["per_image"]}
        rows = []
        for i, img in enumerate(sorted(comp)):
            cm = np.zeros_like(np.array(res["confusion_matrix"]["counts"]))
            if i == 0:
                cm = np.array(res["confusion_matrix"]["counts"])
            rows.append({"image_id": img, "inferred_group": f"g{i}", "runs": {rec["run_id"]: {"cm": cm.tolist(), "comp": comp[img]}}})
        (diag / "per_image.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        (diag / "infer_meta.json").write_text(json.dumps({"runs": [rec["run_id"]]}))
        (diag / "reproduction_gate.json").write_text(json.dumps({"passed": True}))
        paths = e2.E2Paths(env.mdir, env.mapping, env.data_root)
        out = paired_compare(diag, diag, replicates=200, seed=1, cfg=env.cfg, paths=paths)
        self.assertEqual(out["metrics"]["tvd"]["paired_diff_new_minus_ref"]["point"], 0.0)
        self.assertEqual(out["metrics"]["tvd"]["paired_diff_new_minus_ref"]["ci95"], [0.0, 0.0])
        self.assertFalse(out["test_split_accessed"])


if __name__ == "__main__":
    unittest.main()
