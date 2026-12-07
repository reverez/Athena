# Local model ecosystem: research reconciliation

2026-12-03. **Proposed research direction, not an accepted architecture or download authorization.** Source: user-supplied "HERMES-LAB — LOCAL MODEL ECOSYSTEM RESEARCH HANDOFF", dated 3 December 2026, 18 sections, 1,413 lines. The original attachment remains the full research record; these curated documents consolidate its actionable content and corrections.

- [Minimum effective intelligence architecture](minimum-effective-architecture.md): 7 December synthesis of minimal-harness literature, Millie and competing model leads, paired ablations and final selection gate #148; no new subsystem or model promotion.
- [Candidate registry](candidates.md): model priorities, source checks, quantization and deployment unknowns.
- [Architecture proposal](architecture-proposal.md): logical tiers, residency, routing, verification and decision gates.
- [Experiment plan](experiment-plan.md): comparison suites, telemetry, admission, sequencing and stop criteria.
- [Evidence corrections](reconciliation.md): local baseline reconciliation and limitations.
- [GPT-OSS-20B compatibility](gpt-oss-20b-compatibility.md): read-only WP-13 check; implementation evidence in bundled llama.cpp, no verified Athena launch path.
- [Expert-cache simulator](expert-cache-simulator.md): offline trace replay of cache policies and budgets (OPP-16, issue #20); uncalibrated until a live trace exists.

The existing [architecture](../architecture.md), [roadmap](../roadmap.md), [charter](../charter.md), [manifest](../../manifest.json) and [evidence index](../evidence.md) remain authoritative for implemented behavior. No existing model is demoted or installed by this proposal. Gemma E4B and Qwen Flash-Next remain controls.

Primary insight: seek a minimum effective ecosystem; a small controller plus a memory-resident intermediate model may outperform a larger SSD-streamed default on useful work/time. This is testable, not established. Do not abandon Strata optimization before comparative evidence. Prioritize LFM3-1.7B and Qwen3.6-35B-A3B compatibility research alongside M1/M3.

**7 December research clarification:** The number of production models is an experimental outcome, not an architectural requirement. Compare one efficient default against optional escalation before retaining specialist tiers; follow the foundation-first queue and existing qualification issues. The new synthesis is a delta to the candidate registry, not a second registry.
