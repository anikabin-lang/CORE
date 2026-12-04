"""Print a job's saved annotations (admin API): per frame, shapes with label, z, group, source, points, non-default attrs."""
import json, sys
sys.path.insert(0, "."); import wincred, requests
job = int(sys.argv[1]); u, p = wincred.read("CORE/cvat/core-admin")
S = requests.Session(); S.auth = (u, p); S.headers.update({"Accept": "application/vnd.cvat+json", "X-Organization": "core-acceptance"})
ann = S.get(f"http://localhost:8080/api/jobs/{job}/annotations").json()
labels = {l["id"]: l for l in S.get("http://localhost:8080/api/labels", params={"job_id": job, "page_size": 100}).json()["results"]}
spec = {a["id"]: (a["name"], a["default_value"]) for l in labels.values() for a in l["attributes"]}
for s in sorted(ann["shapes"], key=lambda s: (s["frame"], s["z_order"], s["id"])):
    attrs = {spec[a["spec_id"]][0]: a["value"] for a in s["attributes"] if a["value"] != spec[a["spec_id"]][1]}
    print(f"f{s['frame']} {labels[s['label_id']]['name']:20s} z={s['z_order']} g={s['group']} src={s['source']} n={len(s['points'])//2} pts={[round(x,2) for x in s['points']]} {attrs}")
for t in ann["tags"]:
    print(f"f{t['frame']} TAG {labels[t['label_id']]['name']} src={t['source']} {[ (spec[a['spec_id']][0], a['value']) for a in t['attributes']]}")
print("version", ann.get("version"))
