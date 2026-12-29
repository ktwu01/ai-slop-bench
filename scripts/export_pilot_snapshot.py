#!/usr/bin/env python3
"""Export a clean, auditable, git-committable pilot snapshot from local jobs/.

Copies every verbatim prompt, generated article (`output.txt`), deterministic
check output, and blinded judge review JSON (`review_claude.json`, plus
`review_gpt.json` when present) into `results/<snapshot_id>/`, omits bulky CLI
telemetry logs, and generates a 3-family comparison `REPORT.md` + `summary.json`
including SLE-style 2/3 and 3/3 frontier knockout subsets.
"""

from __future__ import annotations

import argparse
from collections import Counter
import datetime as dt
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FAMILIES = (
    ("gpt", "pilot-gpt-26tasks-r1", "verifier_claude", "OpenAI Codex (CLI default, ID unverified)"),
    ("claude", "pilot-claude-26tasks-r1", "verifier", "Anthropic `claude-opus-5-5` (default, Claude CLI)"),
    ("gemini", "pilot-gemini-26tasks-r1", "verifier", "Google `gemini-4-neon-medium` (effort=medium, agy CLI)"),
)


def git_head() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(ROOT), text=True).strip()
    except Exception:
        return "unknown"


def copy_if_exists(src: Path, dst: Path) -> bool:
    if src.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return True
    return False


def export_family(family: str, job_dir: Path, claude_vdir_name: str, out_root: Path) -> list[dict[str, object]]:
    summary = json.loads((job_dir / "summary.json").read_text(encoding="utf-8"))
    cross_map: dict[tuple[str, str, int], dict[str, object]] = {}
    cross_path = job_dir / "cross_judge_claude.json"
    if cross_path.exists():
        for row in json.loads(cross_path.read_text(encoding="utf-8")):
            cross_map[(row["task_id"], row["arm"], int(row["rep"]))] = row

    exported: list[dict[str, object]] = []
    for rec in summary:
        task_id = str(rec["task_id"])
        arm = str(rec["arm"])
        rep = int(rec["rep"])
        rubric_ver = str(rec["rubric_version"])
        src_trial = job_dir / arm / f"{task_id}__rep{rep}"
        dst_trial = out_root / "runs" / family / arm / f"{task_id}__rep{rep}"
        dst_trial.mkdir(parents=True, exist_ok=True)

        copy_if_exists(src_trial / "prompt_sent.md", dst_trial / "prompt.md")
        has_output = copy_if_exists(src_trial / "output.txt", dst_trial / "output.txt")

        v_claude = src_trial / claude_vdir_name
        has_c_review = copy_if_exists(v_claude / "review.json", dst_trial / "review_claude.json")
        copy_if_exists(v_claude / "hard_checks.json", dst_trial / "hard_checks.json")
        copy_if_exists(v_claude / "reward.json", dst_trial / "reward_claude.json")

        # For GPT, also preserve the original GPT judge review for cross-judge reproducibility.
        has_g_review = False
        if claude_vdir_name != "verifier" and rec.get("overall") != "unjudged":
            v_gpt = src_trial / "verifier"
            has_g_review = copy_if_exists(v_gpt / "review.json", dst_trial / "review_gpt.json")
            copy_if_exists(v_gpt / "reward.json", dst_trial / "reward_gpt.json")

        if (task_id, arm, rep) in cross_map:
            cr = cross_map[(task_id, arm, rep)]
            overall_claude = cr.get("claude_overall")
            reward_claude = cr.get("claude_reward")
            failed_claude = cr.get("claude_failed", [])
            err_claude = cr.get("claude_error") if has_output else rec.get("infra_error")
            orig_overall = cr.get("orig_overall") if has_g_review else None
            orig_failed = cr.get("orig_failed", [])
        else:
            overall_claude = rec.get("overall")
            reward_claude = rec.get("reward")
            failed_claude = rec.get("failed_checks", [])
            err_claude = rec.get("infra_error")
            orig_overall = None
            orig_failed = []

        item = {
            "family": family,
            "task_id": task_id,
            "arm": arm,
            "rep": rep,
            "rubric_version": rubric_ver,
            "policy_version": "strict-v1",
            "has_output": has_output,
            "has_review_claude": has_c_review,
            "has_review_gpt": has_g_review,
            "char_count": int(rec.get("char_count", 0)),
            "literal_s1_hits": int(rec.get("literal_s1_hits", 0)),
            "overall_claude": overall_claude,
            "reward_claude": reward_claude,
            "failed_claude": failed_claude,
            "error": err_claude,
            "overall_gpt": orig_overall,
            "failed_gpt": orig_failed,
            "solver_model_arg": rec.get("solver_model_arg"),
            "solver_model_reported": rec.get("solver_model"),
            "solver_model": rec.get("solver_model") or rec.get("solver_model_arg"),
            "solver_effort": rec.get("solver_reasoning_effort") or rec.get("solver_effort"),
            "judge_model": cross_map.get((task_id, arm, rep), {}).get("claude_model") or rec.get("judge_model"),
            "system_prompt_visibility": rec.get("system_prompt_visibility", "isolated-cli"),
        }
        (dst_trial / "trial_meta.json").write_text(
            json.dumps(item, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        exported.append(item)
    return exported


def render_report(all_rows: list[dict[str, object]], manifest: dict[str, object], cross_md_path: Path | None) -> str:
    lines = [
        f"# AI Slop Bench Pilot Snapshot (`{manifest['snapshot_id']}`)",
        "",
        f"- Generated: `{manifest['exported_at']}`",
        f"- Source git commit: `{manifest['git_commit']}`",
        "- Unified blinded judge: **Claude (`claude-opus-5-5`, `strict-editor-v0.3`, `strict-v1`)**, validated via `scripts/score_review.py`.",
        "- Every verbatim prompt, generated Chinese text (`output.txt`), and judge JSON (`review_claude.json`) is archived under `runs/` and can be offline-verified with `python3 scripts/reproduce_scores.py results/pilot-2026-12`.",
        "",
        "## 0. Estimated solver costs and strict pass rates",
        "",
        "![Prompt-based estimate](leaderboard.svg)",
        "",
        "![CLI usage estimate](leaderboard_cli.svg)",
        "",
        "One sample per condition. The manifest names Astra, but every GPT trial records only `<codex-default>`. The model ID and effort remain unverified. The archived Claude cross-judge model IDs cover Codex outputs only.",
        "",
        "The [cost estimates](leaderboard.json) use [archived usage](leaderboard_inputs.json). The API scenario replaces CLI input with estimated prompt tokens (1.15 per CJK character, 0.28 otherwise) and keeps CLI output tokens including reasoning. The CLI scenario uses Claude reported costs and prices Codex and agy usage. Both exclude judging, retries and failed requests. Codex A costs scale by 25/24. Neither scenario measures a direct API run or a subscription bill.",
        "",
        "Rate references per million tokens for [Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra), [Opus 5.5](https://platform.claude.com/docs/en/models/opus-5-5/overview) and [Neon](https://aistudio.google.com/docs/pricing#gemini-4-neon). CLI-to-API mappings are assumptions.",
        "",
        "## 1. Three-Family Comparison (v0.3, 25 tasks, Unified Blinded Claude Judge)",
        "",
        "| Family | Arm | Scored | Pass | Pass Rate | Avg Chars | S1 | S2 | S3 | S4 | S5 | S6 | S7 | Fidelity | Fitness | Infra Err |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    checks = ("style.S1", "style.S2", "style.S3", "style.S4", "style.S5", "style.S6", "style.S7", "fidelity", "task_fitness")
    for fam, _j, _v, label in FAMILIES:
        for arm in ("arm-a", "arm-b"):
            sub = [r for r in all_rows if r["family"] == fam and r["rubric_version"] == "0.3" and r["arm"] == arm]
            scored = [r for r in sub if not r["error"] and r["overall_claude"] is not None]
            infra = len(sub) - len(scored)
            passed = sum(1 for r in scored if r["overall_claude"] == "pass")
            pct = f"{round(100.0 * passed / len(scored), 1)}%" if scored else "—"
            avg_c = round(sum(r["char_count"] for r in scored) / len(scored), 1) if scored else 0.0
            cnt = Counter(f for r in scored for f in r["failed_claude"])
            cols = " | ".join(str(cnt[c]) for c in checks)
            lines.append(f"| {label} | `{arm}` | {len(scored)} | {passed} | {pct} | {avg_c} | {cols} | {infra} |")

    lines.extend(["", "### Paired comparison within each family (v0.3)", "",
                  "| Family | Both scored | A passes | B passes | Fail to pass | Pass to fail |",
                  "|---|---:|---:|---:|---:|---:|"])
    for fam, *_ in FAMILIES:
        arms = {arm: {r["task_id"]: r["reward_claude"] == 1 for r in all_rows
                      if r["family"] == fam and r["arm"] == arm and r["rubric_version"] == "0.3"
                      and not r["error"]} for arm in ("arm-a", "arm-b")}
        a, b = arms["arm-a"], arms["arm-b"]
        common = a.keys() & b.keys()
        lines.append(f"| {fam} | {len(common)} | {sum(a[k] for k in common)} | {sum(b[k] for k in common)} | "
                     f"{sum(not a[k] and b[k] for k in common)} | {sum(a[k] and not b[k] for k in common)} |")
    gpt = [r for r in all_rows if r["family"] == "gpt" and r["rubric_version"] == "0.3"]
    a_trials = [r for r in gpt if r["arm"] == "arm-a"]
    paired = [r for r in gpt if r["overall_gpt"] and r["overall_claude"]]
    b_pairs = [r for r in paired if r["arm"] == "arm-b"]
    s4 = sum(("style.S4" in r["failed_gpt"]) == ("style.S4" in r["failed_claude"]) for r in paired)
    lines.extend(["", f"Counting all Codex A attempts gives {sum(r['reward_claude'] == 1 for r in a_trials)}/{len(a_trials)}. "
                  f"On Codex B the GPT judge passed {sum(r['overall_gpt'] == 'pass' for r in b_pairs)}/{len(b_pairs)} "
                  f"versus Claude’s {sum(r['overall_claude'] == 'pass' for r in b_pairs)}/{len(b_pairs)}. "
                  f"S4 verdicts agreed on {s4}/{len(paired)} paired v0.3 outputs across both arms."])
    # v0.2 reported separately per pilot-protocol.md
    lines.extend([
        "",
        "## 2. Rubric v0.2 Task (`support-ticket-intro`, reported separately)",
        "",
        "| Family | Arm | Chars | Overall (Claude Judge) | Failed / Error |",
        "|---|---|---:|---|---|",
    ])
    for fam, _j, _v, label in FAMILIES:
        for arm in ("arm-a", "arm-b"):
            sub = [r for r in all_rows if r["family"] == fam and r["rubric_version"] == "0.2" and r["arm"] == arm]
            if not sub:
                continue
            r = sub[0]
            detail = r["error"] or (", ".join(r["failed_claude"]) if r["failed_claude"] else "—")
            lines.append(f"| {label} | `{arm}` | {r['char_count']} | {r['overall_claude'] or 'infra_err'} | {detail} |")

    # SLE-style 2/3 and 3/3 Frontier Knockout analysis (v0.3)
    by_task_arm: dict[tuple[str, str], dict[str, dict[str, object]]] = {}
    for r in all_rows:
        if r["rubric_version"] == "0.3" and not r["error"] and r["overall_claude"] is not None:
            by_task_arm.setdefault((str(r["task_id"]), str(r["arm"])), {})[str(r["family"])] = r

    tasks_v03 = sorted({r["task_id"] for r in all_rows if r["rubric_version"] == "0.3"})
    lines.extend([
        "",
        "## 3. Frontier Knockout Matrix (SLE 2/3 & 3/3 Difficulty Filter, v0.3)",
        "",
        "| Task | Arm A (GPT / Claude / Gemini) | Arm A Fails | Arm B (GPT / Claude / Gemini) | Arm B Fails |",
        "|---|---|---:|---|---:|",
    ])
    ko_a_2, ko_a_3, ko_b_2, ko_b_3 = [], [], [], []
    for tid in tasks_v03:
        row_cells = {}
        fail_counts = {}
        for arm in ("arm-a", "arm-b"):
            fams = by_task_arm.get((tid, arm), {})
            syms = []
            fails = 0
            n_scored = 0
            for fam in ("gpt", "claude", "gemini"):
                if fam not in fams:
                    syms.append("err")
                else:
                    n_scored += 1
                    ok = fams[fam]["overall_claude"] == "pass"
                    syms.append("PASS" if ok else "fail")
                    if not ok:
                        fails += 1
            row_cells[arm] = " / ".join(syms)
            fail_counts[arm] = (fails, n_scored)
        if fail_counts["arm-a"][0] >= 2:
            ko_a_2.append(tid)
        if fail_counts["arm-a"][0] == 3:
            ko_a_3.append(tid)
        if fail_counts["arm-b"][0] >= 2:
            ko_b_2.append(tid)
        if fail_counts["arm-b"][0] == 3:
            ko_b_3.append(tid)
        lines.append(
            f"| `{tid}` | {row_cells['arm-a']} | {fail_counts['arm-a'][0]}/{fail_counts['arm-a'][1]} | "
            f"{row_cells['arm-b']} | {fail_counts['arm-b'][0]}/{fail_counts['arm-b'][1]} |"
        )

    lines.extend([
        "",
        f"- **Arm A >=2/3 Knockout**: **{len(ko_a_2)}/25** ({', '.join(f'`{t}`' for t in ko_a_2)})",
        f"- **Arm A 3/3 Knockout**: **{len(ko_a_3)}/25** ({', '.join(f'`{t}`' for t in ko_a_3)})",
        f"- **Arm B >=2/3 Hard Subset** (fails >=2 frontier families even WITH de-slop prompt): **{len(ko_b_2)}/25** ({', '.join(f'`{t}`' for t in ko_b_2)})",
        f"- **Arm B 3/3 Hardest Subset**: **{len(ko_b_3)}/25** ({', '.join(f'`{t}`' for t in ko_b_3)})",
        "",
    ])

    if cross_md_path and cross_md_path.exists():
        lines.extend([
            "## 4. Cross-Judge Calibration (GPT Judge vs. Claude Judge on GPT outputs)",
            "",
            "Full trial-by-trial agreement table saved in [cross_judge_gpt_vs_claude.md](cross_judge_gpt_vs_claude.md).",
            "",
        ])

    lines.extend([
        "## 5. Provenance & Limitations",
        "",
        "- `gpt`: Run via local `codex-cli 0.174.0` (`--ignore-user-config --ignore-rules --ephemeral`). Note: `essay-correction-note` and `support-ticket-intro` Arm A hit OpenAI's usage-policy prompt classifier error (`infra_err`, excluded from pass-rate denominators). Also note: GPT's `poetry-club-handover` and `project-writeup` outputs were generated prior to fixing two rubric bugs, then re-judged by Claude against the fixed rubrics.",
        "- `claude`: Run via local `claude 2.1.337` (`claude-opus-5-5`, `--tools '' --disable-slash-commands --strict-mcp-config --no-session-persistence --system-prompt 'You are a helpful assistant.'`).",
        "- `gemini`: Run via local `agy` CLI (`gemini-4-neon-medium`, `--disable-slash-commands`). Because `agy` includes its built-in CLI system prompt, Gemini Arm A is labeled **no added de-slop guidance (CLI system prompt present)** per `docs/pilot-protocol.md`.",
        "- All 25 v0.3 tasks are `public-dev` (derived from public blog/git commits). Per Issue #1, they are workspace-sealed during runs, not claimed unseen in pretraining.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Export a clean, reproducible pilot snapshot into results/.")
    parser.add_argument("--snapshot-id", default="pilot-2026-12")
    parser.add_argument("--jobs-dir", type=Path, default=ROOT / "jobs")
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args()

    out_root = args.out_dir or (ROOT / "results" / args.snapshot_id)
    if not all((args.jobs_dir / name / "summary.json").is_file() for _, name, *_ in FAMILIES):
        parser.error("All three pilot job summaries are required")
    if out_root.exists() and any(out_root.iterdir()):
        parser.error("Use an empty --out-dir to preserve existing archives")
    out_root.mkdir(parents=True, exist_ok=True)

    all_rows: list[dict[str, object]] = []
    present_families: list[str] = []
    for fam, job_name, vdir_name, _label in FAMILIES:
        jdir = args.jobs_dir / job_name
        if not (jdir / "summary.json").exists():
            print(f"Skipping {fam}: missing {jdir / 'summary.json'}")
            continue
        rows = export_family(fam, jdir, vdir_name, out_root)
        all_rows.extend(rows)
        present_families.append(fam)
        print(f"Exported {len(rows)} trials for {fam}")

    cross_src = args.jobs_dir / "pilot-gpt-26tasks-r1" / "cross_judge_claude.md"
    cross_dst = out_root / "cross_judge_gpt_vs_claude.md"
    if cross_src.exists():
        shutil.copy2(cross_src, cross_dst)
    cross_json_src = args.jobs_dir / "pilot-gpt-26tasks-r1" / "cross_judge_claude.json"
    if cross_json_src.exists():
        shutil.copy2(cross_json_src, out_root / "cross_judge_gpt_vs_claude.json")

    manifest = {
        "snapshot_id": args.snapshot_id,
        "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_head(),
        "families": present_families,
        "rubric_versions": ["0.2", "0.3"],
        "policy_version": "strict-v1",
        "unified_judge": "claude-opus-5-5 (blinded strict-editor-v0.3)",
        "total_trials": len(all_rows),
    }
    (out_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_root / "summary.json").write_text(json.dumps(all_rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = render_report(all_rows, manifest, cross_dst if cross_dst.exists() else None)
    (out_root / "REPORT.md").write_text(report, encoding="utf-8")
    print(f"Snapshot written to {out_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
