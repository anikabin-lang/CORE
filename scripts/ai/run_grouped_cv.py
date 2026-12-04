"""Grouped 5-fold cross-validation of the E2 configuration on the frozen development snapshot.

    python scripts/ai/run_grouped_cv.py folds    # freeze folds.json (trains nothing)
    python scripts/ai/run_grouped_cv.py bundle   # source and environment bundle
    python scripts/ai/run_grouped_cv.py run      # features, harness check, five folds

Needs CORE_DATA_ROOT and E2's CPU environment. Outputs: `$CORE_DATA_ROOT/runs/grouped-cv-e2-v0.1/`.
There is no test option. While `folds` and `run` work, any Python-level file open under the data root
outside the allowed folders stops the process; the source dataset is not an allowed folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))
sys.path.insert(0, str(REPO / "scripts" / "ai"))

from experiments import e2, grouped_cv, records  # noqa: E402
from experiments.paths import core_data_root  # noqa: E402
from segdata.build import _phash_functions  # noqa: E402
from train_on_snapshot import E2_ENVIRONMENT  # noqa: E402

PROTOCOL = REPO / "docs" / "03-ai-and-data" / "GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.md"
REVIEW = REPO / "datasets" / "manifests" / "public" / "cdw-seg" / "v1" / "review" / "visual_pair_review.json"
SOURCES = ("ml/experiments", "ml/evaluation", "ml/segdata", "ml/tests", "scripts/ai",
           "datasets/mappings/cdw-seg-v1.yaml", "datasets/tools/make_splits.py", "datasets/tools/duplicates.py",
           "docs/03-ai-and-data/GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.md")


def seal(data_root: Path, opened: set[str]) -> None:
    """Refuse opens under the data root outside these folders; record every open."""
    root = os.path.normcase(str(data_root.resolve())) + os.sep
    allowed = tuple(os.path.normcase(str(data_root.resolve() / p)) + os.sep for p in (
        "datasets/CORE_CDW_SEGMENTATION_v1.0", f"runs/{grouped_cv.EXPERIMENT_DIR}", "models", "cache/core/e2",
        f"runs/e2/{grouped_cv.HISTORICAL_RUN}"))

    def hook(event, args):
        if event == "open" and args and isinstance(args[0], (str, os.PathLike)):
            p = os.path.normcase(os.path.abspath(os.fspath(args[0])))
            opened.add(p)
            if p.startswith(root) and not p.startswith(allowed):
                raise PermissionError(f"outside the sealed development data: {p}")

    sys.addaudithook(hook)


def bundle(out: Path) -> None:
    dest = out / "source-bundle"
    dest.mkdir()
    for rel in SOURCES:
        src = REPO / rel
        files = [src] if src.is_file() else [p for p in src.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        for p in files:
            target = dest / "src" / p.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)

    def text(name: str, *cmd: str) -> None:
        r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        (dest / name).write_text(r.stdout, encoding="utf-8")

    text("git-head.txt", "git", "rev-parse", "HEAD", "origin/main")
    text("git-status.txt", "git", "status", "--porcelain=v1", "--branch", "--untracked-files=all")
    text("git-tracked-changes.patch", "git", "diff")
    text("git-upstream-commits.txt", "git", "log", "--oneline", "HEAD..origin/main")
    text("git-upstream-files.txt", "git", "diff", "--name-status", "HEAD...origin/main")
    text("pip-freeze.txt", sys.executable, "-m", "pip", "freeze")
    text("verify-weights.json", sys.executable, "scripts/ai/run_e2.py", "verify-weights")
    snap = core_data_root() / "datasets" / "CORE_CDW_SEGMENTATION_v1.0"
    cfg = grouped_cv.config()
    from dataclasses import asdict
    (dest / "configuration.json").write_text(grouped_cv.dumps({
        "config": asdict(cfg), "environment": records.environment(), "snapshot_id": grouped_cv.SNAPSHOT_ID,
        "snapshot_checksums_sha256": e2.sha256_file(snap / "checksums.sha256"),
        "folds_sha256": e2.sha256_file(out / "folds.json"), "utc": records.utc_now()}), encoding="utf-8")
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(dest).as_posix()}\n"
                   for p in sorted(dest.rglob("*")) if p.is_file())
    (dest / "SHA256SUMS").write_text(sums, encoding="utf-8", newline="\n")
    print(f"bundle: {dest} ({sums.count(chr(10))} files)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["folds", "bundle", "run"])
    a = ap.parse_args(argv)
    root = core_data_root()
    out = root / "runs" / grouped_cv.EXPERIMENT_DIR
    out.mkdir(parents=True, exist_ok=True)
    env = records.environment()
    drift = {k: [env[k], v] for k, v in E2_ENVIRONMENT.items() if env[k] != v}
    if drift:
        print(f"environment differs from E2 (found, expected): {drift}", file=sys.stderr)
        return 2
    if a.command == "bundle":
        bundle(out)
        return 0
    opened: set[str] = set()
    seal(root, opened)
    folds_file = out / "folds.json"
    if a.command == "folds":
        if folds_file.exists():
            print("folds.json is frozen already; it is never overwritten", file=sys.stderr)
            return 2
        data = grouped_cv.Data(root / "datasets" / "CORE_CDW_SEGMENTATION_v1.0")
        ph, dh = _phash_functions()
        hashes = {}
        for sid in data.ids:
            img, _ = data.raw(sid)
            hashes[sid] = (ph(img), dh(img))
        plan = grouped_cv.build_folds(data, hashes, json.loads(REVIEW.read_text("utf-8"))["same_scene"])
        folds_file.write_text(grouped_cv.dumps(plan), encoding="utf-8", newline="\n")
        print(json.dumps({"folds_sha256": e2.sha256_file(folds_file), "checks": plan["checks"],
                          "adjacency": plan["diagnostic_filename_adjacency"]}, indent=1))
        for f in plan["folds"]:
            s = f["held_out_support"]
            print(f"fold {f['fold']}: held {len(f['held_out_ids'])} train {len(f['train_ids'])} groups {len(f['groups'])} "
                  f"dup pairs {len(f['duplicate_pairs'])} " +
                  " ".join(f"{c[:6]}={s[c]['images']}/{s[c]['groups']}" for c in grouped_cv.MATERIALS))
        return 0
    digest = e2.sha256_file(folds_file)
    if not PROTOCOL.is_file() or digest not in PROTOCOL.read_text("utf-8"):
        print("the protocol must exist and name the SHA-256 of folds.json before training", file=sys.stderr)
        return 2
    manifest = (out / "source-bundle" / "SHA256SUMS").read_text("utf-8")
    changed = [line.split("  ", 1)[1] for line in manifest.splitlines()
               if line.split("  ", 1)[1].startswith("src/")
               and e2.sha256_file(REPO / line.split("  ", 1)[1][4:]) != line.split("  ", 1)[0]]
    if changed:
        print(f"source differs from the bundle: {changed}", file=sys.stderr)
        return 2
    run_dir = records.make_run_dir(out, records.new_run_id("CV"))
    try:
        rec = grouped_cv.run(root, folds_file, run_dir)
    finally:
        (run_dir / "opened-files.txt").write_text("\n".join(sorted(opened)) + "\n", encoding="utf-8")
    print(json.dumps({"run_dir": str(run_dir), "status": rec["status"], "seconds": rec["duration_seconds"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
