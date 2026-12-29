#!/usr/bin/env python3
"""Archive the 25-task Codex rerun without copying CLI transcripts or account details."""
import argparse
from collections import Counter
import json
from pathlib import Path

from build_leaderboard import ASTRA, ASTRA_DIR, ROOT
from export_pilot_snapshot import export_family
from run_harbor_codex import parse_codex_jsonl


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def render_report(rows):
    arms = {arm: {r["task_id"]: r for r in rows if r["arm"] == arm}
            for arm in ("arm-a", "arm-b")}
    a, b = arms["arm-a"], arms["arm-b"]
    if len(a) != 25 or a.keys() != b.keys():
        raise ValueError("Expected 25 paired tasks")
    paired = Counter((a[k]["reward_claude"], b[k]["reward_claude"]) for k in a)
    lines = [
        "# GPT-6.3 Astra 中文写作复测",
        "",
        "本轮只重跑 v0.3 的 25 道题，每题每组一次。图中 Claude 和 Gemini 沿用[首轮归档](../pilot-2026-12/REPORT.md)。",
        "两轮的 CLI 版本和配置不同，首轮 Codex 的实际型号未知。两轮分数差异无法单独归因于换模型。",
        "",
        "![估算费用与通过率](leaderboard.svg)",
        "",
        "## 同题比较",
        "",
        "| 条件 | 通过 | 通过率 | 未决 | 平均非空白字符 | 主要未通过项 |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for label, group in (("A 通用提示", a), ("B 增加去套话提示", b)):
        passed = sum(r["reward_claude"] == 1 for r in group.values())
        unresolved = sum(r["overall_claude"] == "unresolved" for r in group.values())
        chars = sum(r["char_count"] for r in group.values()) / len(group)
        failures = Counter(f for r in group.values() for f in r["failed_claude"])
        detail = "、".join(f"{k} ({n})" for k, n in failures.most_common(4))
        lines.append(f"| {label} | {passed}/25 | {passed/25:.0%} | {unresolved} | {chars:.1f} | {detail} |")
    lines.extend([
        "",
        f"增加提示后，{paired[0, 1]} 题从未通过变为通过，{paired[1, 0]} 题从通过变为未通过。"
        f"两组都通过 {paired[1, 1]} 题，都未通过 {paired[0, 0]} 题。单次采样无法区分提示效果与随机波动。",
        "",
        "## 运行与验证",
        "",
        "Codex 使用独立工作目录写入 output.txt。命令明确指定 `gpt-6.3-astra` 和 `low`，事件未返回服务端实际型号。"
        "评审使用 `claude-opus-5-5` 和 `medium`，逐题核对 modelUsage。未额外使用 GPT 裁判。",
        "",
        "采用 strict-v1，硬检查和语义评审都通过才计 1 分。费用按[首轮相同口径](../pilot-2026-12/REPORT.md)估算，"
        "[CLI 估算图](leaderboard_cli.svg)与[用量](leaderboard_inputs.json)可供复核。榜单不计裁判费用。",
        "",
        "离线执行 `python3 scripts/reproduce_scores.py results/astra-low-r1`。原始回答和评审位于 [runs/gpt](runs/gpt/)。",
        "",
        "| 题目 | A 结果与失败项 | B 结果与失败项 |",
        "|---|---|---|",
    ])
    for tid in sorted(a):
        cells = []
        for r in (a[tid], b[tid]):
            path = f"runs/gpt/{r['arm']}/{tid}__rep1"
            detail = ", ".join(r["failed_claude"]) or r["overall_claude"]
            cells.append(f"[{detail}]({path}/review_claude.json) · [原文]({path}/output.txt)")
        lines.append(f"| {tid} | {cells[0]} | {cells[1]} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-dir", type=Path, default=ROOT / "jobs" / ASTRA_DIR.name)
    parser.add_argument("--out-dir", type=Path, default=ASTRA_DIR)
    args = parser.parse_args()
    job, out = args.job_dir, args.out_dir
    if out.exists() and any(out.iterdir()):
        parser.error("Choose an empty destination")
    trials = json.loads((job / "summary.json").read_text(encoding="utf-8"))
    if len(trials) != 50:
        parser.error("Expected exactly 50 trials")
    judges, usage = [], {}
    for rec in trials:
        key = f"{rec['arm']}/{rec['task_id']}"
        src = job / f"{key}__rep1"
        events = parse_codex_jsonl((src / "solver_stdout.jsonl").read_text(encoding="utf-8"))
        if (key in usage or rec["solver_model_arg"] != ASTRA or rec["solver_reasoning_effort"] != "low"
                or rec["rep"] != 1 or rec["rubric_version"] != "0.3" or rec["infra_error"]
                or not events["completed"] or events["usage"] != rec["solver_usage"]
                or events["model"] not in (None, ASTRA)):
            parser.error(f"Inconsistent solver record for {key}")
        verifier = src / "verifier_claude"
        judge = json.loads((verifier / "cross_record.json").read_text(encoding="utf-8"))
        raw = json.loads((verifier / "claude_raw.json").read_text(encoding="utf-8"))
        if judge["claude_error"] or judge["claude_model"] != "claude-opus-5-5" or judge["claude_model"] not in raw["modelUsage"]:
            parser.error(f"Invalid judgment for {key}")
        judges.append(judge)
        usage[key] = {"usage": events["usage"], "elapsed_sec": rec["solver_elapsed_sec"],
                      "judge_list_usd": raw.get("total_cost_usd")}
    write(job / "cross_judge_claude.json", judges)
    rows = export_family("gpt", job, "verifier_claude", out)
    write(out / "summary.json", rows)
    (out / "REPORT.md").write_text(render_report(rows), encoding="utf-8")
    write(out / "leaderboard_inputs.json", {"gpt": usage})
    write(out / "manifest.json", {
        "snapshot_id": ASTRA_DIR.name, "total_trials": len(rows), "repeat": 1,
        "solver_model_arg": ASTRA, "solver_effort": "low",
        "judge_model": "claude-opus-5-5", "judge_effort": "medium",
        "rubric_version": "0.3", "policy_version": "strict-v1",
        "comparison_snapshot": "pilot-2026-12",
    })


if __name__ == "__main__":
    main()
