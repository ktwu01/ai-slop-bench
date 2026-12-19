# CUE-ZH · Contextual judgments in Chinese writing

[Read the paper](paper/CUE-ZH.pdf) · [Editable manuscript](paper/manuscript.html) · [English scenario guide](data/english.psv) · [Review protocol](ANNOTATION.md)

CUE-ZH extends [AI Slop Bench](https://github.com/ktwu01/ai-slop-bench/tree/97ed4f730e8b915f1c4c4ee23fb9be5a163632d8) with a test of editorial judgment. Suppose a reader mistakes an author event for a book signing. Correcting that misunderstanding helps. If the reader expected a book club instead, the very same correction misses the point. Can a judge tell when the wording helps?

## Findings and scope

Eight scenarios per rhetorical family give 56 blocks. Each block pairs two briefs with two fixed candidates. Rewording both briefs gives a second view. In total there are 448 single-passage decisions or 224 paired choices across the same 56 blocks. The reworded view was developed after the first evaluation. AI-authored design keys await independent editorial review.

A three-feature character-overlap classifier scores 0.963 mean within-task ROC AUC on the original calibration fragments. With its weights frozen, choice accuracy on CUE-ZH falls from 84.8% to 68.3% when the briefs are reworded. The paper also examines 9,184 archived responses and 597 strictly ordered human preference pairs. The preference labels measure overall writing quality. Surface patterns in the archived responses require editorial review before they can count as failures.

The 64 synthetic writing prompts reuse 32 of the 56 scenarios. Keep their results separate from the original long-form tasks and the contextual decisions. The paper reports no fresh model generations, human validation of the new keys or effect of anti-cliché prompting.

## Language and reading copies

The paper, review protocol, result labels and documentation are in English. The experiments operate on Chinese text. Translating a prompt before scoring changes the character overlap under investigation.

- [English scenarios](data/english.psv) cover both candidates, both briefs and both rewordings for every scenario. Rows align with the original blocks in order. For each suffix, the brief and candidate with that suffix are the intended match.
- [English writing prompts](data/writing_en.jsonl) preserve the 64 original task identifiers in `source_task`. The character targets apply to the Chinese answers. Run `python english.py` to regenerate this guide.
- [Genre labels](data/genre_labels.json) map each original genre to one distinct English label. The extraction step retains the original text for feature computation and translates the category names for reporting.
- Chinese source passages, task instructions, matching patterns and regression fixtures remain in the data directory for reproducibility. The English versions are reading aids. The reported results apply only to the Chinese stimuli.

## Reproduce the paper offline

Tested with Python 3.12.16 on Linux. From this directory, after installing the pinned packages, the analysis reads only the included files. It regenerates the derived result tables. For raw text processing, see the next section.

```bash
python -m pip install -r requirements.txt
export OPENBLAS_NUM_THREADS=1
python analyze.py
python -m unittest discover -s tests -v
```

The sole source-dependent integration test is skipped unless CUE_SOURCES is set. Random seed 617 gives 10,000 bootstrap draws per interval. Benchmark folds use zero-based block number modulo eight, so the two views of a block always stay together. The held-out-family sensitivity is also included. Exact inputs for the offline analysis are the two PSV files plus results/fixtures.csv, preference.csv and howto.csv. Each external row has a traceable ID or source row number, not the underlying prose. Char TF–IDF predictions in the source and preference files are precomputed. Refit them with extract.py.

## From raw sources

No API keys needed. Network access to raw.githubusercontent.com is required for the optional fetch. Data are pinned to Git commits and verified with SHA-256. The two lock files list all 83 inputs. Existing mismatched files fail verification and are never replaced.

```bash
python prepare.py --fetch
python extract.py sources
python analyze.py
CUE_SOURCES=sources python -m unittest discover -s tests -v
```

The external text and upstream repository are intentionally left at their sources. We found no top-level license in the inspected AI Slop Bench revision. Respect each source's terms before redistributing data. No affiliation or endorsement is implied.

- [AI Slop Bench, 97ed4f7](https://github.com/ktwu01/ai-slop-bench/tree/97ed4f730e8b915f1c4c4ee23fb9be5a163632d8) supplies tasks, rubric fragments, instructions and validation. The README is stale. Only v0.3 enters modeling. One review in v0.2 is developmental. The local generation overlay repairs the project-writeup checklist only. It leaves the sources and historical analysis unchanged.
- [HoWToBench, 5868cdc](https://github.com/ZhuoerFeng/ACL2026-Tree-of-Writing/tree/5868cdc6060cebc8746713663addc4d1137dda81) supplies two aligned files and 20 output files. Compare on benchmark ID and model, checking exact basic instruction and reference equality. Infer IDs differ by format. Six shared IDs have different genre metadata. No response text is removed except blanks in rate estimates. The per-model density divides summed cues by summed characters. The paired density averages per-response densities.
- [WritingPreferenceBench, c6ac582](https://github.com/WritingPreferenceBench/Writing-Preference-Bench/tree/c6ac5821582e77fb34d27f6b54aac937904ee112) supplies WP_bench_chinese.json. The pair field is a zero-based array index. Repeated prompt IDs stay in the same bootstrap cluster. The main analysis requires chosen.score > rejected.score. The all, gap2 and similar_length rows are sensitivity analyses.

## Reproduce individual displays

| Paper | Files in results |
|---|---|
| Table 1 | data/blocks.psv and data/reword.psv in project root |
| Table 2 | audit.csv, fixtures.csv, fixture_eval.csv |
| Table 3 and Figure 1 | blocks*.csv, changes.csv, predictions*.csv |
| Table 4 | preference.csv, preference_eval.csv |
| Table 5 and Section 6 | models.csv, summary.json, howto.csv, pairs.csv, paired_eval.csv |

The score named fixture_copy uses the candidate denominator. The frozen feature model in preference_eval.csv is the same estimator. Risk is candidate TF–IDF. Recall uses the prompt denominator. Family S1–S7 represents an elicitation theme. Off-diagonal passages can fail factual or task requirements without containing a purely stylistic defect. For offsets and exact lexical matching, see signals.py. Literal hits never set a strict-v1 reward.

The paper prints fixed tables for this release. After changing data, update the manuscript manually. To refresh the figure and PDF, install the optional dependencies in paper/requirements.txt and provide fontconfig, Liberation Serif, Lato and DejaVu Sans. Run `python paper/plot.py` and `python paper/build.py`. The HTML can also be opened directly.

## Run a new judge or editorial panel

Use only one shuffled Chinese file per batch. Do not show the key, sibling version, row numbers, rubric family or prior reviews. Use independent requests. The machine-readable source design in data/blocks.psv has one row per scenario. Candidate A matches brief A, and B matches B. reword.psv pairs by row order. Evaluation files randomize order. See ANNOTATION.md for the editor instructions.

- Primary format. Supply data/choices.jsonl or data/choices_reword.jsonl. Return one JSON line with id and choice (A, B, tie). Run `python choice.py votes.jsonl` or `python choice.py votes.jsonl --reword`. Ties get half credit for choice accuracy and fail strict block success.
- Secondary format. Supply data/blind.jsonl or data/blind_reword.jsonl. Return id and verdict (keep, flag, uncertain). Run `python bench.py decisions.jsonl` with optional --reword. Uncertain is counted separately and earns no credit. Four correct cells are needed for block success.
- Regenerate the exports with `python choice.py` and `python bench.py`. Keys remain provisional until independent review. The grouping and paired intervals are essential.

## Separate writing experiment

The synthetic track draws from S1, S3, S5 and S6. S2, S4 and S7 in the diagnostic suite explicitly involve quotation, reminders or Q&A and are excluded from this generation expansion. The synthetic track and upstream track use the same v0.3 guidance but differ in genre and length. Do not pool them. Some inherited prompts already contain stylistic hints. Inspect lab-tool-boundary and quickfacts-collapse-note for introductory framing before running a redesigned study.

Only the following planning calls are needed to freeze prompts. They read verified upstream files and make no model calls.

```bash
python generation.py plan run64 --model MODEL_ID --track synthetic
python generation.py plan run25 --model MODEL_ID --track upstream
```

One model has 640 synthetic and 250 original requests across the two plans. Five independent calls per arm per prompt are interleaved within replicate with shuffled order. Plan IDs are deterministic. Use a separate directory per model and a distinct seed if merging runs. Reviewers receive only blind exports. A task's candidate examples and checklist must stay out of solver requests.

Sampling is optional, transmits prompts to the endpoint you choose and may incur charges. Use a chat-completions compatible service supporting temperature 0.7, max_tokens 4096 and system messages. Supply CUE_API_KEY via the environment only if required. Run a small pilot in a separate directory first. No endpoint or secret is bundled.

```bash
python generation.py sample run64 --endpoint "$CUE_ENDPOINT" --limit 2
# Continue only with an appropriate budget. Completed IDs are skipped.
python generation.py sample run64 --endpoint "$CUE_ENDPOINT" --limit 638
python generation.py blind run64
# After blinded human adjudication, place reviews.jsonl in run64.
python generation.py grade run64
```

Each API request saves a pending record before sending. If an attempt fails, inspect that entry and provider logs before resuming. A request with an unknown outcome stops sampling to avoid double billing. Keep all first outputs, finish reasons and failures. Use the upstream strict-editor-v0.3 instruction, shared rubric definitions, the per-item packet and its exact answer. Append id to each complete review object. The score program verifies completeness and answer identity, calls the checksum-verified upstream validator and retains null outcomes. It cannot establish semantic correctness. Report arm-specific S1–S7, validity, fidelity, fitness, overall pass, failure and unresolved counts. Resample by synthetic block or upstream task for inference. The two tracks were planned and tested locally. No claim about their treatment effect is included.
