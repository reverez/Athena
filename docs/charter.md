# Project charter

## Mission
Build a native-Windows, local-first AI system around Hermes that completes useful software engineering, research, document and project work without frontier-provider inference quotas. Optimize verified useful work per elapsed time, not model size or an isolated tokens/s score. Frontier-level intelligence is an aspiration, not a demonstrated result.

## Binding constraints
- Native Windows inference only: no WSL, Linux, Docker or VMs. No silent cloud inference fallback. External literature research is permitted.
- Preserve all routed experts. Quantization and alternative engines are explicit comparative experiments, never silent substitutions or pruning.
- Reuse pinned weights, packs and portable runtimes; avoid unnecessary downloads, duplicate files, SSD writes and uncontrolled paging.
- Leave the normal Hermes installation, unrelated applications/projects, security services and managed pagefile unchanged. Coordinate process closure; never kill the active development session.
- Keep development in Hermes-Lab. Use isolated profiles, loopback endpoints, bounded memory/time and owned-process cleanup.
- Treat generated code as untrusted. Require independent verification; unrestricted code needs review or approved isolation. Do not weaken approval controls.
- Original RIEF evaluation, not the user's AstraFlow project. Defer external integrations until local reliability is established.

## Provisional success gates
| Metric | Evidence | Target |
|---|---|---|
| Warm Qwen decode | 9.3 t/s, two repeated 1024-token runs | >=10 sustained; explore 15–25 |
| Real coding decode | 2.1–3.8 t/s | Material gain toward >=10 |
| Effective Hermes output rate | 1.55–1.71 t/s including requests | 5–10 t/s research objective |
| Prefill | ~103 s initial Hermes prompt | <30 s initial, <10 s incremental |
| Context | 64K configured Qwen, short input | Actual long-context correctness and stability |
| Reliability | Watchdog aborts, one pool stall | 2h then 8h bounded tests |
| Intelligence | Small repairs and restricted programs | Held-out multi-file tasks, autonomous projects |
| Deployment | Experimental wrappers | Verified Hermes integration with rollback |

Targets are not guarantees. Revisit them with measured quality, latency and resource data. No benchmark result alone establishes Opus parity.

## Direction changes
Architecture is provisional: Qwen-centric, intermediate model, workflow-first routing, different engine or another validated design are all possible. Use an ADR to record alternatives, rationale, migration and rollback. User constraints require explicit user revision; ordinary engineering decisions can evolve through measured evidence. Preserve old results even when superseded. See [decisions](decisions/README.md) and [ideas](ideas/README.md).
