"""Pinned pretrained-weight provenance, download and verification.

Only the approved DINOv2-S files are fetched, over plain HTTPS from the pinned revision, into
$CORE_DATA_ROOT/models/<repo>/<revision>/ (never a Hugging Face cache, never inside the repo).
Every file is verified: model.safetensors by SHA-256, the JSON files by their git blob id
(sha1 of b"blob <len>\\0" + bytes), as listed by the Hub API for that revision.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .paths import core_data_root


@dataclass(frozen=True)
class PinnedFile:
    name: str
    size: int
    sha256: str | None = None      # LFS files
    git_blob_sha1: str | None = None  # small files stored in git


@dataclass(frozen=True)
class PinnedModel:
    repo: str
    revision: str                       # canonical revision (recorded in provenance and cache keys)
    files: tuple[PinnedFile, ...]
    licence: dict
    storage_revision: str | None = None  # directory name of the verified local copy, if downloaded earlier

    @property
    def checkpoint(self) -> PinnedFile:
        return next(f for f in self.files if f.name == "model.safetensors")


DINOV2_SMALL = PinnedModel(
    repo="facebook/dinov2-small",
    revision="ed25f3a31f01632728cabb09d1542f84ab7b0056",          # canonical (Apache-2.0 card metadata)
    storage_revision="150c8e7bb7cef2d30ec31b13a517af14840ee3f7",  # original download; files byte-identical
    files=(
        PinnedFile("config.json", 547, git_blob_sha1="5664b325e6258d3960fad8c4c1cff958f3cc2272"),
        PinnedFile("preprocessor_config.json", 436, git_blob_sha1="ff5b47c2edcd1d3556d63c01a65d93b58b9efce1"),
        PinnedFile("model.safetensors", 88249960,
                   sha256="ae1e99fcefd534ed978cdeb8326f08030c96e28b7a81ffcbc98a857c84d14be1"),
    ),
    licence={
        "effective": "Apache-2.0 (per upstream statement; commercial legal clearance NOT independently established)",
        "canonical_revision_model_card_tag": "apache-2.0",
        "basis": "facebookresearch/dinov2 README: 'DINOv2 code and model weights are released under the Apache "
                 "License 2.0'; LICENSE file Apache-2.0 (checked 2026-12-03)",
        "pinned_revision_model_card_tag": "cc-by-nc-4.0",
        "later_revision": {"sha": "ed25f3a31f01632728cabb09d1542f84ab7b0056", "date": "2023-09-06",
                           "change": "README.md only", "model_card_tag": "apache-2.0"},
        "files_identical_across_revisions": True,
        "note": "Pinned card tag predates the README-only relicensing update; weights/config blobs are identical. "
                "Recorded, not resolved; review before commercial use.",
    },
)


def git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def sha256_file(path: Path, bufsize: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(bufsize):
            h.update(chunk)
    return h.hexdigest()


def model_dir(model: PinnedModel = DINOV2_SMALL) -> Path:
    return core_data_root() / "models" / model.repo.replace("/", "__") / (model.storage_revision or model.revision)


class WeightVerificationError(RuntimeError):
    pass


def verify_file(path: Path, spec: PinnedFile) -> dict:
    if not path.exists():
        raise WeightVerificationError(f"missing {path.name}")
    size = path.stat().st_size
    if size != spec.size:
        raise WeightVerificationError(f"{spec.name}: size {size} != pinned {spec.size}")
    rec = {"file": spec.name, "bytes": size}
    if spec.sha256:
        got = sha256_file(path)
        if got != spec.sha256:
            raise WeightVerificationError(f"{spec.name}: sha256 {got} != pinned {spec.sha256}")
        rec["sha256"] = got
    if spec.git_blob_sha1:
        got = git_blob_sha1(path.read_bytes())
        if got != spec.git_blob_sha1:
            raise WeightVerificationError(f"{spec.name}: git blob {got} != pinned {spec.git_blob_sha1}")
        rec["git_blob_sha1"] = got
        rec["sha256"] = sha256_file(path)
    return rec


def verify_all(model: PinnedModel = DINOV2_SMALL, directory: Path | None = None) -> list[dict]:
    d = directory or model_dir(model)
    return [verify_file(d / f.name, f) for f in model.files]


def download(model: PinnedModel = DINOV2_SMALL, directory: Path | None = None) -> list[dict]:
    """Fetch only the pinned files; verify each before it is moved into place."""
    d = directory or model_dir(model)
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for f in model.files:
        final = d / f.name
        if final.exists():
            out.append(verify_file(final, f))  # already present: verify, never overwrite silently
            continue
        url = f"https://huggingface.co/{model.repo}/resolve/{model.revision}/{f.name}"
        tmp = d / (f.name + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "core-e2-weights"})
        with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as w:
            while chunk := r.read(1 << 20):
                w.write(chunk)
        try:
            rec = verify_file(tmp, f)
        except WeightVerificationError:
            tmp.unlink(missing_ok=True)
            raise
        os.replace(tmp, final)
        out.append(rec)
    (d / "PROVENANCE.json").write_text(json.dumps({
        "repo": model.repo, "revision": model.revision, "files": out, "licence": model.licence,
        "source": f"https://huggingface.co/{model.repo}/tree/{model.revision}",
    }, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return out


def record_canonical_revision(model: PinnedModel = DINOV2_SMALL, evidence: dict | None = None) -> dict:
    """Verify the local files and rewrite PROVENANCE.json (atomically) to name the canonical revision,
    embedding the original download record unchanged. Never downloads."""
    d = model_dir(model)
    files = verify_all(model, d)
    prov_path = d / "PROVENANCE.json"
    original = json.loads(prov_path.read_text("utf-8")) if prov_path.exists() else None
    if original and "original_download" in original:  # already canonicalised: keep the first original record
        original = original["original_download"]
    rec = {
        "repo": model.repo, "canonical_revision": model.revision,
        "canonical_source": f"https://huggingface.co/{model.repo}/tree/{model.revision}",
        "storage_revision": model.storage_revision, "files_verified": files, "licence": model.licence,
        "canonical_revision_evidence": evidence or {},
        "original_download": original,
    }
    tmp = prov_path.with_suffix(".json.part")
    tmp.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, prov_path)
    return rec
