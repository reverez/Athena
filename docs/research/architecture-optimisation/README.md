# Architecture optimisation research (2026-12-05)

This is the source-level research pass for the Athena deep-architecture directive (workstreams R01–R12). It covers four kinds of source:
- what is installed (source, help and settings registers);
- upstream repositories (llama.cpp, Strata, llama-swap, Hermes, Aider, Agentless, MXC, Codex);
- ~40 papers;
- the project's own receipts.

**Nothing here changes runtime behaviour.** Every live item is an experiment that needs approval, the lease and the supervisor. No inference was run for this pass.

## Contents

| Deliverable | Document |
|---|---|
| A Executive report | [below](#executive-report) |
| B Source-code atlas + source registry | [source-registry.md](source-registry.md) |
| C Academic atlas | [academic-atlas.md](academic-atlas.md) |
| D Opportunity register | [implementation/opportunity-register.md](implementation/opportunity-register.md) |
| E Architecture reconciliation | [below](#architecture-reconciliation) |
| F Experimental protocols | [implementation/experimental-protocols.md](implementation/experimental-protocols.md) |
| G Phased roadmap | [implementation/roadmap.md](implementation/roadmap.md) |
| H Decision records | ADR-025 … ADR-031 in the [decision register](../../decisions/README.md) |
| I Handoff | [below](#handoff) |
| Diagrams (10) | [diagrams.md](diagrams.md) |
| R01/R02/R06: installed capabilities | [inference/installed-capability-audit.md](inference/installed-capability-audit.md) |
| R02/R03/R04: SSD inference, expert cache, trace replay, CPU/GPU | [inference/ssd-inference-and-expert-caching.md](inference/ssd-inference-and-expert-caching.md) |
| R05/R06: speculation, prefix/state reuse | [inference/speculation-and-context-reuse.md](inference/speculation-and-context-reuse.md) |
| R07/R08: broker, routing, Hermes | [orchestration/broker-and-hermes.md](orchestration/broker-and-hermes.md) |
| R09/R10/R12: repo context, SWE workflows, experimentation | [orchestration/repository-understanding-and-swe-workflows.md](orchestration/repository-understanding-and-swe-workflows.md) |
| R11: Windows sandboxing | [assurance/windows-sandboxing.md](assurance/windows-sandboxing.md) |

## Follow-up research (2026-12-06)

[Decode throughput research](decode-throughput-research.md) — latest resource matrix, physical-read roofline, trace attribution, exact-expert cache/speculation experiments and staged targets. Supplements R02–R06; no runtime changes or new experiment authorisation.

The [PB-1/PB-2 performance backlog](implementation/performance-backlog.md), merged via #60, contains newer preliminary measured evidence. The roofline and research targets below remain hypotheses; no further experiment is authorized here.

## Evidence levels

| Level | Meaning |
|---|---|
| **A** | Measured on this machine, with a receipt under `experiments/` |
| **B** | Read from installed source, help output, configuration or local receipts on this machine |
| **C** | Read from an upstream repository, official documentation or primary paper text (method descriptions) |
| **D** | Results reported by authors or publishers on their own hardware; community reports |
| **E** | Inference, estimate or unverified claim, including this document's own expected gains |

A D-level number is never a prediction for this laptop.

## Executive report

1. **The cheapest gains are in flags we already have but do not use.** hermeslab launches Strata with `--tune skip` and `conversation-cache-mib=0`, and InferSSD with a 64 MiB prompt cache. This means:
   - **every Hermes turn re-prefills the entire conversation**;
   - **every engine start re-prefills the ~4.5K+ token system and tool prefix**.

   Both engines already ship the fix: Strata's conversation cache, prompt checkpoints and `strata_prefix`; InferSSD's `--cache-disk` and `--checkpoint-branch-points`, built for hybrid models like Qwen3.6. This was the initial prefill-dominance hypothesis. The later [PB performance backlog](implementation/performance-backlog.md) reports decode dominating the sampled agent request time; prioritize attribution and verified wall time over this historical assumption. These are the P0 items (OPP-02, OPP-07), together with Strata's own tuner (OPP-01).
2. **Speculation on an offloaded MoE is bounded by verify-time expert reads.** Five independent papers report that verifying K draft tokens loads the union of their experts, at 2–3.3× one decode step. One reports vanilla EAGLE-3 at 0.90× without offload-aware sizing. This plausibly explains why DFlash2 accepted 90 % of drafts here but gained ~5 %. Upstream issue #5807 shows Strata misjudging the draft step on **this exact quant**, with an owner-endorsed fix (`--draft-conf 0.5`). Measure the union (OPP-17) before anything else.
3. **Cache policy should be decided offline.** Strata and InferSSD both have trace switches that are not yet exercised. MoE-Infinity's Apache-2.0 cache simulator (about 20 policies plus Belady) can replay traces in seconds. That decides whether caching policy is a lever at all before any live A/B.
4. **No engine port is justified.** Palm-Infra (Linux/macOS, NVFP4 second weight copy) and SSD-LLaMA (no code, io_uring) contribute ideas only. A llama.cpp `--moe-cache-mib` run is worth one independent baseline. Strata 0.2.25–0.2.28 contain no Flash-Next changes, so upgrade only by A/B.
5. **Hermes cannot be made local-only by a single switch.** Cloud discovery runs when the main provider is unset, and auxiliary tasks fall back to the main model, so every auxiliary task, the goal judge and delegation must be pinned and an egress assertion added (OPP-18, ADR-030).
6. **The sandbox is the main safety gap.** Network denial today is advisory (proxy variables), and file access is the user's own. Microsoft MXC ProcessContainer (MIT) offers file policy and loopback-only network without elevation. This machine's build (26300.9974) meets its minimum. The fallback is Codex's elevated design with a dedicated offline user. Neither has been exercised yet.
7. **Workflow and context:**
   - Aider's repo map (Apache-2.0, tree-sitter + personalised PageRank) should replace smallest-first context collection.
   - Agentless' batched localise → sample → test-filter → vote shape fits a single slow engine better than long agent loops.
   - Routing should minimise expected time-to-verified, including switch and uncached prefill, at task granularity.

## Architecture reconciliation

| Existing element | Verdict | Change |
|---|---|---|
| Lease + supervisor + admission (ADR-007/013) | **Keep** | Admission also counts the conversation cache and the prefix-cache budget |
| Strata primary, InferSSD control (ADR-003) | **Keep** | InferSSD gains a role as the measurement engine (telemetry, decode probe) and as the Qwen3.6 engine |
| Auto placement, DFlash2 (ADR-004) | **Keep, re-tune** | OPP-01/12/13. DFlash2 is kept only if EXP-07 shows a net gain after union measurement |
| Rule router (router.py) | **Keep as the hard-constraint layer** | Add the measured cost model behind it (ADR-031) |
| Inference broker (ADR-019, WP-07) | **Confirmed** | Specified by OPP-10 with llama-swap's configuration vocabulary, our queue and lease |
| Deterministic context (context.py) | **Extend** | Repo map before BM25 (OPP-14) |
| Sandbox Job Object | **Keep as T0, extend** | ADR-029 tiers |
| Hermes as agent loop (ADR-024: no second framework) | **Keep** | Profile pinning (ADR-030). Adopt worktree isolation and checkpoints instead of rebuilding them |
| Experiment contract (ADR-023) | **Keep** | Offline replay first (ADR-026) |

There are no contradictions with accepted ADRs. Two new constraints: ADR-027 (a byte-stable prefix) and ADR-028 (no local engine patches).

## Handoff

**For the implementation agent (in this order, live work serial under the lease):**
1. **Offline now:** OPP-18 profile generation plus its effective-config test; OPP-20 sandbox gap fixture (EXP-12 at T0); OPP-06 `--plan` capture in receipts.
2. **First supervised runs:**
   - EXP-03: run `scripts/Measure-Qwen36Prefill.py` once ≥ 15 GiB is free; the user already approved it, and the earlier waiter was cancelled.
   - EXP-02: conversation cache 0 / 1,024 / 2,048 MiB on a replayed Hermes transcript.
   - EXP-05: the prefix cache.
3. **Then** EXP-01 (tuner), EXP-07 (`--draft-conf 0.5`), and EXP-04 step 1 (trace capture, to learn the route-dump format).
4. **Needs user approval before starting:**
   - downloads (MXC, llama.cpp binary, a Strata upgrade);
   - Python dependencies for the repo map and simulator;
   - any security-setting change (OPP-22).

**Open unknowns to close early:**
- the format of `STRATA_ROUTE_DUMP` and InferSSD layer events;
- the resolved `--draft-vocab` on this machine;
- per-token state cost of the conversation cache under our context sizes;
- MXC telemetry behaviour.

**Do not:** port Palm-Infra or SSD-LLaMA; enable `--kv-grow`; use low-precision expert substitutes; run RouteLLM's server; use WSL, Docker or Windows Sandbox for isolation; or treat any D-level number as a local expectation.
