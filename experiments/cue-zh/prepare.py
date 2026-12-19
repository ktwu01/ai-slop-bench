"""Materialize locked GitHub files. No external connections unless --fetch."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
REPOS = {
    "upstream": "ktwu01/ai-slop-bench/97ed4f730e8b915f1c4c4ee23fb9be5a163632d8",
    "tow": "ZhuoerFeng/ACL2026-Tree-of-Writing/5868cdc6060cebc8746713663addc4d1137dda81",
    "wp": "WritingPreferenceBench/Writing-Preference-Bench/c6ac5821582e77fb34d27f6b54aac937904ee112",
}


def url(folder, file):
    if folder == "upstream":
        key, path = "upstream", file
    elif file == "wp.json":
        key, path = "wp", "WP_bench_chinese.json"
    else:
        section, item = file.split("/")
        key, path = (
            "tow",
            "data/"
            + section
            + "/"
            + ("" if item == "aligned.jsonl" else "inferences/")
            + item,
        )
    return "https://raw.githubusercontent.com/" + REPOS[key] + "/" + path


def verify(base, fetch=False, folders=("upstream", "external")):
    for folder in folders:
        files = json.loads((ROOT / f"data/{folder}.lock.json").read_text())
        for rel, h in files.items():
            p = base / folder / rel
            if not p.exists() and fetch:
                raw = urlopen(url(folder, rel), timeout=90).read()
                if hashlib.sha256(raw).hexdigest() != h:
                    raise ValueError("download mismatch " + rel)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(raw)
            if hashlib.sha256(p.read_bytes()).hexdigest() != h:
                raise ValueError("local mismatch " + rel)
        print(f"Verified {len(files)} {folder} files")


def tasks(base):
    for p in sorted((base / "upstream/examples/tasks").glob("*/prompt.md")):
        r = (p.parent / "rubric.md").read_text()
        version = re.search(r"Rubric:?\s*`?(0\.[23])", r).group(1)
        yield p.parent.name, version, p.read_text(), r


def fixtures(base):
    for task, v, p, r in tasks(base):
        if v != "0.3":
            continue
        for i, line in enumerate(r.splitlines()):
            if not line.startswith("| `"):
                continue
            a, j, reason = [s.strip() for s in line.strip("|").split("|")]
            assert a.startswith("`") and a.endswith("`")
            yield dict(
                task=task,
                number=i + 1,
                prompt=p,
                text=a.strip("`"),
                label=int("pass" not in j.lower()),
                family=j,
            )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("base", type=Path, nargs="?", default=ROOT / "sources")
    ap.add_argument("--fetch", action="store_true")
    verify(**vars(ap.parse_args()))
