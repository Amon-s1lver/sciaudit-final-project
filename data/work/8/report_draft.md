# Participant 2 report draft: MME-CoT

## Manual annotations

The participant completed source checks for `8_01`-`8_06`: five claims are `warranted`; `8_05` is `contradicted` because Table 2 prints Stability as `-6.8`, while the stated definition and displayed perception values give `56.8 - 63.8 = -7.0`. The negative direction is supported, but the exact printed value conflicts with the displayed inputs. Total reported manual annotation time: 8 minutes.

## Corrections to model outputs

All six baseline outputs and all six agent outputs were checked against MME-CoT Table 2 and its accompanying discussion. The raw output files remain unchanged. Corrected records are in `llm_corrected.jsonl` and `agent_corrected.jsonl`.

- Baseline: retain `8_01`-`8_03` and `8_06`; replace the evidence for `8_04` with Table 2 (`b0802`); change `8_05` to `contradicted` and explain the printed-value arithmetic mismatch.
- Agent: change `8_01` from `overclaimed` to `warranted` using Table 2; retain `8_02`; cite Table 2 directly for `8_03`; change `8_04` from `insufficient` to `warranted` using Table 2; change `8_05` to `contradicted`; retain `8_06`.
- Pair-check time was recorded once per claim: `8_01` 4 min, `8_02` 4 min, `8_03` 5 min, `8_04` 3 min, `8_05` 6 min, `8_06` 5 min; total 27 minutes. The corrected agent rows carry `0.0` so pair time is not counted twice.

These source comparisons were prepared with assistant help. The participant supplied the actual pair-check times. The paper's Table 2 and discussion are the source for the corrections; for `8_05`, the source itself contains an internal mismatch between the reported Stability and the displayed values.

## Independent review of CUB

The participant manually checked Vladimir's six CUB annotations against the original paper and agreed with `warranted` for `5_01`-`5_06`. The review file records the locations checked. Later main commits `2df5087` and `d638a44` recorded the six CUB reviews and final `resolved` labels for `5_02` and `5_03`: `contradicted` and `overclaimed`. The original manual annotations remain unchanged.

## Implementation and remaining work

The repository test suite passed: 20 tests. `src/llm_client.py`, `src/baseline.py`, `src/verification.py`, and `scripts/score.py` are present.

All six MME-CoT cross-reviews by BaffledHedgehog have now been recorded: five `warranted` and one `contradicted`; `8_02` gains `b0803` as additional support for the base-model relationship. The reviewer reported 23 minutes in total. Agreed CUB and MME-CoT final records have been assembled automatically from the participants' decisions. Final-record time is zero because assembly adds no new human annotation stage; original review times remain in the source files and notes. Vladimir's confirmed HellaSwag-Pro cross-review and its six final records are now in main (`1fd52aa`, `6968e7d`). All 18 agreed labels are available, the complete submission check passes, and final metrics are reported in `reports/report.md`.

Integration on 10 December: these working records were copied into `data/submission/` with their decisions, evidence and rationales preserved. Each reported pair time is split equally between the two methods in the common files, matching the CUB and HellaSwag-Pro convention: 13.5 minutes per method. The working 27/0 allocation above remains unchanged. Neither allocation measures the methods separately. The six CUB review rows already present in main were not duplicated.
