#!/usr/bin/env python3
"""Collect primary Opus reviews or a deterministic second-judge sample using CLI logins."""
from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cross_judge_claude import judge_one
from run_harbor_codex import (ROOT, build_blinded_judge_prompt, build_judge_schema, parse_codex_jsonl,
                              run_codex_cmd, run_verifier)

MODELS = ("gpt-6-luna", "gpt-6.2-sol", "claude-haiku-5-5", "claude-sonnet-5-5")
ASTRA = "gpt-6.3-astra"
OPUS = "claude-opus-5-5"
ARMS = ("arm-a", "arm-b")
PANEL = ROOT / "results" / "paired-cli-r1"
JOBS = ROOT / "jobs" / "panel"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


TASKS = sorted(p.name for p in (ROOT / "harbor/arm-a/tasks").iterdir()
               if p.is_dir() and read(p / "tests/meta.json")["rubric_version"] == "0.3")
SUBSET = sorted(TASKS, key=lambda t: hashlib.sha256(t.encode()).hexdigest())[:5]


def source(model, arm, task):
    base = ROOT / "results/astra-low-r1/runs/gpt" if model == ASTRA else JOBS / model
    return base / arm / f"{task}__rep1"


def delivered(model, arm, task):
    trial = source(model, arm, task)
    output = trial / "output.txt"
    if output.is_file():
        return output, "file" if model.startswith("gpt") else "reply"
    if not model.startswith("gpt") or not (trial / "trial_manifest.json").exists():
        return output, "pending"
    # Keep alternative texts outside the original trial and preserve its failure.
    log = (trial / "solver_stdout.jsonl").read_text(encoding="utf-8")
    parsed = parse_codex_jsonl(log)
    if not parsed["completed"] or parsed["failed_event"] or read(trial / "trial_manifest.json")["solver_rc"]:
        raise ValueError(f"Unsuccessful generation: {trial}")
    original = JOBS / model / "_work" / f"{arm}__{trial.name}__solver" / "output.txt"
    if original.is_file() and parsed.get("recovered"):
        answer, mode = original.read_text(encoding="utf-8"), "reconnected_file"
    else:
        events = [json.loads(line) for line in log.splitlines()]
        messages = [e["item"]["text"] for e in events if e["type"] == "item.completed"
                    and e["item"].get("type") == "agent_message" and e["item"].get("phase") == "final_answer"]
        if len(messages) != 1 or not messages[0].strip():
            raise ValueError(f"No unambiguous final answer: {trial}")
        answer, mode = messages[0], "reply_only"
    alt = JOBS / "alternative" / model / arm / trial.name / "output.txt"
    alt.parent.mkdir(parents=True, exist_ok=True)
    if not alt.exists():
        alt.write_text(answer, encoding="utf-8")
    if alt.read_text(encoding="utf-8") != answer:
        raise ValueError(f"Changed answer: {trial}")
    return alt, mode


def primary_review(key, *, collect=False):
    """Use the first valid judgment. One fresh retry only after invalid JSON/evidence."""
    model, arm, task = key
    answer, _ = delivered(*key)
    first = answer.parent / "verifier_claude"
    retry = JOBS / "retry" / model / arm / answer.parent.name / "verifier_claude"
    for i, verifier in enumerate((first, retry), 1):
        record = verifier / "cross_record.json"
        if not record.exists() and collect:
            job = verifier.parents[2]
            if i == 2:
                verifier.parent.mkdir(parents=True, exist_ok=True)
                (verifier.parent / "output.txt").write_bytes(answer.read_bytes())
            judge_one(read(source(*key) / "trial_manifest.json"), job, ROOT / "harbor",
                      job / "_work_claude_judge", model=OPUS, effort="medium", resume=True)
        result = read(record)
        if not result["claude_error"]:
            return verifier, i
        if not result["claude_error"].startswith(("verifier_rejected", "missing_structured_output")):
            raise ValueError(f"Review failed at {record}")
    raise ValueError(f"No valid review at {first}")


def collect_primary(key):
    _, attempt = primary_review(key, collect=True)
    print(*key, attempt, flush=True)
    return "valid"


def check(key):
    model, arm, task = key
    answer, _ = delivered(*key)
    if not answer.is_file():
        return "pending"
    text = answer.read_text(encoding="utf-8")
    folder = JOBS / "second" / model / arm / task
    folder.mkdir(parents=True, exist_ok=True)
    tests = ROOT / "harbor" / arm / "tasks" / task / "tests"
    meta = read(tests / "meta.json")
    prompt = build_blinded_judge_prompt(tests, meta, text)
    for i in (1, 2):
        trial = folder / str(i)
        if (trial / "score_summary.json").exists():
            if read(trial / "review.json")["answer"] != text:
                raise ValueError("Answer changed since judging")
            return "cached"
        if trial.exists():
            continue
        trial.mkdir()
        # No model name, arm, earlier verdict, or repository in the judge workspace.
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            schema, output = cwd / "schema.json", cwd / "response.json"
            schema.write_text(json.dumps(build_judge_schema("0.3")), encoding="utf-8")
            rc, log, err, _, parsed = run_codex_cmd(
                prompt, cwd, sandbox="read-only", timeout_sec=300, model=ASTRA,
                reasoning_effort="medium", output_schema=schema, output_last_message=output)
            (trial / "events.jsonl").write_text(log, encoding="utf-8")
            if (rc or not output.exists() or not parsed["completed"] or parsed["failed_event"]
                    or parsed["model"] not in (None, ASTRA)):
                (trial / "error.txt").write_text(err[:1000], encoding="utf-8")
                continue
            try:
                review = read(output)
            except json.JSONDecodeError:
                continue
            if not isinstance(review, dict):
                continue
        review.update(answer=text, task_id=task, rubric_version="0.3", policy_version="strict-v1")
        path = trial / "input.json"
        path.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
        rc, reward, logs = run_verifier(tests, answer, trial, review_json=path)
        (trial / "verify.log").write_text(logs, encoding="utf-8")
        if rc in (0, 1) and reward and reward.get("semantic_judged"):
            print(*key, "validated", i, flush=True)
            return "valid"
    print(*key, "invalid", flush=True)
    return "invalid"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--primary", action="store_true", help="Collect Opus judgments on the four new models")
    args = parser.parse_args()
    keys = [(m, arm, t) for t in SUBSET for m in (ASTRA, *MODELS) for arm in ARMS]
    if args.primary:
        keys = [(m, a, t) for t in TASKS for m in MODELS for a in ARMS]
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(collect_primary if args.primary else check, keys))
    print({k: results.count(k) for k in set(results)})
    raise SystemExit(int(any(x in ("invalid", "pending") for x in results)))
