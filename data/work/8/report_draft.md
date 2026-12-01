# Participant 2 report draft: MME-CoT

For claims 8_01–8_06, the baseline and agent raw outputs agree on the verdict for 4/6 claims and on the exact evidence-ID set for 2/6. This is inter-method agreement only; without agreed human annotations it is not accuracy.

The methods disagree on 8_01 (baseline `warranted`, agent `overclaimed`) and 8_04 (baseline `warranted`, agent `insufficient`). They agree on the other four verdicts. The agent's evidence set differs from baseline on 8_01, 8_03, 8_04, and 8_05.

Human review time and human correction cost are not available: `manual.jsonl`, independent reviews, and corrected annotations have not been completed. Do not report accuracy, precision/recall against human gold, or time savings from this slice.

These predictions were generated against the paper extraction recorded in the existing experiment. The upstream fix pins Poppler 25.03.0, and its README notes that regenerated JSON hashes for papers 5 and 8 differ from the previous extraction. Revalidate evidence IDs against the regenerated `data/papers/8.json` before treating this slice as a final submission artifact; preserve raw predictions unchanged.
