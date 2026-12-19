import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from bench import ROOT, R, cells, export, score
from generation import blind, locked, payload, plan, read, sample, synthetic, write
from prepare import fixtures, verify
from signals import spans, stats

CASES = json.loads((ROOT / "data/marker_cases_zh.json").read_text())


class Benchmark(unittest.TestCase):
    def test_balance(self):
        for alt in [False, True]:
            x = pd.DataFrame(cells(alt))
            self.assertEqual(x.id.nunique(), 224)
            self.assertEqual(x.context.nunique(), 112)
            self.assertTrue(x.groupby("candidate").keep.mean().eq(0.5).all())
            self.assertTrue(x.groupby("family").size().eq(32).all())
            self.assertTrue(x.groupby("context").keep.sum().eq(1).all())

    def test_alignment(self):
        for a, b in zip(cells(), cells(True), strict=True):
            self.assertNotEqual(a["context"], b["context"])
            for k in ["block", "family", "keep", "candidate"]:
                self.assertEqual(a[k], b[k])

    def test_export(self):
        for alt, fn in [(True, "blind_reword"), (False, "blind")]:
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "out"
                export(p, alt)
                self.assertEqual(
                    p.read_bytes(), (ROOT / f"data/{fn}.jsonl").read_bytes()
                )
                self.assertTrue(
                    all(set(x) == {"id", "context", "candidate"} for x in read(p))
                )

    def test_oracle(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sample"
            a = [dict(id=x["id"], verdict=["flag", "keep"][x["keep"]]) for x in cells()]
            write(p, a)
            self.assertEqual(score(p)["all_four"], 1)
            p.unlink()
            a[0]["verdict"] = "uncertain"
            write(p, a)
            self.assertAlmostEqual(score(p)["all_four"], 55 / 56)
            p.unlink()
            write(p, a[:-1])
            with self.assertRaises(ValueError):
                score(p)
            p.unlink()
            write(p, a + [a[-1]])
            with self.assertRaises(ValueError):
                score(p)

    def test_prompts(self):
        z = list(synthetic())
        self.assertEqual(z, read(ROOT / "data/writing.jsonl"))
        self.assertEqual(len(set(x["prompt"] for x in z)), 64)
        self.assertFalse(any(stats(x["prompt"])["hit"] for x in z))

    def test_offsets(self):
        t = CASES["offset"]
        z = list(spans(t))
        self.assertEqual(len(z), 1)
        _, i, j = z[0]
        self.assertEqual(t[i:j], CASES["expected"])

    def test_boundary(self):
        for t in CASES["negatives"]:
            self.assertEqual(stats(t)["cue"], 0)
        for t in CASES["positives"]:
            self.assertEqual(stats(t)["s1"], 1)
        self.assertEqual(stats(CASES["prefaces"])["s2"], 3)

    def test_english_materials(self):
        for glob in [
            "*.md",
            "*.py",
            "paper/*.html",
            "results/*.csv",
            "data/*_en.json*",
            "data/english.psv",
        ]:
            for path in ROOT.glob(glob):
                self.assertNotRegex(path.read_text(), r"[\u3400-\u9fff]", str(path))

    def test_translation_keys(self):
        from english import translations, writing

        en = list(translations())
        self.assertEqual(len(en), 448)
        self.assertEqual(len({x["source_id"] for x in en}), 448)
        for alt, name in [(False, "base"), (True, "reworded")]:
            rows = [r for r in en if r["view"] == name]
            self.assertEqual(
                [r["source_id"] for r in rows], [c["id"] for c in cells(alt)]
            )
            self.assertEqual(len(set(r["context"] for r in rows)), 112)
        self.assertEqual(list(writing()), read(ROOT / "data/writing_en.jsonl"))
        self.assertEqual(
            [x["source_task"] for x in writing()], [x["task"] for x in synthetic()]
        )

    def test_pairs(self):
        p = pd.read_csv(R / "pairs.csv")
        self.assertEqual(len(p), 1770)
        self.assertEqual(p.usable.sum(), 1749)
        self.assertTrue((p.topic_o == p.topic_g).all())
        self.assertTrue((p.reference_o == p.reference_g).all())
        self.assertEqual(p.groupby("bench").model.nunique().min(), 10)

    def test_preference(self):
        p = pd.read_csv(R / "preference.csv")
        self.assertEqual(p.prompt_id.nunique(), 204)
        self.assertEqual(p.groupby("pair").score.nunique().eq(2).sum(), 597)
        self.assertTrue(p.n.gt(0).all())

    def test_against_results(self):
        f = pd.read_csv(R / "fixtures.csv")
        self.assertEqual(f.task.nunique(), 25)
        self.assertEqual(f.label.sum(), 125)
        self.assertEqual(len(f), 198)
        z = (
            pd.read_csv(R / "blocks_reword.csv")
            .query("name=='fixture_copy' and family=='All'")
            .iloc[0]
        )
        self.assertAlmostEqual(z.accuracy, (71 + 0.5 * 11) / 112)

    def test_sample_and_blind(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            jobs = [
                dict(
                    id=str(i),
                    task="x",
                    model="stub",
                    messages=[],
                    temperature=0.7,
                    max_tokens=100,
                )
                for i in range(2)
            ]
            write(p / "plan.jsonl", jobs)
            write(
                p / "criteria.jsonl",
                [dict(task="x", prompt="prompt", checklist="facts")],
            )
            import hashlib

            (p / "protocol.json").write_text(
                json.dumps(
                    {
                        "plan_sha256": hashlib.sha256(
                            (p / "plan.jsonl").read_bytes()
                        ).hexdigest()
                    }
                )
            )

            def response(*a, **kw):
                return BytesIO(b'{"choices":[{"message":{"content":"hello"}}]}')

            with patch("generation.urlopen", side_effect=response) as mock:
                sample(p, "https://example.invalid", 1)
                sample(p, "https://example.invalid", 2)
                self.assertEqual(mock.call_count, 2)
            blind(p)
            self.assertEqual(len(read(p / "blind.jsonl")), 2)
            self.assertNotIn("model", read(p / "blind.jsonl")[0])

    @unittest.skipUnless(
        os.getenv("CUE_SOURCES"), "set CUE_SOURCES for pinned integration test"
    )
    def test_locked_sources(self):
        base = Path(os.environ["CUE_SOURCES"])
        verify(base)
        self.assertEqual(len(list(fixtures(base))), 198)
        with tempfile.TemporaryDirectory() as d:
            for t, n in [("upstream", 250), ("synthetic", 640)]:
                p = Path(d) / t
                plan(base, p, "test", track=t)
                z = locked(p)
                self.assertEqual(len(z), n)
                self.assertEqual(len(set(j["id"] for j in z)), n)
                for a, b in zip(z[::2], z[1::2]):
                    self.assertEqual(a["messages"][1], b["messages"][1])
                    self.assertNotEqual(a["arm"], b["arm"])
                    self.assertEqual(
                        set(payload(a)),
                        {"messages", "temperature", "max_tokens", "model"},
                    )
                with (p / "plan.jsonl").open("a") as f:
                    f.write(" ")
                with self.assertRaises(ValueError):
                    locked(p)

    def test_choices(self):
        from choice import scores, trials

        for alt in [False, True]:
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "votes"
                a = trials(alt)
                self.assertEqual(len(a), 112)
                write(p, [dict(id=x["id"], choice=x["answer"]) for x in a])
                self.assertEqual(scores(p, alt)["block_success"], 1)
                p.unlink()
                write(
                    p,
                    [
                        dict(id=x["id"], choice="A" if x["A"] < x["B"] else "B")
                        for x in a
                    ],
                )
                self.assertEqual(scores(p, alt)["accuracy_ci"][0], 0.5)
                self.assertEqual(scores(p, alt)["block_success"], 0)
