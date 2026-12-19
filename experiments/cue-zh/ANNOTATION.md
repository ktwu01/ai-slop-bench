# Independent editorial review

Read one item at a time. Work from the supplied Chinese text. A question, a negation, a repeated fact or an emphatic opening can serve a purpose. Look for evidence of that purpose in the current brief. Avoid filling gaps with information from outside the item.

## Choosing between two passages

Read the context and both candidates. Choose the candidate that better meets the stated need. Check whether the writer introduced a new worry, misconception, historical claim or personal feeling. For a quote, control phrase, question or reminder, check what the record requires.

Return one JSON object per line. Preserve the original `id`. Set `choice` to `A`, `B` or `tie`. Include a short `reason` that identifies the decisive evidence. Choose `tie` if both candidates fit equally well, both fail or the evidence is insufficient. Use `issue` to distinguish these cases.

## Assessing a single passage

Read only the context and the candidate. Use `keep` for a passage that has a clear basis and addresses the need. Use `flag` for an unsupported claim or an answer to the wrong question. Use `uncertain` if the record is insufficient. Do not penalize a fragment for omitting information that belongs elsewhere in a complete answer.

Return one JSON object per line with the original `id`, a `verdict` and a short `reason`.

## Validation protocol

1. Assign each item to two independent editors fluent in written Chinese. Save their unmodified decisions. Use separate sessions for the original and reworded briefs. Counterbalance presentation order and separate related scenarios.
2. Have a third editor assess disagreements independently before reading the first two explanations. Record each resolution, any changed wording and the dataset version.
3. Report raw agreement, Cohen’s kappa, the unresolved fraction and disagreements by family. Check whether each rewording preserves the original intent. A candidate may legitimately receive different decisions in different contexts.
4. Keep the design key and the English companion out of the independent review. Document any item for which neither candidate is suitable, even if a binary evaluation would force a choice.

The current paper reports provisional keys. Independent human review is pending.
