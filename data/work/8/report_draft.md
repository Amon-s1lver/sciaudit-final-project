# Participant 2 report draft: MME-CoT

For claims 8_01-8_06, the baseline and agent raw outputs agree on the verdict for 4/6 claims and on the exact evidence-ID set for 2/6. This is inter-method agreement only; without agreed human annotations it is not accuracy.

The methods disagree on 8_01 (baseline `warranted`, agent `overclaimed`) and 8_04 (baseline `warranted`, agent `insufficient`). They agree on the other four verdicts. The agent's evidence set differs from baseline on 8_01, 8_03, 8_04, and 8_05.

For 8_05, the recalculated stability is -7.0 percentage points: 56.8 - 63.8 under the paper's stated definition. Table 2 and the discussion instead print -6.8. Both raw methods repeat the inconsistent reported value; baseline incorrectly presents it as the result of subtraction. The source-check candidate now marks the original numerical claim as `contradicted` and provides a corrected claim. This is a correction based on printed values, not a reconstruction of the paper's underlying predictions. Frozen experimental inputs and raw outputs retain their original contents.

Human review time and human correction cost are not available: `manual.jsonl`, independent reviews, and corrected annotations have not been completed. Do not report accuracy, precision/recall against human gold, or time savings from this slice.

The three papers were regenerated locally with `pdftotext 25.03.0`. Both raw prediction slices for 8_01-8_06 pass the project prediction validator against the regenerated article 8; their evidence IDs remain valid. Candidate annotation evidence IDs for article 8 and review evidence IDs for article 5 were also checked against the regenerated papers. Raw model outputs remain unchanged. Human review and annotation are still required.
