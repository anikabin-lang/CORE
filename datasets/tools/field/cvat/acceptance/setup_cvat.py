"""Admin-side setup for the acceptance test (API, as the coordinator would via the UI). SYNTHETIC ONLY.

Creates: test users ann-TA1, ann-TB2, rev-TR1 (unique random passwords in Windows Credential Manager under
CORE/cvat/test/<user>; .invalid e-mails), organisation core-acceptance (all three as Worker), project from
datasets/manifests/field/pilot-v0.1/cvat/labels.json, and tasks from the connected share:
  T1 synth-primary      both staged images   -> job assigned to ann-TA1
  T2 synth-independent  image A only (sample) -> job assigned to ann-TB2
Writes ids to evidence/ids.json. Never prints passwords.
"""
import json
import os
import secrets
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).parent
REPO = Path(__file__).resolve().parents[5]
WORK = Path(os.environ.get("CORE_CVAT_ACCEPT_DIR", r"C:\core-data\tools\cvat\acceptance"))
sys.path.insert(0, str(HERE))
import wincred  # noqa: E402

B = "http://localhost:8080"
ORG = "core-acceptance"
LABELS = json.loads((REPO / "datasets" / "manifests" / "field" / "pilot-v0.1" / "cvat" / "labels.json").read_text())
STAGED = sorted(p.name for p in (WORK / "field-root" / "derived" / "cvat_staging" / "s01").glob("*.png"))
IMG_A = "fimg-47001a24859b2bea.png"


def session(user: str, org: str | None = None) -> requests.Session:
    s = requests.Session()
    s.auth = wincred.read(f"CORE/cvat/test/{user}") if user != "core-admin" else wincred.read("CORE/cvat/core-admin")
    s.headers["Accept"] = "application/vnd.cvat+json"
    if org:
        s.headers["X-Organization"] = org
    return s


def ok(r):
    if r.status_code >= 400:
        raise SystemExit(f"{r.request.method} {r.url} -> {r.status_code}: {r.text[:400]}")
    return r


def wait(s, rq):
    for _ in range(180):
        st = ok(s.get(f"{B}/api/requests/{rq}")).json()
        if st["status"] in ("finished", "failed"):
            return st
        time.sleep(1)


if __name__ == "__main__":
    admin = session("core-admin")
    users = {}
    for u in ("ann-TA1", "ann-TB2", "rev-TR1"):
        pw = secrets.token_urlsafe(18)
        r = requests.post(f"{B}/api/auth/register", json={"username": u, "email": f"{u.lower()}@core-pilot.invalid",
                                                          "password1": pw, "password2": pw, "first_name": "pseudonym",
                                                          "last_name": u, "confirmations": []})
        ok(r)
        wincred.write(f"CORE/cvat/test/{u}", u, pw, "TEMPORARY acceptance-test account; delete after test")
        users[u] = ok(session(u).get(f"{B}/api/users/self")).json()["id"]
    org = ok(admin.post(f"{B}/api/organizations", json={"slug": ORG, "name": ORG})).json()
    ao = session("core-admin", ORG)
    for u in users:
        r = ao.post(f"{B}/api/invitations", json={"role": "worker", "email": f"{u.lower()}@core-pilot.invalid"})
        if r.status_code < 400 and not r.json().get("accepted"):
            session(u).post(f"{B}/api/invitations/{r.json()['key']}/accept")
    members = {m["user"]["username"]: m["role"] for m in ok(ao.get(f"{B}/api/memberships", params={"page_size": 50})).json()["results"]}
    proj = ok(ao.post(f"{B}/api/projects", json={"name": "synth-acceptance", "labels": LABELS})).json()

    def task(name, files, assignee):
        t = ok(ao.post(f"{B}/api/tasks", json={"name": name, "project_id": proj["id"]})).json()
        r = ok(ao.post(f"{B}/api/tasks/{t['id']}/data", json={"server_files": [f"s01/{f}" for f in files],
                                                              "image_quality": 100, "sorting_method": "lexicographical"}))
        assert wait(ao, r.json()["rq_id"])["status"] == "finished"
        job = ok(ao.get(f"{B}/api/jobs", params={"task_id": t["id"]})).json()["results"][0]
        ok(ao.patch(f"{B}/api/jobs/{job['id']}", json={"assignee": users[assignee]}))
        return {"task": t["id"], "job": job["id"], "files": files, "assignee": assignee}

    ids = {"org": org["id"], "project": proj["id"], "users": users, "members": members,
           "primary": task("synth-primary", STAGED, "ann-TA1"),
           "independent": task("synth-independent", [IMG_A], "ann-TB2")}
    (WORK / "evidence" / "ids.json").write_text(json.dumps(ids, indent=1))
    print(json.dumps(ids, indent=1))
