"""Shared paths, polite HTTP client and record helpers for web-sourced dataset acquisition.

All data lives outside Git under $CORE_DATA_ROOT/web-acquisition/v0.1/ (recorded deviation from the
datasets/README.md public/<id>/<version> layout: this is a multi-source collection with per-file licences).

HTTP rules enforced here:
  - generic User-Agent (no project, person or e-mail);
  - robots.txt honoured per host (urllib.robotparser); the ONE exception is the Wikimedia Action API
    (/w/api.php), which robots.txt hides from crawlers but Wikimedia's Robot policy permits with limits;
  - one request at a time, minimum interval per host, Retry-After on 429/503, hard stop on 401/403;
  - every request is logged to logs/requests.jsonl.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.parse
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import data_root, read_jsonl, sha256_file  # noqa: E402,F401

USER_AGENT = "dataset-research-client/0.1 (low-rate research bot; honours robots.txt)"
SUBDIRS = ("originals", "quarantine", "metadata", "manifests", "reports", "contact-sheets", "logs", "licenses",
           "rejected")
# seconds between requests per host: Wikimedia Action API (<5 rps, 1 concurrent) and media (<=2, <=25 Mbps);
# Zenodo robots.txt Crawl-delay: 10
MIN_INTERVAL = {"commons.wikimedia.org": 1.0, "upload.wikimedia.org": 1.0, "zenodo.org": 10.0}
ALLOWED_HOSTS = tuple(MIN_INTERVAL)
MAX_BYTES_PER_SECOND = 20_000_000 // 8        # stay under 25 Mbps for media
ROBOTS_EXCEPTIONS = (("commons.wikimedia.org", "/w/api.php"),)
# Wikimedia's User-Agent policy asks for a contact. It is supplied by the operator at run time (never stored in the
# repository) and sent to Wikimedia hosts only.
CONTACT_ENV, CONTACT_HOSTS = "WA_WIKIMEDIA_CONTACT", ("commons.wikimedia.org", "upload.wikimedia.org")


def user_agent(host: str) -> str:
    contact = os.environ.get(CONTACT_ENV, "").strip()
    if contact and host in CONTACT_HOSTS:
        return f"dataset-research-client/0.1 ({contact}; low-rate research bot; honours robots.txt)"
    return USER_AGENT


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def acq_root(create: bool = True) -> Path:
    root = data_root() / "web-acquisition" / "v0.1"       # data_root() refuses roots inside the repository
    if create:
        for d in SUBDIRS:
            (root / d).mkdir(parents=True, exist_ok=True)
    return root


def write_new(path: Path, data: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(data.encode("utf-8") if isinstance(data, str) else data)


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    tmp.replace(path)


def scrub(text: str, limit: int = 300) -> str:
    """Plain-text excerpt of a server error page with client IP addresses removed (error pages echo them)."""
    text = re.sub(r"(?s)<(style|script).*?</\1>", " ", text)
    text = " ".join(re.sub(r"<[^>]+>", " ", text).split())
    text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b|\b(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{0,4}\b", "[ip removed]", text)
    return text[:limit]


class Refused(RuntimeError):
    """The request must not be made or the server refused it; never retried around."""


class Client:
    def __init__(self, log_path: Path | None = None, session: Any = None, sleep=time.sleep) -> None:
        self.s = session or requests.Session()
        self.log_path = log_path
        self.sleep = sleep
        self.last: dict[str, float] = {}
        self.slow: dict[str, float] = {}
        self.robots: dict[str, urllib.robotparser.RobotFileParser] = {}

    def _log(self, **kw) -> None:
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"utc": utc_now(), **kw}) + "\n")

    def _wait(self, host: str) -> None:
        gap = self.slow.get(host, MIN_INTERVAL[host]) - (time.monotonic() - self.last.get(host, -1e9))
        if gap > 0:
            self.sleep(gap)
        self.last[host] = time.monotonic()

    def allowed(self, url: str) -> bool:
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
            return False
        if any(u.hostname == h and u.path == p for h, p in ROBOTS_EXCEPTIONS):
            return True
        if u.hostname == "zenodo.org":
            return zenodo_allowed(u.path)
        rp = self.robots.get(u.hostname)
        if rp is None:
            self._wait(u.hostname)
            r = self.s.get(f"https://{u.hostname}/robots.txt", headers={"User-Agent": user_agent(u.hostname)},
                           timeout=60)
            if r.status_code != 200:
                raise Refused(f"cannot read robots.txt of {u.hostname}: {r.status_code}")
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(r.text.splitlines())
            self.robots[u.hostname] = rp
        return rp.can_fetch(USER_AGENT, url)

    def get(self, url: str, *, params: dict | None = None, headers: dict | None = None, stream: bool = False,
            tries: int = 5):
        full = url if not params else url + "?" + urllib.parse.urlencode(params)
        if not self.allowed(full):
            raise Refused(f"not allowed by host list or robots.txt: {url}")
        host = urllib.parse.urlsplit(url).hostname
        for attempt in range(tries):
            self._wait(host)
            r = self.s.get(url, params=params, stream=stream, timeout=180,
                           headers={"User-Agent": user_agent(host), "Accept-Encoding": "gzip", **(headers or {})})
            extra = {}
            if r.status_code not in (200, 206):
                extra = {"retry_after": r.headers.get("Retry-After"),
                         "server_message": scrub(getattr(r, "text", "") or "")}
            self._log(url=full[:400], status=r.status_code, attempt=attempt, **extra)
            if r.status_code in (200, 206):
                return r
            if r.status_code in (401, 403):
                raise Refused(f"{r.status_code} from {host}: stopping (do not work around a refusal)")
            if r.status_code == 429:                  # throttled: slow this host down for the rest of the run
                self.slow[host] = min(max(self.slow.get(host, MIN_INTERVAL[host]) * 2, 5.0), 60.0)
            if r.status_code in (429, 500, 502, 503, 504):
                # never less than an exponential floor, even if the server suggests a shorter wait
                wait = max(float(r.headers.get("Retry-After") or 0), min(5 * 2 ** attempt, 120))
                if wait > 900:
                    raise Refused(f"{host} asks to wait {wait:.0f}s; stopping")
                self.sleep(wait)
                continue
            raise Refused(f"unexpected HTTP {r.status_code} for {url}")
        raise Refused(f"gave up after {tries} tries: {url}")


def zenodo_allowed(path: str) -> bool:
    """Zenodo robots.txt (read 2026-12-03). urllib.robotparser has no wildcard support, so the rules are explicit:
    Allow /api/records/*/files...; Disallow /api (otherwise), files-archive, /search, previews and account pages."""
    if path.startswith("/api/records/") and path.split("/")[4:5] == ["files"]:
        return True
    if path.startswith(("/api", "/search", "/administration", "/account", "/uploads", "/me", "/login", "/logout")):
        return False
    return not (path.startswith("/records/") and path.endswith("/preview"))
