#!/usr/bin/env python3
"""Offline, zero-API, deterministic score reproduction for an archived snapshot.

Replays every Harbor task's `tests/verify.py` (Layer 1 deterministic checks +
`scripts/score_review.py` quote & strict-v1 validation) over every saved verbatim
`output.txt` and `review_claude.json` (and `review_gpt.json` if present) under
`results/<snapshot_id>/`, verifying that every archived reward and summary count
reproduces identically.

Usage:
    python3 scripts/reproduce_scores.py results/pilot-2026-12
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import build_leaderboard as board
import cross_judge_claude
import export_pilot_snapshot
import export_astra
from run_harbor_claude import DELIVERY_LINE

ROOT = Path(__file__).resolve().parent.parent


def verify_pair(tests_dir: Path, output_path: Path, review_path: Path) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        env = os.environ.copy()
        env["SLOP_OUTPUT_PATH"] = str(output_path)
        env["SLOP_REVIEW_JSON"] = str(review_path)
        env["SLOP_REWARD_DIR"] = str(work)
        env["SLOP_ENABLE_API_JUDGE"] = "0"
        proc = subprocess.run(
            [sys.executable, str(tests_dir / "verify.py")],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        reward_path = work / "reward.json"
        if proc.returncode >= 2 or not reward_path.exists():
            raise RuntimeError(f"verify.py failed (rc={proc.returncode}): {(proc.stdout + proc.stderr).strip()}")
        reward = json.loads(reward_path.read_text(encoding="utf-8"))
        summary = json.loads((work / "score_summary.json").read_text(encoding="utf-8"))
        return {"reward": reward, "summary": summary, "hard": read(work / "hard_checks.json")}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_trial(row, snapshot, harbor, cross):
    fam, arm, tid, rep = (row[k] for k in ("family", "arm", "task_id", "rep"))
    trial = snapshot / "runs" / fam / arm / f"{tid}__rep{rep}"
    task = harbor / arm / "tasks" / tid
    tests = task / "tests"
    require(read(trial / "trial_meta.json") == row, f"{trial}: summary mismatch")
    meta = read(tests / "meta.json")
    require(all(row[k] == meta[k] for k in ("task_id", "arm", "rubric_version", "policy_version")),
            f"{trial}: task metadata mismatch")
    prompt = (task / "instruction.md").read_text(encoding="utf-8")
    if fam == "gpt":
        prompt = prompt.replace("/app/output.txt", "output.txt")
    else:
        prompt = prompt.replace(DELIVERY_LINE + "\n\n", "").replace(DELIVERY_LINE, "")
        if fam == "gemini":
            prompt += "\nReturn ONLY the requested Chinese text directly in your reply. Do not create files or call any tools.\n"
    require(prompt == (trial / "prompt.md").read_text(encoding="utf-8"), f"{trial}: prompt mismatch")
    out = trial / "output.txt"
    paired = fam == "gpt" and cross is not None
    scored = not row["error"]
    for key, filename, expected in (
        ("has_output", "output.txt", scored),
        ("has_review_claude", "review_claude.json", scored),
        ("has_review_gpt", "review_gpt.json", scored and paired),
    ):
        require(row[key] == expected == (trial / filename).is_file(), f"{trial}: unexpected or missing {filename}")
    if paired:
        pair = cross[arm, tid, rep]
        require(pair["orig_infra_error"] == row["error"] and pair["rubric_version"] == row["rubric_version"]
                and bool(pair["claude_error"]) == bool(row["error"]), f"{trial}: cross-judge status mismatch")
    if not scored:
        require(row["reward_claude"] is None and row["overall_claude"] is None, f"{trial}: scored error")
        return
    for judge in (["claude", "gpt"] if paired else ["claude"]):
        review = trial / f"review_{judge}.json"
        require(read(review)["task_id"] == tid, f"{review}: wrong task")
        res = verify_pair(tests, out, review)
        reward, summary = res["reward"], res["summary"]
        require(reward == read(trial / f"reward_{judge}.json"), f"{review}: reward mismatch")
        require(res["hard"] == read(trial / "hard_checks.json") and reward["char_count"] == row["char_count"]
                and reward["literal_s1_hits"] == row["literal_s1_hits"], f"{trial}: hard checks mismatch")
        result = (summary["overall"], summary["failed_checks"], reward["reward"])
        require(result[:2] == (row[f"overall_{judge}"], row[f"failed_{judge}"])
                and (judge != "claude" or result[2] == row["reward_claude"]), f"{review}: summary mismatch")
        if paired:
            prefix = "orig" if judge == "gpt" else "claude"
            require(result == tuple(pair[f"{prefix}_{k}"] for k in ("overall", "failed", "reward")),
                    f"{review}: cross-judge mismatch")


def audit(snapshot, harbor):
    rows = read(snapshot / "summary.json")
    manifest = read(snapshot / "manifest.json")
    expected = {(fam, arm, task.name, 1) for fam in board.JOB_MAP for arm in ("arm-a", "arm-b")
                for task in (harbor / arm / "tasks").iterdir() if task.is_dir()}
    keys = {(r["family"], r["arm"], r["task_id"], r["rep"]) for r in rows}
    astra = manifest["snapshot_id"] == board.ASTRA_DIR.name
    if astra:
        expected = {k for k in expected if k[0] == "gpt" and
                    read(harbor / k[1] / "tasks" / k[2] / "tests" / "meta.json")["rubric_version"] == "0.3"}
    require(keys == expected and len(rows) == len(keys) == manifest["total_trials"] > 0,
            "Missing or duplicate trials")
    if astra:
        require(len(rows) == 50 and all(
            r["solver_model_arg"] == r["solver_model"] == manifest["solver_model_arg"] == board.ASTRA
            and r["solver_model_reported"] in (None, board.ASTRA)
            and r["solver_effort"] == manifest["solver_effort"] == "low"
            and r["judge_model"] == manifest["judge_model"] == "claude-opus-5-5"
            and not r["error"] and r["overall_gpt"] is None for r in rows), "Invalid Astra series")
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda r: verify_trial(r, snapshot, harbor, None), rows))
        require((snapshot / "REPORT.md").read_text(encoding="utf-8") == export_astra.render_report(rows),
                "Astra report mismatch")
    else:
        pairs = read(snapshot / "cross_judge_gpt_vs_claude.json")
        cross = {(r["arm"], r["task_id"], r["rep"]): r for r in pairs}
        require(len(cross) == len(pairs) and set(cross) == {k[1:] for k in keys}, "Cross-judge coverage mismatch")
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda r: verify_trial(r, snapshot, harbor, cross), rows))
        md = snapshot / "cross_judge_gpt_vs_claude.md"
        require(md.read_text(encoding="utf-8") == cross_judge_claude.render_report(pairs, Path(board.JOB_MAP["gpt"])),
                "Cross-judge report mismatch")
        require((snapshot / "REPORT.md").read_text(encoding="utf-8") ==
                export_pilot_snapshot.render_report(rows, manifest, md), "REPORT.md mismatch")
    entries = board.collect_metrics(snapshot, None, astra=astra)
    pricing = board.ASTRA_PRICING if astra else board.PRICING_USD_PER_M
    require(read(snapshot / "leaderboard.json") == {"pricing_usd_per_m": pricing, "entries": entries},
            "Leaderboard mismatch")
    for name, svg in zip(("leaderboard.svg", "leaderboard_cli.svg"), board.render_charts(entries)):
        require((snapshot / name).read_text(encoding="utf-8") == svg, f"{name} mismatch")
    print(f"Verified {len(rows)} prompts, {sum(r['has_review_claude'] for r in rows)} Claude reviews, "
          f"{sum(r['has_review_gpt'] for r in rows)} GPT reviews, leaderboard.json and SVGs.")
    for r in rows:
        if r["error"]:
            print("Excluded:", r["family"], r["arm"], r["task_id"])
    for e in entries:
        print(e["id"], f"{e['passed']}/{e['scored']}", f"{e['pass_rate']}%")


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline-verify all archived outputs and reviews in a snapshot.")
    parser.add_argument("snapshot_dir", type=Path, help="Path to snapshot directory, e.g. results/pilot-2026-12")
    parser.add_argument("--harbor-dir", type=Path, default=ROOT / "harbor")
    args = parser.parse_args()

    try:
        audit(args.snapshot_dir, args.harbor_dir)
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
