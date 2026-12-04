"""Offline tests for datasets/tools/web_acquisition/. No network: API responses come from fixtures or fakes."""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "web_acquisition"))
import commons  # noqa: E402
import dedup  # noqa: E402
import download as dl  # noqa: E402
import licence as lc  # noqa: E402
import relevance  # noqa: E402
import report  # noqa: E402
import review  # noqa: E402
import wa_common as wa  # noqa: E402
import zenodo  # noqa: E402

BY = "https://creativecommons.org/licenses/by/4.0"


def cls(short, url=BY, **kw):
    kw.setdefault("author", "Someone")
    return lc.classify(short_name=short, url=url, **kw)["category"]


class LicenceTests(unittest.TestCase):
    def test_eligible(self):
        self.assertEqual(cls("CC BY 4.0"), lc.ELIGIBLE)
        self.assertEqual(cls("CC BY 2.0", "https://creativecommons.org/licenses/by/2.0"), lc.ELIGIBLE)
        self.assertEqual(cls("CC BY 3.0 de", "https://creativecommons.org/licenses/by/3.0/de/deed.en"), lc.ELIGIBLE)
        self.assertEqual(cls("CC0", "http://creativecommons.org/publicdomain/zero/1.0/deed.en"), lc.ELIGIBLE)
        self.assertEqual(cls("Public domain", None), lc.ELIGIBLE)
        r = lc.classify(short_name="CC BY 2.5", url="https://creativecommons.org/licenses/by/2.5", author="A")
        self.assertEqual((r["licence_id"], r["licence_version"]), ("CC-BY-2.5", "2.5"))

    def test_share_alike_and_other_open_licences_need_review(self):
        for short in ("CC BY-SA 4.0", "CC BY-SA 3.0", "CC BY SA 2.0", "GFDL", "GODL-India", "FAL", "OGL 3", "Attribution"):
            self.assertEqual(cls(short, "https://creativecommons.org/licenses/by-sa/4.0"), lc.REVIEW, short)

    def test_non_commercial_no_derivatives_and_unknown_are_prohibited(self):
        for short in ("CC BY-NC 4.0", "CC BY-ND 4.0", "CC BY-NC-SA 3.0", "CC BY-NC-ND 2.0", "All rights reserved",
                      "Fair use", "Some custom licence", "", None):
            self.assertEqual(cls(short, None), lc.PROHIBITED, str(short))

    def test_doubt_never_upgrades(self):
        self.assertEqual(cls("CC BY 4.0", "https://creativecommons.org/licenses/by-sa/4.0"), lc.REVIEW)
        self.assertEqual(cls("CC BY 4.0", "https://creativecommons.org/licenses/by-nc/4.0"), lc.PROHIBITED)
        self.assertEqual(cls("CC BY 4.0", ""), lc.REVIEW)
        self.assertEqual(cls("CC BY", BY), lc.REVIEW)                                  # version missing
        self.assertEqual(cls("CC BY 4.0", author=""), lc.REVIEW)                       # attribution impossible
        self.assertEqual(cls("Public domain", None, author=None, credit=None), lc.REVIEW)
        self.assertEqual(cls("CC BY 4.0", restrictions="personality"), lc.REVIEW)
        self.assertEqual(cls("CC0", None, restrictions="trademarked"), lc.REVIEW)
        for cat in ("Deletion requests December 2026", "Media without a license", "License review needed",
                    "Flickr images reviewed: failed review", "Items with disputed copyright status"):
            self.assertEqual(cls("CC BY 4.0", categories=[cat]), lc.REVIEW, cat)
        self.assertEqual(cls("CC BY 3.0", "https://creativecommons.org/licenses/by/3.0",
                             categories=["CC-BY-SA-3.0", "Self-published work"]), lc.REVIEW)
        self.assertEqual(cls("CC BY 4.0", categories=["License migration redundant"]), lc.REVIEW)

    def test_unconfirmed_imports_need_review(self):
        for cats in (["Images from DoD uploaded by someone (check needed)"],
                     ["Flickr images needing human review"], ["Panoramio files needing review"],
                     ["Flickr images uploaded by Flickr upload bot"]):
            self.assertEqual(cls("CC BY 2.0", "https://creativecommons.org/licenses/by/2.0", categories=cats), lc.REVIEW, cats)
        self.assertEqual(cls("CC BY 2.0", "https://creativecommons.org/licenses/by/2.0",
                             categories=["Flickr images uploaded by Flickr upload bot",
                                         "Flickr images reviewed by FlickreviewR"]), lc.ELIGIBLE)
        self.assertEqual(cls("Public domain", None, categories=["All media needing categories as of 2026"]), lc.ELIGIBLE)

    def test_ordinary_categories_do_not_flag(self):
        self.assertEqual(cls("CC BY 4.0", categories=["CC-BY-4.0", "Construction debris", "Self-published work",
                                                      "Flickr images reviewed by FlickreviewR"]), lc.ELIGIBLE)


class RecordAndRelevanceTests(unittest.TestCase):
    def sample_pages(self):
        return json.loads((HERE / "fixtures" / "web" / "commons_search_sample.json").read_text(encoding="utf-8"))["query"]["pages"]

    def test_captured_api_response_parses(self):
        recs = [commons.record_from_page(p, "search:x", "search") for p in self.sample_pages()]
        recs = [r for r in recs if r]
        self.assertTrue(recs)
        for r in recs:
            self.assertTrue(r["image_id"].startswith("web-"))
            self.assertNotIn("?", r["direct_file_url"])
            self.assertIn(r["licence_category"], (lc.ELIGIBLE, lc.REVIEW, lc.PROHIBITED))
            self.assertIsNone(r["material_tags"])
            self.assertIsNone(r["site_id"])
            self.assertEqual(r["relevance_review_status"], "pending_human_review")
            self.assertNotIn("<", r["author"] or "")

    def rec(self, **kw):
        d = {"title": "Demolition rubble.jpg", "description": "Pile of concrete and brick debris", "categories": [],
             "mime": "image/jpeg", "width": 1600, "height": 1200, "file_size": 500_000, "date_original": "2019-05-01"}
        d.update(kw)
        return d

    def test_stage1(self):
        ok = relevance.stage1(self.rec())
        self.assertTrue(ok["pass"], ok)
        self.assertEqual(ok["tier"], 1)
        self.assertIn("concrete", ok["topics"])
        for bad in ({"title": "Map of demolition sites.png"}, {"description": "Architectural rendering of a building"},
                    {"mime": "image/svg+xml"}, {"width": 400, "height": 300}, {"date_original": "1944"},
                    {"title": "City skyline.jpg", "description": "A view of the city"},
                    {"width": 6000, "height": 900}, {"title": "Rubble masonry wall.jpg", "description": ""}):
            self.assertFalse(relevance.stage1(self.rec(**bad))["pass"], bad)

    def test_noise_terms_and_categories_are_rejected(self):
        for title in ("The Petronas Towers (1).jpg", "Plastic bag stuck on a branch.jpg", "Scrap metal art 02.jpg",
                      "Teliya Hindu monastery debris.jpg", "Winterdienst 12.jpg", "Scrap on trains.jpg"):
            self.assertFalse(relevance.stage1(self.rec(title=title))["pass"], title)
        for cat in ("Scrap metal sculptures", "Cantilever skip trucks", "Junk art"):
            self.assertFalse(relevance.stage1(self.rec(categories=[cat]))["pass"], cat)
        self.assertTrue(relevance.stage1(self.rec(categories=["Construction debris", "Demolition in Cartagena"]))["pass"])

    def test_no_control_characters_in_sources(self):
        for f in (HERE.parent / "web_acquisition").glob("*.py"):
            self.assertFalse([c for c in f.read_bytes() if c < 32 and c not in (9, 10, 13)], f.name)

    def test_india_evidence(self):
        ev = relevance.india_evidence
        self.assertEqual(ev("Debris in Delhi.jpg", "", [], None, None), ["description"])
        self.assertEqual(ev("x", "", ["Buildings in Mumbai"], None, None), ["category"])
        self.assertEqual(ev("x", "Demolition in Pune, India", [], 18.52, 73.85), ["description", "coordinates"])
        self.assertEqual(ev("Indiana demolition", "West Indian quarter", [], None, None), [])
        self.assertEqual(ev("Indian restaurant demolition in Delhi style", "", [], 51.5, -0.1), [])  # coords win
        self.assertEqual(ev("x", "", [], 28.6, 77.2), ["coordinates"])
        self.assertEqual(ev("x", "", [], None, None), [])


class FakeResponse:
    def __init__(self, status=200, content=b"", headers=None, text=""):
        self.status_code, self.content, self.headers, self.text = status, content, headers or {}, text


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        return self.responses.pop(0)


class ClientTests(unittest.TestCase):
    def test_robots_hosts_and_zenodo_rules(self):
        c = wa.Client(session=FakeSession([]), sleep=lambda s: None)
        self.assertTrue(c.allowed("https://commons.wikimedia.org/w/api.php?action=query"))
        self.assertTrue(c.allowed("https://zenodo.org/records/1/export/json"))
        self.assertTrue(c.allowed("https://zenodo.org/api/records/1/files/a.zip/content"))
        for url in ("https://zenodo.org/api/records/1", "https://zenodo.org/search?q=x",
                    "https://zenodo.org/api/records/1/files-archive", "https://www.flickr.com/photos/x",
                    "https://images.google.com/x", "http://zenodo.org/records/1"):
            self.assertFalse(c.allowed(url), url)
        self.assertNotIn("@", wa.USER_AGENT)
        self.assertNotIn("CORE", wa.USER_AGENT)

    def test_retry_after_and_refusal(self):
        waits = []
        s = FakeSession([FakeResponse(429, headers={"Retry-After": "7"}), FakeResponse(200)])
        c = wa.Client(session=s, sleep=waits.append)
        self.assertEqual(c.get("https://zenodo.org/records/1/export/json").status_code, 200)
        self.assertIn(7.0, waits)
        for status in (403, 401):
            s = FakeSession([FakeResponse(status), FakeResponse(200)])
            with self.assertRaises(wa.Refused):
                wa.Client(session=s, sleep=lambda x: None).get("https://zenodo.org/records/1")
            self.assertEqual(len(s.calls), 1)                                          # never retried
        with self.assertRaises(wa.Refused):
            wa.Client(session=FakeSession([]), sleep=lambda x: None).get("https://example.org/a")

    def test_error_pages_are_logged_without_ip_addresses(self):
        msg = wa.scrub("<style>a{}</style><p>429 Too Many Requests IP address: 2001:db8:1:2:3:4:5:6 or 203.0.113.9</p>")
        self.assertNotIn("2001:db8", msg)
        self.assertNotIn("203.0.113.9", msg)
        self.assertIn("429 Too Many Requests", msg)

    def test_contact_only_goes_to_wikimedia(self):
        old = os.environ.get(wa.CONTACT_ENV)
        os.environ[wa.CONTACT_ENV] = "https://example.org/operator"
        try:
            self.assertIn("https://example.org/operator", wa.user_agent("upload.wikimedia.org"))
            self.assertEqual(wa.user_agent("zenodo.org"), wa.USER_AGENT)
        finally:
            os.environ.pop(wa.CONTACT_ENV) if old is None else os.environ.__setitem__(wa.CONTACT_ENV, old)
        self.assertNotIn("http", wa.USER_AGENT)

    def test_repository_rows_carry_no_email(self):
        row = report.public_row({"author": "A Person person@example.com", "credit": "x (at) y.org", "n": 1})
        self.assertNotIn("@", row["author"])
        self.assertIn("A Person", row["author"])
        self.assertEqual(row["n"], 1)

    def test_range_reader_lists_a_zip(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("a/1.txt", "x" * 5000)
            z.writestr("a/2.txt", "y" * 10)
        data = buf.getvalue()

        class Ranged:
            def get(self, url, headers=None, **kw):
                a, b = map(int, headers["Range"][6:].split("-"))
                return FakeResponse(206, data[a:b + 1])

        r = zenodo.RangeReader(Ranged(), "u", len(data), block=64)
        zf = zipfile.ZipFile(r)
        self.assertEqual(zf.namelist(), ["a/1.txt", "a/2.txt"])
        self.assertEqual(zf.read("a/2.txt"), b"y" * 10)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wa-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._env = os.environ.get("CORE_DATA_ROOT")
        os.environ["CORE_DATA_ROOT"] = str(self.tmp)
        self.addCleanup(lambda: os.environ.__setitem__("CORE_DATA_ROOT", self._env) if self._env else
                        os.environ.pop("CORE_DATA_ROOT", None))
        self.root = wa.acq_root()
        rng = np.random.default_rng(3)
        self.blobs, self.rows = {}, []
        for k, cat in enumerate([lc.ELIGIBLE, lc.ELIGIBLE, lc.REVIEW, lc.PROHIBITED]):
            arr = (rng.random((60, 80, 3)) * 255).astype("uint8")
            if k == 1:
                arr = first.copy()
                arr[0:3, 0:3] = 0                                                      # near duplicate of image 0
            else:
                first = arr if k == 0 else first
            b = io.BytesIO()
            Image.fromarray(arr).resize((800, 600), Image.Resampling.NEAREST).save(b, "PNG")
            data = b.getvalue()
            url = f"https://upload.wikimedia.org/wikipedia/commons/a/{k}.png"
            self.blobs[url] = data
            self.rows.append({"image_id": f"web-{k:016x}", "title": f"Demolition rubble {k}.png", "author": f"a{k}",
                              "licence_category": cat, "licence_id": "x", "mime": "image/png", "direct_file_url": url,
                              "source_page_url": "https://commons.wikimedia.org/wiki/File:x", "india_evidence": [],
                              "source_sha1": hashlib.sha1(data).hexdigest(), "file_size": len(data),
                              "search_queries": ["q"], "stage1": {"pass": True, "topics": ["mixed_debris"], "tier": 1,
                                                                 "disaster": False, "mentions_people": False}})
        blobs = self.blobs

        class Media:
            sleep = staticmethod(lambda s: None)

            def get(self, url, **kw):
                return FakeResponse(200, blobs[url])

        self.client = Media()

    def test_download_routes_verifies_and_never_overwrites(self):
        stats = dl.fetch(self.rows, self.root, None, client=self.client)
        self.assertEqual(stats["downloaded"], 3)
        self.assertEqual(len(list((self.root / "originals").iterdir())), 2)
        self.assertEqual(len(list((self.root / "quarantine" / "files").iterdir())), 1)
        self.assertFalse((self.root / "metadata" / "records" / "web-0000000000000003.json").exists())  # prohibited
        with self.assertRaises(ValueError):
            dl.target_dir(self.root, lc.PROHIBITED)
        rec = self.root / "metadata" / "records" / "web-0000000000000000.json"
        before = rec.read_bytes()
        self.assertEqual(dl.fetch(self.rows, self.root, None, client=self.client)["exists"], 3)
        self.assertEqual(rec.read_bytes(), before)
        self.assertEqual(dl.verify(self.root), [])
        f = next((self.root / "originals").iterdir())
        f.write_bytes(b"changed")
        self.assertEqual(len(dl.verify(self.root)), 1)

    def test_corrupt_or_mismatched_download_is_rejected(self):
        bad = dict(self.rows[0], source_sha1="0" * 40)
        self.assertEqual(dl.acquire(self.client, self.root, bad)[0], "failed")
        junk = b"not an image"
        url = "https://upload.wikimedia.org/wikipedia/commons/a/junk.png"
        self.blobs[url] = junk
        bad = dict(self.rows[0], direct_file_url=url, source_sha1=hashlib.sha1(junk).hexdigest(), file_size=len(junk))
        self.assertEqual(dl.acquire(self.client, self.root, bad)[0], "failed")
        self.assertEqual(list((self.root / "originals").iterdir()), [])

    def test_selection_caps_one_author_and_series(self):
        rows = [dict(self.rows[0], image_id=f"web-{i:016x}", source_sha1=str(i), title=f"Rubble {i}.jpg",
                     author="same") for i in range(40)]
        self.assertEqual(len(dl.select(rows, lc.ELIGIBLE, 500)), dl.PER_SERIES)

    def test_duplicates_review_manifest_and_sheets(self):
        dl.fetch(self.rows, self.root, None, client=self.client)
        work = self.tmp / "work"
        q = dedup.describe(next((self.root / "originals").glob("web-0000000000000000.png")))
        (work / "codd" / "v3").mkdir(parents=True)
        (work / "codd" / "v3" / "inventory.jsonl").write_text(json.dumps(
            {"is_image": True, "decode_ok": True, "path": "r.jpg", "sha256": "0", "phash": f"{q['phash']:016x}",
             "dhash": f"{q['dhash']:016x}"}) + "\n", encoding="utf-8")
        res = dedup.run(self.root, work)
        self.assertEqual(res["images"], 3)
        self.assertEqual(res["exact_duplicate_groups"], [])
        self.assertEqual(res["similarity_groups"], [["web-0000000000000000", "web-0000000000000001"]])
        self.assertTrue(res["against_existing"]["codd/v3"]["pairs"])
        self.assertEqual(res["against_existing"]["cdw-seg/v1"]["status"], "inventory not found; not checked")
        rows = review.rows(self.root)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["relevance_review_status"] == "pending_human_review" and r["material_tags"] == "" and
                            r["relevance_decision"] == "" for r in rows))
        review.write_manifest(self.root)
        with self.assertRaises(SystemExit):
            review.write_manifest(self.root)
        names = review.sheets(self.root)
        self.assertTrue(any(n.startswith("eligible_") for n in names) and any(n.startswith("quarantine_") for n in names))
        self.assertEqual(dl.verify(self.root), [])                                      # originals untouched


if __name__ == "__main__":
    unittest.main()
