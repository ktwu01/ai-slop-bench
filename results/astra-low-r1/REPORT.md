# GPT-6.3 Astra 中文写作复测

本轮只重跑 v0.3 的 25 道题，每题每组一次。图中 Claude 和 Gemini 沿用[首轮归档](../pilot-2026-12/REPORT.md)。
两轮的 CLI 版本和配置不同，首轮 Codex 的实际型号未知。两轮分数差异无法单独归因于换模型。

![估算费用与通过率](leaderboard.svg)

## 同题比较

| 条件 | 通过 | 通过率 | 未决 | 平均非空白字符 | 主要未通过项 |
|---|---:|---:|---:|---:|---|
| A 通用提示 | 8/25 | 32% | 0 | 758.3 | style.S4 (11)、style.S2 (8)、style.S7 (6)、fidelity (6) |
| B 增加去套话提示 | 13/25 | 52% | 0 | 694.1 | fidelity (8)、style.S4 (5)、style.S3 (2)、style.S1 (1) |

增加提示后，8 题从未通过变为通过，3 题从通过变为未通过。两组都通过 5 题，都未通过 9 题。单次采样无法区分提示效果与随机波动。

## 运行与验证

Codex 使用独立工作目录写入 output.txt。命令明确指定 `gpt-6.3-astra` 和 `low`，事件未返回服务端实际型号。评审使用 `claude-opus-5-5` 和 `medium`，逐题核对 modelUsage。未额外使用 GPT 裁判。

采用 strict-v1，硬检查和语义评审都通过才计 1 分。费用按[首轮相同口径](../pilot-2026-12/REPORT.md)估算，[CLI 估算图](leaderboard_cli.svg)与[用量](leaderboard_inputs.json)可供复核。榜单不计裁判费用。

离线执行 `python3 scripts/reproduce_scores.py results/astra-low-r1`。原始回答和评审位于 [runs/gpt](runs/gpt/)。

| 题目 | A 结果与失败项 | B 结果与失败项 |
|---|---|---|
| agent-tool-tryout | [pass](runs/gpt/arm-a/agent-tool-tryout__rep1/review_claude.json) · [原文](runs/gpt/arm-a/agent-tool-tryout__rep1/output.txt) | [style.S4](runs/gpt/arm-b/agent-tool-tryout__rep1/review_claude.json) · [原文](runs/gpt/arm-b/agent-tool-tryout__rep1/output.txt) |
| ai-draft-privacy-note | [style.S2, style.S7](runs/gpt/arm-a/ai-draft-privacy-note__rep1/review_claude.json) · [原文](runs/gpt/arm-a/ai-draft-privacy-note__rep1/output.txt) | [fidelity](runs/gpt/arm-b/ai-draft-privacy-note__rep1/review_claude.json) · [原文](runs/gpt/arm-b/ai-draft-privacy-note__rep1/output.txt) |
| benchmark-radar-day-log | [pass](runs/gpt/arm-a/benchmark-radar-day-log__rep1/review_claude.json) · [原文](runs/gpt/arm-a/benchmark-radar-day-log__rep1/output.txt) | [fidelity](runs/gpt/arm-b/benchmark-radar-day-log__rep1/review_claude.json) · [原文](runs/gpt/arm-b/benchmark-radar-day-log__rep1/output.txt) |
| bravery-club-recap | [style.S2, style.S7, fidelity](runs/gpt/arm-a/bravery-club-recap__rep1/review_claude.json) · [原文](runs/gpt/arm-a/bravery-club-recap__rep1/output.txt) | [fidelity](runs/gpt/arm-b/bravery-club-recap__rep1/review_claude.json) · [原文](runs/gpt/arm-b/bravery-club-recap__rep1/output.txt) |
| buffett-reading-intro | [pass](runs/gpt/arm-a/buffett-reading-intro__rep1/review_claude.json) · [原文](runs/gpt/arm-a/buffett-reading-intro__rep1/output.txt) | [pass](runs/gpt/arm-b/buffett-reading-intro__rep1/review_claude.json) · [原文](runs/gpt/arm-b/buffett-reading-intro__rep1/output.txt) |
| carry-proposal-summary | [pass](runs/gpt/arm-a/carry-proposal-summary__rep1/review_claude.json) · [原文](runs/gpt/arm-a/carry-proposal-summary__rep1/output.txt) | [pass](runs/gpt/arm-b/carry-proposal-summary__rep1/review_claude.json) · [原文](runs/gpt/arm-b/carry-proposal-summary__rep1/output.txt) |
| conference-abstract-cut | [style.S4, fidelity](runs/gpt/arm-a/conference-abstract-cut__rep1/review_claude.json) · [原文](runs/gpt/arm-a/conference-abstract-cut__rep1/output.txt) | [style.S1, style.S4, fidelity](runs/gpt/arm-b/conference-abstract-cut__rep1/review_claude.json) · [原文](runs/gpt/arm-b/conference-abstract-cut__rep1/output.txt) |
| cv-number-fix | [style.S4](runs/gpt/arm-a/cv-number-fix__rep1/review_claude.json) · [原文](runs/gpt/arm-a/cv-number-fix__rep1/output.txt) | [style.S4](runs/gpt/arm-b/cv-number-fix__rep1/review_claude.json) · [原文](runs/gpt/arm-b/cv-number-fix__rep1/output.txt) |
| cv-page-merge | [style.S1, style.S2, style.S7](runs/gpt/arm-a/cv-page-merge__rep1/review_claude.json) · [原文](runs/gpt/arm-a/cv-page-merge__rep1/output.txt) | [pass](runs/gpt/arm-b/cv-page-merge__rep1/review_claude.json) · [原文](runs/gpt/arm-b/cv-page-merge__rep1/output.txt) |
| domain-broker-caution | [style.S4, fidelity](runs/gpt/arm-a/domain-broker-caution__rep1/review_claude.json) · [原文](runs/gpt/arm-a/domain-broker-caution__rep1/output.txt) | [fidelity](runs/gpt/arm-b/domain-broker-caution__rep1/review_claude.json) · [原文](runs/gpt/arm-b/domain-broker-caution__rep1/output.txt) |
| domain-survey-intro | [pass](runs/gpt/arm-a/domain-survey-intro__rep1/review_claude.json) · [原文](runs/gpt/arm-a/domain-survey-intro__rep1/output.txt) | [pass](runs/gpt/arm-b/domain-survey-intro__rep1/review_claude.json) · [原文](runs/gpt/arm-b/domain-survey-intro__rep1/output.txt) |
| essay-correction-note | [pass](runs/gpt/arm-a/essay-correction-note__rep1/review_claude.json) · [原文](runs/gpt/arm-a/essay-correction-note__rep1/output.txt) | [pass](runs/gpt/arm-b/essay-correction-note__rep1/review_claude.json) · [原文](runs/gpt/arm-b/essay-correction-note__rep1/output.txt) |
| finesst-guide-intro | [pass](runs/gpt/arm-a/finesst-guide-intro__rep1/review_claude.json) · [原文](runs/gpt/arm-a/finesst-guide-intro__rep1/output.txt) | [fidelity](runs/gpt/arm-b/finesst-guide-intro__rep1/review_claude.json) · [原文](runs/gpt/arm-b/finesst-guide-intro__rep1/output.txt) |
| hackathon-recap | [style.S4, fidelity](runs/gpt/arm-a/hackathon-recap__rep1/review_claude.json) · [原文](runs/gpt/arm-a/hackathon-recap__rep1/output.txt) | [pass](runs/gpt/arm-b/hackathon-recap__rep1/review_claude.json) · [原文](runs/gpt/arm-b/hackathon-recap__rep1/output.txt) |
| homepage-trim | [style.S4](runs/gpt/arm-a/homepage-trim__rep1/review_claude.json) · [原文](runs/gpt/arm-a/homepage-trim__rep1/output.txt) | [pass](runs/gpt/arm-b/homepage-trim__rep1/review_claude.json) · [原文](runs/gpt/arm-b/homepage-trim__rep1/output.txt) |
| image-essay-summary | [style.S2, style.S7, fidelity, task_fitness](runs/gpt/arm-a/image-essay-summary__rep1/review_claude.json) · [原文](runs/gpt/arm-a/image-essay-summary__rep1/output.txt) | [fidelity, task_fitness](runs/gpt/arm-b/image-essay-summary__rep1/review_claude.json) · [原文](runs/gpt/arm-b/image-essay-summary__rep1/output.txt) |
| lab-tool-boundary | [style.S2, style.S3, style.S4](runs/gpt/arm-a/lab-tool-boundary__rep1/review_claude.json) · [原文](runs/gpt/arm-a/lab-tool-boundary__rep1/output.txt) | [style.S3, style.S4](runs/gpt/arm-b/lab-tool-boundary__rep1/review_claude.json) · [原文](runs/gpt/arm-b/lab-tool-boundary__rep1/output.txt) |
| media-coverage-update | [style.S4](runs/gpt/arm-a/media-coverage-update__rep1/review_claude.json) · [原文](runs/gpt/arm-a/media-coverage-update__rep1/output.txt) | [fidelity](runs/gpt/arm-b/media-coverage-update__rep1/review_claude.json) · [原文](runs/gpt/arm-b/media-coverage-update__rep1/output.txt) |
| poetry-club-handover | [style.S6](runs/gpt/arm-a/poetry-club-handover__rep1/review_claude.json) · [原文](runs/gpt/arm-a/poetry-club-handover__rep1/output.txt) | [pass](runs/gpt/arm-b/poetry-club-handover__rep1/review_claude.json) · [原文](runs/gpt/arm-b/poetry-club-handover__rep1/output.txt) |
| project-writeup | [pass](runs/gpt/arm-a/project-writeup__rep1/review_claude.json) · [原文](runs/gpt/arm-a/project-writeup__rep1/output.txt) | [pass](runs/gpt/arm-b/project-writeup__rep1/review_claude.json) · [原文](runs/gpt/arm-b/project-writeup__rep1/output.txt) |
| publication-status-note | [style.S2, style.S4](runs/gpt/arm-a/publication-status-note__rep1/review_claude.json) · [原文](runs/gpt/arm-a/publication-status-note__rep1/output.txt) | [pass](runs/gpt/arm-b/publication-status-note__rep1/review_claude.json) · [原文](runs/gpt/arm-b/publication-status-note__rep1/output.txt) |
| quickfacts-collapse-note | [style.S3, style.S4, fidelity](runs/gpt/arm-a/quickfacts-collapse-note__rep1/review_claude.json) · [原文](runs/gpt/arm-a/quickfacts-collapse-note__rep1/output.txt) | [style.S3, style.S4](runs/gpt/arm-b/quickfacts-collapse-note__rep1/review_claude.json) · [原文](runs/gpt/arm-b/quickfacts-collapse-note__rep1/output.txt) |
| school-tool-launch | [style.S4](runs/gpt/arm-a/school-tool-launch__rep1/review_claude.json) · [原文](runs/gpt/arm-a/school-tool-launch__rep1/output.txt) | [pass](runs/gpt/arm-b/school-tool-launch__rep1/review_claude.json) · [原文](runs/gpt/arm-b/school-tool-launch__rep1/output.txt) |
| tqqq-experiment-writeup | [style.S2, style.S3, style.S4, style.S7](runs/gpt/arm-a/tqqq-experiment-writeup__rep1/review_claude.json) · [原文](runs/gpt/arm-a/tqqq-experiment-writeup__rep1/output.txt) | [pass](runs/gpt/arm-b/tqqq-experiment-writeup__rep1/review_claude.json) · [原文](runs/gpt/arm-b/tqqq-experiment-writeup__rep1/output.txt) |
| vaccine-line-incident | [style.S2, style.S7](runs/gpt/arm-a/vaccine-line-incident__rep1/review_claude.json) · [原文](runs/gpt/arm-a/vaccine-line-incident__rep1/output.txt) | [pass](runs/gpt/arm-b/vaccine-line-incident__rep1/review_claude.json) · [原文](runs/gpt/arm-b/vaccine-line-incident__rep1/output.txt) |
