"""Blind export, independent and paired scoring on CUE-ZH."""

import csv
import hashlib
import json
import random
import sys
from pathlib import Path

from prepare import ROOT

R = ROOT / "results"


def cells(reword=False):
    with open(ROOT / "data/reword.psv") as alt:
        variants = list(csv.DictReader(alt, delimiter="|"))
    if len(variants) != 56:
        raise ValueError("invalid reword file")
    with open(ROOT / "data/blocks.psv") as f:
        for k, row in enumerate(csv.DictReader(f, delimiter="|")):
            if reword:
                row.update(brief_a=variants[k]["a"], brief_b=variants[k]["b"])
            for a in "ab":
                for b in "ab":
                    context = row["setting"] + row["brief_" + a]
                    text = row["candidate_" + b]
                    uid = hashlib.sha256((context + "\n" + text).encode()).hexdigest()[
                        :16
                    ]
                    yield dict(
                        id=uid,
                        block=k,
                        family=row["family"],
                        setting=row["setting"],
                        context=context,
                        brief=row["brief_" + a],
                        candidate=text,
                        keep=int(a == b),
                    )


def export(path, reword=False):
    qs = [
        {k: v for k, v in row.items() if k in ["id", "context", "candidate"]}
        for row in cells(reword)
    ]
    random.Random(36411 + int(reword)).shuffle(qs)
    path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in qs))


def score(path, reword=False):
    import pandas as pd

    f = pd.DataFrame(cells(reword)).set_index("id")
    preds = {}
    for x in map(json.loads, path.read_text().splitlines()):
        uid = x["id"]
        if uid in preds or uid not in f.index:
            raise ValueError("duplicate/unknown id")
        if x["verdict"] not in ("keep", "flag", "uncertain"):
            raise ValueError("bad verdict")
        preds[uid] = {"keep": 1, "flag": 0, "uncertain": -1}[x["verdict"]]
    if set(preds) != set(f.index):
        raise ValueError("incomplete run")
    ok = f.keep == pd.Series(preds).reindex(f.index)
    return dict(
        n=len(f),
        uncertain=list(preds.values()).count(-1),
        cell=ok.mean().item(),
        all_four=ok.groupby(f.block).all().mean().item(),
        by_family=ok.groupby(f.family).mean().to_dict(),
    )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        export(ROOT / "data/blind.jsonl")
        export(ROOT / "data/blind_reword.jsonl", True)
    else:
        print(json.dumps(score(Path(sys.argv[1]), "--reword" in sys.argv), indent=2))
