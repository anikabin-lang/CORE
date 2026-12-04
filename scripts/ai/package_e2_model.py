"""Build the immutable external package of the E2 seed-123 research baseline.

    python scripts/ai/package_e2_model.py [--out DIR]

Copies the verified head from the E2 reproduction run and records everything needed to run it with the
pinned DINOv2-S backbone (referenced and hashed, not copied). Needs CORE_DATA_ROOT. Never overwrites,
downloads nothing and writes nothing inside the repository.
"""
from __future__ import annotations

import argparse
import json
import shutil
import stat
import sys
from dataclasses import asdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from experiments.e2 import E2Config, E2Paths, load_label_space  # noqa: E402
from experiments.paths import core_data_root  # noqa: E402
from experiments.records import environment, utc_now  # noqa: E402
from experiments.weights import DINOV2_SMALL, model_dir, sha256_file, verify_all  # noqa: E402
from inference.render import PALETTE  # noqa: E402

PACKAGE = "core-seg-e2-seed123-repro-v1.0"
RUN = "e2-reproduction-v1.0/e2-20261204T111812Z-1ee8683a"
HEAD_SHA256 = "8ecdf94e7ab1f42f84420778bf10cc8a0e8a047be496bf41a8d205b442ec9af5"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", help=f"default: $CORE_DATA_ROOT/models/{PACKAGE}")
    a = ap.parse_args(argv)
    root = core_data_root()
    run_dir = root / "runs" / RUN
    source = run_dir / "head_selected.safetensors"
    if sha256_file(source) != HEAD_SHA256:
        raise SystemExit("the E2 head does not have the expected SHA-256; nothing written")
    run = json.loads((run_dir / "run.json").read_text("utf-8"))
    taxonomy = json.loads((REPO / "contracts/inference/v1/taxonomy.json").read_text("utf-8"))
    out = Path(a.out) if a.out else root / "models" / PACKAGE
    files = verify_all(DINOV2_SMALL)
    out.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(source, out / "head.safetensors")
    # head output index -> class, in the training run's order
    space = load_label_space(E2Paths.default(E2Config()).mapping_path)
    names = [c.name for c in space.scored]
    expected = run["label_space"]["non_material_scored"] + run["label_space"]["material"]
    if sorted(names) != sorted(expected) or space.version != run["label_space"]["version"]:
        raise SystemExit("the label mapping differs from the one the run recorded")
    classes = [{"index": i, "source_id": c.id, "name": c.name, "role": c.role,
                "colour": list(PALETTE.get(c.name, (90, 90, 90)))} for i, c in enumerate(space.scored)]
    manifest = {
        "name": "core-seg-e2-seed123-repro", "version": "v1.0", "package": PACKAGE, "status": "research_baseline",
        "created_utc": utc_now(),
        "architecture": "frozen DINOv2 ViT-S/14 patch tokens + linear 1x1 convolution (384 -> 9), bilinear upsampling",
        "backbone": {"repo": DINOV2_SMALL.repo, "revision": DINOV2_SMALL.revision,
                     "storage_revision": DINOV2_SMALL.storage_revision, "checkpoint_sha256": DINOV2_SMALL.checkpoint.sha256,
                     "local_dir_relative": model_dir(DINOV2_SMALL).relative_to(root).as_posix(),
                     "files": [asdict(f) for f in DINOV2_SMALL.files], "verified_files": files, "licence": DINOV2_SMALL.licence},
        "head": {"file": "head.safetensors", "sha256": HEAD_SHA256, "parameters": 384 * 9 + 9},
        "preprocessing": run["preprocessing"], "extraction": run["extraction"],
        "taxonomy_version": run["taxonomy_version"],
        "contract_taxonomy": {"id": taxonomy["id"], "version": taxonomy["version"]},
        "classes": classes,
        "input": {"formats": ["JPEG", "PNG", "WEBP"], "colour": "RGB; transparency flattened on white",
                  "orientation": "EXIF orientation applied before inference", "max_pixels": 25_000_000, "batch_size": 1},
        "output": {"mask": "one class per pixel at the input's upright size",
                   "composition_basis": "visible_area_fraction over predicted material pixels (container excluded)",
                   "confidence": "none reported: the softmax values are uncalibrated"},
        "inference_defaults": {"device": "cpu", "dtype": "float32", "low_confidence_threshold": 0.5,
                               "low_confidence_threshold_source": "not used by the service"},
        "environment": environment(),
        "training": {"dataset": f"{run['dataset']['id']}@{run['dataset']['version']}", "split": run["split"]["id"],
                     "run_id": run["run_id"], "seed": run["training"]["seed"],
                     "selected_epoch": run["selection"]["selected_epoch"], "snapshot": "core-cdw-seg-v1.0-97fac8e5448ccca4"},
        "provenance": {"data_licence": "CDW-Seg v1, CC0-1.0, doi:10.6084/m9.figshare.28573229.v1",
                       "backbone_licence": "see backbone.licence; commercial clearance not independently established"},
        "limitations": taxonomy["limitations"] + [
            "Trained on 301 public photographs of skip bins in one city; selected on 65 validation images.",
            "Not evaluated on the sealed test set and not field-validated."],
        "test_split_accessed": False,
    }
    (out / "model.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    (out / "SHA256SUMS").write_text("".join(f"{sha256_file(out / n)}  {n}\n" for n in ("head.safetensors", "model.json")),
                                    encoding="utf-8", newline="\n")
    for p in out.iterdir():
        p.chmod(stat.S_IREAD)
    print(f"package written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
