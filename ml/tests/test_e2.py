"""Synthetic tests for the E2 runner (ml/experiments). No CDW-Seg data is read.

A tiny random-initialised DINOv2 is saved to a temp folder and pinned by hash; a synthetic dataset
with train/val/test rows is generated, and the TEST rows point to files that do not exist, so any
attempt to open them would surface as FileNotFoundError instead of the expected TestSplitAccessError.
The real pinned checkpoint is used only in `RealCheckpoint` (synthetic input; skipped if absent).

Run:  python -m unittest discover -s ml/tests -v      (do not use `python -I`)
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
import torch
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from evaluation import LabelSpace  # noqa: E402
from experiments import e2, records  # noqa: E402
from experiments.cache import FeatureCache, cache_key  # noqa: E402
from experiments.guard import AccessLog, GuardedSplit, TestSplitAccessError, authorise_test_access  # noqa: E402
from experiments.paths import DataRootError, core_data_root  # noqa: E402
from experiments.weights import (DINOV2_SMALL, PinnedFile, PinnedModel, WeightVerificationError,  # noqa: E402
                                 git_blob_sha1, model_dir, verify_all)

MAPPING = """dataset_id: syn
candidates_version: test-cand-0
labels:
  - {source_label: _background_, source_id: 0, core_candidate: ignore_unlabelled, mapping_type: ignore}
  - {source_label: BIN, source_id: 1, core_candidate: ignore_container, mapping_type: ignore}
  - {source_label: CB, source_id: 2, core_candidate: concrete, mapping_type: one_to_one}
  - {source_label: WT, source_id: 3, core_candidate: timber, mapping_type: one_to_one}
  - {source_label: CP, source_id: 9, core_candidate: null, mapping_type: unresolved}
  - {source_label: GL, source_id: null, core_candidate: null, mapping_type: unresolved}
"""
SPACE_IDS = {"unlabelled": 0}


def tiny_model(directory: Path) -> PinnedModel:
    from transformers import Dinov2Config, Dinov2Model
    torch.manual_seed(0)
    cfg = Dinov2Config(hidden_size=24, num_hidden_layers=1, num_attention_heads=2, intermediate_size=48,
                       patch_size=14, image_size=56)
    Dinov2Model(cfg).save_pretrained(str(directory), safe_serialization=True)
    (directory / "preprocessor_config.json").write_text(json.dumps(
        {"image_mean": list(e2.SPEC_MEAN), "image_std": list(e2.SPEC_STD)}), encoding="utf-8")
    files = []
    for name in ("config.json", "preprocessor_config.json"):
        b = (directory / name).read_bytes()
        files.append(PinnedFile(name, len(b), git_blob_sha1=git_blob_sha1(b)))
    st = directory / "model.safetensors"
    files.append(PinnedFile("model.safetensors", st.stat().st_size, sha256=hashlib.sha256(st.read_bytes()).hexdigest()))
    return PinnedModel("test/tiny-dinov2", "local", tuple(files), {"effective": "test"})


def make_image_and_mask(w: int, h: int, seed: int) -> tuple[Image.Image, Image.Image]:
    rng = np.random.default_rng(seed)
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    lab = np.zeros((h, w), dtype=np.uint8)
    split = w // 2
    rgb[:, :split] = (200, 40, 40)
    lab[:, :split] = 2                 # concrete
    rgb[:, split:] = (40, 40, 200)
    lab[:, split:] = 3                 # timber
    lab[: h // 6, :] = 1               # container strip
    rgb[: h // 6, :] = (40, 160, 40)
    lab[-3:, :5] = 9                   # unresolved CP
    lab[0, 0] = 7                      # unmapped value
    rgb = np.clip(rgb.astype(int) + rng.integers(-10, 10, rgb.shape), 0, 255).astype(np.uint8)
    m = Image.fromarray(lab, mode="L").convert("P")
    return Image.fromarray(rgb), m


class SynEnv:
    def __init__(self, tmp: Path, n_train: int = 4, n_val: int = 2, n_test: int = 2) -> None:
        self.tmp = tmp
        self.data_root = tmp / "data"
        files_root_rel = "public/syn/v1/extracted"
        self.files_root = self.data_root / files_root_rel
        self.files_root.mkdir(parents=True)
        self.mdir = tmp / "manifests" / "syn" / "v1"
        (self.mdir / "splits").mkdir(parents=True)
        (self.mdir / "dataset.yaml").write_text(f"id: syn\nextraction: {{files_root: {files_root_rel}}}\n", encoding="utf-8")
        self.mapping = tmp / "mapping.yaml"
        self.mapping.write_text(MAPPING, encoding="utf-8")
        rows, split = [], []
        sizes = [(70, 50), (50, 70), (84, 56), (60, 45), (77, 41), (45, 60)]
        k = 0
        for part, n in (("train", n_train), ("val", n_val), ("test", n_test)):
            for i in range(n):
                sid = f"{part}_{i}"
                rel_img, rel_mask = f"img/{sid}.png", f"mask/{sid}.png"
                if part == "test":
                    sha = "0" * 64  # files intentionally absent
                else:
                    w, h = sizes[k % len(sizes)]
                    im, m = make_image_and_mask(w, h, k)
                    (self.files_root / "img").mkdir(exist_ok=True)
                    (self.files_root / "mask").mkdir(exist_ok=True)
                    im.save(self.files_root / rel_img)
                    m.save(self.files_root / rel_mask)
                    sha = hashlib.sha256((self.files_root / rel_img).read_bytes()).hexdigest()
                k += 1
                rows.append({"source_image_id": sid, "relative_path": rel_img, "checksum_sha256": sha,
                             "annotation_path": {"voc_class_png": rel_mask}})
                split.append({"source_image_id": sid, "split": part, "inferred_group": f"g{sid}"})
        # TEST rows are written as deliberately INVALID JSON that also carries label-like fields: if the
        # runner ever parsed them, json.loads would raise and the run would fail.
        lines = []
        for r in rows:
            if r["source_image_id"].startswith("test_"):
                lines.append('NOT-JSON {"source_image_id": "%s", "source_classes": {"CB": 3}, ' % r["source_image_id"])
            else:
                lines.append(json.dumps(r))
        (self.mdir / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (self.mdir / "splits" / "syn-split.jsonl").write_text("".join(json.dumps(r) + "\n" for r in split), encoding="utf-8")
        self.model_dir = tmp / "model"
        self.model_dir.mkdir()
        self.model = tiny_model(self.model_dir)
        self.paths = e2.E2Paths(self.mdir, self.mapping, self.data_root)
        self.cfg = e2.E2Config(
            dataset_id="syn", split_id="syn-split",
            preprocess=e2.PreprocessConfig(long_side=56),
            train=e2.TrainConfig(epochs=4, eval_every=2, batch_images=2, num_threads=1, lr=5e-2),
            selection=e2.SelectionConfig(exclude_classes=()))

    def run(self) -> dict:
        old = os.environ.get("CORE_DATA_ROOT")
        os.environ["CORE_DATA_ROOT"] = str(self.data_root)
        try:
            return e2.run_e2(self.cfg, self.paths, self.model, self.model_dir)
        finally:
            if old is None:
                os.environ.pop("CORE_DATA_ROOT", None)
            else:
                os.environ["CORE_DATA_ROOT"] = old


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="core-e2-test-"))
        torch.use_deterministic_algorithms(False)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)
        torch.use_deterministic_algorithms(False)


# ---------------------------------------------------------------- cache

class CacheTests(Base):
    INPUTS = {"image_sha256": "a" * 64, "model_repo": "r", "model_revision": "v", "checkpoint_sha256": "c" * 64,
              "preprocess": {"long_side": 518, "mean": [0.485, 0.456, 0.406]}, "input_geometry": {"grid_hw": [28, 37]},
              "extraction": {"drop_cls": True}, "dataset": "cdw-seg@v1", "taxonomy_version": "candidates-0.1",
              "libs": {"torch": "x"}}

    def test_cache_key_stable_and_order_independent(self):
        k1 = cache_key(self.INPUTS)
        reordered = dict(reversed(list(self.INPUTS.items())))
        self.assertEqual(k1, cache_key(reordered))
        self.assertEqual(k1, cache_key(copy.deepcopy(self.INPUTS)))
        self.assertRegex(k1, r"^[0-9a-f]{64}$")

    def test_any_changed_field_changes_key(self):
        base = cache_key(self.INPUTS)
        for field_name in self.INPUTS:
            changed = copy.deepcopy(self.INPUTS)
            v = changed[field_name]
            changed[field_name] = {**v, "_changed": 1} if isinstance(v, dict) else v + "x"
            with self.subTest(field=field_name):
                self.assertNotEqual(base, cache_key(changed))

    def test_put_get_and_invalidation(self):
        c = FeatureCache(self.tmp / "cache")
        arr = np.arange(24, dtype=np.float32).reshape(2, 3, 4)
        key = c.put(self.INPUTS, arr)
        np.testing.assert_array_equal(c.get(self.INPUTS), arr)
        stale = {**self.INPUTS, "checkpoint_sha256": "d" * 64}
        self.assertIsNone(c.get(stale))  # different input -> miss
        npy = self.tmp / "cache" / key[:2] / f"{key}.npy"
        data = bytearray(npy.read_bytes())
        data[-1] ^= 0xFF
        npy.write_bytes(bytes(data))
        self.assertIsNone(c.get(self.INPUTS))  # corrupted -> detected, treated as miss
        self.assertTrue(any("hash mismatch" in s for s in c.invalid))
        with self.assertRaises(TypeError):
            c.put(self.INPUTS, arr.astype(np.float64))


# ---------------------------------------------------------------- backbone & head

class ModelTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.mdir = self.tmp / "m"
        self.mdir.mkdir()
        self.model = tiny_model(self.mdir)

    def test_backbone_frozen_and_unchanged_by_training(self):
        bb = e2.FrozenDinov2(self.model, self.mdir, e2.ExtractionConfig(), e2.PreprocessConfig(long_side=56))
        self.assertFalse(bb.model.training)
        self.assertTrue(all(not p.requires_grad for p in bb.model.parameters()))
        before = {k: v.clone() for k, v in bb.model.state_dict().items()}
        im, m = make_image_and_mask(70, 50, 0)
        x, geom = e2.preprocess(im, e2.PreprocessConfig(long_side=56))
        f = bb.features(x)
        self.assertEqual(list(f.shape), [24, *geom["grid_hw"]])
        space = e2.load_label_space(self._mapping())
        t = e2.patch_targets(np.asarray(m), space, tuple(geom["content_wh"][::-1]), tuple(geom["grid_hw"]), 14)
        head = e2.LinearHead(24, len(space.scored))
        opt = torch.optim.AdamW(head.parameters(), lr=0.1)
        loss = torch.nn.functional.cross_entropy(head(torch.from_numpy(f)[None]), torch.from_numpy(t)[None], ignore_index=255)
        loss.backward()
        opt.step()
        for k, v in bb.model.state_dict().items():
            self.assertTrue(torch.equal(v, before[k]), k)
        bb.model.layernorm.weight.requires_grad_(True)
        with self.assertRaises(RuntimeError):
            bb.assert_frozen()

    def test_linear_head_is_linear_and_updates(self):
        head = e2.LinearHead(24, 4)
        mods = [m for m in head.modules() if m is not head]
        self.assertEqual(len(mods), 1)
        self.assertIsInstance(mods[0], torch.nn.Conv2d)
        self.assertEqual(mods[0].kernel_size, (1, 1))
        torch.manual_seed(0)
        f = torch.randn(1, 24, 3, 5)
        # linearity: head(a*x + b*y) == a*head(x) + b*head(y) - (a+b-1)*bias
        y = torch.randn(1, 24, 3, 5)
        lhs = head(2 * f + 3 * y)
        rhs = 2 * head(f) + 3 * head(y) - 4 * head.proj.bias.view(1, -1, 1, 1)
        self.assertTrue(torch.allclose(lhs, rhs, atol=1e-5))
        w0 = head.proj.weight.detach().clone()
        opt = torch.optim.AdamW(head.parameters(), lr=0.1)
        torch.nn.functional.cross_entropy(head(f), torch.zeros(1, 3, 5, dtype=torch.long)).backward()
        self.assertIsNotNone(head.proj.weight.grad)
        opt.step()
        self.assertFalse(torch.equal(w0, head.proj.weight))

    def test_weight_verification_rejects_tampering(self):
        verify_all(self.model, self.mdir)
        st = self.mdir / "model.safetensors"
        data = bytearray(st.read_bytes())
        data[-1] ^= 0xFF
        st.write_bytes(bytes(data))
        with self.assertRaises(WeightVerificationError):
            verify_all(self.model, self.mdir)
        with self.assertRaises(WeightVerificationError):
            e2.FrozenDinov2(self.model, self.mdir)

    def _mapping(self) -> Path:
        p = self.tmp / "map.yaml"
        p.write_text(MAPPING, encoding="utf-8")
        return p


# ---------------------------------------------------------------- alignment & labels

class AlignmentTests(Base):
    def test_resize_rule_and_grid(self):
        self.assertEqual(e2.resize_dims(4000, 3000, 518), (518, 389))   # 388.5 rounds half up
        self.assertEqual(e2.resize_dims(3000, 4000, 518), (389, 518))
        self.assertEqual(e2.resize_dims(1080, 1920, 518), (291, 518))   # 291.375
        self.assertEqual((e2.padded(389, 14), e2.padded(518, 14)), (392, 518))
        im = Image.new("RGB", (4000, 3000))
        x, g = e2.preprocess(im, e2.PreprocessConfig())
        self.assertEqual(g, {"original_wh": [4000, 3000], "content_wh": [518, 389], "padded_wh": [518, 392], "grid_hw": [28, 37]})
        self.assertEqual(tuple(x.shape), (3, 392, 518))
        self.assertTrue(torch.all(x[:, 389:, :] == 0))  # padding after normalisation

    def space(self) -> LabelSpace:
        p = self.tmp / "map.yaml"
        p.write_text(MAPPING, encoding="utf-8")
        return e2.load_label_space(p)

    def test_patch_targets_hand_calculated(self):
        # original 28x28 == content 28x28, grid 2x2, patch 14. Scored order: container(1), concrete(2), timber(3)
        s = self.space()
        m = np.zeros((28, 28), dtype=np.uint8)
        m[:14, :14] = 2                       # TL: concrete -> idx 1
        m[:14, 14:] = 3                       # TR: timber -> idx 2
        m[14:, :14] = 0                       # BL: unlabelled -> ignore
        m[14:, 14:] = 3
        m[14:20, 14:] = 2                     # BR: timber 112 px vs concrete 84 -> timber
        t = e2.patch_targets(m, s, (28, 28), (2, 2), 14)
        np.testing.assert_array_equal(t, [[1, 2], [255, 2]])

    def test_ignored_and_unmapped_labels_in_targets(self):
        s = self.space()
        m = np.full((14, 28), 9, dtype=np.uint8)  # CP (unresolved) everywhere
        m[:, 14:] = 7                             # unmapped value
        m[:5, :14] = 2                            # 70/196 concrete pixels (< 50%) -> ignore
        m[:, 14:21] = 3                           # 98/196 timber (= 50%) -> timber
        t = e2.patch_targets(m, s, (14, 28), (1, 2), 14)
        np.testing.assert_array_equal(t, [[255, 2]])
        self.assertEqual(s.get(9).role, "ignore")
        self.assertIsNone(s.get(11))              # GL has source_id null -> not in the label space

    def test_padding_patches_are_ignored(self):
        s = self.space()
        m = np.full((20, 30), 2, dtype=np.uint8)
        t = e2.patch_targets(m, s, (20, 30), (2, 3), 14)   # content 20x30 in a 28x42 padded grid
        self.assertEqual(t.shape, (2, 3))
        self.assertTrue((t != 255).all())                    # every patch has content here
        t2 = e2.patch_targets(np.full((10, 10), 2, np.uint8), s, (10, 10), (2, 2), 14)
        np.testing.assert_array_equal(t2, [[1, 255], [255, 255]])  # only the top-left patch has pixels

    def test_oracle_logits_reconstruct_label(self):
        # blocky label at original resolution -> patch targets -> one-hot logits -> mask at original res
        # 400x300 at long side 112 -> content 112x84 -> grid 6x8, each patch = 50x50 original pixels.
        # Label boundaries lie on patch edges (multiples of 50) so targets are unambiguous; an offset,
        # flipped or transposed mapping would misplace whole 50-px bands and fail the interior check.
        s = self.space()
        H, W = 300, 400
        lab = np.full((H, W), 3, dtype=np.uint8)
        lab[:150, :200] = 2
        lab[200:, 300:] = 1
        nw, nh = e2.resize_dims(W, H, 112)
        self.assertEqual((nw, nh), (112, 84))
        grid = (e2.padded(nh, 14) // 14, e2.padded(nw, 14) // 14)
        t = e2.patch_targets(lab, s, (nh, nw), grid, 14)
        k = len(s.scored)
        logits = torch.full((k, *grid), -10.0)
        for r in range(grid[0]):
            for c in range(grid[1]):
                if t[r, c] != 255:
                    logits[t[r, c], r, c] = 10.0
        geom = {"content_wh": [nw, nh], "original_wh": [W, H]}
        self.assertTrue((t != 255).all())
        pred = e2.logits_to_mask(logits, geom, 14, np.array([c.id for c in s.scored]))
        self.assertEqual(pred.shape, (H, W))
        band = np.zeros((H, W), bool)          # exclude 10 px either side of every label boundary
        band[140:160, :210] = band[:160, 190:210] = band[190:210, 290:] = band[190:, 290:310] = True
        np.testing.assert_array_equal(pred[~band], lab[~band])
        self.assertGreater((pred == lab).mean(), 0.97)
        # negative control: a transposed / shifted target grid must fail the same interior check
        shifted = np.roll(logits.numpy(), 1, axis=2)
        bad = e2.logits_to_mask(torch.from_numpy(shifted), geom, 14, np.array([c.id for c in s.scored]))
        self.assertLess((bad[~band] == lab[~band]).mean(), 0.95)

    def test_real_mapping_uses_source_ids(self):
        s = e2.load_label_space(REPO / "datasets" / "mappings" / "cdw-seg-v1.yaml")
        self.assertEqual(len(s.materials), 8)
        self.assertEqual(s.get(1).role, "non_material_scored")
        self.assertEqual(s.get(9).reason, "unresolved mapping")
        self.assertEqual(s.get(0).role, "ignore")


# ---------------------------------------------------------------- selection

class SelectionTests(Base):
    def test_selection_excludes_thin_classes_and_ties_earliest(self):
        def res(a, b):
            return {"per_class": {"concrete": {"role": "material", "status": "present", "iou": a},
                                  "soil_fines": {"role": "material", "status": "present", "iou": b},
                                  "ignore_container": {"role": "non_material_scored", "status": "present", "iou": 0.0},
                                  "steel": {"role": "material", "status": "absent_not_predicted", "iou": None}}}
        sel = e2.SelectionConfig(exclude_classes=("soil_fines",))
        self.assertEqual(e2.selection_score(res(0.4, 0.9), sel), 0.4)
        hist = [{"epoch": 5, "score": 0.4}, {"epoch": 10, "score": 0.6}, {"epoch": 15, "score": 0.6}, {"epoch": 20, "score": None}]
        self.assertEqual(e2.select_checkpoint(hist, sel)["epoch"], 10)
        with self.assertRaises(ValueError):
            e2.select_checkpoint([{"epoch": 1, "score": None}], sel)


# ---------------------------------------------------------------- guard & access log

class GuardTests(Base):
    def make(self, log: AccessLog) -> GuardedSplit:
        split = [{"source_image_id": "a", "split": "train"}, {"source_image_id": "b", "split": "val"},
                 {"source_image_id": "t1", "split": "test"}, {"source_image_id": "x", "split": "excluded_buffer"}]
        manifest = [{"source_image_id": s, "relative_path": f"{s}.png"} for s in ("a", "b", "t1", "x")]
        return GuardedSplit(split, manifest, log, run_id="r1")

    def test_test_partition_and_ids_rejected_and_logged(self):
        log = AccessLog(self.tmp / "runs" / "test_access.jsonl")
        g = self.make(log)
        self.assertEqual(g.ids("train"), ["a"])
        with self.assertRaises(TestSplitAccessError):
            g.ids("test")
        with self.assertRaises(TestSplitAccessError):
            g.record("t1")
        with self.assertRaises(TestSplitAccessError):
            g.record("x")              # excluded_buffer is blocked too
        self.assertNotIn("t1", g._records)  # test rows never stored
        ev = log.read()
        self.assertEqual([(e["request"], e["requested"], e["partition"]) for e in ev],
                         [("partition", "test", "test"), ("image", "t1", "test"), ("image", "x", "excluded_buffer")])
        self.assertEqual(g.rejections, 3)
        self.assertFalse(g.test_split_accessed)
        self.assertEqual(g.counts(), {"train": 1, "val": 1, "blocked_total": 2})

    def test_access_log_is_append_only(self):
        path = self.tmp / "log.jsonl"
        path.write_text('{"event": "pre-existing"}\n', encoding="utf-8")
        before = path.read_bytes()
        log = AccessLog(path)
        g = self.make(log)
        for _ in range(2):
            with self.assertRaises(TestSplitAccessError):
                g.ids("test")
        after = path.read_bytes()
        self.assertTrue(after.startswith(before))
        self.assertEqual(len(log.read()), 3)
        authorise_test_access(log, run_id="future", operator="op", reason="final eval", frozen_candidate="c1")
        self.assertTrue(path.read_bytes().startswith(after))
        self.assertEqual(log.read()[-1]["event"], "authorised")
        with self.assertRaises(ValueError):
            authorise_test_access(log, run_id="f", operator="", reason="", frozen_candidate="")

    def test_data_root_rules(self):
        old = os.environ.get("CORE_DATA_ROOT")
        try:
            os.environ.pop("CORE_DATA_ROOT", None)
            with self.assertRaises(DataRootError):
                core_data_root()
            os.environ["CORE_DATA_ROOT"] = str(REPO / "ml")
            with self.assertRaises(DataRootError):
                core_data_root()
        finally:
            if old is not None:
                os.environ["CORE_DATA_ROOT"] = old
            else:
                os.environ.pop("CORE_DATA_ROOT", None)


# ---------------------------------------------------------------- end-to-end (synthetic)

class PipelineTests(Base):
    def test_end_to_end_record_baselines_and_isolation(self):
        env = SynEnv(self.tmp)
        rec = env.run()
        missing = [k for k in records.REQUIRED_KEYS if k not in rec]
        self.assertEqual(missing, [])
        self.assertIs(rec["test_split_accessed"], False)
        self.assertEqual(rec["split"]["counts"], {"train": 4, "val": 2, "blocked_total": 2})
        self.assertEqual(rec["test_access_log"]["rejections_this_run"], 0)
        # baselines fitted on train only
        self.assertEqual(rec["metrics"]["baseline_majority_val"]["chosen"]["fit_partition"], "train")
        self.assertEqual(rec["metrics"]["baseline_majority_val"]["chosen"]["train_images"], 4)
        self.assertEqual(rec["metrics"]["baseline_composition_val"]["fit"]["train_images_used"], 4)
        # cache was populated; artefacts exist outside the repo; record file written
        self.assertEqual(rec["feature_cache"]["misses"], 6)
        for name in ("head_selected", "head_last", "val_result_selected"):
            p = Path(rec["artifacts"][name]["path"])
            self.assertTrue(p.exists())
            self.assertNotIn(str(REPO), str(p))
        self.assertTrue(Path(rec["record_path"]).exists())
        self.assertIn(rec["selection"]["selected_epoch"], [2, 4])
        self.assertEqual(len(rec["training"]["train_log"]), 4)
        self.assertTrue(rec["code_hashes"])
        self.assertIn("dirty_tree_sha256", rec["git"])

    def test_deterministic_repeated_runs_and_cache_hits(self):
        env = SynEnv(self.tmp)
        a = env.run()
        b = env.run()
        self.assertNotEqual(a["run_id"], b["run_id"])
        self.assertEqual(a["artifacts"]["head_selected"]["sha256"], b["artifacts"]["head_selected"]["sha256"])
        self.assertEqual(json.dumps(a["metrics"], sort_keys=True), json.dumps(b["metrics"], sort_keys=True))
        self.assertEqual(b["feature_cache"]["hits"], 6)
        self.assertEqual(b["feature_cache"]["misses"], 0)

    def test_deterministic_with_six_threads(self):
        env = SynEnv(self.tmp)
        env.cfg = replace(env.cfg, train=replace(env.cfg.train, num_threads=6))
        a = env.run()
        b = env.run()
        self.assertEqual(a["artifacts"]["head_selected"]["sha256"], b["artifacts"]["head_selected"]["sha256"])
        self.assertEqual(json.dumps(a["metrics"], sort_keys=True), json.dumps(b["metrics"], sort_keys=True))
        self.assertEqual(a["environment"]["torch_num_threads"], 6)

    def test_test_manifest_rows_are_never_parsed(self):
        # SynEnv writes test rows as invalid JSON; a successful run proves they were skipped unparsed
        env = SynEnv(self.tmp)
        raw = (env.mdir / "manifest.jsonl").read_text("utf-8")
        self.assertIn("NOT-JSON", raw)
        rec = env.run()
        self.assertEqual(rec["status"], "completed")
        self.assertEqual(rec["split"]["counts"]["blocked_total"], 2)

    def test_failed_run_still_writes_record(self):
        env = SynEnv(self.tmp)
        bad = env.files_root / "mask" / "val_1.png"
        Image.new("P", (13, 7)).save(bad)  # wrong size -> load_mask raises mid-run
        with self.assertRaises(ValueError):
            env.run()
        runs = list((env.data_root / "runs" / "e2").glob("e2-*/run.json"))
        self.assertEqual(len(runs), 1)
        rec = json.loads(runs[0].read_text("utf-8"))
        self.assertEqual(rec["status"], "failed")
        self.assertIs(rec["test_split_accessed"], False)
        self.assertIn("mask size", rec["error"])
        self.assertIn("features_extracted", rec["stages_completed"])
        self.assertNotIn("head_trained_and_selected", rec["stages_completed"])
        self.assertEqual([k for k in records.REQUIRED_KEYS if k not in rec], [])

    def test_cache_invalidated_when_preprocessing_changes(self):
        env = SynEnv(self.tmp)
        env.run()
        env.cfg = replace(env.cfg, preprocess=replace(env.cfg.preprocess, long_side=42))
        rec = env.run()
        self.assertEqual(rec["feature_cache"]["hits"], 0)
        self.assertEqual(rec["feature_cache"]["misses"], 6)

    def test_run_directories_and_records_never_overwrite(self):
        d = records.make_run_dir(self.tmp / "runs", "e2-x")
        with self.assertRaises(FileExistsError):
            records.make_run_dir(self.tmp / "runs", "e2-x")
        rec = {k: None for k in records.REQUIRED_KEYS}
        rec["test_split_accessed"] = True
        with self.assertRaises(ValueError):
            records.write_record(d, rec)
        rec["test_split_accessed"] = False
        records.write_record(d, rec)
        with self.assertRaises(FileExistsError):
            records.write_record(d, rec)
        del rec["model"]
        with self.assertRaises(ValueError):
            records.write_record(self.tmp, rec)


# ---------------------------------------------------------------- real pinned checkpoint (synthetic input)

class RealCheckpoint(Base):
    def test_pinned_checkpoint_smoke(self):
        if not os.environ.get("CORE_DATA_ROOT"):
            self.skipTest("CORE_DATA_ROOT not set")
        if not (model_dir(DINOV2_SMALL) / "model.safetensors").exists():
            self.skipTest("pinned DINOv2-S weights not downloaded")
        out = e2.smoke()
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["checkpoint_sha256"], DINOV2_SMALL.checkpoint.sha256)
        self.assertEqual(out["feature_shape"], [384, 28, 37])
        self.assertEqual(out["layout_probe"]["max_change_at"], [5, 20])


if __name__ == "__main__":
    unittest.main()
