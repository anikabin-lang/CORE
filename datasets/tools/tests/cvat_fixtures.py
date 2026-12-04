"""Synthetic CVAT for images 1.1 exports for the importer tests. No real image, annotation or person is involved.

The layout mirrors CVAT v2.84.0's dumper (cvat/apps/dataset_manager/formats/cvat.py, dump_as_cvat_annotation and
JobData._init_meta): <meta><job> with owner/assignee username + e-mail, labels with newline-separated values, a local-
time <dumped> with offset; per image id/name/width/height; per polygon label, source, occluded, points ("%.2f"),
z_order, optional group_id, then <attribute name=...> children.
"""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "field"))
import cvatlib as cv  # noqa: E402
import fieldlib as fl  # noqa: E402

SPEC = {lb["name"]: lb for lb in cv.label_config()}


def poly(label: str, ring, *, z=0, group=0, source="manual", occluded=False, **attrs) -> dict:
    return {"label": label, "ring": ring, "z": z, "group": group, "source": source, "occluded": occluded,
            "attrs": attrs}


def rect(label: str, x0, y0, x1, y1, **kw) -> dict:
    return poly(label, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], **kw)


def tag(status="complete", **attrs) -> dict:
    return {"tag": cv.IMAGE_LEVEL_TAG, "attrs": {"segmentation_status": status, **attrs}}


def _labels_xml(labels: list[dict]) -> list[str]:
    out = ["      <labels>"]
    for lb in labels:
        out += ["        <label>", f"          <name>{escape(lb['name'])}</name>", f"          <type>{lb['type']}</type>",
                "          <attributes>"]
        for a in lb["attributes"]:
            out += ["            <attribute>", f"              <name>{a['name']}</name>",
                    f"              <mutable>False</mutable>", f"              <input_type>{a['input_type']}</input_type>",
                    f"              <default_value>{escape(a['default_value'])}</default_value>",
                    f"              <values>{escape(chr(10).join(a['values']))}</values>", "            </attribute>"]
        out += ["          </attributes>", "        </label>"]
    return out + ["      </labels>"]


def export_xml(images: list[dict], *, job_id=7, assignee="ann-A1", scope="job", labels=None, mode="annotation",
               dumped="2027-01-11 15:30:00.123456+05:30", size=None, segments=1) -> str:
    """images: [{"name", "width", "height", "shapes": [poly|tag|{"other": "mask", ...}]}]"""
    labels = cv.label_config() if labels is None else labels
    m = [f"      <id>{job_id}</id>", f"      <size>{len(images) if size is None else size}</size>",
         f"      <mode>{mode}</mode>",
         "      <overlap>0</overlap>", "      <bugtracker></bugtracker>",
         "      <created>2027-01-10 10:00:00.000000+05:30</created>",
         "      <updated>2027-01-11 15:29:00.000000+05:30</updated>", "      <subset>default</subset>",
         "      <segments>"]
    for sg in range(segments):
        m += ["        <segment>", f"          <id>{job_id + sg}</id>", "          <start>0</start>",
              f"          <stop>{max(len(images) - 1, 0)}</stop>",
              f"          <url>http://localhost:8080/api/jobs/{job_id + sg}</url>", "        </segment>"]
    m += ["      </segments>",
         "      <owner>", "        <username>core-admin</username>", "        <email>admin@example.invalid</email>",
         "      </owner>"]
    if assignee:
        m += ["      <assignee>", f"        <username>{assignee}</username>",
              "        <email>annotator@example.invalid</email>", "      </assignee>"]
    else:
        m += ["      <assignee></assignee>"]
    m += _labels_xml(labels)
    x = ['<?xml version="1.0" encoding="utf-8"?>', "<annotations>", "  <version>1.1</version>", "  <meta>",
         f"    <{scope}>", *m, f"    </{scope}>", f"    <dumped>{dumped}</dumped>", "  </meta>"]
    for i, im in enumerate(images):
        x.append(f'  <image id="{i}" name={quoteattr(im["name"])} width="{im["width"]}" height="{im["height"]}">')
        for s in im.get("shapes", []):
            if "tag" in s:
                x.append(f'    <tag label="{s["tag"]}" source="manual">')
                for k, v in s["attrs"].items():
                    x.append(f'      <attribute name="{k}">{escape(str(v))}</attribute>')
                x.append("    </tag>")
                continue
            if "other" in s:
                x.append(f'    <{s["other"]} label="{s["label"]}" source="manual" occluded="0" z_order="0" />')
                continue
            pts = ";".join(f"{px:.2f},{py:.2f}" for px, py in s["ring"])
            g = f' group_id="{s["group"]}"' if s["group"] else ""
            x.append(f'    <polygon label={quoteattr(s["label"])} source="{s["source"]}" '
                     f'occluded="{int(s["occluded"])}" points="{pts}" z_order="{s["z"]}"{g}>')
            spec = {a["name"]: a for a in SPEC.get(s["label"], {"attributes": []})["attributes"]}
            vals = {k: a["default_value"] for k, a in spec.items()}
            vals.update({k: v for k, v in s["attrs"].items()})
            for k, v in vals.items():
                x.append(f'      <attribute name={quoteattr(k)}>{escape(str(v))}</attribute>')
            x.append("    </polygon>")
        x.append("  </image>")
    x.append("</annotations>")
    return "\n".join(x) + "\n"


def write_zip(path: Path, xml: str, extra_images: dict[str, bytes] | None = None) -> Path:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("annotations.xml", date_time=(2027, 1, 11, 0, 0, 0)), xml)
        for n, b in (extra_images or {}).items():
            z.writestr(zipfile.ZipInfo(n, date_time=(2027, 1, 11, 0, 0, 0)), b)
    path.write_bytes(buf.getvalue())
    return path


def submission(pass_="primary", annotator="ann-A1", *, status="draft", reviewer=None, reviewed_at=None,
               task_id=3, job_id=7, batch="b01", assistance="none", derived_from=None, adjudication_id=None,
               image_ids=None) -> dict:
    return {"format": "cvat-submission-0.1", "annotation_pass": pass_, "annotator_id": annotator,
            "review_status": status, "reviewer_id": reviewer, "reviewed_at": reviewed_at, "assistance": assistance,
            "cvat_task_id": task_id, "cvat_job_id": job_id, "batch_id": batch,
            "derived_from": derived_from or [], "adjudication_id": adjudication_id, "notes": None,
            **({"image_ids": image_ids} if image_ids is not None else {})}


_ = fl  # re-exported for tests
