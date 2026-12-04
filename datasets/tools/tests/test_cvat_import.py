"""Synthetic integration tests for the CVAT workflow (cvat_export.py, import_cvat.py, make_masks.py, format 0.2).

No real field photograph, annotation, permission or person is used: images are generated noise, exports are built by
cvat_fixtures.py in the layout of CVAT v2.84.0. Run from the repository root:
    python -m unittest discover -s datasets/tools/tests -v
"""
from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cvat_fixtures as cf  # noqa: E402
from test_field_tools import FieldFixture, H, W  # noqa: E402

FIELD = Path(__file__).resolve().parents[1] / "field"
sys.path.insert(0, str(FIELD))
import cvat_export as ce  # noqa: E402
import cvatlib as cv  # noqa: E402
import fieldlib as fl  # noqa: E402
import import_cvat as ic  # noqa: E402
import agreement as ag  # noqa: E402
import make_masks as mk  # noqa: E402
import validate as fv  # noqa: E402


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class CvatFixture(FieldFixture):
    def setUp(self) -> None:
        super().setUp()
        self.rows = self.build()
        self.manifest = self.write_manifest(self.rows)
        reg, refused = ce.stage(self.rows, "b01", self.root, None)
        self.assertEqual(refused, [])
        self.register = self.root / "provenance" / "cvat" / "staging-b01.jsonl"
        fl.write_new(self.register, "".join(json.dumps(x, sort_keys=True) + "\n" for x in reg))
        self.reg = reg
        self.n = 0

    # helpers ------------------------------------------------------------------------------------------------
    def img(self, k: int, shapes: list, **kw) -> dict:
        r = self.rows[k]
        return {"name": kw.get("name", f"b01/{r['image_id']}.png"), "width": kw.get("width", r["oriented_width"]),
                "height": kw.get("height", r["oriented_height"]), "shapes": shapes}

    def full(self, k: int) -> list:
        """A clean, complete annotation of image k: 4 quadrants + image_level tag."""
        return [cf.rect("concrete", 0, 0, 120, 90, cementitious_subtype="mortar_plaster"),
                cf.rect("masonry_brick", 120, 0, 240, 90, brick_subtype="clay_fired", object_type="region"),
                cf.rect("masonry_block_other", 0, 90, 120, 180, block_subtype="aac"),
                cf.rect("ignore_background", 120, 90, 240, 180), cf.tag()]

    def all_images(self, shapes_fn=None) -> list[dict]:
        return [self.img(k, (shapes_fn or self.full)(k)) for k in range(len(self.rows))]

    def export(self, images=None, zipped=True, extra=None, **kw) -> Path:
        self.n += 1
        xml = cf.export_xml(self.all_images() if images is None else images, **kw)
        p = self.tmp / f"export{self.n}.{'zip' if zipped else 'xml'}"
        if zipped:
            return cf.write_zip(p, xml, extra)
        p.write_text(xml, encoding="utf-8")
        return p

    def sub(self, **kw) -> Path:
        self.n += 1
        p = self.tmp / f"submission{self.n}.json"
        p.write_text(json.dumps(cf.submission(**kw)), encoding="utf-8")
        return p

    def run_import(self, export=None, sub=None, out=None, dry=False):
        return ic.run(export or self.export(), sub or self.sub(), self.manifest, self.register, self.root,
                      out, dry)

    def codes(self, md: str) -> set[str]:                      # noqa: D401 - parse report codes
        import re
        return set(re.findall(r"`([a-z_:]+)`", md.split("## Findings")[1].split("## Files")[0]))

    def errors(self, md: str) -> set[str]:
        import re
        return set(re.findall(r"\*\*ERROR\*\* `([a-z_:]+)`", md))

    def one_image(self, shapes, **kw):
        """Export with image 0 annotated as given and every other image clean."""
        return self.export([self.img(0, shapes, **kw)] + [self.img(k, self.full(k)) for k in range(1, len(self.rows))])

    def written(self, out: Path) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.rglob("*.json"))]


class ExportSideTests(CvatFixture):
    def test_label_config_matches_taxonomy(self):
        labels = {lb["name"]: lb for lb in cv.label_config()}
        self.assertEqual(set(labels) - {cv.IMAGE_LEVEL_TAG}, set(fl.REGION_LABELS))
        self.assertTrue(all(lb["type"] == "polygon" for n, lb in labels.items() if n != cv.IMAGE_LEVEL_TAG))
        self.assertEqual(labels[cv.IMAGE_LEVEL_TAG]["type"], "tag")
        block = {a["name"]: a for a in labels["masonry_block_other"]["attributes"]}
        self.assertEqual(block["block_subtype"]["values"], ["aac", "fly_ash", "cement_block", "unknown"])
        self.assertNotIn("brick", labels)                                   # no silent new classes
        self.assertTrue(all(f"hz_{f}" in {a["name"] for a in labels["concrete"]["attributes"]}
                            for f in fl.HAZARD_FLAGS))
        self.assertFalse(any(f in labels for f in fl.HAZARD_FLAGS))         # hazards are flags, never labels
        self.assertEqual(labels["person"]["attributes"], [])

    def test_staging_strips_metadata_and_applies_orientation(self):
        src = self.images / "site-P01" / "rot.jpg"
        arr = (np.random.default_rng(1).random((60, 80, 3)) * 255).astype("uint8")
        exif = Image.Exif()
        exif[0x0112] = 6                    # rotate 90 CW on display
        exif[0x010F] = "SyntheticMake"
        Image.fromarray(arr).save(src, exif=exif.tobytes())
        data = ce.staged_png(src)
        import io
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.size, (60, 80))                             # oriented
            self.assertEqual(dict(im.getexif()), {})
            self.assertNotIn("exif", im.info)
            self.assertNotIn("icc_profile", im.info)
        self.assertEqual(ce.staged_png(src), data)                          # deterministic

    def test_stage_refuses_unpermitted_and_never_overwrites(self):
        rows = [dict(self.rows[0], permission_status="pending"),
                dict(self.rows[1], privacy_review_status="not_reviewed")]
        reg, refused = ce.stage(rows, "b02", self.root, None)
        self.assertEqual(reg, [])
        self.assertEqual(len(refused), 2)
        with self.assertRaises(FileExistsError):
            ce.stage(self.rows[:1], "b01", self.root, None)                 # b01 already staged

    def test_round_trip_seed_for_adjudication(self):
        code, md, _ = self.run_import()
        self.assertEqual(code, 0, md)
        out = self.root / "derived" / "annotations"
        first = self.written(out)
        regmap = {x["image_id"]: x for x in self.reg}
        xml = ce.to_cvat_xml(first, regmap)
        self.assertIn('source="file"', xml)
        self.assertNotIn("@", xml)                                          # no e-mail, no owner
        # CVAT would add meta; the importer needs it, so wrap with the fixture meta and re-import as adjudication
        body = xml.split("<version>1.1</version>")[1].split("</annotations>")[0]
        full = cf.export_xml([], job_id=9, size=len(first)).replace("</annotations>", body.strip() + "\n</annotations>")
        exp = self.tmp / "adj.xml"
        exp.write_text(full, encoding="utf-8")
        sid = first[0]["submission"]["submission_id"]
        code, md, plan = self.run_import(exp, self.sub(pass_="adjudicated", annotator="ann-A1", status="adjudicated",
                                                       reviewer="rev-R1", reviewed_at="2027-01-13T10:00:00Z",
                                                       job_id=9, derived_from=[sid], adjudication_id="adj-0001"),
                                         dry=True)
        self.assertEqual(code, 0, md)
        adj = {d["image_id"]: d for _, d, _ in plan}
        for d in first:
            self.assertEqual([r["polygons"] for r in adj[d["image_id"]]["regions"]],
                             [r["polygons"] for r in d["regions"]])
            self.assertEqual([r["attributes"] for r in adj[d["image_id"]]["regions"]],
                             [r["attributes"] for r in d["regions"]])


class ImportTests(CvatFixture):
    def test_clean_export_parses_and_writes(self):
        before = {p: sha(p) for p in self.images.rglob("*.png")}
        staged = {p: sha(p) for p in (self.root / "derived" / "cvat_staging").rglob("*.png")}
        code, md, plan = self.run_import()
        self.assertEqual(code, 0, md)
        self.assertEqual(self.errors(md), set())
        out = self.root / "derived" / "annotations"
        docs = self.written(out)
        self.assertEqual(len(docs), len(self.rows))
        d = docs[0]
        self.assertEqual(d["format"], "field-annotation-0.2")
        self.assertEqual(d["tool"], "cvat")
        self.assertEqual(d["tool_version"], cv.CVAT_VERSION)
        self.assertEqual(d["created_at"], "2027-01-11T10:00:00.123456Z")    # 15:30 +05:30 -> UTC
        self.assertEqual(d["image_level"]["materials_present"], ["concrete", "masonry_brick", "masonry_block_other"])
        self.assertEqual(d["review_status"], "draft")
        self.assertTrue(d["submission"]["submission_id"].startswith("sub-"))
        # full validator agrees: no errors on the written files
        out_v = fv.validate(self.rows, self.images, self.root, out, None, near_dups=False)
        self.assertEqual({f["code"] for f in out_v["findings"] if f["severity"] == "error"}, set())
        # raw export archived in restricted storage; report written; originals and staged copies untouched
        self.assertEqual(len(list((self.root / "provenance" / "restricted" / "cvat_exports").iterdir())), 1)
        self.assertEqual(len(list((self.root / "provenance" / "imports").iterdir())), 1)
        self.assertEqual(before, {p: sha(p) for p in self.images.rglob("*.png")})
        self.assertEqual(staged, {p: sha(p) for p in (self.root / "derived" / "cvat_staging").rglob("*.png")})

    def test_bare_xml_and_dry_run_write_nothing(self):
        code, md, plan = self.run_import(self.export(zipped=False), dry=True)
        self.assertEqual(code, 0, md)
        self.assertIn("DRY RUN", md)
        self.assertEqual(len(plan), len(self.rows))
        self.assertFalse((self.root / "derived" / "annotations").exists())
        self.assertFalse((self.root / "provenance" / "restricted").exists())

    def test_missing_export_and_missing_images(self):
        code, md, _ = self.run_import(self.tmp / "nope.zip")
        self.assertEqual(code, 1)
        self.assertIn("unreadable_export", self.errors(md))
        md = self.run_import(self.export(self.all_images()[1:], size=len(self.rows)))[1]
        self.assertIn("missing_image", self.errors(md))                    # fewer frames than the job holds
        self.assertFalse((self.root / "derived" / "annotations").exists())   # any error: nothing written
        # a job is normally a subset of the staged batch (25-image jobs, the ~10% independent sample)
        code, md, plan = self.run_import(self.export(self.all_images()[:3]), dry=True)
        self.assertEqual(code, 0, md)
        self.assertEqual(len(plan), 3)
        ids = [r["image_id"] for r in self.rows[:4]]
        md = self.run_import(self.export(self.all_images()[:3]), self.sub(image_ids=ids))[1]
        self.assertIn("missing_image", self.errors(md))                    # coordinator's list is authoritative
        md = self.run_import(self.export(self.all_images()[:3]), self.sub(image_ids=ids[:2]))[1]
        self.assertIn("unexpected_image", self.errors(md))
        md = self.run_import(self.export(scope="task", job_id=3, segments=2), self.sub(job_id=None))[1]
        self.assertIn("unsupported_export_scope", self.errors(md))         # several jobs = several annotators
        code, md, _ = self.run_import(self.export(scope="task", job_id=3), self.sub(job_id=None), dry=True)
        self.assertEqual(code, 0, md)

    def test_unknown_image_and_checksum_mismatch(self):
        imgs = self.all_images()
        imgs[0]["name"] = "b01/fimg-0000000000000000.png"
        self.assertIn("unknown_image", self.errors(self.run_import(self.export(imgs))[1]))
        imgs = self.all_images()
        imgs[1]["name"] = "b01/photo_0001.jpg"                              # filename alone is not identity
        self.assertIn("unknown_image", self.errors(self.run_import(self.export(imgs))[1]))
        rows = [dict(r) for r in self.rows]
        rows[0]["checksum_sha256"] = "0" * 64
        self.manifest = self.write_manifest(rows)
        self.assertIn("checksum_mismatch", self.errors(self.run_import()[1]))

    def test_staged_file_changed(self):
        f = self.root / "derived" / "cvat_staging" / "b01" / self.reg[0]["staged_name"]
        f.chmod(0o644)
        f.write_bytes(f.read_bytes() + b"x")
        self.assertIn("staged_file_mismatch", self.errors(self.run_import()[1]))

    def test_filename_collision_and_duplicate_images(self):
        imgs = self.all_images()
        imgs.append(dict(imgs[0], name="other/" + imgs[0]["name"].split("/")[-1]))
        self.assertIn("filename_collision", self.errors(self.run_import(self.export(imgs))[1]))
        imgs = self.all_images()
        imgs.append(dict(imgs[0]))
        self.assertIn("duplicate_export_image", self.errors(self.run_import(self.export(imgs))[1]))

    def test_image_copies_in_export_are_ignored(self):
        code, md, _ = self.run_import(self.export(extra={"images/b01/x.png": b"\x89PNG fake"}))
        self.assertEqual(code, 0, md)
        self.assertIn("export_contains_image_copies", self.codes(md))
        self.assertEqual(sorted(p.suffix for p in (self.root / "derived").rglob("x.png")), [])

    def test_unsupported_and_incorrect_labels(self):
        md = self.run_import(self.one_image([cf.rect("brick", 0, 0, 50, 50), cf.tag()]))[1]
        self.assertIn("unknown_label", self.errors(md))
        md = self.run_import(self.one_image([cf.rect("Concrete", 0, 0, 50, 50), cf.tag()]))[1]
        self.assertIn("unknown_label", self.errors(md))
        drift = cv.label_config() + [{"name": "brick", "type": "polygon", "attributes": []}]
        md = self.run_import(self.export(labels=drift))[1]
        self.assertIn("label_config_mismatch", self.errors(md))
        drift = [dict(lb, type="any") if lb["name"] == "concrete" else lb for lb in cv.label_config()]
        self.assertIn("label_config_mismatch", self.errors(self.run_import(self.export(labels=drift))[1]))

    def test_unsupported_shapes_scope_and_mode(self):
        md = self.run_import(self.one_image([{"other": "mask", "label": "concrete"}, cf.tag()]))[1]
        self.assertIn("unsupported_shape", self.errors(md))
        self.assertIn("unsupported_export_scope", self.errors(self.run_import(self.export(scope="project"))[1]))
        self.assertIn("unsupported_mode", self.errors(self.run_import(self.export(mode="interpolation"))[1]))

    def test_invalid_geometry(self):
        bow = [(0, 0), (60, 40), (60, 0), (0, 60)]
        for shape, why in ((cf.poly("concrete", bow), "self_intersection"),
                           (cf.poly("concrete", [(0, 0), (50, 0), (100, 0)]), "zero_area"),
                           (cf.rect("concrete", 0, 0, 300, 50), "out_of_bounds")):
            md = self.run_import(self.one_image([shape, cf.tag()]))[1]
            self.assertIn("invalid_geometry", self.errors(md))
            self.assertIn(why, md)

    def test_dimension_mismatch_raw_frame(self):
        r = self.rows[0]
        md = self.run_import(self.one_image(self.full(0), width=r["oriented_height"], height=r["oriented_width"]))[1]
        self.assertIn("dimension_mismatch", self.errors(md))

    def test_multiple_polygons_and_groups(self):
        shapes = [cf.rect("timber", 0, 0, 40, 40, group=5, object_type="object"),
                  cf.rect("timber", 100, 100, 140, 140, group=5, object_type="object"),
                  cf.rect("glass", 50, 0, 90, 40, glass_subtype="flat"), cf.tag(status="partial")]
        code, md, plan = self.run_import(self.one_image(shapes), dry=True)
        self.assertEqual(code, 0, md)
        d = plan[0][1]
        timber = [r for r in d["regions"] if r["label"] == "timber"]
        self.assertEqual(len(timber), 1)
        self.assertEqual(len(timber[0]["polygons"]), 2)                    # one multi-part object
        self.assertFalse(timber[0]["is_region"])
        self.assertEqual(timber[0]["instance_id"], timber[0]["region_id"])
        bad = [cf.rect("timber", 0, 0, 40, 40, group=5), cf.rect("glass", 100, 100, 140, 140, group=5), cf.tag()]
        self.assertIn("inconsistent_group", self.errors(self.run_import(self.one_image(bad))[1]))

    def test_overlap_and_z_order(self):
        same = [cf.rect("soil_fines", 0, 0, 240, 180), cf.rect("masonry_brick", 50, 50, 100, 100), cf.tag()]
        md = self.run_import(self.one_image(same))[1]
        self.assertIn("validator:region_overlap", self.errors(md))
        layered = [cf.rect("soil_fines", 0, 0, 240, 180, z=0),
                   cf.rect("masonry_brick", 50, 50, 100, 100, z=1, object_type="object"), cf.tag()]
        code, md, plan = self.run_import(self.one_image(layered), dry=True)
        self.assertEqual(code, 0, md)
        d = plan[0][1]
        self.assertEqual([r["z_order"] for r in d["regions"]], [0, 1])
        m, counts = mk.mask_for(d)
        self.assertEqual(counts["masonry_brick"], 50 * 50)                  # front layer owns the shared pixels
        self.assertEqual(counts["soil_fines"], W * H - 2500)
        self.assertEqual(int(m[75, 75]), mk.MASK_CLASSES["masonry_brick"])

    def test_attributes_unknown_mixed_hazards(self):
        shapes = [cf.rect("unknown", 0, 0, 60, 60, reason="coated_or_dusty", best_guess="concrete",
                          occlusion="partial", truncated="true", surface_obscured="dust"),
                  cf.rect("mixed", 60, 0, 120, 60, mixed_components="masonry_brick, concrete",
                          dominant_component="masonry_brick", label_confidence="uncertain"),
                  cf.rect("concrete", 120, 0, 180, 60, cementitious_subtype="fibre_cement", hz_asbestos_suspect="true"),
                  cf.rect("glass", 180, 0, 240, 60, glass_subtype="tube_lamp", hz_mercury_lamp="true"),
                  cf.tag(status="partial", extra_materials_present="timber")]
        code, md, plan = self.run_import(self.one_image(shapes), dry=True)
        self.assertEqual(code, 0, md)
        regs = {r["label"]: r for r in plan[0][1]["regions"]}
        self.assertEqual(regs["unknown"]["attributes"], {"reason": "coated_or_dusty", "best_guess": "concrete"})
        self.assertEqual((regs["unknown"]["occlusion"], regs["unknown"]["truncated"],
                          regs["unknown"]["surface_obscured"]), ("partial", True, "dust"))
        self.assertEqual(regs["mixed"]["attributes"]["mixed_components"], ["concrete", "masonry_brick"])
        self.assertTrue(regs["mixed"]["is_region"])
        self.assertEqual(regs["mixed"]["label_confidence"], "uncertain")
        self.assertEqual(regs["concrete"]["hazard_flags"], ["asbestos_suspect"])
        self.assertEqual(regs["concrete"]["attributes"]["cementitious_subtype"], "fibre_cement")
        self.assertEqual(regs["glass"]["hazard_flags"], ["mercury_lamp"])
        self.assertIn("timber", plan[0][1]["image_level"]["materials_present"])
        # unresolved choices stay explicit errors, never silent defaults
        md = self.run_import(self.one_image([cf.rect("unknown", 0, 0, 60, 60), cf.tag()]))[1]
        self.assertIn("invalid_attribute", self.errors(md))
        md = self.run_import(self.one_image([cf.rect("mixed", 0, 0, 60, 60, mixed_components="brick"), cf.tag()]))[1]
        self.assertIn("invalid_attribute", self.errors(md))
        md = self.run_import(self.one_image([cf.rect("concrete", 0, 0, 60, 60, cementitious_subtype="aac"),
                                             cf.tag()]))[1]
        self.assertIn("invalid_attribute", self.errors(md))
        md = self.run_import(self.one_image([cf.rect("concrete", 0, 0, 60, 60, colour="grey"), cf.tag()]))[1]
        self.assertIn("unknown_attribute", self.errors(md))
        md = self.run_import(self.one_image([cf.rect("glass", 0, 0, 60, 60, glass_subtype="tube_lamp"), cf.tag()]))[1]
        self.assertIn("validator:missing_required_flag", self.errors(md))
        md = self.run_import(self.one_image([cf.rect("concrete", 0, 0, 60, 60)]))[1]
        self.assertIn("missing_image_level_tag", self.errors(md))
        md = self.run_import(self.one_image([cf.rect("concrete", 0, 0, 60, 60), cf.tag(status=cv.UNDEFINED)]))[1]
        self.assertIn("image_level_incomplete", self.errors(md))
        self.assertIn("unannotated_image", self.errors(self.run_import(self.one_image([]))[1]))

    def test_provenance_and_reviewer(self):
        code, md, plan = self.run_import(sub=self.sub(status="reviewed", reviewer="rev-R1",
                                                      reviewed_at="2027-01-12T09:00:00Z"), dry=True)
        self.assertEqual(code, 0, md)
        d = plan[0][1]
        self.assertEqual((d["annotator_id"], d["reviewer_id"], d["review_status"]), ("ann-A1", "rev-R1", "reviewed"))
        self.assertEqual(d["submission"]["cvat"]["job_id"], 7)
        self.assertEqual(len(d["submission"]["submission_record_sha256"]), 64)
        self.assertEqual(d["reviewed_at"], "2027-01-12T09:00:00.000000Z")
        code, md, plan = self.run_import(sub=self.sub(status="reviewed", reviewer="rev-R1",
                                                      reviewed_at="2027-01-12T14:30:00+05:30"), dry=True)
        self.assertEqual(code, 0, md)                                       # IST offset normalised to UTC
        self.assertEqual(plan[0][1]["reviewed_at"], "2027-01-12T09:00:00.000000Z")
        self.assertIn("submission_invalid", self.errors(self.run_import(sub=self.sub(reviewer="rev-R1"))[1]))
        self.assertIn("submission_invalid", self.errors(self.run_import(sub=self.sub(annotator="Priya"))[1]))
        md = self.run_import(sub=self.sub(status="reviewed", reviewer="rev-R1", reviewed_at="2027-01-12T09:00:00Z", annotator="ann-R1"),
                             export=self.export(assignee="ann-R1"))[1]
        self.assertEqual(self.errors(md), set())                            # distinct pseudonym spaces
        self.assertIn("annotator_mismatch", self.errors(self.run_import(self.export(assignee="ann-ZZ"))[1]))
        code, md, _ = self.run_import(self.export(assignee="rev-R1"),             # job reassigned for validation
                                      self.sub(status="reviewed", reviewer="rev-R1", reviewed_at="2027-01-12T09:00:00Z"),
                                      dry=True)
        self.assertEqual(code, 0, md)
        self.assertIn("annotator_mismatch", self.errors(self.run_import(self.export(assignee="rev-R1"))[1]))
        self.assertIn("job_mismatch", self.errors(self.run_import(sub=self.sub(job_id=8))[1]))
        self.assertIn("annotator_unverified", self.codes(self.run_import(self.export(assignee=None), dry=True)[1]))

    def test_independent_double_annotation(self):
        out = self.root / "derived" / "annotations"
        self.assertEqual(self.run_import()[0], 0)
        exp_b = self.export(assignee="ann-B2", job_id=11)
        code, md, _ = self.run_import(exp_b, self.sub(pass_="independent", annotator="ann-B2", job_id=11, task_id=4))
        self.assertEqual(code, 0, md)
        docs = self.written(out)
        self.assertEqual(len(docs), 2 * len(self.rows))
        per = {}
        for d in docs:
            per.setdefault(d["image_id"], set()).add((d["annotation_pass"], d["annotator_id"], d["annotation_id"]))
        self.assertTrue(all(len(v) == 2 and len({x[2] for x in v}) == 2 for v in per.values()))
        # B's task must not be seeded with A's shapes
        seeded = self.all_images(lambda k: [dict(s, source="file") if "ring" in s else s for s in self.full(k)])
        md = self.run_import(self.export(seeded, assignee="ann-B2", job_id=12),
                             self.sub(pass_="independent", annotator="ann-B2", job_id=12))[1]
        self.assertIn("validator:not_independent", self.errors(md))
        # same person in both passes is caught by the dataset validator
        self.assertEqual(self.run_import(self.export(job_id=13),
                                         self.sub(pass_="independent", annotator="ann-A1", job_id=13))[0], 0)
        v = fv.validate(self.rows, self.images, self.root, out, None, near_dups=False)
        self.assertIn("double_annotation_not_independent",
                      {f["code"] for f in v["findings"] if f["severity"] == "error"})

    def test_ai_assisted_shapes_must_be_declared(self):
        shapes = [cf.rect("concrete", 0, 0, 60, 60, source="semi-auto"), cf.tag()]
        self.assertIn("validator:undeclared_assistance", self.errors(self.run_import(self.one_image(shapes))[1]))
        code, md, _ = self.run_import(self.one_image(shapes), self.sub(assistance="sam:2.1"), dry=True)
        self.assertEqual(code, 0, md)

    def test_deterministic_reimport_and_append_only(self):
        exp, sub = self.export(), self.sub()
        a, b = self.tmp / "outA", self.tmp / "outB"
        self.assertEqual(self.run_import(exp, sub, a)[0], 0)
        self.assertEqual(self.run_import(exp, sub, b)[0], 0)
        fa = {p.relative_to(a): p.read_bytes() for p in a.rglob("*.json")}
        fb = {p.relative_to(b): p.read_bytes() for p in b.rglob("*.json")}
        self.assertEqual(fa, fb)
        code, md, plan = self.run_import(exp, sub, a)                       # identical re-import: no new revision
        self.assertEqual(code, 0)
        self.assertTrue(all(p is None for p, _, _ in plan))
        self.assertEqual(len(list(a.rglob("*.json"))), len(self.rows))
        changed = self.all_images()
        changed[0]["shapes"][0] = cf.rect("concrete", 0, 0, 110, 90, cementitious_subtype="concrete")
        changed[0]["shapes"][2] = cf.rect("masonry_block_other", 0, 90, 110, 180, block_subtype="aac")
        changed[0]["shapes"].insert(0, cf.rect("unknown", 110, 0, 120, 180, reason="blur"))
        self.assertEqual(self.run_import(self.export(changed), sub, a)[0], 0)
        files = sorted((a / self.rows[0]["image_id"]).glob("*.json"))
        self.assertEqual([p.name.split(".")[-2] for p in files], ["r001", "r002"])   # old revision kept
        self.assertNotEqual(files[0].read_bytes(), files[1].read_bytes())

    def test_sensitive_metadata_rejected_and_not_copied(self):
        shapes = [cf.rect("concrete", 0, 0, 60, 60, notes="call 98765 43210 at the gate"), cf.tag()]
        self.assertIn("sensitive_text", self.errors(self.run_import(self.one_image(shapes))[1]))
        shapes = [cf.rect("concrete", 0, 0, 60, 60), cf.tag(notes="owner a.person@example.com")]
        self.assertIn("sensitive_text", self.errors(self.run_import(self.one_image(shapes))[1]))
        shapes = [cf.rect("concrete", 0, 0, 60, 60), cf.tag(not_feasible_reason="28.61394, 77.20902")]
        self.assertIn("sensitive_text", self.errors(self.run_import(self.one_image(shapes))[1]))
        self.assertEqual(self.run_import()[0], 0)
        text = "".join(p.read_text(encoding="utf-8") for p in (self.root / "derived").rglob("*.json"))
        for leak in ("@", "core-admin", "localhost", "example.invalid"):
            self.assertNotIn(leak, text)


REAL = Path(__file__).resolve().parent / "fixtures" / "cvat"


class RealExportTests(CvatFixture):
    """Exports produced by the actual local CVAT v2.84.0 deployment from one generated noise image (240 x 180).

    cvat-2.84.0-job-export-synthetic.xml: shapes created through the CVAT API with source=manual (2 layers, a group,
    subtypes, a hazard flag, unknown with a reason). cvat-2.84.0-job-export-seeded-synthetic.xml: the same regions
    after cvat_export.py -> CVAT upload -> export (source=file). Only the image name is substituted here, because the
    staged name depends on the fixture's generated image bytes.
    """

    def real(self, fname: str, batch: str) -> Path:
        xml = (REAL / fname).read_text(encoding="utf-8")
        xml = xml.replace('name="fimg-5e1f0000c0ffee00.png"', f'name="{self.reg[0]["staged_name"]}"')
        p = self.tmp / fname
        p.write_text(xml, encoding="utf-8")
        self.register = self.tmp / f"reg-{batch}.jsonl"
        self.register.write_text(json.dumps(dict(self.reg[0], batch_id=batch)) + "\n", encoding="utf-8")
        return p

    def test_real_export_imports_cleanly(self):
        code, md, plan = self.run_import(self.real("cvat-2.84.0-job-export-synthetic.xml", "s1"),
                                         self.sub(job_id=1, task_id=1, batch="s1"), dry=True)
        self.assertEqual(code, 0, md)
        self.assertEqual(self.errors(md), set())                           # label config matches the live CVAT
        d = plan[0][1]
        regs = {r["label"]: r for r in d["regions"]}
        self.assertEqual(set(regs), {"soil_fines", "masonry_brick", "timber", "concrete", "unknown"})
        self.assertEqual(len(regs["timber"]["polygons"]), 2)
        self.assertEqual(regs["concrete"]["hazard_flags"], ["asbestos_suspect"])
        self.assertEqual(regs["masonry_brick"]["occlusion"], "partial")
        counts = mk.mask_for(d)[1]
        self.assertEqual(counts["masonry_brick"], 2500)                     # x 50.25..100 -> 50 pixel centres
        self.assertEqual(sum(counts.values()), W * H)

    def test_real_seeded_export_only_valid_as_adjudication(self):
        p = self.real("cvat-2.84.0-job-export-seeded-synthetic.xml", "s2")
        md = self.run_import(p, self.sub(pass_="independent", annotator="ann-B2", job_id=2, task_id=2, batch="s2"))[1]
        self.assertIn("validator:not_independent", self.errors(md))
        code, md, _ = self.run_import(p, self.sub(pass_="adjudicated", status="adjudicated", reviewer="rev-R1",
                                                  reviewed_at="2027-01-13T10:00:00Z", job_id=2, task_id=2,
                                                  batch="s2", derived_from=["sub-0123456789abcdef"]), dry=True)
        self.assertEqual(code, 0, md)


class SchemaTests(CvatFixture):
    def test_schema_matches_taxonomy_code(self):
        s = json.loads(fv.SCHEMA_PATH.read_text(encoding="utf-8"))
        d = s["$defs"]
        self.assertEqual(tuple(d["material"]["enum"]), fl.MATERIALS)
        self.assertEqual(tuple(d["label"]["anyOf"][1]["enum"]), fl.NON_MATERIAL + fl.PRIVACY_LABELS)
        self.assertEqual(tuple(d["region"]["properties"]["hazard_flags"]["items"]["enum"]), fl.HAZARD_FLAGS)
        attrs = d["region"]["properties"]["attributes"]["properties"]
        for key, values in fl.SUBTYPE_ATTRIBUTES.values():
            self.assertEqual(tuple(attrs[key]["enum"]), values)
        self.assertEqual(tuple(attrs["reason"]["enum"]), fl.UNKNOWN_REASONS)
        self.assertEqual(tuple(s["properties"]["format"]["enum"]), fl.ANNOTATION_FORMATS)

    def test_schema_rejects_identifying_keys_and_wrong_types(self):
        self.assertEqual(self.run_import()[0], 0)
        out = self.root / "derived" / "annotations"
        f = sorted(out.rglob("*.json"))[0]
        d = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual(fv.schema_problems(d), [])
        self.assertTrue(fv.schema_problems({**d, "site_name": "x"}))
        self.assertTrue(fv.schema_problems({**d, "annotator_id": "a.person@example.com"}))
        bad = json.loads(json.dumps(d))
        bad["regions"][0]["polygons"][0]["exterior"][0] = ["1", 2]
        self.assertTrue(fv.schema_problems(bad))


class AgreementAndConfigTests(CvatFixture):
    def test_stored_label_config_is_generated(self):
        stored = json.loads((Path(__file__).resolve().parents[2] / "manifests" / "field" / "pilot-v0.1" / "cvat" /
                             "labels.json").read_text(encoding="utf-8"))
        self.assertEqual(stored, cv.label_config())

    def test_agreement_needs_real_pairs_and_measures_disagreement(self):
        self.assertEqual(ag.agreement([], self.rows)["pairs"], 0)
        self.assertEqual(self.run_import()[0], 0)
        b = self.all_images()
        b[0]["shapes"][0] = cf.rect("mixed", 0, 0, 120, 90, mixed_components="concrete")   # B: mixed, A: concrete
        b[1]["shapes"][0] = cf.rect("concrete", 0, 0, 120, 90, hz_asbestos_suspect="true")
        self.assertEqual(self.run_import(self.export(b, assignee="ann-B2", job_id=11),
                                         self.sub(pass_="independent", annotator="ann-B2", job_id=11))[0], 0)
        anns = self.written(self.root / "derived" / "annotations")
        rep = ag.agreement(anns, self.rows)
        self.assertEqual(rep["pairs"], len(self.rows))
        self.assertEqual(rep["per_label"]["masonry_brick"]["iou"], 1.0)
        self.assertLess(rep["per_label"]["concrete"]["iou"], 1.0)
        self.assertEqual(rep["mixed_unknown_disagreement"], 1.0)
        self.assertTrue(rep["mixed_unknown_flag_for_review"])
        self.assertEqual(rep["hazard_disagreement_images"], [self.rows[1]["image_id"]])


class UiAcceptanceRegressionTests(CvatFixture):
    """Behaviours found by the CVAT UI acceptance test (CVAT_ACCEPTANCE_REPORT.md)."""

    def test_group_parts_on_different_layers_kept_with_shared_instance(self):
        shapes = [cf.rect("soil_fines", 0, 0, 240, 180, z=0),
                  cf.rect("plastic_rigid", 10, 10, 50, 50, z=1, group=4, object_type="object"),
                  cf.rect("plastic_rigid", 60, 10, 100, 50, z=2, group=4, object_type="object"), cf.tag()]
        code, md, plan = self.run_import(self.one_image(shapes), dry=True)
        self.assertEqual(code, 0, md)
        self.assertIn("group_parts_on_layers", self.codes(md))
        parts = [r for r in plan[0][1]["regions"] if r["label"] == "plastic_rigid"]
        self.assertEqual(sorted(r["z_order"] for r in parts), [1, 2])               # nothing re-layered
        self.assertEqual(len({r["instance_id"] for r in parts}), 1)
        self.assertTrue(parts[0]["instance_id"].startswith("g-"))
        regmap = {x["image_id"]: x for x in self.reg}
        xml = ce.to_cvat_xml([plan[0][1]], regmap)                                   # seed keeps the group
        self.assertEqual(xml.count('group_id="1"'), 2)

    def test_buried_regions_are_caught(self):
        hidden = [cf.rect("masonry_brick", 50, 50, 100, 100, z=0, object_type="object"),
                  cf.rect("soil_fines", 0, 0, 240, 180, z=1), cf.tag()]
        self.assertIn("validator:region_fully_hidden", self.errors(self.run_import(self.one_image(hidden))[1]))
        mostly = [cf.rect("masonry_brick", 50, 50, 100, 100, z=0, object_type="object"),
                  cf.rect("concrete", 40, 40, 90, 110, z=1), cf.tag()]
        code, md, _ = self.run_import(self.one_image(mostly), dry=True)
        self.assertEqual(code, 0, md)
        self.assertIn("region_mostly_hidden", self.codes(md))

    def test_seed_keeps_image_level_fields(self):
        shapes = [cf.rect("concrete", 0, 0, 60, 60), cf.tag(status="partial", extra_materials_present="glass",
                                                            not_feasible_reason="")]
        code, md, plan = self.run_import(self.one_image(shapes), dry=True)
        self.assertEqual(code, 0, md)
        xml = ce.to_cvat_xml([plan[0][1]], {x["image_id"]: x for x in self.reg})
        self.assertIn('<attribute name="extra_materials_present">glass</attribute>', xml)
        self.assertIn('<attribute name="segmentation_status">partial</attribute>', xml)

    def test_agreement_uses_original_drafts_not_reviewed_revisions(self):
        out = self.root / "derived" / "annotations"
        self.assertEqual(self.run_import()[0], 0)                                    # A draft r1
        self.assertEqual(self.run_import(self.export(assignee="ann-B2", job_id=11),
                                         self.sub(pass_="independent", annotator="ann-B2", job_id=11))[0], 0)
        fixed = self.all_images(lambda k: [cf.rect("mixed", 0, 0, 240, 180, mixed_components="concrete"), cf.tag()])
        self.assertEqual(self.run_import(self.export(fixed, assignee="rev-R1"),
                                         self.sub(status="reviewed", reviewer="rev-R1",
                                                  reviewed_at="2027-01-12T09:00:00Z"))[0], 0)  # A reviewed r2
        rep = ag.agreement(self.written(out), self.rows)
        self.assertEqual(rep["per_label"]["masonry_brick"]["iou"], 1.0)              # computed on A's r1, not r2
        self.assertNotIn("mixed", rep["per_label"])
        sub_a = {d["submission"]["submission_id"] for d in self.written(out)
                 if d["annotation_pass"] == "primary" and d["revision"] == 1}
        self.assertTrue(all(p[0] in sub_a for p in rep["pairs_used"].values()))


class RealUiExportTests(unittest.TestCase):
    """The unmodified native UI export of a job drawn through the CVAT v2.84.0 web UI (2 frames, 1280 x 960):
    layers 0..4, a group whose parts sit on different layers, subtypes, hazard, unknown, mixed, two tags.
    The staged names depend on image bytes, so the two frame names are mapped onto this test's generated images."""

    def setUp(self) -> None:
        import shutil
        import tempfile
        from test_field_tools import FieldFixture as FF
        import build_manifest as bm
        self.tmp = Path(tempfile.mkdtemp(prefix="core-ui-export-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "field" / "core-pilot" / "v0.1"
        img = self.root / "original" / "images" / "site-T1"
        img.mkdir(parents=True)
        log = []
        for k in range(2):
            arr = (np.random.default_rng(k).random((96, 128, 3)) * 255).astype("uint8")
            Image.fromarray(arr).resize((1280, 960), Image.Resampling.NEAREST).save(img / f"u{k}.png")
            log.append(FF.log_row(f"site-T1/u{k}.png", "T1", "T1-1", k))
        rows, errs = bm.build_rows(log, self.root / "original" / "images")
        self.assertEqual(errs, [])
        self.manifest = self.tmp / "m.jsonl"
        self.manifest.write_text(bm.render(rows), encoding="utf-8")
        reg, refused = ce.stage(rows, "s01", self.root, None)
        self.register = self.tmp / "reg.jsonl"
        self.register.write_text("".join(json.dumps(x) + "\n" for x in reg), encoding="utf-8")
        xml = (REAL / "cvat-2.84.0-ui-drawn-job-export-synthetic.xml").read_text(encoding="utf-8")
        for old, new in zip(("fimg-15c788687c339986.png", "fimg-47001a24859b2bea.png"), sorted(x["staged_name"] for x in reg)):
            xml = xml.replace(old, new)
        self.export = self.tmp / "ui.xml"
        self.export.write_text(xml, encoding="utf-8")
        self.sub = self.tmp / "sub.json"
        self.sub.write_text(json.dumps(cf.submission(annotator="ann-TA1", task_id=6, job_id=6, batch="s01")), encoding="utf-8")

    def test_ui_drawn_export_round_trips(self):
        code, md, plan = ic.run(self.export, self.sub, self.manifest, self.register, self.root, self.tmp / "out")
        self.assertEqual(code, 0, md)
        docs = {d["image_id"]: d for _, d, _ in plan}
        layered, grouped = sorted(docs.values(), key=lambda d: -len(d["regions"]))
        self.assertEqual([(r["label"], r["z_order"]) for r in layered["regions"]],
                         [("soil_fines", 0), ("masonry_brick", 1), ("concrete", 2), ("unknown", 3),
                          ("masonry_block_other", 4)])
        regs = {r["label"]: r for r in layered["regions"]}
        self.assertEqual(regs["concrete"]["hazard_flags"], ["asbestos_suspect"])
        self.assertEqual(regs["unknown"]["attributes"], {"reason": "coated_or_dusty", "best_guess": "glass"})
        self.assertEqual(regs["masonry_block_other"]["attributes"]["block_subtype"], "aac")
        self.assertTrue(all(r["tool_source"] == "manual" for r in layered["regions"]))
        parts = [r for r in grouped["regions"] if r["label"] == "plastic_rigid"]
        self.assertEqual(len({r["instance_id"] for r in parts}), 1)
        self.assertIn("glass", grouped["image_level"]["materials_present"])
        text = "".join(p.read_text(encoding="utf-8") for p in (self.tmp / "out").rglob("*.json"))
        for leak in ("@", "core-admin", "invalid", "localhost"):
            self.assertNotIn(leak, text)


class RasterTests(unittest.TestCase):
    def test_pixel_centre_convention(self):
        lab, cnt = fl.rasterize([{"label": "concrete", "polygons": [{"exterior": [[10, 10], [20, 10], [20, 20],
                                                                                  [10, 20]]}]}], 40, 30, ["concrete"])
        self.assertEqual(int((lab == 1).sum()), 100)                        # exactly 10 x 10, not 11 x 11
        self.assertTrue(lab[10, 10] and lab[19, 19] and not lab[20, 20] and not lab[9, 9])
        shared = [{"label": "concrete", "polygons": [{"exterior": [[0, 0], [10.5, 0], [10.5, 30], [0, 30]]}]},
                  {"label": "timber", "polygons": [{"exterior": [[10.5, 0], [40, 0], [40, 30], [10.5, 30]]}]}]
        lab, cnt = fl.rasterize(shared, 40, 30, ["concrete", "timber"])
        self.assertEqual(int(cnt.max()), 1)                                 # a shared edge claims no pixel twice
        self.assertEqual(int((lab == 0).sum()), 0)                          # and leaves no gap
        hole = [{"label": "concrete", "polygons": [{"exterior": [[0, 0], [30, 0], [30, 30], [0, 30]],
                                                    "holes": [[[10, 10], [20, 10], [20, 20], [10, 20]]]}]}]
        lab, _ = fl.rasterize(hole, 30, 30, ["concrete"])
        self.assertEqual(int((lab == 1).sum()), 900 - 100)

    def test_mask_files_deterministic_and_never_overwritten(self):
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="core-mask-test-"))
        ann = {"image_id": "fimg-" + "a" * 16, "image_width": 40, "image_height": 30,
               "regions": [{"label": "unknown", "z_order": 0, "polygons": [{"exterior": [[0, 0], [20, 0], [20, 30],
                                                                                         [0, 30]]}]},
                           {"label": "mixed", "z_order": 0, "polygons": [{"exterior": [[20, 0], [30, 0], [30, 30],
                                                                                       [20, 30]]}]}]}
        p = tmp / "x.r001.json"
        p.write_text(json.dumps(ann), encoding="utf-8")
        r1 = mk.write_mask(p, tmp / "m1")
        r2 = mk.write_mask(p, tmp / "m2")
        self.assertEqual(Path(r1["mask"]).read_bytes(), Path(r2["mask"]).read_bytes())
        self.assertEqual(r1["pixel_counts"], {"no_region": 300, "unknown": 600, "mixed": 300})
        with Image.open(r1["mask"]) as im:
            self.assertEqual((im.mode, im.size), ("L", (40, 30)))
        self.assertNotEqual(mk.MASK_CLASSES["unknown"], mk.MASK_CLASSES["mixed"])
        self.assertEqual(mk.MASK_CLASSES["no_region"], 0)
        self.assertEqual(len(set(mk.MASK_CLASSES.values())), len(mk.MASK_CLASSES))
        with self.assertRaises(FileExistsError):
            mk.write_mask(p, tmp / "m1")
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
