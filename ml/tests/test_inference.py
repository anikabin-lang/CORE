"""Synthetic tests for ml/inference (tiny random model package; no dataset, no real weights).

Run:  python -m unittest discover -s ml/tests -v      (do not use `python -I`)
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

import numpy as np
import torch
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from experiments import e2  # noqa: E402
from inference.predictor import InputRefused, PackageError, Predictor  # noqa: E402
from inference.render import confidence_map, overlay  # noqa: E402
from test_e2 import tiny_model  # noqa: E402

CLASSES = [(1, "ignore_container", "non_material_scored"), (2, "concrete", "material"), (3, "timber", "material")]


def make_package(tmp: Path) -> Path:
    mdir = tmp / "backbone"
    mdir.mkdir()
    spec = tiny_model(mdir)
    torch.manual_seed(0)
    head = e2.LinearHead(24, len(CLASSES))
    pkg = tmp / "pkg"
    pkg.mkdir()
    from safetensors.torch import save_file
    save_file({k: v.contiguous() for k, v in head.state_dict().items()}, str(pkg / "head.safetensors"))
    h = hashlib.sha256((pkg / "head.safetensors").read_bytes()).hexdigest()
    meta = {
        "name": "test-pkg", "version": "t0",
        "backbone": {"repo": spec.repo, "revision": spec.revision, "checkpoint_sha256": spec.checkpoint.sha256,
                     "local_dir": str(mdir), "files": [asdict(f) for f in spec.files], "licence": {}},
        "head": {"file": "head.safetensors", "sha256": h},
        "preprocessing": asdict(e2.PreprocessConfig(long_side=56)), "extraction": asdict(e2.ExtractionConfig()),
        "taxonomy_version": "test", "classes": [{"index": i, "source_id": s, "name": n, "role": r, "colour": [i * 80, 50, 200 - i * 60]}
                                                for i, (s, n, r) in enumerate(CLASSES)],
        "training": {"dataset": "syn@v1", "run_id": "none"},
        "inference_defaults": {"low_confidence_threshold_source": "test"},
    }
    (pkg / "model.json").write_text(json.dumps(meta), encoding="utf-8")
    with (pkg / "SHA256SUMS").open("w", encoding="utf-8") as f:
        for n in ("head.safetensors", "model.json"):
            f.write(f"{hashlib.sha256((pkg / n).read_bytes()).hexdigest()}  {n}\n")
    return pkg


class InferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.use_deterministic_algorithms(False)
        cls.tmp = Path(tempfile.mkdtemp(prefix="core-inf-"))
        cls.old = os.environ.get("CORE_DATA_ROOT")
        os.environ["CORE_DATA_ROOT"] = str(cls.tmp / "data")
        cls.pkg = make_package(cls.tmp)
        cls.pred = Predictor(cls.pkg, threads=1)

    @classmethod
    def tearDownClass(cls):
        if cls.old is None:
            os.environ.pop("CORE_DATA_ROOT", None)
        else:
            os.environ["CORE_DATA_ROOT"] = cls.old
        torch.use_deterministic_algorithms(False)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def img(self, name: str, w: int, h: int, seed: int = 0) -> Path:
        p = self.tmp / "in" / name
        p.parent.mkdir(exist_ok=True)
        Image.fromarray(np.random.default_rng(seed).integers(0, 256, (h, w, 3), dtype=np.uint8)).save(p)
        return p

    def test_outputs_shapes_and_values_non_multiple_of_14(self):
        p = self.img("a.png", 61, 37)
        r = self.pred.predict_file(p, self.tmp / "o1")
        m = np.asarray(Image.open(r["outputs"]["mask_png"]))
        self.assertEqual(m.shape, (37, 61))
        self.assertTrue(set(np.unique(m).tolist()) <= {1, 2, 3})
        self.assertAlmostEqual(sum(r["visible_area_fraction_of_region"].values()), 1.0, places=5)
        self.assertEqual(sum(r["class_pixel_counts"].values()), 37 * 61)
        mats = r["visible_area_fraction_of_predicted_material"]
        if any(v is not None for v in mats.values()):
            self.assertAlmostEqual(sum(v for v in mats.values() if v is not None), 1.0, places=5)
        c = r["confidence"]
        self.assertTrue(1 / 3 - 1e-6 <= c["mean"] <= 1.0)       # max softmax over 3 classes
        self.assertIn("UNCALIBRATED", c["kind"])
        self.assertTrue(any("mass" in w for w in r["warnings"]))
        json.loads(Path(r["outputs"]["report_json"]).read_text("utf-8"))
        self.assertGreaterEqual(Image.open(r["outputs"]["overlay_png"]).height, 37)

    def test_mask_equals_argmax_of_e2_path(self):
        p = self.img("b.png", 50, 70, seed=1)
        im = Image.open(p).convert("RGB")
        out = self.pred.predict_arrays(im)
        x, geom = e2.preprocess(im, self.pred.pre)
        f = self.pred.backbone.features(x)
        with torch.no_grad():
            ref = e2.logits_to_mask(self.pred.head(torch.from_numpy(f)[None])[0], geom, 14, self.pred.scored_ids)
        np.testing.assert_array_equal(out["mask"], ref)
        self.assertTrue(np.isfinite(out["confidence"]).all())

    def test_repeatable(self):
        p = self.img("c.png", 45, 45, seed=2)
        a = self.pred.predict_arrays(Image.open(p).convert("RGB"))
        b = self.pred.predict_arrays(Image.open(p).convert("RGB"))
        np.testing.assert_array_equal(a["mask"], b["mask"])
        np.testing.assert_array_equal(a["confidence"], b["confidence"])

    def test_exif_orientation_applied(self):
        p = self.tmp / "in" / "e.jpg"
        p.parent.mkdir(exist_ok=True)
        im = Image.fromarray(np.zeros((20, 30, 3), np.uint8))
        ex = im.getexif()
        ex[0x0112] = 6
        im.save(p, exif=ex.tobytes())
        r = self.pred.predict_file(p, self.tmp / "o2")
        self.assertEqual(r["input"]["original_wh"], [20, 30])
        self.assertTrue(r["input"]["exif_transpose_applied"])

    def test_roi_restricts_region(self):
        p = self.img("d.png", 40, 30, seed=3)
        roi = self.tmp / "in" / "roi.png"
        m = np.zeros((30, 40), np.uint8)
        m[:, :10] = 255
        Image.fromarray(m).save(roi)
        r = self.pred.predict_file(p, self.tmp / "o3", roi=roi)
        self.assertEqual(r["region"]["pixels"], 300)
        self.assertEqual(sum(r["class_pixel_counts"].values()), 300)
        bad = self.tmp / "in" / "roi_bad.png"
        Image.fromarray(np.zeros((5, 5), np.uint8)).save(bad)
        with self.assertRaises(InputRefused):
            self.pred.predict_file(p, self.tmp / "o3b", roi=bad)

    def test_refusals_and_no_overwrite(self):
        pub = Path(os.environ["CORE_DATA_ROOT"]) / "public" / "x.png"
        with self.assertRaises(InputRefused):
            self.pred.predict_file(pub, self.tmp / "o4")
        with self.assertRaises(InputRefused):
            self.pred.predict_file(self.tmp / "in" / "file.gif", self.tmp / "o4")
        p = self.img("f.png", 20, 20, seed=4)
        self.pred.predict_file(p, self.tmp / "o5")
        with self.assertRaises(FileExistsError):
            self.pred.predict_file(p, self.tmp / "o5")

    def test_tampered_package_rejected(self):
        bad = self.tmp / "pkg_bad"
        shutil.copytree(self.pkg, bad)
        data = bytearray((bad / "head.safetensors").read_bytes())
        data[-1] ^= 0xFF
        (bad / "head.safetensors").write_bytes(bytes(data))
        with self.assertRaises(PackageError):
            Predictor(bad, threads=1)

    def test_render_functions(self):
        mask = np.array([[1, 2], [3, 3]])
        ov = overlay(Image.new("RGB", (2, 2)), mask, json.loads((self.pkg / "model.json").read_text())["classes"], 0.4)
        self.assertGreaterEqual(ov.width, 2)
        with self.assertRaises(ValueError):
            overlay(Image.new("RGB", (2, 2)), mask, [], 1.5)
        with self.assertRaises(ValueError):
            confidence_map(np.array([[np.nan]], dtype=np.float32), 0.5)
        cm = confidence_map(np.full((50, 80), 0.7, np.float32), 0.5)
        self.assertEqual(cm.width, 80)


if __name__ == "__main__":
    unittest.main()
