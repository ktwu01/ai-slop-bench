#!/usr/bin/env python3
"""Export (--export) or independently replay the fixed v0.3 paired CLI panel."""
from __future__ import annotations

import argparse
import csv
import io
import hashlib
import json
import math
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from panel_crosscheck import ARMS, ASTRA, JOBS, MODELS, OPUS, PANEL, ROOT, SUBSET, TASKS, delivered, primary_review, read, source
from reproduce_scores import require, verify_pair
from run_harbor_claude import DELIVERY_LINE
from run_harbor_codex import build_blinded_judge_prompt, parse_codex_jsonl
from score_review import InvalidReview, score_review, unique_object, reject_constant

ALL = (*MODELS, ASTRA)
CHECKS = [f"style.S{i}" for i in range(1, 8)] + ["validity", "fidelity", "task_fitness"]


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def public_review(review):
    # One failed response contains a link to a nonexistent file in a private
    # workspace. Keep the length used by hard checks and remove the whole path.
    text = review["answer"]
    prefix, suffix = "[output.txt](<", ">)"
    if text.startswith(prefix + "/Users/") and text.endswith("/output.txt" + suffix):
        path = text[len(prefix):-len(suffix)]
        masked = "/REDACTED/".ljust(len(path) - len("/output.txt"), "_") + "/output.txt"
        return dict(review, answer=prefix + masked + suffix)
    return review


def extract(model, arm, task):
    trial = source(model, arm, task)
    record = read(trial / "trial_manifest.json")
    output, mode = delivered(model, arm, task)
    require((task, arm, 1, "0.3") == tuple(record[k] for k in ("task_id", "arm", "rep", "rubric_version"))
            and (mode in ("reply_only", "reconnected_file") or
                 (record["overall"] == "unjudged" and not record["infra_error"])), str(trial))
    answer = output.read_text(encoding="utf-8")
    if model.startswith("gpt"):
        events = parse_codex_jsonl((trial / "solver_stdout.jsonl").read_text(encoding="utf-8"))
        require(events["completed"] and not events["failed_event"] and
                events["usage"] == record["solver_usage"] and record["solver_model_arg"] == model, str(trial))
        reported, effort = events["model"], record["solver_reasoning_effort"]
    else:
        raw = read(trial / "solver_raw.json")
        require(raw["result"] == answer and list(raw["modelUsage"]) == [model]
                and raw.get("fast_mode_state") == "off", str(trial))
        reported, effort = record["solver_model"], record["solver_effort"]
    verifier, attempt = primary_review((model, arm, task))
    judge = read(verifier / "claude_raw.json")
    review = read(verifier / "review.json")
    require(list(judge["modelUsage"]) == [OPUS] and judge.get("fast_mode_state") == "off"
            and judge["structured_output"] == {k: review[k] for k in judge["structured_output"]}
            and answer == review["answer"], str(verifier))
    previous = output.parent / "verifier_claude" / "review_input.json"
    rejected = public_review(read(previous)) if attempt == 2 and previous.exists() else None
    return dict(model=model, delivery=mode, attempt=attempt, rejected_review=rejected,
                reported_model=reported, effort=effort, arm=arm, task=task,
                prompt=(trial / "prompt_sent.md").read_text(encoding="utf-8"),
                judge=OPUS, review=public_review(review), reward=read(verifier / "reward.json"))


def extract_second(model, arm, task):
    folder = JOBS / "second" / model / arm / task
    for i in (1, 2):
        trial = folder / str(i)
        if (trial / "score_summary.json").exists():
            return dict(model=model, arm=arm, task=task, judge=ASTRA, attempt=i,
                        review=public_review(read(trial / "review.json")), reward=read(trial / "reward.json"))
    raise ValueError(f"No valid second review in {folder}")


def encode(rows):
    return "".join(json.dumps(r, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n" for r in rows)


def load_file(path, expected):
    rows = [json.loads(line, object_pairs_hook=unique_object, parse_constant=reject_constant)
            for line in path.read_text(encoding="utf-8").splitlines()]
    keyed = {(r["model"], r["arm"], r["task"]): r for r in rows}
    require(len(rows) == len(keyed) and set(keyed) == expected, f"Missing, duplicate or unexpected trials in {path}")
    return keyed


def replay(item):
    (model, arm, task), row, other = item
    tests = ROOT / "harbor" / arm / "tasks" / task / "tests"
    prompt = (tests.parent / "instruction.md").read_text(encoding="utf-8")
    if model.startswith("gpt"):
        prompt = prompt.replace("/app/output.txt", "output.txt")
        require(row["delivery"] in ("file", "reply_only", "reconnected_file"), "Unknown delivery")
        require(row["reported_model"] in (None, model), f"Unexpected model for {task}")
    else:
        prompt = prompt.replace(DELIVERY_LINE + "\n\n", "").replace(DELIVERY_LINE, "")
        require(row["delivery"] == "reply" and row["reported_model"] == model, f"Unexpected model for {task}")
    require(prompt == row["prompt"] and row["effort"] == "low" and row["judge"] == OPUS,
            f"Configuration mismatch {model}/{arm}/{task}")
    require(row["attempt"] in (1, 2), "Unexpected judge attempt")
    answer = row["review"]["answer"]
    if row.get("rejected_review"):
        rejected = row["rejected_review"]
        require(row["attempt"] == 2 and rejected["answer"] == answer, "Invalid retry provenance")
        try:
            score_review(rejected)
        except InvalidReview:
            pass
        else:
            raise ValueError("Valid first review replaced")
    if other:
        require(other["judge"] == ASTRA and other["attempt"] in (1, 2)
                and other["review"]["answer"] == answer, "Invalid secondary review")
    with tempfile.TemporaryDirectory() as td:
        output, review = Path(td) / "output.txt", Path(td) / "review.json"
        output.write_text(answer, encoding="utf-8")
        for data in (row, other):
            if not data:
                continue
            review.write_text(json.dumps(data["review"]), encoding="utf-8")
            result = verify_pair(tests, output, review)
            require(data["reward"] == result["reward"] and result["reward"]["hard_ok"]
                    and result["summary"]["overall"] in ("pass", "fail"), f"Invalid score {model}/{arm}/{task}")
            data["failed"] = result["summary"]["failed_checks"]
            data["passed"] = int(result["reward"]["reward"])


def load_panel(path):
    primary = {}
    for model in MODELS:
        primary.update(load_file(path / f"{model}.jsonl", {(model, a, t) for a in ARMS for t in TASKS}))
    for arm in ARMS:
        for task in TASKS:
            d = source(ASTRA, arm, task)
            meta = read(d / "trial_meta.json")
            review = read(d / "review_claude.json")
            require(meta["solver_model_arg"] == ASTRA and review["answer"] == (d / "output.txt").read_text(encoding="utf-8"),
                    f"Astra metadata mismatch in {d}")
            primary[ASTRA, arm, task] = dict(delivery="file", attempt=1, reported_model=meta["solver_model_reported"],
                effort=meta["solver_effort"], prompt=(d / "prompt.md").read_text(encoding="utf-8"),
                judge=meta["judge_model"], review=review, reward=read(d / "reward_claude.json"))
    second = load_file(path / "secondary.jsonl", {(m, a, t) for m in ALL for a in ARMS for t in SUBSET})
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(replay, [(k, r, second.get(k)) for k, r in primary.items()]))
    return primary, second


def exact_p(gains, losses):
    """Two-sided exact McNemar test, conditional on the discordant count."""
    n = gains + losses
    return min(1.0, 2 * sum(math.comb(n, k) for k in range(min(gains, losses) + 1)) / 2**n)


def holm(values):
    last, adjusted = 0, {}
    for i, key in enumerate(sorted(values, key=values.get)):
        last = max(last, min(1, (len(values) - i) * values[key]))
        adjusted[key] = last
    return adjusted


def wilson(k, n):
    z = 1.959963984540054
    p = k / n
    center = (p + z*z / (2*n)) / (1 + z*z/n)
    half = z * math.sqrt(p * (1-p) / n + z*z / (4*n*n)) / (1 + z*z/n)
    return max(0, center-half), min(1, center+half)


def strict(row):
    return int(row["delivery"] != "reply_only" and row["passed"])


def summarize(primary, second):
    stats = {}
    for m in ALL:
        pairs = Counter((strict(primary[m, "arm-a", t]), strict(primary[m, "arm-b", t])) for t in TASKS)
        gains, losses = pairs[0, 1], pairs[1, 0]
        s = dict(gains=gains, losses=losses, both_pass=pairs[1, 1], both_fail=pairs[0, 0],
                 exact_p=exact_p(gains, losses))
        for a in ARMS:
            rows = [primary[m, a, t] for t in TASKS]
            k = sum(strict(r) for r in rows)
            failures = Counter(f for r in rows for f in r["failed"])
            s[a] = dict(n=len(rows), passed=k, wilson95=wilson(k, len(rows)),
                        reply_only=sum(r["delivery"] == "reply_only" for r in rows),
                        text_passed=sum(r["passed"] for r in rows),
                        failures={f: failures[f] for f in CHECKS})
        keys = [(m, a, t) for a in ARMS for t in SUBSET]
        s["secondary"] = dict(n=len(keys), opus=sum(primary[k]["passed"] for k in keys),
                              astra=sum(second[k]["passed"] for k in keys),
                              agree=sum(primary[k]["passed"] == second[k]["passed"] for k in keys),
                              s4_agree=sum(("style.S4" in primary[k]["failed"]) ==
                                           ("style.S4" in second[k]["failed"]) for k in keys))
        stats[m] = s
    for m, p in holm({m: s["exact_p"] for m, s in stats.items()}).items():
        stats[m]["holm_p"] = p
    return stats


def rate(group):
    lo, hi = group["wilson95"]
    return f'{group["passed"]}/{group["n"]} ({group["passed"]/group["n"]:.0%}, {lo:.1%}–{hi:.1%})'


def link_notes(rows, secondary):
    notes = []
    for key, row in sorted(rows.items()):
        if row["delivery"] != "reply_only" or not row["review"]["answer"].startswith("[output.txt](</REDACTED/"):
            continue
        model, arm, task = key
        verdict = "通过" if row["passed"] else "失败"
        if key in secondary:
            verdict += "，第二裁判判为" + ("通过" if secondary[key]["passed"] else "失败")
        notes.append(f"{model} 的 {task}（{arm}）只返回了 output.txt 链接，未交付文件。"
                     f"主裁判判为{verdict}。评审时原路径可能暴露分组与模型，发布时已等长遮盖路径。")
    return notes


def report(stats, rows, secondary):
    counts = Counter(r["delivery"] for r in rows.values())
    retries = sum(r["attempt"] == 2 for r in rows.values())
    retries2 = sum(r["attempt"] == 2 for r in secondary.values())
    lines = [
        "# 同题配对实验 · 5 个模型，25 道中文写作题",
        "",
        "每个模型在每题各生成一次 A 和 B。A 使用通用指令，B 增加去套话段落。"
        "主结果按交付要求和 strict-v1 计分，固定使用 Claude Opus 5.5 盲评。"
        "本表复用 [Astra 的 50 份回答](../astra-low-r1/REPORT.md)，另外四个模型新增 200 份。"
        "首轮未明确型号的 Codex、不同设置的 Opus 与 Gemini 未并入本表。",
        "",
        "![通过率与区间](paired.svg)",
        "",
        "[逐题评分 CSV](trials.csv) · [汇总数据](summary.json) · [裁判复评原文](secondary.jsonl)",
        "",
        "## 主结果",
        "",
        "| 模型 | A 通过率和 95% 区间 | B 通过率和 95% 区间 | B−A 百分点 | 仅 B 通过 | 仅 A 通过 | 双侧 p | Holm p |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for m, s in stats.items():
        lines.append(f'| {m} | {rate(s["arm-a"])} | {rate(s["arm-b"])} | '
                     f'{4*(s["gains"]-s["losses"]):+d} | {s["gains"]} | {s["losses"]} | '
                     f'{s["exact_p"]:.4f} | {s["holm_p"]:.4f} |')
    significant = [m for m, s in stats.items() if s["holm_p"] < .05]
    lines.extend([
        "",
        ("Holm 校正后 p < 0.05 的组为 " + "、".join(significant) + "。" if significant else
         "五组比较经 Holm 校正后均未达到 0.05 阈值。样本有限，不能据此断定提示无效。"),
        "区间为各组 Wilson 95% 区间，不是差值区间。按题配对，用仅一组通过的题数做双侧精确 McNemar 检验，"
        "五个模型的组内检验做 Holm 校正。没有进行模型间显著性检验。题目来自同一公开开发集，"
        "相似题材可能相关，这些推断只作探索。每格只有一次生成，无法估计同题重采样的波动。",
        "",
        "## 文件交付与文本质量",
        "",
        f'Codex 有 {counts["reply_only"]} 份回答只在最终消息中给出，没有写入指定文件。主结果将这些记为失败。'
        "下表额外对唯一的 final_answer 原文执行相同评审，展示放宽交付要求的结果，不重新生成、不挑选文本。"
        f'另有 {counts["reconnected_file"]} 次重连后进程成功退出并发出 turn.completed，使用工作区已写好的文件。',
        "",
        "| 模型 | 仅回复未写文件 A / B | 只看文本通过数 A / B | 保真失败 A / B | S4 失败 A / B |",
        "|---|---:|---:|---:|---:|",
    ])
    for m, s in stats.items():
        a, b = s["arm-a"], s["arm-b"]
        lines.append(f'| {m} | {a["reply_only"]} / {b["reply_only"]} | {a["text_passed"]} / {b["text_passed"]} | '
                     f'{a["failures"]["fidelity"]} / {b["failures"]["fidelity"]} | '
                     f'{a["failures"]["style.S4"]} / {b["failures"]["style.S4"]} |')
    lines.extend([
        "",
        *[line for note in link_notes(rows, secondary) for line in (note, "")],
        "每格分母为 25，失败项可重叠。全部 S1–S7、保真、有效性、任务适配性计数见 [summary.json](summary.json)。",
        "",
        "## 裁判敏感性",
        "",
        "取任务 ID 的 UTF-8 SHA-256 值最小的 5 题，所有模型和两种条件共 50 篇。"
        "选题规则不使用分数，属于探索性复核，未预注册。只比较相同文本上的判断，未写文件不影响此表。"
        "第二裁判为 GPT-6.3 Astra。两位裁判各自与部分生成模型同家族，且重复使用相同题目，"
        "一致率不能替代独立人工校准。选中的题为 " + "、".join(SUBSET) + "。",
        "",
        "| 生成模型 | Opus 通过 | Astra 通过 | 总体一致 | S4 一致 |",
        "|---|---:|---:|---:|---:|",
    ])
    total = Counter()
    for m, s in stats.items():
        r = s["secondary"]
        total.update(r)
        lines.append(f'| {m} | {r["opus"]}/10 | {r["astra"]}/10 | {r["agree"]}/10 | {r["s4_agree"]}/10 |')
    both = sum(rows[k]["passed"] * secondary[k]["passed"] for k in secondary)
    chance = (total["opus"] * total["astra"] +
              (50 - total["opus"]) * (50 - total["astra"])) / 50**2
    kappa = f'{(total["agree"]/50 - chance)/(1 - chance):.3f}' if chance < 1 else "未定义"
    lines.extend([
        f'| 合计 | {total["opus"]}/50 | {total["astra"]}/50 | {total["agree"]}/50 | {total["s4_agree"]}/50 |',
        "",
        f'两位裁判都通过 {both} 篇，都未通过 {total["agree"] - both} 篇。仅 Opus 通过 {total["opus"] - both} 篇，'
        f'仅 Astra 通过 {total["astra"] - both} 篇。总体二元判断的 Cohen’s κ 为 {kappa}。'
        "逐题 CSV 的 astra_text_pass 空白表示未复评，不计为失败。",
        "",
        "## 运行条件与复核",
        "",
        "- 生成均请求 low，裁判均请求 medium。不同厂商的推理档位、隐藏提示和工具权限不可等同。"
        "Codex CLI 0.180.0 以独立工作目录交付文件，Claude Code 2.1.358 禁用工具直接回复。"
        "Codex 型号来自显式命令参数，未获服务端型号回显。Claude 型号核对 modelUsage。",
        "- 评审提示含原题、评分规则、校准材料（若有）和原文，不额外提供模型名、分组或先前评分。"
        "主评审工作路径可能含模型名和组别，不能保证完全盲化。公开题可能出现在训练数据中。",
        f"- 保留首次有效评审。主裁判 {retries} 篇、第二裁判 {retries2} 篇使用第二次评审。"
        "仅技术失败或格式、逐字引文校验失败可重试一次。未因分数低重新生成或重新裁判。",
        "- 原始文章保存在每个模型 JSONL 的 review.answer。命令日志、账号和会话数据不入库。"
        "可用 [复现指南](../../docs/reproduce.md) 中的命令逐条重放验证器。",
        "",
    ])
    return "\n".join(lines)


def trial_table(primary, second):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["model", "task", "arm", "delivery", "strict_pass", "opus_text_pass",
                     "opus_failed", "opus_attempt", "astra_text_pass", "astra_failed", "astra_attempt"])
    for key, row in sorted(primary.items()):
        other = second.get(key, {})
        writer.writerow([key[0], key[2], key[1], row["delivery"], strict(row), row["passed"],
                         "|".join(row["failed"]), row["attempt"], other.get("passed", ""),
                         "|".join(other.get("failed", [])), other.get("attempt", "")])
    return out.getvalue()


def chart(stats):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 470" role="img">',
           '<title>Strict pass rates by model with 95% Wilson intervals</title>',
           '<rect width="960" height="470" rx="14" fill="white"/>',
           '<g font-family="system-ui,sans-serif" fill="#172942">',
           '<text x="28" y="40" font-size="22" font-weight="700">Strict pass rate · paired Chinese writing tasks</text>',
           '<text x="28" y="68" font-size="14">25 tasks per condition · one draw per task · 95% Wilson intervals · Opus 5.5 judge</text>']
    for x, color, label in [(28, "#516381", "A   Baseline"), (190, "#00796b", "B   Added style guidance")]:
        svg.append(f'<circle cx="{x+6}" cy="97" r="5" fill="{color}"/>')
        svg.append(f'<text x="{x+20}" y="102" font-size="14" fill="{color}">{label}</text>')
    for pct in range(0, 101, 20):
        x = 235 + 5.6 * pct
        svg.append(f'<path d="M{x} 130 V444" stroke="#dfe6ed"/>')
        svg.append(f'<text x="{x}" y="123" text-anchor="middle" font-size="13">{pct}%</text>')
    for i, (m, s) in enumerate(stats.items()):
        y = 163 + i*62
        svg.append(f'<text x="28" y="{y+5}" font-size="15" font-weight="600">{m}</text>')
        for a, color, dy in [("arm-a", "#516381", -11), ("arm-b", "#00796b", 11)]:
            lo, hi = [235 + 560*v for v in s[a]["wilson95"]]
            k, cy = s[a]["passed"], y+dy
            svg.append(f'<path d="M{lo} {cy} H{hi}" stroke="{color}" stroke-width="3"/>')
            svg.append(f'<circle cx="{235+560*k/25}" cy="{cy}" r="5.5" fill="{color}"/>')
            svg.append(f'<text x="820" y="{cy+5}" font-size="14" fill="{color}">{4*k}% ({k}/25)</text>')
    return "\n".join(svg + ["</g></svg>", ""])


def artifacts(path):
    primary, second = load_panel(path)
    stats = summarize(primary, second)
    # Hash the reconstructed judge templates (including references and hidden rubrics).
    judge_hashes = {}
    for t in TASKS:
        for arm in ARMS:
            tests = ROOT / "harbor" / arm / "tasks" / t / "tests"
            prompt = build_blinded_judge_prompt(tests, read(tests / "meta.json"), "")
            judge_hashes[f"{arm}/{t}"] = digest(prompt)
        require(judge_hashes[f"arm-a/{t}"] == judge_hashes[f"arm-b/{t}"], f"Different judge prompts for {t}")
    hashes = {p.name: digest(p.read_text(encoding="utf-8")) for p in sorted(path.glob("*.jsonl"))}
    hashes["astra-low-r1"] = digest(encode(primary[k] for k in sorted(primary) if k[0] == ASTRA))
    return {"REPORT.md": report(stats, primary, second), "paired.svg": chart(stats),
            "trials.csv": trial_table(primary, second),
            "summary.json": json.dumps(stats, indent=2) + "\n",
            "manifest.json": json.dumps(dict(inputs=hashes, judge_templates=judge_hashes,
                                          secondary_tasks=SUBSET), indent=2) + "\n"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", action="store_true", help="Read local jobs and create a new archive")
    parser.add_argument("--dir", type=Path, default=PANEL)
    args = parser.parse_args()
    require(len(TASKS) == 25, "Expected the frozen v0.3 task set")
    if args.export:
        require(not args.dir.exists(), "Choose a new --dir to preserve archived results")
        args.dir.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.dir.parent) as td:
            tmp = Path(td) / "archive"
            tmp.mkdir()
            for m in MODELS:
                data = encode(extract(m, a, t) for t in TASKS for a in ARMS)
                (tmp / f"{m}.jsonl").write_text(data, encoding="utf-8")
            data = encode(extract_second(m, a, t) for m in ALL for t in SUBSET for a in ARMS)
            (tmp / "secondary.jsonl").write_text(data, encoding="utf-8")
            for name, text in artifacts(tmp).items():
                (tmp / name).write_text(text, encoding="utf-8")
            tmp.rename(args.dir)
    else:
        for name, text in artifacts(args.dir).items():
            require((args.dir / name).read_text(encoding="utf-8") == text, f"Stale or changed {name}")
    print("Verified 125 task pairs, 250 primary and 50 secondary reviews, statistics and figure.")


if __name__ == "__main__":
    main()
