# Reconciliation and caveats

Review 2026-12-03 of user-supplied local model ecosystem research handoff. Local evidence checked against current manifest, journal and documentation. Primary-source checks for the five main candidates are in [registry](candidates.md). External figures remain publisher-reported, community leads or hypotheses, not local validation.

| Handoff statement | Reconciled interpretation |
|---|---|
| 9.3 t/s DFlash2, ~5% gain | Correct for two repeated warmed 1024-token requests, 4K, same IQ3_XXS; not general coding speed or quality |
| Original workflow completed in 22m41s vs 1m44s | Incorrect completion label: old agent timed out, seven requests totaled 1361.3 s; intermediate candidate 1116/1116. New direct request 104.11 s, reviewed candidate 1116/1116. ~13.1x request-time comparison, not matched end-to-end task speedup |
| Gemma E4B ~60.6 t/s and all repairs | Correct bounded result, three tasks ultimately passed, one retry, 20.547 s request sum; excludes startup and manual review |
| Gemma 8B total | Rounded; earlier GGUF inspection ~7.46B total, E4B effective label. Use pinned metadata and measured file size |
| 538 GB expert-file reads | Engine logical activity reported on a problematic run; not necessarily physical disk I/O, storage consumption or writes |
| 1.55 effective t/s | Intermediate audit; final 1.706 t/s across seven requests; excludes outside-request time, no completed agent result |
| 8B-A1B active ~1B | Official Liquid card lists 8.3B total / 1.5B active |
| New multi-model routing | Conceptual; current two-model verified sequential switch and two-task batch already implemented; no general controller or intermediate model installed |

New content worth preserving: LFM3 controller candidate, specific 35B quant candidates and default-model challenge, MiMo distillation and counterevidence, LFM2.5 efficiency, Gemma26 comparison, Qwen3.5 controls, source evidence taxonomy, proposed tier model and broader test dimensions. Existing material already covers Qwen/Strata, deterministic workflow, RIEF, resource safety, routing, retries and batching; do not duplicate those implementations.

The original roadmap M0-M6 remains intact; new model selection is a parallel research workstream under M1/M3, not a conflicting milestone sequence. The proposed weighted composite is optional exploratory reporting; mandatory safety and correctness gates cannot be averaged away. All external community speed estimates and several secondary candidate quant sizes remain unrecovered/unverified. No new inference test, download, runtime edit or architecture approval was performed.
