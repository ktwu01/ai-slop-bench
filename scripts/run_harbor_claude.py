#!/usr/bin/env python3
"""Run Harbor-formatted AI Slop Bench tasks using local Claude CLI.

Mirrors scripts/run_harbor_codex.py for a second frontier model family (Claude):
  - Reads `harbor/<arm>/tasks/<task_id>/instruction.md` (same frozen prompts)
  - Runs each solver trial in an isolated empty directory with:
      --tools "" --disable-slash-commands --strict-mcp-config
      --no-session-persistence --system-prompt "You are a helpful assistant."
  - Writes the returned text to `output.txt`, runs Harbor `tests/verify.py` (Layer 1),
    then runs a blinded editorial judge (Claude or Codex, default Claude) and validates
    through `tests/verify.py` (`score_review.py`) -> Harbor `reward.json`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime as dt
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from cross_judge_claude import run_claude_judge  # noqa: E402
from run_harbor_codex import (  # noqa: E402
    build_blinded_judge_prompt,
    build_judge_schema,
    render_summary_md,
    run_codex_cmd,
    run_verifier,
)

DEFAULT_HARBOR_DIR = ROOT / "harbor"
DEFAULT_JOBS_DIR = ROOT / "jobs"

SOLVER_TIMEOUT_SEC = 300
DELIVERY_LINE = (
    "Write only the final requested text to `/app/output.txt` "
    "(UTF-8 plain text, no extra explanation or wrapper)."
)


def run_claude_solver(
    prompt: str,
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
        "You are a helpful assistant.",
        "--output-format",
        "json",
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
            timeout=SOLVER_TIMEOUT_SEC,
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


def run_one_trial(
    task_dir: Path,
    arm: str,
    rep: int,
    job_root: Path,
    work_root: Path,
    *,
    model: str | None,
    effort: str | None,
    judge_backend: str,
    judge_model: str | None,
    judge_effort: str | None,
    skip_judge: bool,
) -> dict[str, object]:
    tests_dir = task_dir / "tests"
    meta = json.loads((tests_dir / "meta.json").read_text(encoding="utf-8"))
    task_id = str(meta["task_id"])
    rubric_ver = str(meta["rubric_version"])

    trial_name = f"{task_id}__rep{rep}"
    trial_dir = job_root / arm / trial_name
    verifier_dir = trial_dir / "verifier"
    trial_dir.mkdir(parents=True, exist_ok=True)
    verifier_dir.mkdir(parents=True, exist_ok=True)

    solver_ws = work_root / f"{arm}__{trial_name}__solver"
    solver_ws.mkdir(parents=True, exist_ok=True)

    raw_instruction = (task_dir / "instruction.md").read_text(encoding="utf-8")
    # In direct-text --tools "" mode, strip only the Harbor file-write line so the
    # model returns the requested prose directly instead of mentioning /app/output.txt.
    solver_prompt = raw_instruction.replace(DELIVERY_LINE + "\n\n", "").replace(DELIVERY_LINE, "")
    (trial_dir / "prompt_sent.md").write_text(solver_prompt, encoding="utf-8")

    rc, payload, err, elapsed = run_claude_solver(solver_prompt, solver_ws, model=model, effort=effort)
    if payload:
        (trial_dir / "solver_raw.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    resolved_model = model or "<claude-default>"
    if payload and isinstance(payload.get("modelUsage"), dict) and payload["modelUsage"]:
        resolved_model = next(iter(payload["modelUsage"].keys()))

    record: dict[str, object] = {
        "task_id": task_id,
        "arm": arm,
        "rep": rep,
        "rubric_version": rubric_ver,
        "policy_version": "strict-v1",
        "solver_backend": "claude",
        "solver_model": resolved_model,
        "solver_model_arg": model,
        "solver_effort": effort or "<claude-default>",
        "solver_elapsed_sec": elapsed,
        "solver_rc": rc,
        "solver_usage": payload.get("usage") if payload else None,
        "solver_cost_usd": payload.get("total_cost_usd") if payload else None,
        "judge_backend": judge_backend,
        "infra_error": None,
        "reward": None,
        "overall": None,
        "failed_checks": [],
        "unresolved_checks": [],
        "char_count": 0,
        "literal_s1_hits": 0,
    }

    if rc != 0 or not payload:
        record["infra_error"] = f"solver_failed(rc={rc}): {err}"
        (trial_dir / "trial_manifest.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return record

    answer_text = str(payload.get("result") or "")
    out_file = trial_dir / "output.txt"
    out_file.write_text(answer_text, encoding="utf-8")

    # Layer 1: Harbor deterministic checks
    _vrc, reward_l1, vlogs_l1 = run_verifier(tests_dir, out_file, verifier_dir, review_json=None)
    (verifier_dir / "verify_l1.log").write_text(vlogs_l1 + "\n", encoding="utf-8")
    if reward_l1:
        record["char_count"] = int(reward_l1.get("char_count", 0))
        record["literal_s1_hits"] = int(reward_l1.get("literal_s1_hits", 0))

    if not answer_text.strip():
        record["overall"] = "fail"
        record["reward"] = 0.0
        record["failed_checks"] = ["validity"]
        (trial_dir / "trial_manifest.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return record

    if skip_judge:
        record["overall"] = "unjudged"
        (trial_dir / "trial_manifest.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return record

    # Layer 2: blinded semantic judge
    judge_ws = work_root / f"{arm}__{trial_name}__judge"
    judge_ws.mkdir(parents=True, exist_ok=True)
    judge_prompt = build_blinded_judge_prompt(tests_dir, meta, answer_text)
    schema = build_judge_schema(rubric_ver)

    review_obj: dict[str, object] | None = None
    if judge_backend == "claude":
        jrc, jpayload, jerr, jelapsed = run_claude_judge(
            judge_prompt, schema, judge_ws, model=judge_model, effort=judge_effort
        )
        record["judge_elapsed_sec"] = jelapsed
        if jpayload:
            (verifier_dir / "judge_raw.json").write_text(json.dumps(jpayload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            record["judge_model"] = next(iter(jpayload.get("modelUsage") or {}), judge_model)
            record["judge_cost_usd"] = jpayload.get("total_cost_usd")
        if jrc != 0 or not jpayload or not isinstance(jpayload.get("structured_output"), dict):
            record["infra_error"] = f"judge_failed(rc={jrc}): {jerr}"
        else:
            review_obj = dict(jpayload["structured_output"])
    else:
        schema_path = judge_ws / "review_schema.json"
        schema_path.write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
        raw_review_path = judge_ws / "judge_raw.json"
        jrc, jout, jerr, jelapsed, jparsed = run_codex_cmd(
            judge_prompt,
            judge_ws,
            sandbox="read-only",
            timeout_sec=300,
            model=judge_model,
            reasoning_effort=judge_effort,
            output_schema=schema_path,
            output_last_message=raw_review_path,
        )
        record["judge_elapsed_sec"] = jelapsed
        (verifier_dir / "judge_stdout.jsonl").write_text(jout, encoding="utf-8")
        if jrc != 0 or not raw_review_path.exists():
            record["infra_error"] = f"judge_failed(rc={jrc}, event={jparsed.get('failed_event')})"
        else:
            review_obj = json.loads(raw_review_path.read_text(encoding="utf-8"))

    if review_obj is None:
        (trial_dir / "trial_manifest.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return record

    review_obj["answer"] = answer_text
    review_obj["task_id"] = task_id
    review_obj["rubric_version"] = rubric_ver
    review_obj["policy_version"] = "strict-v1"
    full_review_path = verifier_dir / "review_input.json"
    full_review_path.write_text(json.dumps(review_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    vrc2, reward_l2, vlogs_l2 = run_verifier(tests_dir, out_file, verifier_dir, review_json=full_review_path)
    (verifier_dir / "verify_l2.log").write_text(vlogs_l2 + "\n", encoding="utf-8")
    if vrc2 >= 2 or not reward_l2 or reward_l2.get("verifier_ok") != 1.0:
        record["infra_error"] = f"verifier_rejected_review(rc={vrc2}): {vlogs_l2[:240]}"
    else:
        scored = json.loads((verifier_dir / "score_summary.json").read_text(encoding="utf-8"))
        record["overall"] = scored["overall"]
        record["reward"] = reward_l2["reward"]
        record["failed_checks"] = scored["failed_checks"]
        record["unresolved_checks"] = scored["unresolved_checks"]

    (trial_dir / "trial_manifest.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Harbor AI Slop Bench tasks via local Claude CLI.")
    parser.add_argument("--harbor-dir", type=Path, default=DEFAULT_HARBOR_DIR)
    parser.add_argument("--jobs-dir", type=Path, default=DEFAULT_JOBS_DIR)
    parser.add_argument("--arms", nargs="+", choices=["arm-a", "arm-b"], default=["arm-a", "arm-b"])
    parser.add_argument("--tasks", nargs="*")
    parser.add_argument("--rubric-version", choices=["0.2", "0.3"], help="Limit tasks to one rubric version")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--model", type=str, default=None, help="Claude model alias or ID (default: Claude default)")
    parser.add_argument("--effort", type=str, default=None, help="Claude effort level (low/medium/high)")
    parser.add_argument("--judge-backend", choices=["claude", "codex"], default="claude")
    parser.add_argument("--judge-model", type=str, default=None)
    parser.add_argument("--judge-effort", type=str, default="medium")
    parser.add_argument("--skip-judge", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--run-id", type=str, default=None)
    args = parser.parse_args()

    run_id = args.run_id or dt.datetime.now().strftime("harbor-claude-%Y%m%d-%H%M%S")
    job_root = args.jobs_dir / run_id
    work_root = job_root / "_work"
    job_root.mkdir(parents=True, exist_ok=True)
    work_root.mkdir(parents=True, exist_ok=True)

    first_arm_tasks = args.harbor_dir / args.arms[0] / "tasks"
    all_ids = sorted(p.name for p in first_arm_tasks.iterdir() if p.is_dir())
    if args.rubric_version:
        all_ids = [tid for tid in all_ids if json.loads(
            (first_arm_tasks / tid / "tests" / "meta.json").read_text(encoding="utf-8")
        )["rubric_version"] == args.rubric_version]
        if not all_ids:
            parser.error("No tasks for the requested rubric version")
    selected = args.tasks if args.tasks else all_ids
    missing = [t for t in selected if t not in all_ids]
    if missing:
        print(f"Unknown task IDs: {', '.join(missing)}", file=sys.stderr)
        return 2

    schedule: list[tuple[int, str, str]] = []
    for rep in range(1, args.repeat + 1):
        for task_id in selected:
            for arm in args.arms:
                schedule.append((rep, task_id, arm))

    workers = max(1, args.workers)
    print(f"Run ID: {run_id} (solver=claude, judge={args.judge_backend}, workers={workers})")
    print(f"Scheduled {len(schedule)} trials", flush=True)

    records_by_idx: dict[int, dict[str, object]] = {}
    lock = threading.Lock()
    done_count = 0

    def persist_checkpoint() -> None:
        ordered = [records_by_idx[i] for i in sorted(records_by_idx)]
        (job_root / "summary.json").write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (job_root / "summary.md").write_text(render_summary_md(ordered, run_id), encoding="utf-8")

    def execute(idx: int, rep: int, task_id: str, arm: str) -> tuple[int, dict[str, object]]:
        manifest_path = job_root / arm / f"{task_id}__rep{rep}" / "trial_manifest.json"
        if args.resume and manifest_path.exists():
            try:
                existing = json.loads(manifest_path.read_text(encoding="utf-8"))
                if (existing.get("solver_model_arg", existing.get("solver_model")) != args.model
                        or existing.get("solver_effort") != (args.effort or "<claude-default>")):
                    raise RuntimeError(f"Solver configuration differs from {manifest_path}. Use a fresh --run-id.")
                if existing.get("infra_error") is None and existing.get("overall") is not None:
                    if (existing["overall"] == "unjudged") != args.skip_judge:
                        raise RuntimeError(f"Judge configuration differs from {manifest_path}. Use a fresh --run-id.")
                    return idx, existing
            except (json.JSONDecodeError, OSError):
                pass
        task_dir = args.harbor_dir / arm / "tasks" / task_id
        rec = run_one_trial(
            task_dir, arm, rep, job_root, work_root,
            model=args.model, effort=args.effort,
            judge_backend=args.judge_backend, judge_model=args.judge_model, judge_effort=args.judge_effort,
            skip_judge=args.skip_judge,
        )
        return idx, rec

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(execute, idx, rep, task_id, arm) for idx, (rep, task_id, arm) in enumerate(schedule)]
        for fut in as_completed(futs):
            idx, rec = fut.result()
            with lock:
                done_count += 1
                records_by_idx[idx] = rec
                persist_checkpoint()
                status = rec["infra_error"] or (
                    f"{rec['overall']} (reward={rec['reward']}, chars={rec['char_count']}, "
                    f"s1_lit={rec['literal_s1_hits']}, failed={rec['failed_checks']})"
                )
                print(f"[{done_count}/{len(schedule)}] {rec['arm']} / {rec['task_id']} (rep {rec['rep']}) -> {status}", flush=True)

    ordered = [records_by_idx[i] for i in sorted(records_by_idx)]
    print("\n" + render_summary_md(ordered, run_id))
    print(f"Saved results to {job_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
