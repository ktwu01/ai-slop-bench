#!/usr/bin/env python3
"""Generate a clean, zero-overlap Cost-vs-Accuracy Leaderboard (JSON + SVGs + HTML).

Reads archived v0.3 results from `results/<snapshot>/summary.json` and recorded
token/cost telemetry from `jobs/` (or cached `leaderboard_inputs.json` for
offline reproduction), computing both:
  1. Direct-API Equivalent Cost (USD / 25 tasks): strips CLI harness prompt
     overhead using prompt token estimates + each model's recorded output
     (including thinking/reasoning) tokens at published API list rates.
  2. Estimated CLI Run Cost (USD / 25 tasks): all recorded tokens in the actual
     CLI session (Claude uses CLI-reported `total_cost_usd` directly).

Outputs:
  - results/<snapshot>/leaderboard.json
  - results/<snapshot>/leaderboard.svg      (primary Direct-API Cost chart)
  - results/<snapshot>/leaderboard_cli.svg  (Estimated CLI Run Cost chart)
  - docs/leaderboard.html                   (offline interactive view with both)
"""

from __future__ import annotations

import argparse
from collections import Counter
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Published API list prices ($ per 1M tokens) as of Dec 2026.
# See REPORT.md for pricing references and assumptions.
PRICING_USD_PER_M = {
    "gpt": {
        "label": "Codex default (priced as gpt-6.3-astra)",
        "short": "Codex 默认模型",
        "series": "OpenAI Codex",
        "effort": "unverified",
        "input": 8.00,
        "cached_input": 0.40,
        "cache_write": 10.00,
        "output": 40.00,
        "color": "#059669",
        "soft": "#ecfdf5",
    },
    "claude": {
        "label": "Anthropic claude-opus-5-5 (CLI default)",
        "short": "claude-opus-5-5",
        "series": "Anthropic Claude 5.5",
        "effort": "default",
        "input": 4.00,
        "cached_input": 0.20,
        "cache_write": 5.00,
        "output": 20.00,
        "color": "#d97706",
        "soft": "#fffbeb",
    },
    "gemini": {
        "label": "Google gemini-4-neon-medium (effort=medium)",
        "short": "gemini-4-neon-medium",
        "series": "Google Gemini 4 Neon",
        "effort": "medium",
        "input": 3.00,
        "cached_input": 0.15,
        "cache_write": 3.00,
        "output": 15.00,
        "color": "#2563eb",
        "soft": "#eff6ff",
    },
}

PILOT_DIR = ROOT / "results" / "pilot-2026-12"
ASTRA_DIR = ROOT / "results" / "astra-low-r1"
ASTRA = "gpt-6.3-astra"
ASTRA_PRICING = {**PRICING_USD_PER_M, "gpt": {
    **PRICING_USD_PER_M["gpt"], "label": "GPT-6.3 Astra (Codex CLI, low)",
    "short": ASTRA, "effort": "low",
}}
ASTRA_NOTE = "Codex 显式指定 gpt-6.3-astra（low），CLI 未回传型号。Claude 与 Gemini 沿用首轮结果。每题每组一次，只计生成费用。"

JOB_MAP = {
    "gpt": "pilot-gpt-26tasks-r1",
    "claude": "pilot-claude-26tasks-r1",
    "gemini": "pilot-gemini-26tasks-r1",
}


def estimate_prompt_tokens(text: str) -> int:
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return max(1, int(round(cjk * 1.15 + other * 0.28)))


def collect_metrics(snapshot_dir: Path, jobs_dir: Path | None, *, astra=False) -> list[dict[str, object]]:
    summary = json.loads((snapshot_dir / "summary.json").read_text(encoding="utf-8"))
    cached_in = snapshot_dir / "leaderboard_inputs.json"
    telemetry_cache: dict[str, dict[str, dict[str, object]]] = {}

    if jobs_dir is not None:
        for fam, jname in JOB_MAP.items():
            jrows = json.loads((jobs_dir / jname / "summary.json").read_text(encoding="utf-8"))
            telemetry_cache[fam] = {}
            for r in jrows:
                if r["rubric_version"] != "0.3":
                    continue
                key = f"{r['arm']}/{r['task_id']}"
                think_override = None
                if fam == "claude":
                    raw_p = jobs_dir / jname / r["arm"] / f"{r['task_id']}__rep{r['rep']}" / "solver_raw.json"
                    if raw_p.exists():
                        raw_d = json.loads(raw_p.read_text(encoding="utf-8"))
                        mu = raw_d.get("modelUsage") or {}
                        if mu:
                            think_override = int(next(iter(mu.values())).get("thinkingTokens", 0))
                if key in telemetry_cache[fam] or r["rep"] != 1:
                    raise ValueError("Pilot leaderboard requires one trial per task and arm")
                telemetry_cache[fam][key] = {
                    "usage": r.get("solver_usage") or {},
                    "reported_cost_usd": r.get("solver_cost_usd"),
                    "elapsed_sec": r.get("solver_elapsed_sec"),
                    "thinking_tokens_override": think_override,
                }
    elif cached_in.exists():
        telemetry_cache = json.loads(cached_in.read_text(encoding="utf-8"))
    else:
        raise FileNotFoundError(f"Missing both local jobs/ and {cached_in}")

    entries: list[dict[str, object]] = []
    for fam in (("gpt",) if astra else JOB_MAP):
        price = (ASTRA_PRICING if astra else PRICING_USD_PER_M)[fam]
        for arm in ("arm-a", "arm-b"):
            sub = [
                r for r in summary
                if r["family"] == fam and r["rubric_version"] == "0.3" and r["arm"] == arm
                and not r.get("error") and r.get("overall_claude") is not None
            ]
            n = len(sub)
            if not n or len({r["task_id"] for r in sub}) != n:
                raise ValueError(f"Empty or duplicate group: {fam}/{arm}")
            passed = sum(1 for r in sub if r["reward_claude"] == 1)
            paired = [r for r in sub if r.get("overall_gpt")]
            pass_rate = round(100.0 * passed / n, 1)
            fails = Counter(f for r in sub for f in r.get("failed_claude", []))
            top_fails = ", ".join(f"{k.replace('style.', '')}({v})" for k, v in fails.most_common(3)) or "—"

            scale = 25.0 / n
            cli_cost_sum = 0.0
            api_cost_sum = 0.0
            out_tok_sum = 0
            think_tok_sum = 0
            cli_in_tok_sum = 0
            elapsed_sum = 0.0

            for r in sub:
                tkey = f"{arm}/{r['task_id']}"
                tel = telemetry_cache[fam][tkey]
                u = tel["usage"]
                if not u or not u.get("output_tokens") or "input_tokens" not in u or r["rep"] != 1:
                    raise ValueError(f"Invalid pilot telemetry for {fam}/{tkey}")
                elapsed_sum += float(tel["elapsed_sec"])
                if fam == "gemini" and u["total_tokens"] != u["input_tokens"] + u["output_tokens"]:
                    raise ValueError(f"Unexpected thinking token accounting for {fam}/{tkey}")

                p_file = snapshot_dir / "runs" / fam / arm / f"{r['task_id']}__rep{r['rep']}" / "prompt.md"
                p_tok = estimate_prompt_tokens(p_file.read_text(encoding="utf-8"))

                if fam == "gpt":
                    in_total = int(u.get("input_tokens", 0))
                    in_cached = int(u.get("cached_input_tokens", 0))
                    in_uncached = max(0, in_total - in_cached)
                    out_t = int(u.get("output_tokens", 0))
                    think_t = int(u["reasoning_output_tokens"])
                    writes = int(u.get("cache_write_input_tokens", 0))
                    if in_cached + writes > in_total:
                        raise ValueError(f"Invalid cache usage for {fam}/{tkey}")
                    in_uncached -= writes
                    cli_cost_sum += writes * price["cache_write"] / 1e6
                    cli_in_tok_sum += in_total
                    out_tok_sum += out_t
                    think_tok_sum += think_t
                    cli_cost_sum += (in_uncached * price["input"] + in_cached * price["cached_input"] + out_t * price["output"]) / 1e6
                    api_cost_sum += (p_tok * price["input"] + out_t * price["output"]) / 1e6
                elif fam == "claude":
                    in_uncached = int(u.get("input_tokens", 0))
                    in_cw = int(u.get("cache_creation_input_tokens", 0))
                    in_cr = int(u.get("cache_read_input_tokens", 0))
                    out_t = int(u.get("output_tokens", 0))
                    think_t = int(u.get("output_tokens_details", {}).get("thinking_tokens", tel.get("thinking_tokens_override")))
                    cli_in_tok_sum += in_uncached + in_cw + in_cr
                    out_tok_sum += out_t
                    think_tok_sum += think_t
                    rep_cost = tel.get("reported_cost_usd")
                    if rep_cost is None:
                        raise ValueError(f"Missing Claude CLI quote for {tkey}")
                    cli_cost_sum += float(rep_cost)
                    api_cost_sum += (p_tok * price["input"] + out_t * price["output"]) / 1e6
                else:
                    in_total = int(u.get("input_tokens", 0))
                    in_cached = int(u.get("cache_read_tokens", 0))
                    in_uncached = max(0, in_total - in_cached)
                    out_t = int(u.get("output_tokens", 0))
                    think_t = int(u.get("thinking_tokens", 0))
                    cli_in_tok_sum += in_total
                    out_tok_sum += out_t
                    think_tok_sum += think_t
                    cli_cost_sum += (in_uncached * price["input"] + in_cached * price["cached_input"] + out_t * price["output"]) / 1e6
                    api_cost_sum += (p_tok * price["input"] + out_t * price["output"]) / 1e6

            api_cost_25 = round(api_cost_sum * scale, 3)
            cli_cost_25 = round(cli_cost_sum * scale, 3)

            entries.append({
                "id": f"{fam}_{arm}",
                "family": fam,
                "series": price["series"],
                "name": price["short"],
                "effort": price["effort"],
                "arm": arm,
                "arm_label": "Arm A (默认)" if arm == "arm-a" else "Arm B (去套话)",
                "color": price["color"],
                "soft": price["soft"],
                "scored": n,
                "passed": passed,
                "gpt_judge_scored": len(paired),
                "gpt_judge_passed": sum(r["overall_gpt"] == "pass" for r in paired),
                "pass_rate": pass_rate,
                "api_cost_25_usd": api_cost_25,
                "cli_cost_25_usd": cli_cost_25,
                "cost_per_task_api_usd": round(api_cost_sum / n, 4),
                "cost_per_task_cli_usd": round(cli_cost_sum / n, 4),
                "cost_per_pass_api_usd": round(api_cost_sum / passed, 3) if passed else None,
                "cost_per_pass_cli_usd": round(cli_cost_sum / passed, 3) if passed else None,
                "avg_output_tokens": int(round(out_tok_sum / n)) if n else 0,
                "avg_thinking_tokens": int(round(think_tok_sum / n)) if n else 0,
                "avg_cli_input_tokens": int(round(cli_in_tok_sum / n)) if n else 0,
                "avg_elapsed_sec": round(elapsed_sum / n, 1) if n else 0.0,
                "top_fails": top_fails,
            })
    if astra:
        baseline = collect_metrics(PILOT_DIR, None)
        entries.extend(e for e in baseline if e["family"] != "gpt")
        for e in entries:
            e["source_snapshot"] = "astra-low-r1" if e["family"] == "gpt" else PILOT_DIR.name
    if jobs_dir is not None:
        cached_in.write_text(json.dumps(telemetry_cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entries


def pareto_points(entries: list[dict[str, object]], cost_key: str) -> list[dict[str, object]]:
    ordered = sorted(entries, key=lambda e: (e[cost_key], -e["pass_rate"]))
    frontier: list[dict[str, object]] = []
    best_y = -1.0
    for e in ordered:
        if e["pass_rate"] > best_y:
            frontier.append(e)
            best_y = e["pass_rate"]
    return frontier


def draw_callout(
    svg: list[str],
    *,
    cx: float,
    cy: float,
    bx: float,
    by: float,
    bw: float,
    bh: float,
    line1: str,
    line2: str,
    color: str,
    soft: str,
    is_b: bool,
) -> None:
    """Draw a rounded callout card with a clean leader line to (cx, cy)."""
    # Anchor leader line to the edge of the box closest to (cx, cy)
    ax = max(bx, min(cx, bx + bw))
    ay = max(by, min(cy, by + bh))
    dx, dy = cx - ax, cy - ay
    dist = (dx * dx + dy * dy) ** 0.5
    if dist > 11:
        ux, uy = dx / dist, dy / dist
        lx2, ly2 = cx - ux * 10, cy - uy * 10
        svg.append(
            f'<line x1="{ax:.1f}" y1="{ay:.1f}" x2="{lx2:.1f}" y2="{ly2:.1f}" '
            f'stroke="{color}" stroke-width="1.3" stroke-opacity="0.55"/>'
        )

    bg = soft if is_b else "#ffffff"
    stroke_w = "1.6" if is_b else "1.1"
    svg.append(
        f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
        f'rx="8" fill="{bg}" stroke="{color}" stroke-opacity="{"0.65" if is_b else "0.4"}" stroke-width="{stroke_w}"/>'
    )
    svg.append(
        f'<text x="{bx + 10:.1f}" y="{by + 17:.1f}" font-size="12" font-weight="700" fill="#0f172a">{html.escape(line1)}</text>'
    )
    svg.append(
        f'<text x="{bx + 10:.1f}" y="{by + 34:.1f}" font-size="11.5" font-weight="500" fill="#334155">{html.escape(line2)}</text>'
    )


def render_single_chart_svg(
    entries: list[dict[str, object]],
    *,
    cost_key: str,
    cpp_key: str,
    title: str,
    subtitle: str,
    x_max: float,
    x_step: float,
    callouts: dict[str, tuple[float, float, float]],
    footer_note: str,
) -> str:
    W, H = 980, 580
    x0, x1 = 84, 944
    y_top, y_bot = 112, 476
    y_max = 75.0

    def sx(val: float) -> float:
        return x0 + (min(val, x_max) / x_max) * (x1 - x0)

    def sy(rate: float) -> float:
        return y_bot - (rate / y_max) * (y_bot - y_top)

    gpt_name = next(e["name"] for e in entries if e["family"] == "gpt")
    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        'font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', \'Noto Sans CJK SC\', \'PingFang SC\', sans-serif">',
        '<defs>',
        '  <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">',
        '    <path d="M 0 1.2 L 8.5 5 L 0 8.8 z" fill="#64748b"/>',
        '  </marker>',
        '</defs>',
        f'<rect width="{W}" height="{H}" fill="#ffffff" rx="14"/>',
        f'<text x="34" y="38" font-size="20" font-weight="700" fill="#0f172a">{html.escape(title)}</text>',
        f'<text x="34" y="60" font-size="12.5" fill="#64748b">{html.escape(subtitle)}</text>',
        # Clean legend strip
        '<rect x="34" y="72" width="910" height="28" rx="6" fill="#f8fafc" stroke="#e2e8f0"/>',
        '<circle cx="48" cy="86" r="4.8" fill="#ffffff" stroke="#475569" stroke-width="2"/>',
        '<text x="59" y="90" font-size="11" fill="#334155">Arm A (默认)</text>',
        '<circle cx="144" cy="86" r="5" fill="#475569"/>',
        '<text x="155" y="90" font-size="11" fill="#334155">Arm B (去套话)</text>',
        '<line x1="252" y1="86" x2="276" y2="86" stroke="#64748b" stroke-width="1.6" marker-end="url(#arr)"/>',
        '<text x="283" y="90" font-size="11" fill="#334155">A→B</text>',
        '<line x1="322" y1="86" x2="348" y2="86" stroke="#059669" stroke-width="2" stroke-dasharray="5,4"/>',
        '<text x="355" y="90" font-size="11" fill="#334155">Pareto 前沿</text>',
        f'<circle cx="446" cy="86" r="4.8" fill="#059669"/><text x="456" y="90" font-size="11" font-weight="600" fill="#059669">{html.escape(gpt_name)}</text>',
        '<circle cx="622" cy="86" r="4.8" fill="#d97706"/><text x="632" y="90" font-size="11" font-weight="600" fill="#d97706">claude-opus-5-5</text>',
        '<circle cx="746" cy="86" r="4.8" fill="#2563eb"/><text x="756" y="90" font-size="11" font-weight="600" fill="#2563eb">gemini-4-neon-medium</text>',
        # Plot area
        f'<rect x="{x0}" y="{y_top}" width="{x1-x0}" height="{y_bot-y_top}" fill="#f8fafc" stroke="#cbd5e1" rx="8"/>',
        f'<rect x="{x0+12}" y="{y_top+12}" width="136" height="24" rx="12" fill="#ecfdf5" stroke="#a7f3d0"/>',
        f'<text x="{x0+80}" y="{y_top+28}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#047857">↖ 估价低 + 通过率高</text>',
    ]

    # Gridlines Y
    for pct in (0, 15, 30, 45, 60, 75):
        yy = sy(pct)
        svg.append(f'<line x1="{x0}" y1="{yy:.1f}" x2="{x1}" y2="{yy:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        svg.append(f'<text x="{x0-10}" y="{yy+4:.1f}" text-anchor="end" font-size="12" fill="#64748b">{pct}%</text>')

    # Gridlines X
    v = 0.0
    while v <= x_max + 1e-6:
        xx = sx(v)
        svg.append(f'<line x1="{xx:.1f}" y1="{y_top}" x2="{xx:.1f}" y2="{y_bot}" stroke="#e2e8f0" stroke-width="1"/>')
        svg.append(f'<text x="{xx:.1f}" y="{y_bot+20}" text-anchor="middle" font-size="12" fill="#64748b">${v:.1f}</text>')
        v += x_step

    # Axis titles
    svg.append(f'<text x="{(x0+x1)/2:.1f}" y="{y_bot+44}" text-anchor="middle" font-size="13" font-weight="600" fill="#334155">生成费用估算（USD / 25 题，不含裁判和失败请求）</text>')
    svg.append(f'<text x="26" y="{(y_top+y_bot)/2:.1f}" text-anchor="middle" font-size="13" font-weight="600" fill="#334155" transform="rotate(-90 26 {(y_top+y_bot)/2:.1f})">strict-v1 通过率（%）</text>')

    # Pareto frontier
    pf = pareto_points(entries, cost_key)
    if len(pf) >= 2:
        pts_str = " ".join(f"{sx(p[cost_key]):.1f},{sy(p['pass_rate']):.1f}" for p in pf)
        svg.append(f'<polyline points="{pts_str}" fill="none" stroke="#059669" stroke-width="2.2" stroke-dasharray="6,4" opacity="0.85"/>')

    # Arrows Arm A -> Arm B
    by_fam: dict[str, dict[str, dict[str, object]]] = {}
    for e in entries:
        by_fam.setdefault(str(e["family"]), {})[str(e["arm"])] = e
    for fam, arms in by_fam.items():
        if "arm-a" in arms and "arm-b" in arms:
            a, b = arms["arm-a"], arms["arm-b"]
            ax, ay = sx(a[cost_key]), sy(a["pass_rate"])
            bx, by = sx(b[cost_key]), sy(b["pass_rate"])
            dx, dy = bx - ax, by - ay
            dist = (dx * dx + dy * dy) ** 0.5
            if dist > 18:
                ux, uy = dx / dist, dy / dist
                svg.append(
                    f'<line x1="{ax + ux*10:.1f}" y1="{ay + uy*10:.1f}" '
                    f'x2="{bx - ux*12:.1f}" y2="{by - uy*12:.1f}" '
                    f'stroke="#64748b" stroke-width="1.8" marker-end="url(#arr)"/>'
                )

    # Callout boxes (drawn BEFORE dots so dots remain crisp on top of leader endpoints)
    for e in entries:
        cx, cy = sx(e[cost_key]), sy(e["pass_rate"])
        bx, by, bw = callouts[str(e["id"])]
        is_b = e["arm"] == "arm-b"
        tag = "Arm B · 去套话" if is_b else "Arm A · 默认"
        cpp = e[cpp_key]
        cpp_str = f" · ${cpp:.3f}/过" if cpp is not None else ""
        line1 = f"{e['name']} ({tag})"
        line2 = f"{e['pass_rate']}% ({e['passed']}/{e['scored']}) · ${e[cost_key]:.2f}{cpp_str}"
        draw_callout(
            svg,
            cx=cx, cy=cy, bx=bx, by=by, bw=bw, bh=44,
            line1=line1, line2=line2,
            color=str(e["color"]), soft=str(e["soft"]), is_b=is_b,
        )

    # Dots on top
    for e in entries:
        cx, cy = sx(e[cost_key]), sy(e["pass_rate"])
        col = str(e["color"])
        if e["arm"] == "arm-b":
            svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="8" fill="{col}" stroke="#ffffff" stroke-width="2.5"/>')
        else:
            svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="7.5" fill="#ffffff" stroke="{col}" stroke-width="3"/>')

    # Footer
    svg.append(f'<line x1="34" y1="538" x2="946" y2="538" stroke="#e2e8f0"/>')
    svg.append(f'<text x="34" y="556" font-size="11" fill="#475569">{html.escape(footer_note)}</text>')
    svg.append('<text x="34" y="572" font-size="11" fill="#64748b">估价假设（输入 / 缓存读取 / 输出，美元每百万 tokens）  Astra 8 / 0.40 / 40 · Opus 5.5 4 / 0.20 / 20 · Neon 3 / 0.15 / 15</text>')
    svg.append("</svg>")
    return "\n".join(svg) + "\n"


def render_html(entries: list[dict[str, object]], svg_api: str, svg_cli: str) -> str:
    sorted_entries = sorted(entries, key=lambda e: (-e["pass_rate"], e["api_cost_25_usd"]))
    groups = {e["id"]: e for e in entries}
    a, b = groups["gpt_arm-a"], groups["gpt_arm-b"]
    note = ASTRA_NOTE if a["name"] == ASTRA else f'''每题采样一次。Codex 只记录了默认模型，按 Astra 估价。Arm A 按全部尝试计为 {a["passed"]}/25。裁判换为 GPT 后，Codex Arm B 为 {b["gpt_judge_passed"]}/{b["gpt_judge_scored"]}。费用只计有效生成，按 25 题折算，未计裁判或重试。'''
    rows_html = []
    for rank, e in enumerate(sorted_entries, 1):
        cpp_api = f"${e['cost_per_pass_api_usd']:.3f}" if e["cost_per_pass_api_usd"] is not None else "—"
        cpp_cli = f"${e['cost_per_pass_cli_usd']:.3f}" if e["cost_per_pass_cli_usd"] is not None else "—"
        badge = '<span class="pill pill-b">Arm B 去套话</span>' if e["arm"] == "arm-b" else '<span class="pill pill-a">Arm A 默认</span>'
        rows_html.append(
            f"<tr>"
            f"<td><strong>#{rank}</strong></td>"
            f"<td><span class='dot' style='background:{e['color']}'></span><strong>{html.escape(str(e['name']))}</strong> {badge}<div class='muted' style='margin-left:17px;'>{html.escape(str(e['series']))} · effort={html.escape(str(e['effort']))}</div></td>"
            f"<td class='num'><strong>{e['pass_rate']}%</strong> <span class='muted'>({e['passed']}/{e['scored']})</span></td>"
            f"<td class='num'><strong>${e['api_cost_25_usd']:.2f}</strong></td>"
            f"<td class='num'>{cpp_api}</td>"
            f"<td class='num'>${e['cli_cost_25_usd']:.2f}</td>"
            f"<td class='num'>{cpp_cli}</td>"
            f"<td class='num'>{e['avg_output_tokens']:,} <span class='muted'>(think {e['avg_thinking_tokens']:,})</span></td>"
            f"<td class='muted'>{html.escape(str(e['top_fails']))}</td>"
            f"</tr>"
        )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>AI Slop Bench Leaderboard — Cost vs. Accuracy</title>
<style>
  body {{ margin: 0; padding: 28px 20px 56px; background: #f1f5f9; color: #0f172a; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans CJK SC", "PingFang SC", sans-serif; }}
  .wrap {{ max-width: 1020px; margin: 0 auto; }}
  .card {{ overflow-x: auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 20px 24px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(15,23,42,.04); }}
  h1 {{ margin: 0 0 6px; font-size: 24px; }}
  .sub {{ margin: 0; color: #64748b; font-size: 14px; }}
  .tabs {{ display: flex; gap: 10px; margin-bottom: 14px; }}
  .tab {{ padding: 8px 14px; border-radius: 8px; border: 1px solid #cbd5e1; background: #f8fafc; cursor: pointer; font-weight: 600; font-size: 13px; color: #334155; }}
  .tab.active {{ background: #0f172a; color: #fff; border-color: #0f172a; }}
  .chart-wrap svg {{ width: 100%; height: auto; display: block; }}
  .hidden {{ display: none; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
  th, td {{ padding: 10px 10px; border-bottom: 1px solid #e2e8f0; text-align: left; }}
  th {{ color: #475569; font-weight: 600; background: #f8fafc; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .muted {{ color: #64748b; font-size: 12.5px; }}
  .dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 7px; vertical-align: middle; }}
  .pill {{ display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 11.5px; margin-left: 6px; }}
  .pill-a {{ background: #f1f5f9; color: #475569; }}
  .pill-b {{ background: #ecfdf5; color: #047857; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>AI Slop Bench Leaderboard（估算费用 vs. 严格通过率）</h1>
    <p class="sub">v0.3 25 道中文自然写作诱发题 · 统一盲评裁判 Claude Opus 5.5 · 严格门禁 <code>strict-v1</code></p>
  </div>
  <div class="card">
    <div class="tabs">
      <button class="tab active" id="btn-api" onclick="showView('api')">API 估算（替换输入）</button>
      <button class="tab" id="btn-cli" onclick="showView('cli')">CLI 估算（含代理开销）</button>
    </div>
    <div id="view-api" class="chart-wrap">{svg_api}</div>
    <div id="view-cli" class="chart-wrap hidden">{svg_cli}</div>
  </div>
  <div class="card">
    <table>
      <thead>
        <tr>
          <th>排名</th>
          <th>模型与条件</th>
          <th class="num">通过率</th>
          <th class="num">API 估算 / 25 题</th>
          <th class="num">每通过1题(API)</th>
          <th class="num">CLI 估算 / 25 题</th>
          <th class="num">每通过1题(CLI)</th>
          <th class="num">平均输出 Tokens</th>
          <th>主要失败项</th>
        </tr>
      </thead>
      <tbody>{"".join(rows_html)}</tbody>
    </table>
    <p class="sub">{note}</p>
  </div>
</div>
<script>
function showView(v) {{
  document.getElementById('view-api').classList.toggle('hidden', v !== 'api');
  document.getElementById('view-cli').classList.toggle('hidden', v !== 'cli');
  document.getElementById('btn-api').classList.toggle('active', v === 'api');
  document.getElementById('btn-cli').classList.toggle('active', v === 'cli');
}}
</script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Cost-vs-Accuracy leaderboard SVGs, HTML, and JSON.")
    parser.add_argument("--snapshot-dir", type=Path, default=ASTRA_DIR)
    parser.add_argument("--jobs-dir", type=Path, default=None, help="Refresh telemetry from local jobs")
    parser.add_argument("--html-out", type=Path, default=ROOT / "docs" / "leaderboard.html")
    args = parser.parse_args()

    manifest = json.loads((args.snapshot_dir / "manifest.json").read_text(encoding="utf-8"))
    astra = manifest["snapshot_id"] == ASTRA_DIR.name
    if astra and args.jobs_dir:
        parser.error("Astra uses its own archived telemetry. Do not substitute pilot jobs.")
    entries = collect_metrics(args.snapshot_dir, args.jobs_dir, astra=astra)
    (args.snapshot_dir / "leaderboard.json").write_text(
        json.dumps({"pricing_usd_per_m": ASTRA_PRICING if astra else PRICING_USD_PER_M, "entries": entries}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    svg_api, svg_cli = render_charts(entries)
    (args.snapshot_dir / "leaderboard.svg").write_text(svg_api, encoding="utf-8")
    (args.snapshot_dir / "leaderboard_cli.svg").write_text(svg_cli, encoding="utf-8")
    args.html_out.write_text(render_html(entries, svg_api, svg_cli), encoding="utf-8")
    print("Generated leaderboard.svg, leaderboard_cli.svg, leaderboard.json, and HTML")
    return 0


def render_charts(entries):
    astra = any(e["name"] == ASTRA for e in entries)
    callouts_api = {
        "gpt_arm-a": (396, 286, 248),
        "gpt_arm-b": (404, 162, 260),
        "claude_arm-a": (316, 426, 228),
        "claude_arm-b": (96, 250, 246),
        "gemini_arm-a": (510, 354, 254),
        "gemini_arm-b": (670, 214, 260),
    }
    if astra:
        callouts_api.update({
            "claude_arm-b": (92, 340, 212),
            "gpt_arm-a": (95, 198, 229),
            "gpt_arm-b": (416, 230, 235),
            "gemini_arm-b": (663, 290, 270),
        })
    svg_api = render_single_chart_svg(
        entries,
        cost_key="api_cost_25_usd",
        cpp_key="cost_per_pass_api_usd",
        title="AI Slop Bench Leaderboard — API 估算 / 25 题 vs. 严格通过率",
        subtitle="v0.3 25 道中文自然写作诱发题 · 统一盲评裁判 claude-opus-5-5 · 按提示词估算输入，保留 CLI 输出（含推理与工具开销）",
        x_max=3.0,
        x_step=0.5,
        callouts=callouts_api,
        footer_note=ASTRA_NOTE if astra else "每题仅一次。Codex 型号和推理档位未核实，按 Astra 估价。Arm A 有 1 题被拦截，费用按 25/24 折算。",
    )

    callouts_cli = {
        "gpt_arm-a": (558, 326, 240),
        "gpt_arm-b": (540, 162, 264),
        "claude_arm-a": (96, 308, 232),
        "claude_arm-b": (96, 224, 246),
        "gemini_arm-a": (270, 376, 244),
        "gemini_arm-b": (390, 236, 256),
    }
    if astra:
        callouts_cli.update({
            "claude_arm-a": (104, 360, 230),
            "claude_arm-b": (134, 282, 240),
            "gpt_arm-a": (692, 282, 235),
            "gpt_arm-b": (685, 208, 238),
            "gemini_arm-a": (400, 424, 255),
            "gemini_arm-b": (665, 352, 268),
        })
    svg_cli = render_single_chart_svg(
        entries,
        cost_key="cli_cost_25_usd",
        cpp_key="cost_per_pass_cli_usd",
        title="AI Slop Bench Leaderboard — CLI 估算 / 25 题 vs. 严格通过率",
        subtitle="v0.3 25 道中文自然写作诱发题 · Codex 和 agy 按归档用量估算，Claude 采用 CLI 报价。均不代表实际扣款。",
        x_max=4.0 if astra else 7.0,
        x_step=0.5 if astra else 1.0,
        callouts=callouts_cli,
        footer_note=ASTRA_NOTE if astra else "每题仅一次。Codex 型号和推理档位未核实，按 Astra 估价。Arm A 有 1 题被拦截，费用按 25/24 折算。",
    )

    return svg_api, svg_cli


if __name__ == "__main__":
    raise SystemExit(main())
