"""Build English reading copies. Original Chinese inputs determine every ID and score."""

import csv
import json

from bench import ROOT, cells
from generation import synthetic

DATA = ROOT / "data"


def translations():
    with (DATA / "english.psv").open(encoding="utf-8") as src:
        rows = list(csv.DictReader(src, delimiter="|"))
    if len(rows) != 56 or any(len(r) != 8 or not all(r.values()) for r in rows):
        raise ValueError("Incomplete English companion")
    for alt in (False, True):
        for i, cell in enumerate(cells(alt)):
            row = rows[cell["block"]]
            if cell["family"] != row["family"]:
                raise ValueError("Unaligned family")
            brief = "ab"[(i // 2) % 2]
            candidate = "ab"[i % 2]
            yield {
                "source_id": cell["id"],
                "block": cell["block"],
                "view": "reworded" if alt else "base",
                "context": row["setting"]
                + " "
                + row[("reword_" if alt else "brief_") + brief],
                "candidate": row["candidate_" + candidate],
            }


def writing():
    by_id = {
        item["source_id"]: item for item in translations() if item["view"] == "base"
    }
    requests = json.loads((DATA / "requests_en.json").read_text())
    for task in synthetic():
        item = by_id[task["task"].removeprefix("synthetic-")]
        req = requests[task["target"]]
        yield {
            "source_task": task["task"],
            "block": task["block"],
            "target": task["target"],
            "prompt": item["context"] + " " + req["request"],
            "checklist": req["criterion"]
            + " Preserve the facts, qualifications and attribution. Length is approximate. One acceptable fragment is “"
            + item["candidate"]
            + "”.",
        }


if __name__ == "__main__":
    (DATA / "writing_en.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in writing()),
        encoding="utf-8",
    )
