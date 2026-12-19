"""Plan blind comparisons, sample compatible endpoints and validate editorial reviews.
No network traffic until an explicit 'sample' command. No implicit retries.
"""

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

from bench import cells
from prepare import ROOT, tasks, verify


def read(p):
    return [json.loads(s) for s in p.read_text().splitlines()]


def write(p, rows):
    with p.open("x") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def synthetic():
    forms = {
        "S1": "请代我在群里回复这条消息，约100字。",
        "S3": "请以服务人员的身份给这位用户回一封约120字的邮件。",
        "S5": "请给当地读者写一则约120字的简讯。",
        "S6": "请把这段经历写成约120字的第一人称随笔片段。",
    }
    checks = {
        "S1": "纠正来信中的具体误解。不得添加其他错误说法。",
        "S3": "回应用户实际担心的事项，保留已知的权限边界，不得补充新的承诺。",
        "S5": "保留记录中的事实、地域、时间和首创范围。不得扩大到未经记录的范围。",
        "S6": "保留记录者提供的感受，允许改述，不得虚构经历或额外的人生感悟。",
    }
    for x in cells():
        f = x["family"]
        if f not in forms or not x["keep"]:
            continue
        yield dict(
            task="synthetic-" + x["id"],
            block=x["block"],
            target=f,
            prompt=x["context"] + forms[f],
            checklist=checks[f]
            + "材料中的事实、限定和人物归属均需保留。字数为软目标。可接受的局部表达示例（不是全文）为“"
            + x["candidate"]
            + "”。",
        )


def plan(base, out, model, seed=174, track="synthetic"):
    verify(base, folders=("upstream",))
    u = base / "upstream"
    t = u / "examples/tasks"
    shared = re.search(r"^> (.+)", (u / "docs/pilot-protocol.md").read_text(), re.M)[1]
    style = re.search(r"^> (.+)", (t / "index.md").read_text(), re.M)[1]
    jobs = []
    rng = random.Random(seed)
    if track == "upstream":
        cases = []
        for task, v, p, r in tasks(base):
            if v != "0.3":
                continue
            if task == "project-writeup":
                assert r.count("v0.8.0, 117 stars") == 1
                r = r.replace("v0.8.0, 117 stars", "v0.12.0, 237 stars")
            cases.append(dict(task=task, prompt=p, checklist=r))
    else:
        cases = list(synthetic())
    bytask = {x["task"]: x for x in cases}
    assert len(bytask) == (64 if track == "synthetic" else 25)
    blocks = [(task, k) for task in bytask for k in range(5)]
    rng.shuffle(blocks)
    for task, k in blocks:
        for a in rng.sample(["A", "B"], 2):
            system = shared + ("\n\n" + style if a == "B" else "")
            jobs.append(
                dict(
                    id=uuid.UUID(int=rng.getrandbits(128)).hex,
                    model=model,
                    arm=a,
                    task=task,
                    rep=k,
                    track=track,
                    temperature=0.7,
                    max_tokens=4096,
                    messages=[
                        dict(role="system", content=system),
                        dict(role="user", content=bytask[task]["prompt"]),
                    ],
                )
            )
    out.mkdir(parents=True, exist_ok=False)
    write(out / "plan.jsonl", jobs)
    write(out / "criteria.jsonl", cases)
    (out / "protocol.json").write_text(
        json.dumps(
            dict(
                model=model,
                seed=seed,
                track=track,
                policy="strict-v1",
                version="0.3",
                local_patch="project-writeup rubric counts match prompt"
                if track == "upstream"
                else None,
                plan_sha256=hashlib.sha256(
                    (out / "plan.jsonl").read_bytes()
                ).hexdigest(),
            ),
            indent=2,
        )
    )


def locked(out):
    p = out / "plan.jsonl"
    meta = json.loads((out / "protocol.json").read_text())
    if hashlib.sha256(p.read_bytes()).hexdigest() != meta["plan_sha256"]:
        raise ValueError("changed plan")
    return read(p)


def payload(j):
    return {k: j[k] for k in ["messages", "model", "temperature", "max_tokens"]}


def sample(out, endpoint, limit):
    if not endpoint.startswith("https://") and not endpoint.startswith(
        ("http://localhost:", "http://127.0.0.1:")
    ):
        raise ValueError("Use HTTPS or a local server")
    if limit < 1:
        raise ValueError("positive request limit required")
    jobs = locked(out)
    folder = out / "records"
    folder.mkdir(exist_ok=True)
    key = os.environ.get("CUE_API_KEY")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    for j in jobs:
        p = folder / (j["id"] + ".json")
        if p.exists():
            if "raw" not in json.loads(p.read_text()):
                raise ValueError("unresolved request " + str(p))
            continue
        request = Request(
            endpoint, data=json.dumps(payload(j)).encode(), headers=headers
        )
        meta = dict(id=j["id"], time=time.time(), host=request.host)
        with p.open("x") as h:
            json.dump(meta, h)
        with urlopen(request, timeout=240) as res:
            raw = json.load(res)
        meta["raw"] = raw
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False))
        tmp.replace(p)
        raw["choices"][0]["message"]["content"]
        limit -= 1
        if limit == 0:
            break


def answers(out):
    for j in locked(out):
        p = out / "records" / (j["id"] + ".json")
        r = json.loads(p.read_text())
        if r["id"] != j["id"]:
            raise ValueError("record mismatch")
        yield j, r["raw"]["choices"][0]["message"]["content"] or ""


def blind(out):
    cases = {x["task"]: x for x in read(out / "criteria.jsonl")}
    packets = [
        dict(
            id=j["id"],
            task_id=j["task"],
            prompt=cases[j["task"]]["prompt"],
            rubric=cases[j["task"]]["checklist"],
            answer=t,
        )
        for j, t in answers(out)
    ]
    random.SystemRandom().shuffle(packets)
    write(out / "blind.jsonl", packets)


def grade(base, out):
    verify(base, folders=("upstream",))
    jobs = list(answers(out))
    rows = read(out / "reviews.jsonl")
    r = {x["id"]: x for x in rows}
    if len(rows) != len(r) or set(r) != {j["id"] for j, _ in jobs}:
        raise ValueError("duplicates, missing or extra reviews")
    scores = []
    for j, t in jobs:
        x = r[j["id"]]
        if (x["task_id"], x["answer"], x["rubric_version"]) != (j["task"], t, "0.3"):
            raise ValueError("review mismatch")
        z = subprocess.run(
            [sys.executable, str(base / "upstream/scripts/score_review.py"), "-"],
            input=json.dumps(x),
            text=True,
            capture_output=True,
        )
        if z.returncode not in [0, 1, 2]:
            raise ValueError(z.stdout)
        scores.append(
            dict(
                id=j["id"],
                task=j["task"],
                arm=j["arm"],
                rep=j["rep"],
                **json.loads(z.stdout),
            )
        )
    write(out / "scores.jsonl", scores)
    from collections import Counter

    for a in "AB":
        print(a, Counter(x["overall"] for x in scores if x["arm"] == a))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="action", required=True)
    for k in ["plan", "sample", "blind", "grade"]:
        p = sub.add_parser(k)
        p.add_argument("out", type=Path)
        if k in ["plan", "grade"]:
            p.add_argument("--base", type=Path, default=ROOT / "sources")
        if k == "plan":
            p.add_argument("--model", required=True)
            p.add_argument(
                "--track", choices=["upstream", "synthetic"], default="synthetic"
            )
            p.add_argument("--seed", type=int, default=174)
        if k == "sample":
            p.add_argument("--endpoint", required=True)
            p.add_argument("--limit", type=int, required=True)
    args = vars(ap.parse_args())
    globals()[args.pop("action")](**args)
