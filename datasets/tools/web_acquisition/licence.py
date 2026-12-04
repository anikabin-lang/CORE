"""Conservative licence classifier. Input: source-declared licence fields. Output category:

  eligible_for_research_training   CC0, public domain with an identified source, CC BY (any version) with an author
  requires_legal_review            CC BY-SA, GFDL, other open licences not in the list above, personality/trademark
                                   restrictions, review/deletion flags, conflicting or incomplete information
  prohibited_or_unverified         NC, ND, all rights reserved, fair use, unknown or missing

Never upgrades on doubt: every ambiguity moves towards review or exclusion. Not legal advice.
"""
from __future__ import annotations

import re
from typing import Any

ELIGIBLE, REVIEW, PROHIBITED = "eligible_for_research_training", "requires_legal_review", "prohibited_or_unverified"

_CC = re.compile(r"^cc[ -]?(by(?:[ -](?:nc|nd|sa))*)(?:[ -](\d\.\d))?(?:[ -]([a-z]{2}|igo|scotland))?$", re.I)
_FLAG_CATS = re.compile(
    r"deletion request|copyright violation|possible copyright|without a licen|no machine-readable (licen|source|author)|"
    r"missing (source|author|permission|licen)|licen[cs]e review needed|review (needed|failed)|failed .*review|"
    r"unreviewed|disputed|permission (pending|needed)|media without|fair use|check needed|"
    r"need(s|ing) (human )?review|requiring review|(vrt|otrs).*pending", re.I)
_SHARE_CATS = re.compile(r"^(cc[- ]by[- ]sa|gfdl|self-published work.*gfdl|license migration)", re.I)
_NC_ND_CATS = re.compile(r"\bcc[- ]by(-[a-z]{2})*-(nc|nd)\b|non-?commercial", re.I)


def parse_cc(short: str) -> tuple[str, str | None, str | None] | None:
    m = _CC.match(" ".join(short.strip().split()))
    if not m:
        return None
    return "-".join(re.split(r"[ -]", m.group(1).upper())), m.group(2), m.group(3)


def classify(*, short_name: str | None, url: str | None = None, restrictions: str | None = None,
             categories: list[str] | tuple = (), author: str | None = None, credit: str | None = None,
             attribution: str | None = None) -> dict[str, Any]:
    short = (short_name or "").strip()
    low = short.lower()
    url_l = (url or "").lower()
    cats = [c.split(":", 1)[-1] for c in categories]
    out: dict[str, Any] = {"licence_id": None, "licence_version": None, "reasons": []}

    def done(cat: str, why: str, lid: str | None = None, ver: str | None = None) -> dict[str, Any]:
        out.update(category=cat, licence_id=lid or out["licence_id"], licence_version=ver or out["licence_version"])
        out["reasons"].append(why)
        return out

    if not short:
        return done(PROHIBITED, "no licence stated")
    if re.search(r"all rights reserved|fair use|non-?free|copyrighted free use provided", low):
        return done(PROHIBITED, f"not an open licence: {short}", "proprietary")
    cc = parse_cc(short)
    if low.startswith("cc0") or "publicdomain/zero" in url_l:
        base, lid, ver = ELIGIBLE, "CC0-1.0", "1.0"
    elif cc:
        kind, ver, port = cc
        lid = "CC-" + kind + (f"-{ver}" if ver else "") + (f"-{port.upper()}" if port else "")
        if "NC" in kind or "ND" in kind:
            return done(PROHIBITED, "non-commercial or no-derivatives terms", lid, ver)
        if "SA" in kind:
            return done(REVIEW, "share-alike: legal review before training or redistribution", lid, ver)
        if not ver:
            return done(REVIEW, "CC licence version not stated", lid)
        base = ELIGIBLE
    elif low.startswith(("public domain", "pd-", "pd ")) or low == "pd":
        base, lid, ver = ELIGIBLE, "public-domain", None
    elif low.startswith(("gfdl", "fal", "free art", "ogl", "godl", "attribution", "no restrictions", "copyleft")):
        return done(REVIEW, f"licence outside the automatic list: {short}", short)
    else:
        return done(PROHIBITED, f"unrecognised licence: {short}", short)
    out.update(licence_id=lid, licence_version=ver)

    if re.search(r"by-(nc|nd)|/by-nc|/by-nd", url_l):
        return done(PROHIBITED, "licence URL says NC/ND, contradicting the name")
    if "by-sa" in url_l:
        return done(REVIEW, "licence URL says share-alike, contradicting the name")
    if lid.startswith("CC-BY") and url_l and "/licenses/by/" not in url_l:
        return done(REVIEW, "licence URL does not match a CC BY deed")
    if lid.startswith("CC-BY") and not url_l:
        return done(REVIEW, "no licence URL for a CC BY file")
    if any(c.lower().startswith("flickr images uploaded by flickr upload bot") for c in cats) and \
            not any(re.search(r"flickr(reviewr| images reviewed)|images reviewed by", c, re.I) for c in cats):
        return done(REVIEW, "Flickr bot import without a recorded licence review")
    if (restrictions or "").strip():
        return done(REVIEW, f"source records restrictions: {restrictions.strip()}")
    flagged = [c for c in cats if _FLAG_CATS.search(c)]
    if flagged:
        return done(REVIEW, "flagged categories: " + "; ".join(flagged[:3]))
    if any(_NC_ND_CATS.search(c) for c in cats):
        return done(REVIEW, "a category mentions NC/ND (mixed licensing)")
    if any(_SHARE_CATS.search(c) for c in cats):
        return done(REVIEW, "dual or migrated licensing that includes share-alike/GFDL")
    if lid.startswith("CC-BY") and not ((author or "").strip() or (attribution or "").strip()):
        return done(REVIEW, "CC BY without an author or attribution line: obligation cannot be met")
    if lid == "public-domain" and not ((author or "").strip() or (credit or "").strip()):
        return done(REVIEW, "public domain claimed without any author or source (provenance unverified)")
    return done(base, "licence and attribution fields present")
