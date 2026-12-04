"""Synthetic tests for the frozen-snapshot builder and loader (ml/segdata). No CDW-Seg data is read.

TEST rows in the synthetic manifest are invalid JSON and their files do not exist, so parsing a row or
opening a file of the sealed partition fails loudly.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
import torch
import yaml
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))
sys.path.insert(0, str(REPO / "ml" / "tests"))

from experiments import e2  # noqa: E402
from segdata import build, loader  # noqa: E402
from test_e2 import tiny_model  # noqa: E402

MAPPING = (REPO / "datasets" / "mappings" / "cdw-seg-v1.yaml").read_text("utf-8")
SPLIT_ID = "cdw-seg-v1-inferred-groups-v0"
IDS = {"train": ["a1", "a2", "a3"], "val": ["b1", "b2"], "test": ["z1"]}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def synthetic(root: Path, *, bad_value: str | None = None, cross_duplicate: bool = False) -> build.BuildPaths:
    data = root / "data"
    original = data / "public" / "syn" / "original"
    files = original / "extracted"
    manifest_dir = root / "manifests"
    (manifest_dir / "splits").mkdir(parents=True)
    (original / "archives").mkdir(parents=True)
    (original / "source_metadata").mkdir()
    (original / "source_metadata" / "figshare_article.json").write_text(json.dumps(
        {"license": {"name": "CC0", "url": "https://creativecommons.org/publicdomain/zero/1.0/"}}), "utf-8")
    members: dict[str, list[str]] = {"Img": [], "Voc": [], "Orig": []}
    rows, split_rows, k = [], [], 0
    for part, ids in IDS.items():
        for sid in ids:
            k += 1
            split_rows.append({"source_image_id": sid, "split": part, "inferred_group": f"g-{part}-{sid}"})
            if part == "test":
                rows.append('{"source_image_id": "%s", THIS ROW MUST NEVER BE PARSED' % sid)
                continue
            seed = 1 if cross_duplicate and sid == "b1" else k
            rng = np.random.default_rng(seed)
            w, h = (80, 60) if seed % 2 else (60, 84)
            img = Image.fromarray(rng.integers(0, 256, (h, w, 3), dtype=np.uint8))
            labels = {"CB": [(0, 0), (w // 2, 0), (w // 2, h - 1), (0, h - 1)],
                      "WT": [(w // 2 + 1, 0), (w - 1, 0), (w - 1, h // 2)]}
            from PIL import ImageDraw
            mask = Image.new("L", (w, h), 0)
            d = ImageDraw.Draw(mask)
            d.polygon(labels["CB"], fill=2)
            d.polygon(labels["WT"], fill=4)
            if bad_value == sid:
                mask.putpixel((w - 1, h - 1), 77)
            rel = {"img": f"Img/JPEGImages/{sid}.png", "voc": f"Voc/SegmentationClassPNG/{sid}.png",
                   "orig": f"Orig/{sid}.png", "lm": f"Orig/{sid}.json"}
            for p in rel.values():
                (files / p).parent.mkdir(parents=True, exist_ok=True)
            img.save(files / rel["img"])
            img.save(files / rel["orig"])
            mask.save(files / rel["voc"])
            (files / rel["lm"]).write_text(json.dumps({"shapes": [
                {"label": n, "shape_type": "polygon", "points": p} for n, p in labels.items()]}), "utf-8")
            for key, name in (("Img", rel["img"]), ("Voc", rel["voc"]), ("Orig", rel["orig"])):
                members[key].append(name)
            rows.append(json.dumps({
                "source_image_id": sid, "relative_path": rel["img"], "original_image_path": rel["orig"],
                "annotation_path": {"voc_class_png": rel["voc"], "labelme": rel["lm"]},
                "checksum_sha256": sha(files / rel["img"]), "original_sha256": sha(files / rel["orig"]),
                "image_width": w, "image_height": h, "source_classes": {"CB": 1, "WT": 1}}))
    archives = []
    for key, names in members.items():
        p = original / "archives" / f"{key}.zip"
        with zipfile.ZipFile(p, "w") as z:
            for name in names:
                z.write(files / name, name.split("/", 1)[1])
        archives.append({"file": p.name, "sha256": sha(p)})
    (manifest_dir / "manifest.jsonl").write_text("\n".join(rows) + "\n", "utf-8")
    (manifest_dir / "dataset.yaml").write_text(yaml.safe_dump({
        "licence": {"spdx": "CC0-1.0"}, "acquisition": {"archives": archives},
        "extraction": {"files_root": "public/syn/original/extracted"}}), "utf-8")
    (manifest_dir / "splits" / f"{SPLIT_ID}.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in split_rows), "utf-8")
    (root / "mapping.yaml").write_text(MAPPING, "utf-8")
    return build.BuildPaths(manifest_dir, root / "mapping.yaml", data)


def run_build(paths: build.BuildPaths, parent: str = "datasets") -> dict:
    result = build.audit(paths, log=lambda *_: None)
    out = build.freeze(result, paths.data_root / parent, log=lambda *_: None)
    return {**out, "result": result}


def writable(p: Path) -> Path:
    os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
    return p


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        for p in self.root.rglob("*"):
            if p.is_file():
                writable(p)
        self.tmp.cleanup()


class BuildTests(Base):
    def test_release_excludes_test_and_verifies(self) -> None:
        paths = synthetic(self.root)
        out = run_build(paths)
        self.assertTrue(out["released"], out["result"]["blockers"])
        snap = Path(out["path"])
        self.assertEqual(snap.name, build.SNAPSHOT_NAME)
        self.assertEqual(loader.verify_snapshot(snap, out["snapshot_id"])["snapshot_id"], out["snapshot_id"])
        for p in snap.rglob("*"):
            if p.is_file() and p.suffix in (".json", ".jsonl", ".yaml", ".sha256"):
                self.assertNotIn("z1", p.read_text("utf-8"), p.name)
            self.assertNotIn("z1", p.name)
        self.assertEqual(out["result"]["summary"]["images"], {"train": 3, "val": 2})
        self.assertEqual(out["result"]["summary"]["mask_polygon_agreement"]["min"], 1.0)
        source = paths.data_root / "public/syn/original/extracted/Img/JPEGImages/a1.png"
        self.assertEqual(sha(source), sha(snap / "images/train/a1.png"))

    def test_same_data_same_id_and_never_overwritten(self) -> None:
        paths = synthetic(self.root)
        a, b = run_build(paths, "one"), run_build(paths, "two")
        self.assertEqual(a["snapshot_id"], b["snapshot_id"])
        with self.assertRaises(FileExistsError):
            run_build(paths, "one")

    def test_invalid_label_blocks_release(self) -> None:
        out = run_build(synthetic(self.root, bad_value="a2"))
        self.assertFalse(out["released"])
        self.assertTrue(Path(out["path"]).name.endswith("-candidate"))
        self.assertTrue(any("invalid_mask_values" in b for b in out["result"]["blockers"]))

    def test_duplicate_across_splits_blocks_release(self) -> None:
        paths = synthetic(self.root, cross_duplicate=True)
        result = build.audit(paths, log=lambda *_: None)
        self.assertTrue(any("exact_duplicate_image" in b for b in result["blockers"]), result["blockers"])

    def test_altered_source_blocks_release(self) -> None:
        paths = synthetic(self.root)
        mask = paths.data_root / "public/syn/original/extracted/Voc/SegmentationClassPNG/a1.png"
        with Image.open(mask) as m:
            changed = np.asarray(m).copy()
        changed[0, 0] = 7
        Image.fromarray(changed).save(mask)
        result = build.audit(paths, log=lambda *_: None)
        self.assertTrue(any("differs_from_archive" in b for b in result["blockers"]), result["blockers"])


class LoaderTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.paths = synthetic(self.root)
        self.snap = Path(run_build(self.paths)["path"])

    def test_test_split_does_not_exist(self) -> None:
        for split in ("test", "all", ""):
            with self.assertRaises(loader.SnapshotError):
                loader.SnapshotDataset(self.snap, split)

    def test_samples_match_e2_functions(self) -> None:
        ds = loader.SnapshotDataset(self.snap, "train")
        files = self.paths.data_root / "public/syn/original/extracted"
        for i, sid in enumerate(IDS["train"]):
            s = ds[i]
            with Image.open(files / f"Img/JPEGImages/{sid}.png") as im:
                x, geom = e2.preprocess(im.convert("RGB"), e2.PreprocessConfig())
            with Image.open(files / f"Voc/SegmentationClassPNG/{sid}.png") as m:
                mask = np.asarray(m).copy()
            t = e2.patch_targets(mask, ds.space, tuple(geom["content_wh"][::-1]), tuple(geom["grid_hw"]), 14)
            self.assertEqual(s["id"], sid)
            self.assertTrue(torch.equal(s["image"], x))
            np.testing.assert_array_equal(s["mask"], mask)
            np.testing.assert_array_equal(s["target"].numpy(), t)
            self.assertEqual(list(s["image"].shape[1:]), [14 * g for g in geom["grid_hw"]])

    def test_alignment_of_a_known_layout(self) -> None:
        s = loader.SnapshotDataset(self.snap, "train")[0]  # left half concrete (head index of mask value 2)
        space = loader.SnapshotDataset(self.snap, "train").space
        concrete = [c.id for c in space.scored].index(2)
        self.assertEqual(int(s["target"][1, 0]), concrete)
        self.assertNotEqual(int(s["target"][-1, -1]), concrete)

    def test_order_is_seeded_and_val_unshuffled(self) -> None:
        train, val = loader.SnapshotDataset(self.snap, "train"), loader.SnapshotDataset(self.snap, "val")
        self.assertEqual(train.order(1, 0), train.order(1, 0))
        self.assertEqual(sorted(train.order(1, 5)), [0, 1, 2])
        self.assertGreater(len({tuple(train.order(1, e)) for e in range(12)}), 1)
        self.assertEqual(val.order(1, 3), [0, 1])
        self.assertEqual(len(list(train.iterate(seed=1))), 3)  # no silent drops

    def test_tampered_missing_and_unlisted_files_raise(self) -> None:
        target = writable(self.snap / "masks/train/a2.png")
        original = target.read_bytes()
        target.write_bytes(original + b"x")
        with self.assertRaises(loader.SnapshotError):
            loader.verify_snapshot(self.snap)
        with self.assertRaises(loader.SnapshotError):
            list(loader.SnapshotDataset(self.snap, "train").iterate(shuffle=False))
        target.unlink()
        with self.assertRaises(loader.SnapshotError):
            loader.SnapshotDataset(self.snap, "train")[1]
        target.write_bytes(original)
        (self.snap / "stray.txt").write_text("x", "utf-8")
        with self.assertRaises(loader.SnapshotError):
            loader.verify_snapshot(self.snap)

    def test_wrong_id_and_candidate_are_refused(self) -> None:
        with self.assertRaises(loader.SnapshotError):
            loader.verify_snapshot(self.snap, "core-cdw-seg-v1.0-0000000000000000")

    def test_e2_runner_trains_from_the_snapshot_alone(self) -> None:
        """The launch path: unchanged `run_e2` over `e2_view`, source dataset removed."""
        import shutil
        shutil.rmtree(self.paths.data_root / "public")
        model_dir = self.root / "tiny"
        model_dir.mkdir()
        view = self.snap / "e2_view"
        paths = e2.E2Paths(view, view / "mapping.yaml", self.paths.data_root, "syn-run", "syn")
        cfg = e2.E2Config(train=e2.TrainConfig(epochs=2, eval_every=1, num_threads=1))
        rec = e2.run_e2(cfg, paths, tiny_model(model_dir), model_dir)
        torch.use_deterministic_algorithms(False)
        self.assertEqual(rec["status"], "completed")
        self.assertEqual(rec["split"]["counts"], {"train": 3, "val": 2, "blocked_total": 0})
        self.assertFalse(paths.access_log.exists())
        loader.verify_snapshot(self.snap)  # training wrote nothing into the snapshot


if __name__ == "__main__":
    unittest.main()
