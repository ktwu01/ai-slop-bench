"""Export shuffled comparisons and score model or annotator decisions."""

import hashlib
import json
import random
import sys
from pathlib import Path

import pandas as pd

from analyze import ci
from bench import ROOT, cells


def trials(alt=False):
    rng = random.Random(291 + int(alt))
    xs = list(cells(alt))
    out = []
    for a, b in zip(xs[::2], xs[1::2]):
        assert a["context"] == b["context"] and a["keep"] + b["keep"] == 1
        if rng.getrandbits(1):
            a, b = b, a
        out.append(
            dict(
                id=hashlib.sha256((a["id"] + b["id"]).encode()).hexdigest()[:16],
                context=a["context"],
                A=a["candidate"],
                B=b["candidate"],
                block=a["block"],
                family=a["family"],
                answer="A" if a["keep"] else "B",
            )
        )
    rng.shuffle(out)
    return out


def export():
    for alt, name in [(False, "choices"), (True, "choices_reword")]:
        with (ROOT / f"data/{name}.jsonl").open("w") as f:
            for x in trials(alt):
                f.write(
                    json.dumps(
                        {k: x[k] for k in ["id", "context", "A", "B"]},
                        ensure_ascii=False,
                    )
                    + "\n"
                )


def scores(path, alt=False):
    gold = pd.DataFrame(trials(alt)).set_index("id")
    votes = pd.DataFrame(
        json.loads(s) for s in path.read_text().splitlines()
    ).set_index("id")
    if votes.index.has_duplicates or set(votes.index) != set(gold.index):
        raise ValueError("IDs do not match")
    v = votes.loc[gold.index, "choice"]
    if not v.isin(["A", "B", "tie"]).all():
        raise ValueError("expected A, B, or tie")
    vals = (v == gold.answer).astype(float) + 0.5 * (v == "tie")
    means = vals.groupby(gold.block).mean()
    return dict(
        n=len(v),
        ties=int((v == "tie").sum()),
        accuracy_ci=ci(means, means.index),
        block_success=float((means == 1).mean()),
        by_family=vals.groupby(gold.family).mean().to_dict(),
    )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        export()
    else:
        print(json.dumps(scores(Path(sys.argv[1]), "--reword" in sys.argv), indent=2))
