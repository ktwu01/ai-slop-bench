#!/usr/bin/env python3
"""Cross-judge an existing Harbor pilot run with a blinded Claude judge.

Reads every trial's saved verbatim `output.txt` from `--job-dir` (e.g.
`jobs/pilot-gpt-26tasks-r1`), runs an isolated blinded `claude -p` editorial
judge against the current Harbor task's hidden rubric bundle (`harbor/<arm>/tasks/<id>/tests`),
validates via `tests/verify.py` (`score_review.py`), writes `verifier_claude/`,
and emits a GPT-judge vs. Claude-judge agreement report (`cross_judge_claude.md`).
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from run_harbor_codex import (  # noqa: E402
    build_blinded_judge_prompt,
    build_judge_schema,
    run_verifier,
)

JUDGE_TIMEOUT_SEC = 300


def run_claude_judge(
    prompt: str,
    schema: dict[str, object],
    cwd: Path,
    *,
    model: str | None = None,
    effort: str | None = None,
) -> tuple[int, dict[str, object] | None, str, float]:
    cmd = [
        "claude",
        "-p",
        "--tools",
        "",
        "--disable-slash-commands",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--system-prompt",
        "You are a strict editorial grader. Return only the JSON object required by the schema.",
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(schema, ensure_ascii=False),
    ]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            input=prompt,
            capture_output=True,
            text=True,
            timeout=JUDGE_TIMEOUT_SEC,
            cwd=str(cwd),
        )
        elapsed = round(time.monotonic() - t0, 3)
    except subprocess.TimeoutExpired:
        return 124, None, "timeout", round(time.monotonic() - t0, 3)

    if proc.returncode != 0:
        return proc.returncode, None, (proc.stderr or proc.stdout).strip()[:400], elapsed
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return 1, None, f"non_json_stdout: {exc}", elapsed
    if payload.get("is_error"):
        return 1, payload, str(payload.get("result", "claude error"))[:400], elapsed
    return 0, payload, "", elapsed


def judge_one(
    rec: dict[str, object],
    job_dir: Path,
    harbor_dir: Path,
    work_dir: Path,
    *,
    model: str | None,
    effort: str | None,
    resume: bool,
) -> dict[str, object]:
    task_id = str(rec["task_id"])
    arm = str(rec["arm"])
    rep = int(rec["rep"])
    trial_dir = job_dir / arm / f"{task_id}__rep{rep}"
    out_file = trial_dir / "output.txt"
    v_claude = trial_dir / "verifier_claude"
    v_claude.mkdir(parents=True, exist_ok=True)
    result_path = v_claude / "cross_record.json"

    if resume and result_path.exists():
        try:
            cached = json.loads(result_path.read_text(encoding="utf-8"))
            if cached.get("claude_error") is None and cached.get("claude_overall") is not None:
                return cached
        except (json.JSONDecodeError, OSError):
            pass

    base: dict[str, object] = {
        "task_id": task_id,
        "arm": arm,
        "rep": rep,
        "rubric_version": rec["rubric_version"],
        "orig_overall": rec.get("overall"),
        "orig_reward": rec.get("reward"),
        "orig_failed": rec.get("failed_checks", []),
        "orig_infra_error": rec.get("infra_error"),
        "claude_overall": None,
        "claude_reward": None,
        "claude_failed": [],
        "claude_unresolved": [],
        "claude_error": None,
        "claude_model": None,
        "claude_elapsed_sec": 0.0,
    }

    if not out_file.exists() or not out_file.read_text(encoding="utf-8", errors="replace").strip():
        base["claude_error"] = "no_output_to_judge"
        result_path.write_text(json.dumps(base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return base

    answer_text = out_file.read_text(encoding="utf-8", errors="replace")
    tests_dir = harbor_dir / arm / "tasks" / task_id / "tests"
    meta = json.loads((tests_dir / "meta.json").read_text(encoding="utf-8"))
    rubric_ver = str(meta["rubric_version"])

    judge_prompt = build_blinded_judge_prompt(tests_dir, meta, answer_text)
    schema = build_judge_schema(rubric_ver)
    cwd = work_dir / f"{arm}__{task_id}__rep{rep}"
    cwd.mkdir(parents=True, exist_ok=True)

    rc, payload, err, elapsed = run_claude_judge(judge_prompt, schema, cwd, model=model, effort=effort)
    base["claude_elapsed_sec"] = elapsed
    if payload:
        (v_claude / "claude_raw.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        mu = payload.get("modelUsage") or {}
        if isinstance(mu, dict) and mu:
            base["claude_model"] = next(iter(mu.keys()))

    if rc != 0 or not payload or not isinstance(payload.get("structured_output"), dict):
        base["claude_error"] = err or f"missing_structured_output(rc={rc})"
        result_path.write_text(json.dumps(base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return base

    review_obj = dict(payload["structured_output"])
    review_obj["answer"] = answer_text
    review_obj["task_id"] = task_id
    review_obj["rubric_version"] = rubric_ver
    review_obj["policy_version"] = "strict-v1"
    review_in = v_claude / "review_input.json"
    review_in.write_text(json.dumps(review_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    vrc, reward, vlogs = run_verifier(tests_dir, out_file, v_claude, review_json=review_in)
    (v_claude / "verify.log").write_text(vlogs + "\n", encoding="utf-8")
    if vrc >= 2 or not reward or reward.get("verifier_ok") != 1.0:
        base["claude_error"] = f"verifier_rejected(rc={vrc}): {vlogs[:240]}"
    else:
        scored = json.loads((v_claude / "score_summary.json").read_text(encoding="utf-8"))
        base["claude_overall"] = scored["overall"]
        base["claude_reward"] = reward["reward"]
        base["claude_failed"] = scored["failed_checks"]
        base["claude_unresolved"] = scored["unresolved_checks"]

    result_path.write_text(json.dumps(base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return base


def render_report(rows: list[dict[str, object]], job_dir: Path) -> str:
    if rows and all(r["orig_overall"] in (None, "unjudged") for r in rows):
        lines = [f"# Claude evaluation (`{job_dir.name}`)", "",
                 "| Task | Arm | Claude | Failed checks or error |", "|---|---|---|---|"]
        for r in rows:
            detail = r["claude_error"] or ", ".join(r["claude_failed"]) or "—"
            lines.append(f"| {r['task_id']} | {r['arm']} | {r['claude_overall'] or 'error'} | {detail} |")
        return "\n".join(lines) + "\n"
    both = [r for r in rows if r["orig_overall"] not in (None, "unjudged")
            and not r["orig_infra_error"] and not r["claude_error"]]
    agree_overall = sum(1 for r in both if r["orig_overall"] == r["claude_overall"])
    pct = round(100.0 * agree_overall / len(both), 1) if both else 0.0

    checks = ["style.S1", "style.S2", "style.S3", "style.S4", "style.S5", "style.S6", "style.S7", "validity", "fidelity", "task_fitness"]
    lines = [
        f"# Cross-Judge Agreement Report: GPT Judge vs. Claude Judge (`{job_dir.name}`)",
        "",
        f"- Paired valid judgments: **{len(both)}** / {len(rows)}",
        f"- Overall `strict-v1` agreement: **{agree_overall}/{len(both)} ({pct}%)**",
        "",
        "## Pass Rates (v0.3 only, paired valid)",
        "",
        "| Arm | n | GPT-Judge Pass | Claude-Judge Pass | Overall Agree |",
        "|---|---:|---:|---:|---:|",
    ]
    for arm in ("arm-a", "arm-b"):
        sub = [r for r in both if r["rubric_version"] == "0.3" and r["arm"] == arm]
        gp = sum(1 for r in sub if r["orig_overall"] == "pass")
        cp = sum(1 for r in sub if r["claude_overall"] == "pass")
        ag = sum(1 for r in sub if r["orig_overall"] == r["claude_overall"])
        lines.append(f"| `{arm}` | {len(sub)} | {gp}/{len(sub)} | {cp}/{len(sub)} | {ag}/{len(sub)} |")

    lines.extend([
        "",
        "## Per-Check Failure Counts & Agreement (v0.3 paired)",
        "",
        "| Check | GPT Fail | Claude Fail | Both Fail | GPT-only | Claude-only | Exact Agree |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    v03 = [r for r in both if r["rubric_version"] == "0.3"]
    for chk in checks:
        gf = cf = bf = go = co = ag = 0
        for r in v03:
            g_hit = chk in r["orig_failed"]
            c_hit = chk in r["claude_failed"]
            gf += int(g_hit)
            cf += int(c_hit)
            bf += int(g_hit and c_hit)
            go += int(g_hit and not c_hit)
            co += int(c_hit and not g_hit)
            ag += int(g_hit == c_hit)
        ap = round(100.0 * ag / len(v03), 1) if v03 else 0.0
        lines.append(f"| `{chk}` | {gf} | {cf} | {bf} | {go} | {co} | {ag}/{len(v03)} ({ap}%) |")

    lines.extend([
        "",
        "## Trial-by-Trial Comparison",
        "",
        "| Task | Arm | GPT Judge | Claude Judge | Match? |",
        "|---|---|---|---|---|",
    ])
    for r in rows:
        g_txt = r["orig_infra_error"] or f"{r['orig_overall']} ({', '.join(r['orig_failed']) or '—'})"
        c_txt = r["claude_error"] or f"{r['claude_overall']} ({', '.join(r['claude_failed']) or '—'})"
        match = "skip" if (r["orig_overall"] in (None, "unjudged") or r["orig_infra_error"] or r["claude_error"]) else ("YES" if r["orig_overall"] == r["claude_overall"] else "**DIFF**")
        lines.append(f"| `{r['task_id']}` | `{r['arm']}` | {g_txt} | {c_txt} | {match} |")

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Cross-judge a Harbor job directory using blinded Claude.")
    parser.add_argument("--job-dir", type=Path, required=True)
    parser.add_argument("--harbor-dir", type=Path, default=ROOT / "harbor")
    parser.add_argument("--model", type=str, default=None, help="Claude model alias or full ID (default: Claude default)")
    parser.add_argument("--effort", type=str, default="medium")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    summary_path = args.job_dir / "summary.json"
    if not summary_path.exists():
        print(f"Missing {summary_path}", file=sys.stderr)
        return 2
    records = json.loads(summary_path.read_text(encoding="utf-8"))
    work_dir = args.job_dir / "_work_claude_judge"
    work_dir.mkdir(parents=True, exist_ok=True)

    print(f"Cross-judging {len(records)} trials from {args.job_dir} with Claude (workers={args.workers})", flush=True)
    results_by_idx: dict[int, dict[str, object]] = {}
    lock = threading.Lock()
    done = 0

    def persist() -> None:
        ordered = [results_by_idx[i] for i in sorted(results_by_idx)]
        (args.job_dir / "cross_judge_claude.json").write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (args.job_dir / "cross_judge_claude.md").write_text(render_report(ordered, args.job_dir), encoding="utf-8")

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {
            pool.submit(
                judge_one, rec, args.job_dir, args.harbor_dir, work_dir,
                model=args.model, effort=args.effort, resume=args.resume,
            ): i
            for i, rec in enumerate(records)
        }
        for fut in as_completed(futs):
            i = futs[fut]
            res = fut.result()
            with lock:
                done += 1
                results_by_idx[i] = res
                persist()
                status = res["claude_error"] or f"{res['claude_overall']} (failed={res['claude_failed']})"
                print(f"[{done}/{len(records)}] {res['arm']} / {res['task_id']} -> GPT:{res['orig_overall']} | Claude:{status}", flush=True)

    ordered = [results_by_idx[i] for i in sorted(results_by_idx)]
    report = render_report(ordered, args.job_dir)
    print("\n" + report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
