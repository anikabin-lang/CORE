"""Summaries and Git-safe metadata for the web acquisition.

    python datasets/tools/web_acquisition/report.py summary     # reports/summary.json (printed)
    python datasets/tools/web_acquisition/report.py repo        # datasets/manifests/public/web-commons/v0.1/
Repository files hold licence and attribution metadata only: no media, coordinates or descriptions.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import licence  # noqa: E402
import review  # noqa: E402
import wa_common as wa  # noqa: E402

REPO_DIR = Path(__file__).resolve().parents[2] / "manifests" / "public" / "web-commons" / "v0.1"
ATTRIBUTION_KEYS = ("image_id", "source_platform", "source_page_id", "title", "source_page_url", "direct_file_url",
                    "author", "attribution", "credit", "licence_id", "licence_version", "licence_name", "licence_url",
                    "licence_category", "retrieved_utc", "sha256", "source_sha1", "file_size", "mime", "india_evidence")


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+\s*(@|\(at\)|\[at\])\s*[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def public_row(r: dict) -> dict:
    """Attribution metadata for Git: e-mail addresses are removed (the external record keeps the source text)."""
    return {k: EMAIL.sub("[e-mail removed]", v) if isinstance(v, str) else v for k, v in r.items()}


def registry(root: Path) -> dict:
    """Machine-readable licence registry of EVERY candidate, plus rejected records with reasons (external only)."""
    cand = list(wa.read_jsonl(root / "manifests" / "candidates.jsonl"))
    acquired = {r["image_id"]: r["retrieved_utc"] for r in review.records(root)}
    keys = ("image_id", "source_platform", "source_page_id", "source_page_url", "author", "licence_name", "licence_id",
            "licence_version", "licence_url", "licence_category", "licence_reasons", "discovered_utc")
    wa.write_jsonl(root / "licenses" / "registry.jsonl",
                   [{k: r.get(k) for k in keys} | {"acquired_utc": acquired.get(r["image_id"])} for r in cand])
    rejected = [{"image_id": r["image_id"], "source_page_url": r["source_page_url"],
                 "licence_category": r["licence_category"], "stage1_reasons": r["stage1"]["reasons"]}
                for r in cand if not r["stage1"]["pass"] or r["licence_category"] == licence.PROHIBITED]
    wa.write_jsonl(root / "rejected" / "rejected_records.jsonl", rejected)
    return {"registry": len(cand), "rejected": len(rejected)}


def summary(root: Path) -> dict:
    cand = list(wa.read_jsonl(root / "manifests" / "candidates.jsonl"))
    recs = review.records(root)
    passed = [r for r in cand if r["stage1"]["pass"]]
    count = lambda rs, key: dict(Counter(key(r) for r in rs).most_common())          # noqa: E731
    out = {"candidates": len(cand), "candidates_by_licence_category": count(cand, lambda r: r["licence_category"]),
           "candidates_by_licence": count(cand, lambda r: r["licence_id"]),
           "stage1_pass_by_category": count(passed, lambda r: r["licence_category"]),
           "stage1_rejected": len(cand) - len(passed),
           "stage1_reasons": dict(Counter(x.split(":")[0] for r in cand for x in r["stage1"]["reasons"]).most_common(12)),
           "downloaded": len(recs), "downloaded_by_category": count(recs, lambda r: r["licence_category"]),
           "downloaded_licences": {c: count([r for r in recs if r["licence_category"] == c], lambda r: r["licence_id"])
                                   for c in (licence.ELIGIBLE, licence.REVIEW)},
           "bytes": {c: sum(r["file_size"] for r in recs if r["licence_category"] == c)
                     for c in (licence.ELIGIBLE, licence.REVIEW)},
           "keyword_topics_eligible": dict(Counter(t for r in recs if r["licence_category"] == licence.ELIGIBLE
                                                   for t in r["stage1"]["topics"]).most_common()),
           "disaster_or_conflict": sum(r["stage1"]["disaster"] for r in recs),
           "authors": len({r.get("author") for r in recs}),
           "india_candidates": count([r for r in cand if r["india_evidence"]], lambda r: "+".join(r["india_evidence"])),
           "india_downloaded": {c: count([r for r in recs if r["licence_category"] == c and r["india_evidence"]],
                                         lambda r: "+".join(r["india_evidence"]))
                                for c in (licence.ELIGIBLE, licence.REVIEW)}}
    (root / "reports" / "summary.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def repo(root: Path) -> int:
    recs = review.records(root)
    rows = [public_row({k: r.get(k) for k in ATTRIBUTION_KEYS} | {"relevance_review_status": "pending_human_review",
                                                                 "relative_path": r["relative_path"]}) for r in recs]
    REPO_DIR.mkdir(parents=True, exist_ok=True)
    wa.write_jsonl(REPO_DIR / "manifest.jsonl", sorted(rows, key=lambda x: x["image_id"]))
    return len(rows)


if __name__ == "__main__":
    r = wa.acq_root()
    if sys.argv[1] == "summary":
        print(json.dumps(summary(r), indent=1, ensure_ascii=False))
    elif sys.argv[1] == "registry":
        print(registry(r))
    else:
        print("rows", repo(r))
