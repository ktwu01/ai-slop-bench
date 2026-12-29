# 复现指南（Reproducibility Guide）

本仓库支持在任意机器上（只需 Python 3.10+，核心脚本零第三方依赖）按三个层次完整复现 AI Slop Bench：

1. **离线复核全部已归档文章与评分（0 API 费用，数秒完成）**
2. **用支持所需参数的 OpenAI 兼容 API 从零重跑生成与盲评（支持 OpenAI、OpenRouter、Gemini 兼容接口、vLLM 等）**
3. **用标准 Harbor 1.4（Docker 容器）或本地 CLI（Codex / Claude / agy）运行**

---

## 1. 离线复核当前榜单

当前榜单采用 [Astra 复测](../results/astra-low-r1/REPORT.md) 的两行 GPT 数据和[首轮](../results/pilot-2026-12/REPORT.md) 的四行 Claude、Gemini 数据。在仓库根目录执行以下命令，两个归档均无需登录或联网。

```bash
python3 scripts/reproduce_scores.py results/pilot-2026-12
python3 scripts/reproduce_scores.py results/astra-low-r1
python3 scripts/build_leaderboard.py
```

### 首轮归档范围

我们在 [results/pilot-2026-12/](../results/pilot-2026-12/) 中保存了三大家族（GPT / Claude / Gemini）在 26 题、两个条件下的 156 份提示词。两次 Codex Arm A 请求被拦截，其中一题属于 v0.2。其余 154 篇有全文和 Claude 评审，50 篇 Codex 输出另有 GPT 评审。主榜仅含 v0.3 的 149 篇。

`reproduce_scores.py` 会逐条校验：
- 每条评审 JSON 的 `quote` 均逐字出现在对应的 `output.txt` 中；
- 所有字段符合 `rubric-v0.2` / `rubric-v0.3` 与 `strict-v1` 全有或全无门禁；
- 逐题奖励、硬检查、两份报告、榜单 JSON 和 SVG 是否与归档一致，详见 [results/pilot-2026-12/REPORT.md](../results/pilot-2026-12/REPORT.md)。

---

使用 `python3 scripts/build_leaderboard.py` 重绘图表和 HTML。默认只读归档用量。复核会重新应用评分规则，无法验证历史登录方式、实际扣费、隐藏系统提示词或语义判断是否正确。Codex 的模型声明来自 manifest，逐题只记录了默认值。交叉评审文件有 50 条 Claude 型号记录，其他两个系列的归档没有逐题裁判型号。榜单估价方法见报告。

## 2. 从零重跑：便携 HTTP API Runner（推荐外部复现）

[scripts/run_harbor_api.py](../scripts/run_harbor_api.py) 仅依赖 Python 标准库（无需 `pip install`），使用 OpenAI 兼容的 `/v1/chat/completions` 接口：

```bash
# 示例 A：OpenAI 官方接口
export OPENAI_API_KEY="sk-..."
python3 scripts/run_harbor_api.py \
  --model gpt-5.4 \
  --judge-model gpt-5.4 \
  --arms arm-a arm-b \
  --repeat 1 \
  --workers 4

# 示例 B：通过 OpenRouter 跑任意模型（Claude / Gemini / 开源模型），并指定独立盲评模型
export OPENAI_API_KEY="sk-or-..."
export OPENAI_BASE_URL="https://openrouter.ai/api/v1"
python3 scripts/run_harbor_api.py \
  --model anthropic/claude-opus-4.5 \
  --judge-model openai/gpt-5.4 \
  --arms arm-a arm-b \
  --repeat 1 \
  --workers 4
```

同一网关有权访问两个模型时，可以共用一个 Key。每次指定一个生成模型，跨模型比较时固定裁判。裁判端还需支持 `temperature=0` 和 JSON object 模式。换用 API 后，系统上下文、推理配置和调用方式可能变化。

若只想先收集生成文本与 Layer 1 确定性检查（稍后统一人工或跨模型盲评），加 `--skip-judge` 即可。所有输出落在 `jobs/<run_id>/`，以相同配置和相同 `--run-id` 加 `--resume` 断点续跑。运行器可增加 `--repeat`，当前 Pilot 导出、榜单和复核脚本仅适用于单轮三组数据。

---

## 3. 使用标准 Harbor 1.4（Docker 容器）

仓库已包含由 [scripts/build_harbor.py](../scripts/build_harbor.py) 生成的标准 Harbor 1.4 任务目录：
- [harbor/arm-a/dataset.toml](../harbor/arm-a/dataset.toml)（无额外去套话提示）
- [harbor/arm-b/dataset.toml](../harbor/arm-b/dataset.toml)（附带对应版本的去套话段落）

安装 Harbor 并具备 Docker 权限后可直接运行：

```bash
# 安装 Harbor
curl -LsSf https://astral.sh/uv/install.sh | sh
uv tool install harbor

# 运行 Arm A / Arm B
export OPENAI_API_KEY="sk-..."
harbor run -p harbor/arm-a/tasks -a codex -m openai/gpt-5.4
harbor run -p harbor/arm-b/tasks -a codex -m openai/gpt-5.4
```

每个 Harbor 任务内的 `tests/verify.py` 默认离线运行 Layer 1 确定性检查（`hard_ok`、字数、零宽字符、S1 字面扫描），不经语义评审永不给出 `reward=1.0`。若传入 `SLOP_REVIEW_JSON` 或在联网 verifier 中传入 `OPENAI_API_KEY`，会自动完成 Layer 2 `strict-v1` 语义校验并写入 `/logs/verifier/reward.json`。

---

## 4. 用本地 CLI 开展新一轮比较

脚本直接读取 Harbor 任务包，无需 Docker。对应 CLI 可用已登录账号时，无需另填 API Key。Codex 默认先用 Codex 评审，需要额外执行 Claude 交叉盲评才能获得同一裁判的结果。本轮用 Codex CLI 0.180.0 和 Claude Code 2.1.358，生成、评审各 6 个 worker。第一题先单独测试，再通过 resume 保留原文和评审，其余题目生成和评审交错执行。下列命令按相同配置分阶段重跑，不保证生成相同文本。请使用新的运行目录。

```bash
python3 scripts/run_harbor_codex.py --run-id codex-r1 --model gpt-6.3-astra --reasoning-effort low --skip-judge --workers 6 --rubric-version 0.3
python3 scripts/cross_judge_claude.py --job-dir jobs/codex-r1 --model claude-opus-5-5 --effort medium --workers 6
```

仅在需要重新采样另外两家时运行下列命令。当前榜单沿用它们的首轮数据。

```bash
python3 scripts/run_harbor_claude.py --model claude-opus-5-5 --judge-model claude-opus-5-5
python3 scripts/run_harbor_gemini.py --model gemini-4-neon-medium --judge-model claude-opus-5-5
```

Arm A 仍有通用写作指令。Codex 写文件，Claude 禁用工具后直接回复，agy 另加直接回复指令。字数和 S1 字面扫描提供诊断，字数不直接决定奖励。盲评提示包含原题、评分规则和待评文本，省略生成方和组别。只有硬检查与语义评审均通过才得 1 分。

## 5. 五模型同题配对实验

[配对报告](../results/paired-cli-r1/REPORT.md) 只合并相同 v0.3 题集上明确指定型号、请求 low 的 Codex 与 Claude 运行。Astra 来自上节归档。新增的四个模型每个 50 次生成。此单轮扩展与 [pilot protocol](pilot-protocol.md) 建议的每格五次独立采样有差距。

### 离线核验

在仓库根目录运行以下命令。无需 API、登录或 Docker。每个模型的 JSONL 包含提示、回答、评审与奖励。Luna 有一次仅回复本机文件链接，归档等长遮盖了路径，原判决不变。Astra 原文直接引用已归档文件。校验器重放每份评审、核对两位裁判评的是同一篇文章、重算统计量和图表，并检查归档哈希。

```bash
python3 -m unittest discover -s tests
python3 scripts/reproduce_scores.py results/astra-low-r1
python3 scripts/paired_panel.py
```

归档哈希用于检查文件是否一致。它不能证明服务端实际模型、历史认证方式或盲评结论正确。跨平台复核建议使用 Python 3.10 以上版本。

### 新采样

以下命令会消耗订阅额度。在新克隆、空的 `jobs/panel/` 中运行。默认裁判 Opus 5.5 对同一份报告内的所有正文使用相同的提示和评分规则。第一裁判覆盖新增 200 份，第二裁判覆盖五个模型各 10 份。示例串行启动各模型，也可独立调度不同模型。每个任务的 A 和 B 交错提交，各自独立会话。执行顺序可能因并发不同。

```bash
for model in gpt-6-luna gpt-6.2-sol; do
  python3 scripts/run_harbor_codex.py --model "$model" --reasoning-effort low \
    --rubric-version 0.3 --skip-judge --workers 3 --run-id "panel/$model"
done
for model in claude-haiku-5-5 claude-sonnet-5-5; do
  python3 scripts/run_harbor_claude.py --model "$model" --effort low \
    --rubric-version 0.3 --skip-judge --workers 2 --run-id "panel/$model"
done
python3 scripts/panel_crosscheck.py --primary --workers 4
python3 scripts/panel_crosscheck.py --workers 3
python3 scripts/paired_panel.py --export --dir jobs/panel/replication
python3 scripts/paired_panel.py --dir jobs/panel/replication
```

本次生成与评审交错执行。Codex CLI 0.180.0 当时用 `-c model_reasoning_effort` 指定档位，后续脚本按 CLI 提示改用 `--effort`。Claude Code 2.1.358 通过 modelUsage 核对型号。两种 CLI 的隐藏指令、工具和输出交付方式不同。主裁判通过 Claude Code 禁用工具运行，第二裁判在随机命名的临时工作区以只读 Codex 运行。评审提示不提供分组、生成方、已有评分或其他样本。

文件缺失时，主指标按交付失败计零。另行提取唯一的最终回复，原样盲评供敏感性分析。程序不会从多个候选中选优。进程返回成功且存在最终完成事件和交付文件时，保留重连后的原始文件。对不合规评审最多重试一次，保留重试标记和可解析的被拒评审。若无可用正文、有效评审或完整配对，导出会报错。新增模型的比较关注配对通过率，未对其订阅用量折算美元费用。
