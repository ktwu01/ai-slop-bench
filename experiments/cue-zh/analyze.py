"""All manuscript estimates can be regenerated without fetching external text."""

import json

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import LeaveOneGroupOut, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from bench import R, cells
from extract import features, gram


def ci(x, g):
    """Observation-weighted mean, resample clusters, retaining cluster sizes."""
    d = (
        pd.DataFrame({"x": np.asarray(x), "g": np.asarray(g)})
        .dropna()
        .groupby("g")
        .x.agg(["sum", "size"])
    )
    a, b = d.to_numpy().T
    w = np.random.default_rng(617).integers(len(d), size=(10000, len(d)))
    return [a.sum() / b.sum(), *np.percentile(a[w].sum(1) / b[w].sum(1), [2.5, 97.5])]


def model():
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(C=1, class_weight="balanced", max_iter=1000),
    )


def oof(data, y, g):
    return cross_val_predict(
        model(), data, y, groups=g, cv=LeaveOneGroupOut(), method="predict_proba"
    )[:, 1]


def transfer(est, x, y, g, xt):
    pred = np.zeros(len(y))
    for tr, te in LeaveOneGroupOut().split(x, y, g):
        pred[te] = est.fit(x.iloc[tr], y.iloc[tr]).predict_proba(xt.iloc[te])[:, 1]
    return pred


def block_eval(alt=False):
    tag = "_reword" if alt else ""
    f = pd.DataFrame(cells())
    f["fold"] = f.block % 8
    s = {}
    test = pd.DataFrame(cells(alt))
    for col in ["candidate", "context"]:
        s[col + "_only"] = transfer(gram(), f[col], f.keep, f.fold, test[col])
    s["concat"] = transfer(
        gram(),
        f.context + " " + f.candidate,
        f.keep,
        f.fold,
        test.context + " " + test.candidate,
    )
    for c in ["setting", "context", "brief"]:
        d = pd.DataFrame([features(p, t) for p, t in zip(f[c], f.candidate)])
        x = d[["copy1", "copy2", "copy3"]]
        xt = pd.DataFrame([features(p, t) for p, t in zip(test[c], test.candidate)])[
            x.columns
        ]
        s[c + "_lr"] = transfer(model(), x, f.keep, f.fold, xt)
        if c == "context":
            fs = pd.read_csv(R / "fixtures.csv")
            s["fixture_copy"] = (
                model().fit(fs[x.columns], fs.label).predict_proba(xt)[:, 0]
            )
            rec = ["recall1", "recall2", "recall3"]
            xtrec = pd.DataFrame(
                [features(p, t) for p, t in zip(test[c], test.candidate)]
            )[rec]
            s["fixture_recall"] = (
                model().fit(fs[rec], fs.label).predict_proba(xtrec)[:, 0]
            )
        s[c + "_bigram"] = xt.copy2
        if c == "brief":
            s["family_out"] = transfer(model(), x, f.keep, f.family, xt)
    z = []
    tmp = test.copy()
    for name, v in s.items():
        f["v"] = np.round(v, 10)
        tmp[name] = f.v
        delta = f.v * (2 * f.keep - 1)
        q = delta.groupby([f.block, f.context]).sum().round(9)
        e = (q > 0).astype(float) + 0.5 * (q == 0)
        w = e.groupby(level=0).mean()
        for fam, idx in [("All", w.index)] + [
            (fam, t.block.unique()) for fam, t in f.groupby("family")
        ]:
            xs = w.loc[idx]
            sub = q[q.index.get_level_values(0).isin(idx)]
            z.append(
                dict(
                    name=name,
                    family=fam,
                    **dict(zip(["accuracy", "lo", "hi"], ci(xs, xs.index))),
                    both=(xs == 1).mean(),
                    ties=(sub == 0).mean(),
                    wins=int((sub > 0).sum()),
                    losses=int((sub < 0).sum()),
                )
            )
    tmp.drop(
        columns=["setting", "candidate", "context", "brief"], errors="ignore"
    ).to_csv(R / ("predictions" + tag + ".csv"), index=False)
    pd.DataFrame(z).to_csv(R / ("blocks" + tag + ".csv"), index=False)


def fixture_eval():
    f = pd.read_csv(R / "fixtures.csv")
    out = []
    for name, cols in {
        "length": ["n"],
        "literal": ["hit"],
        "copy": ["copy1", "copy2", "copy3"],
        "recall": ["recall1", "recall2", "recall3"],
        "all_numeric": ["n", "hit", "copy1", "copy2", "copy3"],
        "char": ["char_oof"],
    }.items():
        y = f.label
        v = (
            f.char_oof
            if name == "char"
            else f.hit
            if name == "literal"
            else oof(f[cols], y, f.task)
        )
        rank = []
        for _, idx in f.groupby("task").groups.items():
            rank.append(roc_auc_score(y.loc[idx], np.asarray(v)[idx]))
        out.append(
            dict(
                name=name,
                pooled=roc_auc_score(y, v),
                **dict(zip(["macro", "lo", "hi"], ci(rank, range(len(rank))))),
            )
        )
    for subset, g in [
        ("style_only", f[~f.family.str.contains("fidelity", case=False)]),
        ("no_conflict", f[f.task != "project-writeup"]),
    ]:
        g = g.reset_index(drop=True)
        v = oof(g[["copy1", "copy2", "copy3"]], g.label, g.task)
        vals = [
            roc_auc_score(g.label.loc[ix], v[ix])
            for _, ix in g.groupby("task").groups.items()
            if g.loc[ix].label.nunique() == 2
        ]
        out.append(
            dict(
                name=subset,
                pooled=roc_auc_score(g.label, v),
                tasks=len(vals),
                **dict(zip(["macro", "lo", "hi"], ci(vals, range(len(vals))))),
            )
        )
    pd.DataFrame(out).to_csv(R / "fixture_eval.csv", index=False)


def preferences():
    d = pd.read_csv(R / "preference.csv")
    fs = pd.read_csv(R / "fixtures.csv")
    cols = ["copy1", "copy2", "copy3"]
    d["frozen"] = model().fit(fs[cols], fs.label).predict_proba(d[cols])[:, 1]
    cols = ["recall1", "recall2", "recall3"]
    d["recall"] = model().fit(fs[cols], fs.label).predict_proba(d[cols])[:, 1]
    a, b = [d[d.role == r].set_index("pair") for r in ("chosen", "rejected")]
    assert a.prompt_id.equals(b.prompt_id) and len(a) == 600
    out = []
    for sub, mask in {
        "strict": a.score > b.score,
        "all": a.score >= b.score,
        "similar_length": (a.score > b.score)
        & (np.maximum(a.n, b.n) <= 1.2 * np.minimum(a.n, b.n)),
        "gap2": a.score - b.score >= 2,
    }.items():
        x, y = a[mask], b[mask]
        for key in [
            "cue",
            "s1",
            "s2",
            "risk",
            "frozen",
            "recall",
            "copy2",
            "n",
            "density",
        ]:

            def val(t):
                if key == "density":
                    return t.cue / t.n
                return -t[key] if key == "copy2" else t[key]

            q = val(y) - val(x)
            for m, sel in [("all", q.notna()), ("decisive", q != 0)]:
                t = q[sel]
                if len(t) == 0:
                    continue
                out.append(
                    dict(
                        subset=sub,
                        metric=key,
                        mode=m,
                        n=len(t),
                        prompts=x.prompt_id[sel].nunique(),
                        wins=int((t > 0).sum()),
                        losses=int((t < 0).sum()),
                        ties=int((t == 0).sum()),
                        **dict(
                            zip(
                                ["acc", "lo", "hi"],
                                ci(np.sign(t) * 0.5 + 0.5, x.prompt_id[sel]),
                            )
                        ),
                    )
                )
    pd.DataFrame(out).to_csv(R / "preference_eval.csv", index=False)


def robustness():
    frames = []
    for tag in ["", "_reword"]:
        p = pd.read_csv(R / ("predictions" + tag + ".csv")).set_index("id")
        rows = pd.DataFrame(cells(bool(tag))).set_index("id")
        assert rows.index.equals(p.index)
        s = p.drop(columns=["block", "family", "keep"]).mul(p.keep * 2 - 1, axis=0)
        margin = s.groupby([p.block, rows.context]).sum().round(9)
        frames.append(((np.sign(margin) + 1) / 2).groupby(level=0).mean())
    diff = frames[1] - frames[0]
    pd.DataFrame(
        [
            dict(name=k, **dict(zip(["change", "lo", "hi"], ci(v, v.index))))
            for k, v in diff.items()
        ]
    ).to_csv(R / "changes.csv", index=False)


def corpus():
    d = pd.read_csv(R / "howto.csv")
    assert len(d) == 10153
    ref = d[d.model == "ref"].drop_duplicates("reference")
    x = d[d.model != "ref"]
    t = x[x.n > 0].copy()
    z = t.groupby("model").agg(
        n=("n", "size"),
        length=("n", "mean"),
        hit=("hit", "mean"),
        s1=("s1", "sum"),
        s2=("s2", "sum"),
    )
    z["density"] = 1000 * (z.s1 + z.s2) / (z.n * z.length)
    z["rank_doc"] = z.hit.rank(ascending=False)
    z["rank_density"] = z.density.rank(ascending=False)
    z.to_csv(R / "models.csv")
    a, b = [x[x.section == u].set_index(["bench", "model"]) for u in ("open", "guide")]
    p = a.join(b, lsuffix="_o", rsuffix="_g", how="inner").reset_index()
    p["usable"] = (p.n_o > 0) & (p.n_g > 0)
    p.to_csv(R / "pairs.csv", index=False)
    q = p[p.usable].copy()
    out = []
    for name, g in [
        ("pooled", q),
        ("same_genre", q[q.genre_o == q.genre_g]),
        ("cue_free", q[(q.outline_cues_g == 0) & (q.prompt_cues_o == 0)]),
        ("all_models", q[q.groupby("bench").bench.transform("size") == 10]),
        *q.groupby("model"),
    ]:
        for k in ["hit", "s1", "s2", "n", "density"]:

            def val(s):
                if k == "density":
                    return 1000 * g["cue_" + s] / g["n_" + s]
                return g[k + "_" + s]

            o = val("o")
            v = val("g")
            out.append(
                dict(
                    model=name,
                    metric=k,
                    N=len(g),
                    topics=g.bench.nunique(),
                    open=o.mean(),
                    guide=v.mean(),
                    up=int((v > o).sum()),
                    down=int((v < o).sum()),
                    **dict(zip(["delta", "lo", "hi"], ci(v - o, g.bench))),
                )
            )
    pd.DataFrame(out).to_csv(R / "paired_eval.csv", index=False)
    return dict(
        slots=len(x),
        usable=len(t),
        hits=int(t.hit.sum()),
        ref_unique=len(ref),
        ref_hit=int(ref.hit.sum()),
        pairs=len(q),
        paired_topics=q.bench.nunique(),
        changed_genre=p[p.genre_o != p.genre_g].bench.nunique(),
        rho=spearmanr(z.hit, z.density).statistic,
        unique_paired_refs=q.reference_o.nunique(),
        unique_paired_topics=q.topic_o.nunique(),
    )


if __name__ == "__main__":
    block_eval()
    block_eval(True)
    robustness()
    fixture_eval()
    preferences()
    summary = corpus()
    (R / "summary.json").write_text(json.dumps(summary, indent=2, default=int) + "\n")
    print(summary)
