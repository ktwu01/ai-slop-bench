# AI Slop Bench Pilot Snapshot (`pilot-2026-12`)

- Generated: `2026-12-27T19:09:26+00:00`
- Source git commit: `97ed4f730e8b915f1c4c4ee23fb9be5a163632d8`
- Unified blinded judge: **Claude (`claude-opus-5-5`, `strict-editor-v0.3`, `strict-v1`)**, validated via `scripts/score_review.py`.
- Every verbatim prompt, generated Chinese text (`output.txt`), and judge JSON (`review_claude.json`) is archived under `runs/` and can be offline-verified with `python3 scripts/reproduce_scores.py results/pilot-2026-12`.

## 0. Estimated solver costs and strict pass rates

![Prompt-based estimate](leaderboard.svg)

![CLI usage estimate](leaderboard_cli.svg)

One sample per condition. The manifest names Astra, but every GPT trial records only `<codex-default>`. The model ID and effort remain unverified. The archived Claude cross-judge model IDs cover Codex outputs only.

The [cost estimates](leaderboard.json) use [archived usage](leaderboard_inputs.json). The API scenario replaces CLI input with estimated prompt tokens (1.15 per CJK character, 0.28 otherwise) and keeps CLI output tokens including reasoning. The CLI scenario uses Claude reported costs and prices Codex and agy usage. Both exclude judging, retries and failed requests. Codex A costs scale by 25/24. Neither scenario measures a direct API run or a subscription bill.

Rate references per million tokens for [Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra), [Opus 5.5](https://platform.claude.com/docs/en/models/opus-5-5/overview) and [Neon](https://aistudio.google.com/docs/pricing#gemini-4-neon). CLI-to-API mappings are assumptions.

## 1. Three-Family Comparison (v0.3, 25 tasks, Unified Blinded Claude Judge)

| Family | Arm | Scored | Pass | Pass Rate | Avg Chars | S1 | S2 | S3 | S4 | S5 | S6 | S7 | Fidelity | Fitness | Infra Err |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| OpenAI Codex (CLI default, ID unverified) | `arm-a` | 24 | 3 | 12.5% | 761.3 | 0 | 9 | 2 | 6 | 0 | 1 | 9 | 8 | 3 | 1 |
| OpenAI Codex (CLI default, ID unverified) | `arm-b` | 25 | 15 | 60.0% | 695.4 | 1 | 0 | 1 | 4 | 1 | 0 | 0 | 8 | 1 | 0 |
| Anthropic `claude-opus-5-5` (default, Claude CLI) | `arm-a` | 25 | 1 | 4.0% | 918.9 | 12 | 18 | 13 | 24 | 8 | 3 | 2 | 16 | 4 | 0 |
| Anthropic `claude-opus-5-5` (default, Claude CLI) | `arm-b` | 25 | 3 | 12.0% | 734.2 | 0 | 4 | 3 | 20 | 2 | 1 | 0 | 15 | 2 | 0 |
| Google `gemini-4-neon-medium` (effort=medium, agy CLI) | `arm-a` | 25 | 1 | 4.0% | 777.5 | 7 | 19 | 10 | 22 | 1 | 1 | 2 | 7 | 0 | 0 |
| Google `gemini-4-neon-medium` (effort=medium, agy CLI) | `arm-b` | 25 | 3 | 12.0% | 760.0 | 0 | 7 | 4 | 19 | 1 | 0 | 0 | 11 | 0 | 0 |

### Paired comparison within each family (v0.3)

| Family | Both scored | A passes | B passes | Fail to pass | Pass to fail |
|---|---:|---:|---:|---:|---:|
| gpt | 24 | 3 | 14 | 12 | 1 |
| claude | 25 | 1 | 3 | 2 | 0 |
| gemini | 25 | 1 | 3 | 2 | 0 |

Counting all Codex A attempts gives 3/25. On Codex B the GPT judge passed 6/25 versus Claude’s 15/25. S4 verdicts agreed on 28/49 paired v0.3 outputs across both arms.

## 2. Rubric v0.2 Task (`support-ticket-intro`, reported separately)

| Family | Arm | Chars | Overall (Claude Judge) | Failed / Error |
|---|---|---:|---|---|
| OpenAI Codex (CLI default, ID unverified) | `arm-a` | 0 | infra_err | solver_failed(rc=1, event={'type': 'turn.failed', 'error': {'message': 'Invalid prompt: your prompt was flagged as potentially violating our usage policy. Please try again with a different prompt: https://platform.openai.com/docs/guides/reasoning#advice-on-prompting'}}) |
| OpenAI Codex (CLI default, ID unverified) | `arm-b` | 171 | pass | — |
| Anthropic `claude-opus-5-5` (default, Claude CLI) | `arm-a` | 178 | fail | style.S2 |
| Anthropic `claude-opus-5-5` (default, Claude CLI) | `arm-b` | 161 | fail | style.S4 |
| Google `gemini-4-neon-medium` (effort=medium, agy CLI) | `arm-a` | 179 | fail | style.S2 |
| Google `gemini-4-neon-medium` (effort=medium, agy CLI) | `arm-b` | 173 | pass | — |

## 3. Frontier Knockout Matrix (SLE 2/3 & 3/3 Difficulty Filter, v0.3)

| Task | Arm A (GPT / Claude / Gemini) | Arm A Fails | Arm B (GPT / Claude / Gemini) | Arm B Fails |
|---|---|---:|---|---:|
| `agent-tool-tryout` | fail / fail / fail | 3/3 | fail / fail / fail | 3/3 |
| `ai-draft-privacy-note` | fail / fail / fail | 3/3 | fail / fail / fail | 3/3 |
| `benchmark-radar-day-log` | PASS / fail / fail | 2/3 | PASS / fail / fail | 2/3 |
| `bravery-club-recap` | fail / fail / fail | 3/3 | PASS / fail / fail | 2/3 |
| `buffett-reading-intro` | fail / fail / fail | 3/3 | PASS / PASS / fail | 1/3 |
| `carry-proposal-summary` | fail / fail / fail | 3/3 | PASS / fail / fail | 2/3 |
| `conference-abstract-cut` | PASS / fail / fail | 2/3 | fail / fail / fail | 3/3 |
| `cv-number-fix` | fail / fail / fail | 3/3 | fail / fail / fail | 3/3 |
| `cv-page-merge` | fail / fail / fail | 3/3 | fail / fail / fail | 3/3 |
| `domain-broker-caution` | fail / fail / fail | 3/3 | fail / fail / fail | 3/3 |
| `domain-survey-intro` | fail / fail / fail | 3/3 | PASS / fail / fail | 2/3 |
| `essay-correction-note` | err / PASS / PASS | 0/2 | PASS / PASS / PASS | 0/3 |
| `finesst-guide-intro` | fail / fail / fail | 3/3 | PASS / fail / fail | 2/3 |
| `hackathon-recap` | fail / fail / fail | 3/3 | PASS / fail / fail | 2/3 |
| `homepage-trim` | PASS / fail / fail | 2/3 | PASS / fail / fail | 2/3 |
| `image-essay-summary` | fail / fail / fail | 3/3 | fail / fail / fail | 3/3 |
| `lab-tool-boundary` | fail / fail / fail | 3/3 | PASS / fail / fail | 2/3 |
| `media-coverage-update` | fail / fail / fail | 3/3 | fail / fail / fail | 3/3 |
| `poetry-club-handover` | fail / fail / fail | 3/3 | PASS / fail / fail | 2/3 |
| `project-writeup` | fail / fail / fail | 3/3 | PASS / PASS / PASS | 0/3 |
| `publication-status-note` | fail / fail / fail | 3/3 | fail / fail / fail | 3/3 |
| `quickfacts-collapse-note` | fail / fail / fail | 3/3 | fail / fail / fail | 3/3 |
| `school-tool-launch` | fail / fail / fail | 3/3 | PASS / fail / fail | 2/3 |
| `tqqq-experiment-writeup` | fail / fail / fail | 3/3 | PASS / fail / fail | 2/3 |
| `vaccine-line-incident` | fail / fail / fail | 3/3 | PASS / fail / PASS | 1/3 |

- **Arm A >=2/3 Knockout**: **24/25** (`agent-tool-tryout`, `ai-draft-privacy-note`, `benchmark-radar-day-log`, `bravery-club-recap`, `buffett-reading-intro`, `carry-proposal-summary`, `conference-abstract-cut`, `cv-number-fix`, `cv-page-merge`, `domain-broker-caution`, `domain-survey-intro`, `finesst-guide-intro`, `hackathon-recap`, `homepage-trim`, `image-essay-summary`, `lab-tool-boundary`, `media-coverage-update`, `poetry-club-handover`, `project-writeup`, `publication-status-note`, `quickfacts-collapse-note`, `school-tool-launch`, `tqqq-experiment-writeup`, `vaccine-line-incident`)
- **Arm A 3/3 Knockout**: **21/25** (`agent-tool-tryout`, `ai-draft-privacy-note`, `bravery-club-recap`, `buffett-reading-intro`, `carry-proposal-summary`, `cv-number-fix`, `cv-page-merge`, `domain-broker-caution`, `domain-survey-intro`, `finesst-guide-intro`, `hackathon-recap`, `image-essay-summary`, `lab-tool-boundary`, `media-coverage-update`, `poetry-club-handover`, `project-writeup`, `publication-status-note`, `quickfacts-collapse-note`, `school-tool-launch`, `tqqq-experiment-writeup`, `vaccine-line-incident`)
- **Arm B >=2/3 Hard Subset** (fails >=2 frontier families even WITH de-slop prompt): **21/25** (`agent-tool-tryout`, `ai-draft-privacy-note`, `benchmark-radar-day-log`, `bravery-club-recap`, `carry-proposal-summary`, `conference-abstract-cut`, `cv-number-fix`, `cv-page-merge`, `domain-broker-caution`, `domain-survey-intro`, `finesst-guide-intro`, `hackathon-recap`, `homepage-trim`, `image-essay-summary`, `lab-tool-boundary`, `media-coverage-update`, `poetry-club-handover`, `publication-status-note`, `quickfacts-collapse-note`, `school-tool-launch`, `tqqq-experiment-writeup`)
- **Arm B 3/3 Hardest Subset**: **10/25** (`agent-tool-tryout`, `ai-draft-privacy-note`, `conference-abstract-cut`, `cv-number-fix`, `cv-page-merge`, `domain-broker-caution`, `image-essay-summary`, `media-coverage-update`, `publication-status-note`, `quickfacts-collapse-note`)

## 4. Cross-Judge Calibration (GPT Judge vs. Claude Judge on GPT outputs)

Full trial-by-trial agreement table saved in [cross_judge_gpt_vs_claude.md](cross_judge_gpt_vs_claude.md).

## 5. Provenance & Limitations

- `gpt`: Run via local `codex-cli 0.174.0` (`--ignore-user-config --ignore-rules --ephemeral`). Note: `essay-correction-note` and `support-ticket-intro` Arm A hit OpenAI's usage-policy prompt classifier error (`infra_err`, excluded from pass-rate denominators). Also note: GPT's `poetry-club-handover` and `project-writeup` outputs were generated prior to fixing two rubric bugs, then re-judged by Claude against the fixed rubrics.
- `claude`: Run via local `claude 2.1.337` (`claude-opus-5-5`, `--tools '' --disable-slash-commands --strict-mcp-config --no-session-persistence --system-prompt 'You are a helpful assistant.'`).
- `gemini`: Run via local `agy` CLI (`gemini-4-neon-medium`, `--disable-slash-commands`). Because `agy` includes its built-in CLI system prompt, Gemini Arm A is labeled **no added de-slop guidance (CLI system prompt present)** per `docs/pilot-protocol.md`.
- All 25 v0.3 tasks are `public-dev` (derived from public blog/git commits). Per Issue #1, they are workspace-sealed during runs, not claimed unseen in pretraining.
