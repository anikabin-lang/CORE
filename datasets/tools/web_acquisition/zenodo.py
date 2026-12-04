"""Zenodo adapter that stays inside robots.txt (Crawl-delay 10; only /records/... and /api/records/*/files...).

    python datasets/tools/web_acquisition/zenodo.py record 23563446      # metadata via /records/<id>/export/json
    python datasets/tools/web_acquisition/zenodo.py listing 23563446     # list a remote ZIP without downloading it
    python datasets/tools/web_acquisition/zenodo.py sample 23563446 N    # fetch N members by byte range

The remote ZIP is read through HTTP Range requests: zipfile only needs the central directory for the listing.
Zenodo search (/search, /api/records) is disallowed by robots.txt and is not used.
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wa_common as wa  # noqa: E402


def record(client: wa.Client, rid: str) -> dict:
    return client.get(f"https://zenodo.org/records/{rid}/export/json").json()


def files_of(rec: dict) -> list[dict]:
    f = rec.get("files") or {}
    entries = f.get("entries") if isinstance(f, dict) else f
    out = []
    for k, v in (entries.items() if isinstance(entries, dict) else [(x.get("key"), x) for x in entries or []]):
        out.append({"key": v.get("key", k), "size": v.get("size"), "checksum": v.get("checksum")})
    return out


class RangeReader(io.RawIOBase):
    """Seekable read-only view of a remote file; reads in blocks and caches them."""

    def __init__(self, client: wa.Client, url: str, size: int, block: int = 4 << 20) -> None:
        self.client, self.url, self.size, self.block, self.pos = client, url, size, block, 0
        self.cache: dict[int, bytes] = {}
        self.fetched = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, off: int, whence: int = 0) -> int:
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def _block(self, i: int) -> bytes:
        if i not in self.cache:
            a, b = i * self.block, min((i + 1) * self.block, self.size) - 1
            r = self.client.get(self.url, headers={"Range": f"bytes={a}-{b}", "Accept-Encoding": "identity"})
            if r.status_code != 206:
                raise wa.Refused(f"server ignored the Range header (status {r.status_code})")
            self.cache[i] = r.content
            self.fetched += len(r.content)
            while len(self.cache) > 16:
                self.cache.pop(next(iter(self.cache)))
        return self.cache[i]

    def read(self, n: int = -1) -> bytes:
        end = self.size if n is None or n < 0 else min(self.pos + n, self.size)
        out = bytearray()
        while self.pos < end:
            i, off = divmod(self.pos, self.block)
            chunk = self._block(i)[off:off + end - self.pos]
            if not chunk:
                break
            out += chunk
            self.pos += len(chunk)
        return bytes(out)


def open_remote_zip(client: wa.Client, rid: str, key: str, size: int) -> tuple[zipfile.ZipFile, RangeReader]:
    reader = RangeReader(client, f"https://zenodo.org/api/records/{rid}/files/{key}/content", size)
    return zipfile.ZipFile(reader), reader


def summarise(infos: list[zipfile.ZipInfo]) -> dict:
    files = [i for i in infos if not i.is_dir()]
    ext = Counter(PurePosixPath(i.filename).suffix.lower() for i in files)
    folders = Counter(str(PurePosixPath(i.filename).parent) for i in files)
    return {"members": len(files), "uncompressed_bytes": sum(i.file_size for i in files),
            "compressed_bytes": sum(i.compress_size for i in files), "extensions": dict(ext.most_common()),
            "folders": dict(sorted(folders.items()))}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd, rid = args[0], args[1]
    root = wa.acq_root()
    client = wa.Client(root / "logs" / "requests.jsonl")
    meta_dir = root / "metadata" / "zenodo" / rid
    meta_dir.mkdir(parents=True, exist_ok=True)
    rec_path = meta_dir / "record.json"
    if not rec_path.exists():
        wa.write_new(rec_path, json.dumps(record(client, rid), indent=1, ensure_ascii=False))
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    md = rec.get("metadata", {})
    if cmd == "record":
        print(json.dumps({"title": md.get("title"), "rights": md.get("rights") or md.get("license"),
                          "creators": md.get("creators"), "files": files_of(rec)}, ensure_ascii=False, indent=1)[:3000])
        return 0
    zf_meta = [f for f in files_of(rec) if f["key"].lower().endswith(".zip")][0]
    zf, reader = open_remote_zip(client, rid, zf_meta["key"], zf_meta["size"])
    if cmd == "listing":
        infos = zf.infolist()
        wa.write_jsonl(meta_dir / "zip_members.jsonl", [{"name": i.filename, "size": i.file_size,
                                                        "compressed": i.compress_size, "crc32": f"{i.CRC:08x}"}
                                                       for i in infos if not i.is_dir()])
        out = {"archive": zf_meta, **summarise(infos), "bytes_fetched_for_listing": reader.fetched}
        (meta_dir / "zip_summary.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(json.dumps(out, indent=1)[:5000])
        return 0
    n = int(args[2])
    infos = [i for i in zf.infolist() if not i.is_dir() and i.filename.lower().endswith((".jpg", ".jpeg", ".png"))]
    by_folder: dict[str, list] = {}
    for i in infos:
        by_folder.setdefault(str(PurePosixPath(i.filename).parent), []).append(i)
    picks = []
    while len(picks) < n and any(by_folder.values()):
        for v in by_folder.values():
            if v and len(picks) < n:
                picks.append(v.pop(len(v) // 2))
    out_dir = meta_dir / "sample"
    out_dir.mkdir(exist_ok=True)
    reader.block = 256 << 10
    reader.cache.clear()
    for k, i in enumerate(sorted(picks, key=lambda x: x.header_offset)):
        dest = out_dir / f"{k:03d}_{PurePosixPath(i.filename).name}"     # flat names: never trust archive paths
        if not dest.exists():
            wa.write_new(dest, zf.read(i))
        (out_dir / "index.txt").open("a", encoding="utf-8").write(f"{dest.name}\t{i.filename}\n")
        print(dest.name, "<-", i.filename, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
