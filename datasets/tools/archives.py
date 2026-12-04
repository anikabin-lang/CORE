"""Verify, describe and extract original dataset archives.

Usage:
    python datasets/tools/archives.py verify  <dataset_id> <version>
    python datasets/tools/archives.py extract <dataset_id> <version> [--exclude-prefix P ...] [--exclude-ext .pt ...]

verify : SHA-256 + MD5 of every archive in original/archives/, zip CRC test, structure summary
         -> $CORE_DATA_ROOT/work/<id>/<version>/archives.json
extract: checks free disk space (uncompressed size + 10% margin) before extracting into
         original/extracted/<archive stem>/ ; archives are never modified or deleted.
"""
from __future__ import annotations

import argparse
import json
import shutil
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

from common import data_root, md5_file, sha256_file, work_dir


def ds_dir(dataset_id: str, version: str) -> Path:
    return data_root() / "public" / dataset_id / version / "original"


def summarise(zf: zipfile.ZipFile) -> dict:
    infos = [i for i in zf.infolist() if not i.is_dir()]
    dirs: Counter[str] = Counter()
    exts: Counter[str] = Counter()
    for i in infos:
        p = PurePosixPath(i.filename)
        dirs[str(p.parent)] += 1
        exts[p.suffix.lower() or "<none>"] += 1
    return {
        "entries": len(infos),
        "uncompressed_bytes": sum(i.file_size for i in infos),
        "by_directory": dict(sorted(dirs.items())),
        "by_extension": dict(sorted(exts.items())),
    }


def verify(dataset_id: str, version: str) -> None:
    arch = ds_dir(dataset_id, version) / "archives"
    out = []
    for z in sorted(arch.glob("*.zip")):
        rec = {"archive": z.name, "bytes": z.stat().st_size, "sha256": sha256_file(z), "md5": md5_file(z)}
        try:
            with zipfile.ZipFile(z) as zf:
                bad = zf.testzip()
                rec["zip_crc_ok"] = bad is None
                if bad:
                    rec["first_bad_member"] = bad
                rec["structure"] = summarise(zf)
        except zipfile.BadZipFile as e:
            rec["zip_crc_ok"] = False
            rec["error"] = str(e)
        out.append(rec)
        print(z.name, rec["bytes"], rec["md5"], "crc_ok" if rec.get("zip_crc_ok") else "CRC/ZIP ERROR")
    (work_dir(dataset_id, version) / "archives.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def extract(dataset_id: str, version: str, exclude_prefix: list[str], exclude_ext: list[str]) -> None:
    base = ds_dir(dataset_id, version)
    target_root = base / "extracted"
    for z in sorted((base / "archives").glob("*.zip")):
        with zipfile.ZipFile(z) as zf:
            members = [
                i for i in zf.infolist()
                if not i.is_dir()
                and not any(i.filename.startswith(p) for p in exclude_prefix)
                and PurePosixPath(i.filename).suffix.lower() not in exclude_ext
            ]
            need = int(sum(i.file_size for i in members) * 1.1)
            free = shutil.disk_usage(data_root()).free
            print(f"{z.name}: {len(members)} members, need {need/1e9:.2f} GB, free {free/1e9:.1f} GB")
            if free < need:
                raise SystemExit("Not enough free disk space; aborting before extraction.")
            dest = target_root / z.stem
            for i in members:
                out = (dest / i.filename).resolve()
                if dest.resolve() not in out.parents:
                    raise SystemExit(f"unsafe path in archive: {i.filename}")
                if out.exists() and out.stat().st_size == i.file_size:
                    continue
                zf.extract(i, dest)
            skipped = len([i for i in zf.infolist() if not i.is_dir()]) - len(members)
            print(f"  extracted to {dest} (skipped {skipped} excluded members)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["verify", "extract"])
    ap.add_argument("dataset_id")
    ap.add_argument("version")
    ap.add_argument("--exclude-prefix", action="append", default=[])
    ap.add_argument("--exclude-ext", action="append", default=[])
    a = ap.parse_args()
    if a.cmd == "verify":
        verify(a.dataset_id, a.version)
    else:
        extract(a.dataset_id, a.version, a.exclude_prefix, [e.lower() for e in a.exclude_ext])


if __name__ == "__main__":
    main()
