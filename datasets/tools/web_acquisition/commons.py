"""Wikimedia Commons adapter (official Action API) and metadata collector. Metadata only; downloads nothing.

    python datasets/tools/web_acquisition/commons.py collect [--max-per-query 150]
Writes manifests/candidates.jsonl (one record per Commons file page) and metadata/commons_raw.jsonl.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import licence  # noqa: E402
import relevance  # noqa: E402
import wa_common as wa  # noqa: E402

API = "https://commons.wikimedia.org/w/api.php"
CATEGORIES = [   # (category, follow one level of subcategories)
    ("Construction and demolition waste", True), ("Demolition debris", True), ("Construction waste", True),
    ("Rubble", True), ("Debris", False), ("Demolition", False), ("Building demolition", True),
    ("Demolition of buildings", False), ("Brick rubble", True), ("Concrete rubble", True), ("Concrete recycling", True),
    ("Construction and demolition waste recycling", True), ("Recycling centres", False), ("Recycling facilities", False),
    ("Materials recovery facilities", True), ("Waste sorting facilities", False), ("Skips (containers)", True),
    ("Dumpsters", False), ("Scrap metal", True), ("Rebar", True), ("Wood waste", True), ("Glass waste", False),
    ("Plastic waste", False), ("Autoclaved aerated concrete", True), ("Fly ash bricks", True), ("Brick stacks", False),
    ("Broken bricks", True), ("Broken tiles", True), ("Roof tile stacks", False), ("Architectural salvage", True),
    ("Reclaimed building materials", True), ("Demolitions in India", True), ("Rubble in India", True),
    ("Waste in India", False), ("Construction in India", False), ("Bricks in India", False), ("Recycling in India", True),
]
SEARCHES = [
    "construction debris", "demolition waste", "construction waste", "demolition rubble", "concrete rubble",
    "brick rubble", "pile of bricks demolition", "demolition site debris", "building demolition rubble",
    "recycling facility construction", "construction waste sorting", "C&D waste", "construction material recovery",
    "skip full of rubble", "dumpster construction debris", "truck load rubble", "scrap metal demolition",
    "rebar demolished concrete", "demolished reinforced concrete", "broken concrete pile", "wood waste demolition",
    "broken tiles pile", "broken glass demolition", "PVC pipes waste construction", "gypsum plasterboard waste",
    "aerated concrete blocks pile", "fly ash bricks", "salvaged building materials", "reclaimed doors salvage yard",
    "reclaimed bricks stack", "construction waste India", "demolition India debris", "rubble Delhi", "demolition Delhi",
    "debris Mumbai demolition", "demolition Bangalore rubble", "bricks India construction site", "malba Delhi",
    "Kota stone", "vitrified tiles waste", "brick kiln India bricks stack", "recycling India construction material",
    "scrap yard India steel", "mortar plaster debris", "fibre cement sheets pile",
]


def strip_html(s: str | None) -> str | None:
    if s is None:
        return None
    t = re.sub(r"<[^>]+>", " ", str(s))
    t = " ".join(html.unescape(t).split())
    return t or None


def record_from_page(page: dict, query: str, method: str) -> dict[str, Any] | None:
    ii = (page.get("imageinfo") or [None])[0]
    if not ii or not ii.get("url"):
        return None
    em = ii.get("extmetadata") or {}
    v = lambda k: (em.get(k) or {}).get("value")                                      # noqa: E731
    cats = sorted({c["title"].split(":", 1)[-1] for c in page.get("categories") or []} |
                  {c for c in str(v("Categories") or "").split("|") if c})
    try:
        lat, lon = float(v("GPSLatitude")), float(v("GPSLongitude"))
    except (TypeError, ValueError):
        lat = lon = None
    title = page["title"].split(":", 1)[-1]
    desc = strip_html(v("ImageDescription"))
    author, credit, attribution = strip_html(v("Artist")), strip_html(v("Credit")), strip_html(v("Attribution"))
    lic = licence.classify(short_name=v("LicenseShortName"), url=v("LicenseUrl"), restrictions=v("Restrictions"),
                           categories=cats, author=author, credit=credit, attribution=attribution)
    rec = {
        "image_id": "web-" + hashlib.sha256(f"wikimedia-commons:{page['pageid']}".encode()).hexdigest()[:16],
        "source_platform": "wikimedia-commons", "source_page_id": str(page["pageid"]), "title": title,
        "original_filename": title, "source_page_url": ii.get("descriptionurl"),
        "direct_file_url": ii["url"].split("?", 1)[0], "mime": ii.get("mime"), "width": ii.get("width"),
        "height": ii.get("height"), "file_size": ii.get("size"), "source_sha1": ii.get("sha1"),
        "author": author, "author_raw_html": v("Artist"), "credit": credit, "attribution": attribution,
        "description": desc[:2000] if desc else None, "categories": cats,
        "licence_name": v("LicenseShortName"), "licence_url": v("LicenseUrl"), "licence_usage_terms": v("UsageTerms"),
        "licence_restrictions": v("Restrictions") or None, "licence_id": lic["licence_id"],
        "licence_version": lic["licence_version"], "licence_category": lic["category"],
        "licence_reasons": lic["reasons"], "date_original": strip_html(v("DateTimeOriginal")),
        "location": {"lat": lat, "lon": lon, "source": "commons_file_metadata"} if lat is not None else None,
        "search_queries": [query], "acquisition_method": method, "discovered_utc": wa.utc_now(),
        "site_id": None, "project_id": None, "sequence_id": None, "material_tags": None,
        "relevance_review_status": "pending_human_review",
    }
    rec["india_evidence"] = relevance.india_evidence(title, desc or "", cats, lat, lon)
    rec["stage1"] = relevance.stage1(rec)
    return rec


def _params(**kw) -> dict:
    return {"action": "query", "format": "json", "formatversion": "2", "maxlag": "5", **kw}


FILE_PROPS = {"prop": "imageinfo|categories", "iiprop": "url|size|mime|sha1|extmetadata", "cllimit": "max"}


def pages(client: wa.Client, params: dict, limit: int):
    """Yield pages across continuations, merging split per-page properties."""
    got: dict[int, dict] = {}
    cont: dict = {}
    while True:
        d = client.get(API, params={**params, **cont}).json()
        if "error" in d:
            if d["error"].get("code") == "maxlag":
                client.sleep(10)
                continue
            raise wa.Refused(f"API error: {d['error']}")
        for p in d.get("query", {}).get("pages", []):
            cur = got.setdefault(p["pageid"], p)
            if cur is not p:
                cur["categories"] = (cur.get("categories") or []) + (p.get("categories") or [])
                cur.setdefault("imageinfo", p.get("imageinfo"))
        cont = d.get("continue") or {}
        batch_done = "clcontinue" not in cont
        if not cont or (batch_done and len(got) >= limit):
            break
    yield from got.values()


def subcategories(client: wa.Client, category: str) -> list[str]:
    d = client.get(API, params=_params(list="categorymembers", cmtitle=f"Category:{category}", cmtype="subcat",
                                       cmlimit="50")).json()
    return [m["title"].split(":", 1)[1] for m in d.get("query", {}).get("categorymembers", [])]


def collect(client: wa.Client, root: Path, max_per_query: int) -> list[dict]:
    out: dict[str, dict] = {}
    raw = (root / "metadata" / "commons_raw.jsonl").open("a", encoding="utf-8")
    stats = []

    def add(params: dict, query: str, method: str) -> None:
        n = new = 0
        for p in pages(client, params, max_per_query):
            rec = record_from_page(p, query, method)
            if rec is None:
                continue
            n += 1
            if rec["image_id"] in out:
                out[rec["image_id"]]["search_queries"].append(query)
                continue
            new += 1
            raw.write(json.dumps(p, ensure_ascii=False) + "\n")
            out[rec["image_id"]] = rec
        stats.append({"query": query, "method": method, "returned": n, "new": new})
        print(f"{method:8s} {query!r}: {n} files, {new} new, total {len(out)}", flush=True)

    seen_cats: set[str] = set()
    for cat, deep in CATEGORIES:
        names = [cat] + (subcategories(client, cat)[:25] if deep else [])
        for name in names:
            if name in seen_cats:
                continue
            seen_cats.add(name)
            add(_params(generator="categorymembers", gcmtitle=f"Category:{name}", gcmtype="file", gcmlimit="50",
                        **FILE_PROPS), f"category:{name}", "category")
    for q in SEARCHES:
        add(_params(generator="search", gsrsearch=f"{q} filetype:bitmap", gsrnamespace="6", gsrlimit="50",
                    **FILE_PROPS), f"search:{q}", "search")
    raw.close()
    rows = sorted(out.values(), key=lambda r: r["image_id"])
    wa.write_jsonl(root / "manifests" / "candidates.jsonl", rows)
    wa.write_jsonl(root / "reports" / "query_stats.jsonl", stats)
    return rows


def restage(root: Path) -> list[dict]:
    """Re-apply the stage-1 filter and India evidence to the collected records (no network)."""
    path = root / "manifests" / "candidates.jsonl"
    rows = list(wa.read_jsonl(path))
    for r in rows:
        loc = r.get("location") or {}
        r["india_evidence"] = relevance.india_evidence(r["title"], r["description"] or "", r["categories"],
                                                       loc.get("lat"), loc.get("lon"))
        r["stage1"] = relevance.stage1(r)
        lic = licence.classify(short_name=r["licence_name"], url=r["licence_url"], restrictions=r["licence_restrictions"],
                               categories=r["categories"], author=r["author"], credit=r["credit"],
                               attribution=r["attribution"])
        r.update(licence_id=lic["licence_id"], licence_version=lic["licence_version"],
                 licence_category=lic["category"], licence_reasons=lic["reasons"])
    wa.write_jsonl(path, rows)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["collect", "restage"])
    ap.add_argument("--max-per-query", type=int, default=150)
    a = ap.parse_args(argv)
    root = wa.acq_root()
    rows = restage(root) if a.cmd == "restage" else         collect(wa.Client(root / "logs" / "requests.jsonl"), root, a.max_per_query)
    print(f"candidates: {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
