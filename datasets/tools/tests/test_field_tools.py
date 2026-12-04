"""Synthetic tests for the field-pilot tools (datasets/tools/field/). No real field data exists or is read.

Run from the repository root:
    python -m unittest discover -s datasets/tools/tests -v
Every fixture is generated in a temporary directory; CORE_DATA_ROOT points there during the tests.
"""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

FIELD = Path(__file__).resolve().parents[1] / "field"
sys.path.insert(0, str(FIELD))
import build_manifest as bm  # noqa: E402
import fieldlib as fl  # noqa: E402
import freeze as fz  # noqa: E402
import make_split as ms  # noqa: E402
import score as fs  # noqa: E402
import validate as fv  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "ai"))
import run_field_inference as rfi  # noqa: E402

MAPPING = Path(__file__).resolve().parents[2] / "manifests" / "field" / "pilot-v0.1" / "evaluation_mapping.yaml"
W, H = 240, 180


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


class FieldFixture(unittest.TestCase):
    """A temporary field root with synthetic images and a capture log (3 sites, 2 loads each, 2 shots per load)."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="core-field-test-"))
        self._env = os.environ.get("CORE_DATA_ROOT")
        os.environ["CORE_DATA_ROOT"] = str(self.tmp)
        self.root = self.tmp / "field" / "core-pilot" / "v0.1"
        self.images = self.root / "original" / "images"
        self.images.mkdir(parents=True)
        self.log = []
        rng = np.random.default_rng(7)
        n = 0
        for s in ("P01", "P02", "P03"):
            for ld in (1, 2):
                for k in range(2):
                    n += 1
                    arr = (rng.random((H // 6, W // 6, 3)) * 255).astype("uint8")   # blocky, distinct images
                    img = Image.fromarray(arr).resize((W, H), Image.Resampling.NEAREST)
                    rel = f"site-{s}/img{n:02d}.png"
                    (self.images / rel).parent.mkdir(parents=True, exist_ok=True)
                    img.save(self.images / rel)
                    self.log.append(self.log_row(rel, s, f"{s}-{ld}", k))

    def tearDown(self) -> None:
        if self._env is None:
            os.environ.pop("CORE_DATA_ROOT", None)
        else:
            os.environ["CORE_DATA_ROOT"] = self._env
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def log_row(rel: str, site: str, load: str, seq: int) -> dict:
        return {"relative_path": rel, "stage": "post-demolition", "site_id": f"site-{site}",
                "site_kind": "recovery_facility", "project_id": "", "project_id_status": "unavailable",
                "load_id": f"load-{load}", "pile_id": "", "pile_id_status": "not_applicable",
                "capture_session_id": f"sess-{load}", "sequence_index": str(seq),
                "captured_at": "2027-01-10T10:15:00+05:30", "captured_at_source": "capture_log",
                "viewpoint": "tipping_floor_pile", "lighting": "overcast", "weather": "haze_smog",
                "surface_condition": "dusty", "permission_record_id": f"perm-{site}", "permission_status": "granted",
                "privacy_review_status": "reviewed_none_visible"}

    def build(self, log=None) -> list[dict]:
        rows, errors = bm.build_rows(log or self.log, self.images)
        self.assertEqual(errors, [])
        return rows

    def write_manifest(self, rows) -> Path:
        p = self.root / "manifests" / f"m{len(list((self.root / 'manifests').glob('*'))) if (self.root / 'manifests').exists() else 0}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(bm.render(rows), encoding="utf-8")
        return p

    @staticmethod
    def ann(row: dict, regions: list[dict], *, pass_="primary", annotator="ann-A1", status="reviewed",
            revision=1, **over) -> dict:
        a = {"format": "field-annotation-0.1", "annotation_id": f"a-{row['image_id']}-{pass_}", "revision": revision,
             "image_id": row["image_id"], "image_sha256": row["checksum_sha256"], "coordinate_frame": "exif_oriented",
             "image_width": row["oriented_width"], "image_height": row["oriented_height"],
             "annotator_id": annotator, "reviewer_id": "rev-R1" if status != "draft" else None,
             "review_status": status, "annotation_pass": pass_, "created_at": "2027-01-11T09:00:00Z",
             "reviewed_at": "2027-01-12T09:00:00Z" if status != "draft" else None,
             "guide_version": fl.GUIDE_VERSION, "taxonomy_version": fl.TAXONOMY_VERSION, "tool": "synthetic",
             "tool_version": "0", "assistance": "none",
             "image_level": {"segmentation_status": "complete", "materials_present": []}, "regions": regions}
        a.update(over)
        return a

    @staticmethod
    def box(rid, label, x0, y0, x1, y1, **kw) -> dict:
        return {"region_id": rid, "label": label, "is_region": True,
                "polygons": [{"exterior": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}], **kw}

    def std_regions(self):
        return [self.box("r1", "concrete", 0, 0, 120, 90, attributes={"cementitious_subtype": "mortar_plaster"}),
                self.box("r2", "masonry_brick", 120, 0, 240, 90, attributes={"brick_subtype": "clay_fired"}),
                self.box("r3", "timber", 0, 90, 120, 180),
                self.box("r4", "ignore_background", 120, 90, 240, 180)]

    def write_anns(self, rows, regions_fn=None) -> Path:
        d = self.root / "derived" / "annotations"
        d.mkdir(parents=True, exist_ok=True)
        for r in rows:
            (d / f"{r['image_id']}.json").write_text(json.dumps(self.ann(r, (regions_fn or self.std_regions)())),
                                                     encoding="utf-8")
        return d

    def validate(self, rows, ann=None, split=None, near=True) -> dict:
        return fv.validate(rows, self.images, self.root, ann, split, near_dups=near)

    def split(self, rows, unit="site_id", assignments=None, default="locked_eval") -> Path:
        out = ms.make_split(rows, {"format": "field-split-definition-0.1", "split_id": "t1", "unit": unit,
                                   "default": default, "assignments": assignments or {}})
        p = self.root / "manifests" / f"split-{unit}-{len(list(self.root.rglob('split-*')))}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in out), encoding="utf-8")
        return p

    def codes(self, out, severity="error") -> set[str]:
        return {f["code"] for f in out["findings"] if f["severity"] == severity}


class ManifestTests(FieldFixture):
    def test_clean_manifest_has_no_errors(self):
        rows = self.build()
        out = self.validate(rows)
        self.assertEqual(self.codes(out), set())
        self.assertIn("files_ok", self.codes(out, "info"))
        self.assertTrue(all(r["project_id"] is None and r["project_id_status"] == "unavailable" for r in rows))
        self.assertTrue(all(r["organization_id_status"] == "not_yet_assigned" for r in rows))

    def test_missing_file(self):
        rows = self.build()
        (self.images / rows[0]["relative_path"]).unlink()
        self.assertIn("file_missing", self.codes(self.validate(rows)))
        log = [dict(self.log[0], relative_path="site-P01/nope.png")]
        _, errors = bm.build_rows(log, self.images)
        self.assertTrue(errors and "file not found" in errors[0])

    def test_duplicate_images(self):
        shutil.copy(self.images / self.log[0]["relative_path"], self.images / "site-P01/copy.png")
        _, errors = bm.build_rows(self.log + [dict(self.log[0], relative_path="site-P01/copy.png")], self.images)
        self.assertTrue(any("exact duplicate" in e for e in errors))
        rows = self.build()
        dup = dict(rows[0], relative_path="site-P01/copy.png")
        out = self.validate(rows + [dup], near=False)
        self.assertTrue({"exact_duplicate_image", "duplicate_image_id"} <= self.codes(out))

    def test_near_duplicate_across_groups_is_flagged(self):
        src = Image.open(self.images / self.log[0]["relative_path"])
        src.resize((W - 2, H - 2)).resize((W, H)).save(self.images / "site-P02/near.png")
        rows = self.build(self.log + [self.log_row("site-P02/near.png", "P02", "P02-9", 0)])
        out = self.validate(rows)
        self.assertIn("near_duplicates_across_groups", self.codes(out, "warning"))

    def test_sequence_overlap(self):
        rows = self.build()
        rows[1] = dict(rows[1], capture_session_id=rows[0]["capture_session_id"], sequence_index=rows[0]["sequence_index"])
        self.assertIn("sequence_overlap", self.codes(self.validate(rows, near=False)))

    def test_physical_load_must_nest_in_one_site(self):
        rows = self.build()
        other = next(r for r in rows if r["site_id"] != rows[0]["site_id"])
        idx = rows.index(other)
        rows[idx] = dict(other, load_id=rows[0]["load_id"])
        self.assertIn("load_id_spans_sites", self.codes(self.validate(rows, near=False)))

    def test_missing_required_metadata(self):
        rows = self.build()
        r = dict(rows[0])
        del r["lighting"]
        r2 = dict(rows[1], weather=None)
        r2.pop("weather_status", None)
        r3 = dict(rows[2], site_id=None, site_id_status="not_recorded")      # honest null: legal, but not eligible
        out = self.validate([r, r2, r3] + rows[3:], near=False)
        self.assertTrue({"schema_missing_field", "schema_null_without_status"} <= self.codes(out))
        self.assertIn("not_evaluation_eligible", self.codes(out, "warning"))
        self.assertFalse(fl.eval_eligible(r3)[0])

    def test_forbidden_identifying_column(self):
        rows = self.build()
        out = self.validate([dict(rows[0], address="somewhere")] + rows[1:], near=False)
        self.assertIn("schema_forbidden_key", self.codes(out))
        _, errors = bm.build_rows([dict(self.log[0], site_name="x")], self.images)
        self.assertTrue(errors and "forbidden" in errors[0])

    def test_invalid_image_dimensions(self):
        rows = self.build()
        out = self.validate([dict(rows[0], image_width=999, oriented_width=999)] + rows[1:], near=False)
        self.assertIn("image_dimension_mismatch", self.codes(out))
        Image.new("RGB", (40, 30)).save(self.images / "site-P01/tiny.png")
        tiny = self.build([self.log_row("site-P01/tiny.png", "P01", "P01-7", 0)])
        self.assertIn("image_dimension_mismatch", self.codes(self.validate(tiny, near=False)))

    def test_inference_limits_and_undecodable_files(self):
        (self.images / "site-P01/phone.jpg").write_bytes(b"not really an image (e.g. HEIC saved as .jpg)")
        _, errors = bm.build_rows([self.log_row("site-P01/phone.jpg", "P01", "P01-5", 0)], self.images)
        self.assertTrue(errors and "cannot be decoded" in errors[0])
        rows = self.build()
        old = fl.INFERENCE_MAX_PIXELS
        fl.INFERENCE_MAX_PIXELS = W * H - 1                         # pretend these are > 25 MP
        try:
            self.assertIn("exceeds_inference_limits", self.codes(self.validate(rows, near=False)))
        finally:
            fl.INFERENCE_MAX_PIXELS = old
        Image.new("RGB", (W, H)).save(self.images / "site-P01/scan.bmp")
        bmp = self.build([self.log_row("site-P01/scan.bmp", "P01", "P01-4", 0)])
        self.assertIn("exceeds_inference_limits", self.codes(self.validate(bmp, near=False)))

    def test_sensitive_metadata_detection(self):
        e = Image.Exif()
        e[0x8825] = {1: "N", 2: (28.0, 36.0, 0.0)}
        e[0xA431] = "SERIAL123"
        Image.new("RGB", (W, H), (90, 60, 30)).save(self.images / "site-P01/gps.jpg", exif=e)
        rows = self.build([self.log_row("site-P01/gps.jpg", "P01", "P01-8", 0)])
        self.assertTrue(rows[0]["gps_in_original"])
        self.assertIn("GPSInfo", rows[0]["sensitive_exif_tags"])
        self.assertIn("gps_in_original_restricted", rows[0]["flags"])
        out = self.validate(rows, near=False)
        self.assertTrue({"gps_in_originals", "sensitive_exif_tags"} <= self.codes(out, "warning"))
        self.assertNotIn("28", json.dumps(out))                    # coordinates are never written to reports
        deriv = self.root / "derived" / "privacy_filtered" / "gps.jpg"
        deriv.parent.mkdir(parents=True)
        shutil.copy(self.images / "site-P01/gps.jpg", deriv)       # an unfiltered "derivative"
        out = self.validate([dict(rows[0], privacy_filtered_path="derived/privacy_filtered/gps.jpg")], near=False)
        self.assertIn("privacy_derivative_has_sensitive_exif", self.codes(out))

    def test_exif_orientation_frame(self):
        e = Image.Exif()
        e[0x0112] = 6
        Image.new("RGB", (W, H), (20, 120, 30)).save(self.images / "site-P01/rot.jpg", exif=e)
        row = self.build([self.log_row("site-P01/rot.jpg", "P01", "P01-6", 0)])[0]
        self.assertEqual((row["oriented_width"], row["oriented_height"]), (H, W))
        bad = self.ann(row, [self.box("r1", "timber", 0, 0, 50, 50)], image_width=W, image_height=H)
        rep = fl.Report()
        fv.check_annotations([row], [("x.json", bad)], rep)
        self.assertIn("annotation_in_raw_frame", rep.codes("error"))

    def test_manifest_reproducibility(self):
        a, b = bm.render(self.build()), bm.render(self.build(list(reversed(self.log))))
        self.assertEqual(a, b)
        o1, o2 = self.tmp / "a.jsonl", self.tmp / "b.jsonl"
        log = self.tmp / "log.csv"
        with log.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=sorted({k for r in self.log for k in r}))
            w.writeheader()
            w.writerows(self.log)
        with quiet():
            self.assertEqual(bm.main(["--capture-log", str(log), "--out", str(o1)]), 0)
            self.assertEqual(bm.main(["--capture-log", str(log), "--out", str(o2)]), 0)
        self.assertEqual(o1.read_bytes(), o2.read_bytes())
        with self.assertRaises(FileExistsError):                   # never overwritten
            with quiet():
                bm.main(["--capture-log", str(log), "--out", str(o1)])

    def test_refuses_public_and_repo_paths(self):
        with self.assertRaises(SystemExit):
            fl.refuse_public(self.tmp / "public" / "cdw-seg")
        with self.assertRaises(SystemExit):
            fl.field_root(fl.REPO_ROOT / "datasets")


class AnnotationTests(FieldFixture):
    def check(self, regions, **over) -> set[str]:
        row = self.build()[0]
        rep = fl.Report()
        fv.check_annotations([row], [("a.json", self.ann(row, regions, **over))], rep)
        return rep.codes("error") | rep.codes("warning")

    def test_valid_annotation(self):
        self.assertFalse(self.check(self.std_regions()) & {"invalid_polygon", "region_overlap", "unresolved_label"})

    def test_malformed_annotations(self):
        row = self.build()[0]
        rep = fl.Report()
        fv.check_annotations([row], [("bad.json", ValueError("x")), ("f.json", {"format": "coco"}),
                                     ("r.json", self.ann(row, "notalist"))], rep)
        self.assertIn("malformed_annotation", rep.codes("error"))
        self.assertIn("missing_provenance", self.check(self.std_regions(), annotator_id=None))
        self.assertIn("self_review", self.check(self.std_regions(), reviewer_id="ann-A1"))
        self.assertIn("annotation_checksum_mismatch", self.check(self.std_regions(), image_sha256="0" * 64))

    def test_invalid_polygons(self):
        bow = {"region_id": "b", "label": "timber", "is_region": True,
               "polygons": [{"exterior": [[0, 0], [100, 100], [100, 0], [0, 100]]}]}
        self.assertIn("invalid_polygon", self.check([bow]))
        out = {"region_id": "o", "label": "timber", "is_region": True,
               "polygons": [{"exterior": [[0, 0], [W + 50, 0], [W + 50, 10]]}]}
        flat = {"region_id": "f", "label": "timber", "is_region": True, "polygons": [{"exterior": [[0, 0], [10, 0], [20, 0]]}]}
        two = {"region_id": "t", "label": "timber", "is_region": True, "polygons": [{"exterior": [[0, 0], [10, 0]]}]}
        for r in (out, flat, two):
            self.assertIn("invalid_polygon", self.check([r]), r["region_id"])
        self.assertTrue(fl.self_intersects(np.array([[0, 0], [100, 100], [100, 0], [0, 100]], float)))
        self.assertFalse(fl.self_intersects(np.array([[0, 0], [100, 0], [100, 100], [0, 100]], float)))
        hole = {"region_id": "h", "label": "timber", "is_region": True,
                "polygons": [{"exterior": [[0, 0], [50, 0], [50, 50], [0, 50]], "holes": [[[60, 60], [70, 60], [70, 70]]]}]}
        self.assertIn("invalid_polygon", self.check([hole]))

    def test_shared_diagonal_edge_is_not_an_overlap_error(self):
        t1 = {"region_id": "t1", "label": "timber", "is_region": True,
              "polygons": [{"exterior": [[0, 0], [150, 0], [0, 150]]}]}
        t2 = {"region_id": "t2", "label": "concrete", "is_region": True,
              "polygons": [{"exterior": [[150, 0], [150, 150], [0, 150]]}]}
        codes = self.check([t1, t2])
        self.assertNotIn("region_overlap", codes)

    def test_overlap_and_hazard_as_class(self):
        a = self.box("a", "timber", 0, 0, 100, 100)
        b = self.box("b", "concrete", 50, 50, 150, 150)
        self.assertIn("region_overlap", self.check([a, b]))
        hz = self.box("z", "hazardous_suspect", 0, 0, 50, 50)
        self.assertIn("hazard_as_class", self.check([hz]))
        lamp = self.box("l", "glass", 0, 0, 50, 50, attributes={"glass_subtype": "tube_lamp"})
        self.assertIn("missing_required_flag", self.check([lamp]))
        ok = self.box("l", "glass", 0, 0, 50, 50, attributes={"glass_subtype": "tube_lamp"}, hazard_flags=["mercury_lamp"])
        self.assertNotIn("missing_required_flag", self.check([ok]))
        wrong = self.box("w", "timber", 0, 0, 50, 50, attributes={"brick_subtype": "clay_fired"})
        self.assertIn("invalid_attribute", self.check([wrong]))

    def test_unresolved_labels(self):
        codes = self.check([self.box("u", "GL", 0, 0, 50, 50)])
        self.assertIn("unresolved_label", codes)
        self.assertIn("invalid_attribute", self.check([self.box("k", "unknown", 0, 0, 50, 50)]))   # reason required

    def test_review_status_and_reference_selection(self):
        rows = self.build()
        r = rows[0]
        draft = self.ann(r, self.std_regions(), status="draft")
        rep = fl.Report()
        res = fv.check_annotations([r], [("d.json", draft)], rep)
        self.assertIsNone(res[r["image_id"]]["reference"])
        self.assertIn("no_reviewed_annotation", rep.codes("warning"))
        prim = self.ann(r, self.std_regions())
        ind = self.ann(r, self.std_regions(), pass_="independent", annotator="ann-B2")
        adj = self.ann(r, self.std_regions(), pass_="adjudicated", status="adjudicated", annotator="ann-C3")
        rep = fl.Report()
        res = fv.check_annotations([r], [("p", prim), ("i", ind), ("a", adj)], rep)
        self.assertEqual(res[r["image_id"]]["reference"]["annotation_pass"], "adjudicated")
        same = self.ann(r, self.std_regions(), pass_="independent")
        rep = fl.Report()
        fv.check_annotations([r], [("p", prim), ("s", same)], rep)
        self.assertIn("double_annotation_not_independent", rep.codes("error"))


class SplitTests(FieldFixture):
    def test_site_split_is_clean(self):
        rows = self.build()
        out = self.validate(rows, split=self.split(rows, assignments={"site-P03": "dev"}), near=False)
        self.assertEqual(self.codes(out), set())
        self.assertIn("site_generalisation_not_assessable", self.codes(out, "warning"))   # only 2 sites locked

    def test_site_leakage_with_load_unit(self):
        rows = self.build()
        p = self.split(rows, unit="load_id", assignments={"load-P01-2": "dev"})
        out = self.validate(rows, split=p, near=False)
        self.assertIn("site_leakage", self.codes(out))

    def test_group_leakage(self):
        rows = self.build()
        p = self.split(rows)
        lines = [json.loads(x) for x in p.read_text().splitlines()]
        lines[0]["split"] = "dev"                                    # one image of a load moved alone
        p.write_text("".join(json.dumps(x) + "\n" for x in lines))
        out = self.validate(rows, split=p, near=False)
        self.assertTrue({"site_leakage", "group_leakage"} <= self.codes(out))

    def test_near_duplicate_leakage(self):
        src = Image.open(self.images / self.log[0]["relative_path"])
        src.resize((W - 2, H - 2)).resize((W, H)).save(self.images / "site-P03/near.png")
        rows = self.build(self.log + [self.log_row("site-P03/near.png", "P03", "P03-9", 0)])
        out = self.validate(rows, split=self.split(rows, assignments={"site-P03": "dev"}))
        self.assertIn("near_duplicate_leakage", self.codes(out))

    def test_invalid_split_definitions(self):
        rows = self.build()
        with self.assertRaises(ValueError):
            ms.make_split(rows, {"format": "field-split-definition-0.1", "split_id": "x", "unit": "image_id",
                                 "default": "locked_eval"})
        with self.assertRaises(ValueError):
            ms.make_split(rows, {"format": "field-split-definition-0.1", "split_id": "x", "unit": "site_id",
                                 "default": "test"})
        with self.assertRaises(ValueError):
            ms.make_split(rows, {"format": "field-split-definition-0.1", "split_id": "x", "unit": "site_id",
                                 "default": "locked_eval", "assignments": {"site-ZZ9": "dev"}})
        p = self.split(rows)
        lines = p.read_text().splitlines()
        p.write_text("\n".join(lines[1:] + [lines[2]]) + "\n")       # one image missing, one assigned twice
        self.assertIn("invalid_split_definition", self.codes(self.validate(rows, split=p, near=False)))

    def test_ineligible_images_are_excluded(self):
        rows = self.build()
        rows[0] = dict(rows[0], permission_status="pending")
        rows[1] = dict(rows[1], site_id=None, site_id_status="not_recorded")
        out = ms.make_split(rows, {"format": "field-split-definition-0.1", "split_id": "x", "unit": "site_id",
                                   "default": "locked_eval"})
        ex = {r["image_id"]: r for r in out if r["split"] == "excluded"}
        self.assertEqual(set(ex), {rows[0]["image_id"], rows[1]["image_id"]})


class FreezeScoreTests(FieldFixture):
    def fake_package(self, content=b"fake head") -> Path:
        pkg = self.tmp / f"pkg-{len(list(self.tmp.glob('pkg-*')))}"
        pkg.mkdir()
        (pkg / "head.safetensors").write_bytes(content)
        for n in ("SHA256SUMS", "model.json"):
            (pkg / n).write_text(n)
        return pkg

    def pipeline(self):
        import hashlib
        self.head_sha = hashlib.sha256(b"fake head").hexdigest()
        self.mapping = self.tmp / "mapping.yaml"                     # the real mapping with the fake head pinned
        self.mapping.write_text(MAPPING.read_text(encoding="utf-8").replace(
            "8ecdf94e7ab1f42f84420778bf10cc8a0e8a047be496bf41a8d205b442ec9af5", self.head_sha), encoding="utf-8")
        rows = self.build()
        man = self.write_manifest(rows)
        ann = self.write_anns(rows)
        split = self.split(rows)
        ds = fz.dataset_freeze(man, ann, split, self.mapping, self.root)
        ds_path = self.root / "provenance" / "freezes" / "ds.json"
        fl.write_new(ds_path, json.dumps(ds))
        return rows, ann, ds, ds_path

    def test_freeze_digest_is_reproducible_and_detects_change(self):
        rows, ann, ds, _ = self.pipeline()
        d2 = fz.dataset_freeze(Path(ds["files"]["manifest"]["path"]), ann, Path(ds["files"]["split"]["path"]),
                               self.mapping, self.root)
        self.assertEqual(ds["digest"], d2["digest"])
        f = next(ann.glob("*.json"))
        f.write_text(f.read_text() + " ")
        self.assertTrue(any("changed" in p for p in fz.verify_record(ds)))

    def test_blind_run_then_score(self):
        rows, ann, ds, ds_path = self.pipeline()

        head_sha = self.head_sha
        bb_sha = "ae1e99fcefd534ed978cdeb8326f08030c96e28b7a81ffcbc98a857c84d14be1"

        class FakePredictor:                     # writes a 'perfect where supported' mask; never sees annotations
            meta, pkg = {"version": "fake"}, self.tmp

            def predict_file(self_, path, out_dir):
                out_dir.mkdir(parents=True)
                m = np.full((H, W), 7, np.uint8)  # metal everywhere
                m[0:90, 0:120] = 2                # concrete region predicted concrete
                m[90:180, 0:120] = 4              # timber region predicted timber
                Image.fromarray(m, "L").save(out_dir / f"{Path(path).stem}_mask.png")
                import hashlib
                rep = {"input": {"sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest()},
                       "model": {"head_sha256": head_sha, "backbone": {"checkpoint_sha256": bb_sha}}}
                (out_dir / f"{Path(path).stem}_prediction.json").write_text(json.dumps(rep))
                return rep

        out_dir = self.root / "derived" / "inference" / "run1"
        rec = rfi.run(ds_path, out_dir, self.root, FakePredictor())
        self.assertEqual(len(rec["images"]), len(rows))
        self.assertFalse(rec["roi_used"] or rec["annotations_opened"])
        with self.assertRaises(SystemExit):                          # a different model package is refused
            fz.prediction_freeze(ds_path, out_dir, self.fake_package(b"another head"))
        pf = fz.prediction_freeze(ds_path, out_dir, self.fake_package())
        res = fs.score(ds, pf)
        self.assertEqual(res["images_scored"], len(rows))
        self.assertAlmostEqual(res["per_class"]["timber"]["iou_A"], 1.0)
        self.assertAlmostEqual(res["per_class"]["concrete"]["recall"], 1.0)        # mortar_plaster counts as concrete
        self.assertIn("concrete|mortar_plaster", res["confusion_rows_pixels"])
        brick = res["confusion_rows_pixels"]["masonry_brick|clay_fired"]
        self.assertEqual(set(brick), {"metal_ferrous"})                            # OOT row: what the model calls brick
        self.assertAlmostEqual(res["summary"]["scene_predicted_as_material"], 1.0)
        self.assertAlmostEqual(res["composition"]["unavoidable_floor_image_macro"], 1 / 3)
        self.assertLess(res["per_class"]["timber"]["precision_B"] or 0, 1.01)
        self.assertTrue(res["site_generalisation_assessable"])
        self.assertIsNotNone(res["bootstrap"])
        f = next(out_dir.rglob("*_mask.png"))                                      # tampering after freeze
        f.write_bytes(f.read_bytes() + b"x")
        with self.assertRaises(SystemExit):
            fs.score(ds, pf)

    def test_freeze_refuses_invalid_dataset(self):
        rows = self.build()
        rows[1] = dict(rows[1], capture_session_id=rows[0]["capture_session_id"], sequence_index=rows[0]["sequence_index"])
        man = self.write_manifest(rows)
        with self.assertRaises(SystemExit):
            fz.dataset_freeze(man, self.write_anns(rows), self.split(self.build()), MAPPING, self.root)

    def test_non_blind_run_is_refused(self):
        rows, ann, ds, ds_path = self.pipeline()
        out_dir = self.root / "derived" / "inference" / "run2"
        out_dir.mkdir(parents=True)
        (out_dir / "run.json").write_text(json.dumps({"roi_used": True, "annotations_opened": False,
                                                      "dataset_freeze_digest": ds["digest"], "images": []}))
        with self.assertRaises(SystemExit):
            fz.prediction_freeze(ds_path, out_dir, self.fake_package())


if __name__ == "__main__":
    unittest.main()
