"""Derive non-text features from three external sources."""

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import LeaveOneGroupOut, cross_val_predict
from sklearn.pipeline import make_pipeline

from prepare import ROOT, fixtures, tasks, verify
from signals import stats

OUT = ROOT / "results"
GENRES = json.loads((ROOT / "data/genre_labels.json").read_text())


def gram():
    return make_pipeline(
        TfidfVectorizer(analyzer="char", ngram_range=(1, 3), sublinear_tf=True),
        LogisticRegression(C=5, class_weight="balanced", max_iter=1000),
    )


def short(s):
    return "".join(s.split())


def features(p, t):
    x, y = map(short, (p, t))
    d = stats(t)
    for k in [1, 2, 3]:
        a, b = [{s[i : i + k] for i in range(len(s) - k + 1)} for s in (x, y)]
        d[f"copy{k}"] = len(a & b) / max(1, len(b))
        d[f"recall{k}"] = len(a & b) / max(1, len(a))
    return d


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def howto(path):
    rows = []
    meta = {}
    for section in ["guide", "open"]:
        folder = path / section
        info = {
            r["bench_id"]: r for r in map(json.loads, open(folder / "aligned.jsonl"))
        }
        meta[section] = info
        for p in sorted(folder.glob("*.jsonl")):
            ref = p.stem == "aligned"
            source = list(map(json.loads, open(p)))
            assert len(source) == len(info) and {r["bench_id"] for r in source} == set(
                info
            )
            for r in source:
                b = r["bench_id"]
                x = info[b]
                model = "ref" if ref else r["model"]
                assert x["infer_id"] == r["infer_id"] and x["sub_task"] == r["sub_task"]
                assert ref or p.stem == model
                s = r["reference"] if ref else r["output"] or ""
                rows.append(
                    dict(
                        bench=b,
                        source=r["infer_id"],
                        section=section,
                        genre=GENRES[x["sub_task"]],
                        model=model,
                        topic=sha(x["basic_instruction"]),
                        reference=sha(x["reference"]),
                        prompt_cues=stats(x["basic_instruction"])["cue"],
                        outline_cues=stats(x["information"] or "")["cue"],
                        **stats(s),
                    )
                )
    inter = meta["guide"].keys() & meta["open"].keys()
    assert len(inter) == 177 and all(
        meta["guide"][b]["information"] and not meta["open"][b]["information"]
        for b in inter
    )
    df = pd.DataFrame(rows)
    assert (df.groupby("bench")[["topic", "reference"]].nunique() == 1).all().all()
    df.to_csv(OUT / "howto.csv", index=False)


def extract(base):
    verify(base)
    fx = pd.DataFrame(fixtures(base))
    assert len(fx) == 198 and fx.label.sum() == 125
    reg = gram().fit(fx.text, fx.label)
    pred = cross_val_predict(
        gram(),
        fx.text,
        fx.label,
        cv=LeaveOneGroupOut(),
        groups=fx.task,
        method="predict_proba",
    )[:, 1]
    ff = pd.DataFrame([features(p, t) for p, t in zip(fx.prompt, fx.text)])
    tab = pd.concat([fx.drop(columns=["prompt", "text"]), ff], axis=1)
    tab["char_oof"] = pred
    tab.to_csv(OUT / "fixtures.csv", index=False)
    audit = []
    for k, v, p, r in tasks(base):
        a = fx[fx.task == k]
        audit.append(
            dict(
                task=k,
                rubric=v,
                nonspace=len(short(p)),
                fail=int(a.label.sum()),
                control=int((1 - a.label).sum()),
                **{"s1_input": stats(p)["s1"]},
                conflict="prompt 0.12.0 / 237 vs rubric 0.8.0 / 117"
                if k == "project-writeup"
                else "",
            )
        )
    pd.DataFrame(audit).to_csv(OUT / "audit.csv", index=False)
    wp = json.loads((base / "external/wp.json").read_text())
    rows = []
    for i, r in enumerate(wp):
        for role in ["chosen", "rejected"]:
            x = r[role]
            t = x["response"]
            rows.append(
                dict(
                    pair=i,
                    prompt_id=r["prompt_id"],
                    role=role,
                    score=x["score"],
                    model=x["model"],
                    genre=GENRES[r["tag"]],
                    **features(r["prompt"], t),
                    risk=reg.predict_proba([t])[0, 1],
                )
            )
    pd.DataFrame(rows).to_csv(OUT / "preference.csv", index=False)
    howto(base / "external")


if __name__ == "__main__":
    extract(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sources")
