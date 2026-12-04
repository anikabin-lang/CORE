"""Tests for evaluate.py using small synthetic fixtures built in a temporary directory.

Run from the repository root:
    python -m unittest discover -s datasets/tools/tests -v
No real dataset files are read or written; CORE_DATA_ROOT is pointed at a temp folder.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evaluate  # noqa: E402

MAPPING = """dataset_id: fixture
labels:
  - {source_label: brick, core_candidate: masonry_brick, mapping_type: one_to_one}
  - {source_label: wood, core_candidate: timber, mapping_type: one_to_one}
  - {source_label: pipes, core_candidate: null, mapping_type: unresolved}
  - {source_label: BIN, core_candidate: ignore_container, mapping_type: ignore}
"""

VOC_XML = """<annotation><filename>{name}.jpg</filename>
<size><width>{w}</width><height>{h}</height><depth>3</depth></size>
{objects}</annotation>"""
VOC_OBJ = """<object><name>{cls}</name><bndbox><xmin>2</xmin><ymin>2</ymin><xmax>20</xmax><ymax>20</ymax></bndbox>
<polygon><x1>2</x1><y1>2</y1><x2>20</x2><y2>2</y2><x3>20</x3><y3>20</y3></polygon></object>"""


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def make_image(p: Path, w: int = 64, h: int = 48, seed: int = 0) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (w, h), ((seed * 37) % 255, (seed * 91) % 255, (seed * 13) % 255)).save(p, "PNG")


class Fixture:
    """A tiny VOC-style dataset: 6 images, 2 classes, publisher + inferred splits."""

    def __init__(self, tmp: Path, ds_id: str = "fixture-voc", fmt: str = "pascal_voc_xml_with_polygon") -> None:
        self.tmp = tmp
        self.data = tmp / "data"
        self.mdir = tmp / "manifest" / ds_id / "v1"
        self.files = self.data / "public" / ds_id / "v1" / "extracted"
        self.ds_id = ds_id
        self.fmt = fmt
        self.rows: list[dict] = []
        self.split: dict[str, tuple[str, str]] = {}
        (tmp / "mappings").mkdir(parents=True, exist_ok=True)
        (tmp / "mappings" / "fixture.yaml").write_text(MAPPING, encoding="utf-8")

    def add_voc(self, sid: str, classes: list[str], split: str, group: str, seed: int, source_split: str | None) -> None:
        img = self.files / f"{sid}.png"
        make_image(img, seed=seed)
        xml = self.files / f"{sid}.xml"
        xml.write_text(VOC_XML.format(name=sid, w=64, h=48, objects="".join(VOC_OBJ.format(cls=c) for c in classes)),
                       encoding="utf-8")
        counts: dict[str, int] = {}
        for c in classes:
            counts[c] = counts.get(c, 0) + 1
        self.rows.append({
            "dataset_id": self.ds_id, "dataset_version": "v1", "source_image_id": sid, "source_split": source_split,
            "relative_path": f"{sid}.png", "checksum_sha256": sha(img), "image_width": 64, "image_height": 48,
            "image_format": "PNG", "annotation_path": f"{sid}.xml", "source_classes": dict(sorted(counts.items())),
            "instances": len(classes), "group_id": None, "group_id_status": "not_provided_by_source",
            "licence": "CC0-1.0", "provenance": "public", "stage": "post-demolition", "flags": [],
        })
        self.split[sid] = (split, group)

    def write(self, extra_split_rows: list[dict] | None = None) -> None:
        self.mdir.mkdir(parents=True, exist_ok=True)
        rel_map = os.path.relpath(self.tmp / "mappings" / "fixture.yaml", self.mdir).replace("\\", "/")
        (self.mdir / "dataset.yaml").write_text(
            f"id: {self.ds_id}\nversion: v1\nlicence: {{spdx: CC0-1.0, commercial_use: allowed}}\n"
            f"extraction: {{files_root: public/{self.ds_id}/v1/extracted}}\n"
            f"domain: {{geography: test fixture}}\n"
            f"annotation: {{formats: [{self.fmt}], class_map: {rel_map}}}\n", encoding="utf-8")
        with (self.mdir / "manifest.jsonl").open("w", encoding="utf-8") as f:
            for r in self.rows:
                f.write(json.dumps(r, sort_keys=True) + "\n")
        (self.mdir / "splits").mkdir(exist_ok=True)
        with (self.mdir / "splits" / "fixture-inferred-v0.jsonl").open("w", encoding="utf-8") as f:
            for sid, (s, g) in self.split.items():
                f.write(json.dumps({"source_image_id": sid, "split": s, "inferred_group": g}) + "\n")
            for r in extra_split_rows or []:
                f.write(json.dumps(r) + "\n")

    def run(self, *extra: str) -> dict:
        out = self.tmp / "out"
        old = os.environ.get("CORE_DATA_ROOT")
        os.environ["CORE_DATA_ROOT"] = str(self.data)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                evaluate.main([self.ds_id, "--manifest-dir", str(self.mdir), "--out-dir", str(out),
                               "--min-instances", "1", "--min-images", "1", *extra])
        finally:
            if old is None:
                os.environ.pop("CORE_DATA_ROOT", None)
            else:
                os.environ["CORE_DATA_ROOT"] = old
        return json.loads((out / "evaluation.json").read_text("utf-8"))


def codes(report: dict, category: str | None = None) -> set[str]:
    return {f["code"] for f in report["findings"] if category is None or f["category"] == category}


def standard(fx: Fixture) -> None:
    layout = [("a1", ["brick", "wood"], "train", "g1", "training"), ("a2", ["brick"], "train", "g1", "training"),
              ("b1", ["wood", "pipes"], "val", "g2", "validation"), ("b2", ["brick", "wood"], "val", "g2", "validation"),
              ("c1", ["brick", "wood"], "test", "g3", "testing"), ("c2", ["wood"], "test", "g3", "testing")]
    for i, (sid, cls, sp, g, src) in enumerate(layout):
        fx.add_voc(sid, cls, sp, g, seed=i + 1, source_split=src)


class EvaluateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="core-eval-test-"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fx(self) -> Fixture:
        fx = Fixture(self.tmp)
        standard(fx)
        return fx

    def test_clean_fixture_has_no_errors(self) -> None:
        fx = self.fx(); fx.write()
        r = fx.run()
        self.assertEqual(r["errors"], 0, [f for f in r["findings"] if f["severity"] == "error"])
        self.assertEqual(r["counts"]["records"], 6)
        self.assertIn("publisher", r["splits"])
        self.assertEqual(r["splits"]["publisher"]["kind"], "publisher")
        self.assertEqual(r["splits"]["fixture-inferred-v0"]["kind"], "core_inferred_groups")
        self.assertFalse(r["site_independence"]["possible"])
        self.assertIn("class_map_unresolved_labels", codes(r, "unresolved"))
        self.assertIn("core_inferred_split_groups", codes(r, "inferred"))

    def test_missing_image(self) -> None:
        fx = self.fx(); fx.write()
        (fx.files / "b1.png").unlink()
        r = fx.run()
        self.assertIn("image_missing", codes(r, "warning"))
        self.assertGreater(r["errors"], 0)

    def test_malformed_annotation(self) -> None:
        fx = self.fx(); fx.write()
        (fx.files / "c2.xml").write_text("<annotation><object><name>wood", encoding="utf-8")
        r = fx.run()
        self.assertIn("annotation_malformed", codes(r, "warning"))

    def test_annotation_size_and_class_mismatch(self) -> None:
        fx = self.fx(); fx.write()
        (fx.files / "a2.xml").write_text(VOC_XML.format(name="a2", w=100, h=48, objects=VOC_OBJ.format(cls="wood")),
                                         encoding="utf-8")
        r = fx.run()
        self.assertIn("annotation_size_mismatch", codes(r))
        self.assertIn("annotation_class_mismatch", codes(r))

    def test_checksum_and_dimension_mismatch(self) -> None:
        fx = self.fx(); fx.write()
        make_image(fx.files / "a1.png", w=70, h=48, seed=99)
        r = fx.run()
        self.assertIn("image_checksum_mismatch", codes(r))
        self.assertIn("image_dimension_mismatch", codes(r))
        r2 = fx.run("--no-hash")
        self.assertNotIn("image_checksum_mismatch", codes(r2))
        self.assertIn("checksums_skipped", codes(r2))

    def test_group_spanning_splits(self) -> None:
        fx = self.fx()
        fx.split["c1"] = ("test", "g1")  # g1 also used in train
        fx.write()
        r = fx.run()
        self.assertIn("split_group_spans_splits", codes(r, "warning"))
        self.assertEqual(r["splits"]["fixture-inferred-v0"]["group_violations"], ["g1"])

    def test_exact_duplicate_across_splits(self) -> None:
        fx = self.fx(); fx.write()
        shutil.copy(fx.files / "a1.png", fx.files / "c1.png")
        rows = [json.loads(l) for l in (fx.mdir / "manifest.jsonl").read_text("utf-8").splitlines()]
        for r in rows:
            if r["source_image_id"] == "c1":
                r["checksum_sha256"] = sha(fx.files / "c1.png")
        (fx.mdir / "manifest.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
        rep = fx.run()
        self.assertIn("exact_duplicate_images", codes(rep, "warning"))
        self.assertIn("split_crossing_exact_sha256", codes(rep, "warning"))
        crossing = [f for f in rep["findings"] if f["code"] == "split_crossing_exact_sha256"]
        self.assertTrue(all(f["basis"] == "verified" and f["severity"] == "error" for f in crossing))

    def test_unassigned_and_unknown_split_entries(self) -> None:
        fx = self.fx()
        del fx.split["b2"]
        fx.write(extra_split_rows=[{"source_image_id": "zz9", "split": "test", "inferred_group": "g9"}])
        r = fx.run()
        self.assertIn("split_unassigned_images", codes(r))
        self.assertIn("split_unknown_images", codes(r))

    def test_insufficient_coverage_threshold(self) -> None:
        fx = self.fx(); fx.write()
        out = self.tmp / "out2"
        os.environ["CORE_DATA_ROOT"] = str(fx.data)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                evaluate.main([fx.ds_id, "--manifest-dir", str(fx.mdir), "--out-dir", str(out), "--min-instances", "3"])
        finally:
            os.environ.pop("CORE_DATA_ROOT", None)
        r = json.loads((out / "evaluation.json").read_text("utf-8"))
        ins = r["splits"]["fixture-inferred-v0"]["insufficient_eval_coverage"]
        self.assertIn({"class": "pipes", "split": "val", "instances": 1, "images": 1}, ins)
        self.assertIn("insufficient_eval_coverage", codes(r, "warning"))

    def test_reports_are_deterministic_and_relative(self) -> None:
        fx = self.fx(); fx.write()
        a = fx.run()
        b = fx.run()
        self.assertEqual(a, b)
        text = json.dumps(a)
        self.assertNotIn(str(self.tmp), text)
        self.assertNotIn(str(self.tmp).replace("\\", "/"), text)

    def test_mixing_datasets_is_refused(self) -> None:
        fx = self.fx()
        fx.rows[0]["dataset_id"] = "other"
        fx.write()
        with self.assertRaises(SystemExit):
            fx.run()

    def test_source_files_are_not_modified(self) -> None:
        fx = self.fx(); fx.write()
        before = {p.name: sha(p) for p in fx.files.iterdir()}
        fx.run()
        self.assertEqual(before, {p.name: sha(p) for p in fx.files.iterdir()})


class CocoAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="core-eval-coco-"))
        self.fx = Fixture(self.tmp, ds_id="fixture-coco", fmt="coco_json")
        f = self.fx.files
        coco = {"categories": [{"id": 0, "name": "_background_"}, {"id": 1, "name": "BIN"}, {"id": 2, "name": "wood"}],
                "images": [], "annotations": []}
        for i, sid in enumerate(["x1", "x2", "x3"]):
            img = f / "JPEGImages" / f"{sid}.png"
            make_image(img, seed=i + 5)
            coco["images"].append({"id": i, "file_name": f"JPEGImages\\{sid}.png", "width": 64, "height": 48})
            coco["annotations"].append({"id": i, "image_id": i, "category_id": 2, "bbox": [1, 1, 10, 10], "area": 100,
                                        "segmentation": [[1, 1, 11, 1, 11, 11]]})
            for k in ("cls", "obj"):
                make_image(f / k / f"{sid}.png", seed=0)
            (f / "lm").mkdir(exist_ok=True)
            shapes = [{"label": "wood", "points": [[1, 1], [11, 1], [11, 11]]}]
            if sid == "x2":
                shapes.append({"label": "GL", "points": [[1, 1], [5, 1], [5, 5]]})
            (f / "lm" / f"{sid}.json").write_text(json.dumps({"imageWidth": 64, "imageHeight": 48, "shapes": shapes}),
                                                  encoding="utf-8")
            self.fx.rows.append({
                "dataset_id": "fixture-coco", "dataset_version": "v1", "source_image_id": sid, "source_split": None,
                "relative_path": f"JPEGImages/{sid}.png", "checksum_sha256": sha(img), "image_width": 64,
                "image_height": 48, "image_format": "PNG",
                "annotation_path": {"coco": "annotations.json", "coco_image_id": i, "voc_class_png": f"cls/{sid}.png",
                                    "voc_object_png": f"obj/{sid}.png", "labelme": f"lm/{sid}.json"},
                "source_classes": {"wood": 1}, "instances": 1, "group_id": None, "licence": "CC0-1.0",
                "provenance": "public", "stage": "post-demolition", "flags": []})
            self.fx.split[sid] = (["train", "val", "test"][i], f"g{i}")
        (f / "annotations.json").write_text(json.dumps(coco), encoding="utf-8")
        self.fx.write()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_clean_coco_and_labelme_only_label(self) -> None:
        r = self.fx.run()
        self.assertEqual(r["errors"], 0, [f for f in r["findings"] if f["severity"] == "error"])
        self.assertNotIn("publisher", r["splits"])
        self.assertIn("publisher_split_absent", codes(r, "verified"))
        self.assertIn("labelme_labels_absent_from_published_ground_truth", codes(r, "warning"))
        self.assertIn("labelme_only_label_meaning", codes(r, "unresolved"))

    def test_malformed_coco(self) -> None:
        (self.fx.files / "annotations.json").write_text("{not json", encoding="utf-8")
        r = self.fx.run()
        self.assertIn("annotation_malformed", codes(r, "warning"))

    def test_missing_mask_and_bad_polygon(self) -> None:
        (self.fx.files / "obj" / "x3.png").unlink()
        coco = json.loads((self.fx.files / "annotations.json").read_text("utf-8"))
        coco["annotations"][0]["segmentation"] = [[1, 1, 2]]
        (self.fx.files / "annotations.json").write_text(json.dumps(coco), encoding="utf-8")
        r = self.fx.run()
        self.assertIn("mask_missing", codes(r))
        self.assertIn("annotation_polygon_invalid", codes(r))


if __name__ == "__main__":
    unittest.main()
