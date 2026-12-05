# Implementation opportunity register (Deliverable D)

Status: **proposed**. Ranked by expected benefit ÷ effort, with safety items first where tied. Evidence levels: [README](../README.md#evidence-levels). "Recommendation" uses ADOPT (use as is), ADAPT (reuse the design or code with changes), STUDY, REJECT. Nothing here is authorised to run; each live experiment needs approval, the lease and the supervisor.

Field key: **B** bottleneck · **Src** source · **Mech** mechanism · **Comp** component · **Have** existing functionality · **Reuse** reuse strategy · **Chg** changes · **Dep** dependencies · **Compat** compatibility · **Gain** expected benefit · **Risk** risks · **Eff** effort (XS–L) · **Exp** experiment · **Acc** acceptance · **Rb** rollback · **Ev** evidence level · **Rec** recommendation.

## Tier 1: config only, P0

### OPP-02 Bounded Strata conversation cache
- **B:** every Hermes turn re-prefills history (`conversation-cache-mib=0`).
- **Src:** installed `strata_control/conversation_cache_size.py`; DETAILS.md.
- **Mech:** park conversation state in RAM (~16.7 KB/token) and reuse it on an exact prefix.
- **Comp:** `engine._qwen`.
- **Have:** the flag exists; set to 0 for memory safety on 2026-12-03.
- **Reuse:** ADOPT.
- **Chg:** make the value a registry field, e.g. 1,024 MiB, and count it in admission.
- **Dep:** none.
- **Compat:** Strata 0.2.24 (B).
- **Gain:** −30 % or better per-turn prompt time from turn 2 (estimate, E).
- **Risk:** RAM headroom; Windows commit limit (upstream stall report at much larger sizes).
- **Eff:** XS.
- **Exp:** EXP-02.
- **Acc:** −30 % turn ≥ 2 prompt time; min available ≥ 3 GiB.
- **Rb:** `=0`.
- **Ev:** B (mechanism) / E (gain).
- **Rec:** **ADOPT after EXP-02.**

### OPP-07 Persistent static-prefix cache
- **B:** the system + tool prefix (~4.5K+ tokens) is re-prefilled at every engine start.
- **Src:** InferSSD `--cache-disk`, `--checkpoint-branch-points`; Strata `strata_prefix` + `--prompt-cache`.
- **Mech:** exact-prefix checkpoint persisted to disk (InferSSD) or pinned in RAM (Strata).
- **Comp:** engine launch args; broker injects `strata_prefix`.
- **Have:** flags installed; unused.
- **Reuse:** ADOPT.
- **Chg:** launch flags; a cache dir under local state; a byte-stable profile prefix (ADR-027).
- **Dep:** OPP-18 (stable profile).
- **Compat:** hybrid models need checkpoints at the boundary (C).
- **Gain:** −80 % first-turn prompt time (E).
- **Risk:** SSD writes; stale cache after a model or build change (the engine keys on model file and build, C).
- **Eff:** S.
- **Exp:** EXP-05.
- **Acc:** see EXP-05.
- **Rb:** drop the flag and delete the dir.
- **Ev:** B/C.
- **Rec:** **ADOPT after EXP-05.**

### OPP-01 Strata built-in tuner
- **B:** hand-set flags, `--tune skip`.
- **Src:** installed `strata_cli/launch/cmd.py:133`.
- **Mech:** on-machine search, stored per model and choices.
- **Comp:** `engine._qwen`.
- **Have:** the tuner exists.
- **Reuse:** ADOPT.
- **Chg:** a one-off supervised tune; the tuned result recorded in the registry.
- **Dep:** none.
- **Compat:** B.
- **Gain:** unknown (E).
- **Risk:** the tuner's own probe load (RAM, time); `--tune-allow-small` can change tokens, so keep it off.
- **Eff:** XS.
- **Exp:** EXP-01.
- **Acc:** +10 % decode or prefill, gate passes.
- **Rb:** `--tune skip`.
- **Ev:** B.
- **Rec:** **ADOPT if EXP-01 passes.**

### OPP-12 DFlash2 `--draft-conf 0.5`
- **B:** speculation gain only ~5 % (A).
- **Src:** Strata issue #5807 (same model and quant, owner-endorsed).
- **Mech:** avoid the misestimated window step.
- **Comp:** launch args.
- **Have:** the flag exists.
- **Reuse:** ADOPT.
- **Chg:** one `--set`/flag.
- **Dep:** none.
- **Compat:** C.
- **Gain:** upstream 16.7 % on a 16 GiB card (D); unknown at 8 GiB.
- **Risk:** none for quality (lossless).
- **Eff:** XS.
- **Exp:** EXP-07.
- **Acc:** +5 % decode, identical tokens.
- **Rb:** remove.
- **Ev:** C/D.
- **Rec:** **ADOPT if EXP-07 passes.**

### OPP-13 `--pcie-frac` sweep
- **B:** CPU-vs-copy split on a laptop link.
- **Src:** DETAILS.md ("a narrow link favours a lower value").
- **Mech:** compute more missed-but-RAM-resident experts on the CPU.
- **Comp:** launch args.
- **Have:** auto-refined default.
- **Reuse:** ADOPT.
- **Eff:** XS.
- **Exp:** EXP-06.
- **Acc:** +10 % decode, no pool stall.
- **Rb:** auto.
- **Ev:** C.
- **Rec:** **test.**

### OPP-03 `--pool-cores` P-core placement
- **B:** a hybrid CPU (P/E/LP-E); the CPU pool stall seen once.
- **Src:** installed launcher.
- **Mech:** pin workers.
- **Have:** default of one per physical core.
- **Eff:** XS.
- **Exp:** EXP-06.
- **Acc:** see above.
- **Ev:** B.
- **Rec:** **test** together with OPP-13.

### OPP-04 `--draft-vocab en`
- **Src:** installed launcher.
- **Mech:** restrict draft vocabulary to English + code.
- **Eff:** XS.
- **Exp:** EXP-07.
- **Ev:** B.
- **Rec:** **test.**

### OPP-18 Hermes local-only profile pinning
- **B:** Hermes cloud discovery / fallback paths; delegation default 10.
- **Src:** Hermes docs (fallback-providers, delegation, goals).
- **Mech:** pin the main provider, every auxiliary task, `goal_judge` and delegation to the broker; empty fallbacks; `max_concurrent_children: 1`.
- **Comp:** profile generation (`hermeslab/hermes.py`).
- **Have:** partial (credential stripping on one-shot).
- **Reuse:** ADOPT.
- **Chg:** generated config plus an effective-config test plus a canary egress assertion.
- **Dep:** none.
- **Gain:** a safety guarantee.
- **Risk:** undocumented discovery paths remain; the egress check covers them.
- **Eff:** S.
- **Exp:** offline config test plus one Gemma canary.
- **Acc:** zero non-loopback connections; config dump matches.
- **Rb:** previous profile.
- **Ev:** C.
- **Rec:** **ADOPT (extends WP-01).**

## Tier 2: measurement assets, P0/P1

### OPP-05 Expert trace capture
- **B:** cache decisions without data.
- **Src:** Strata `STRATA_ROUTE_DUMP/_STATS`, `STRATA_TRACE_ADAPT`; InferSSD `--ssd-telemetry` with layer events.
- **Mech:** emit (token, layer, experts).
- **Have:** switches installed, format unknown.
- **Reuse:** ADOPT.
- **Eff:** S.
- **Exp:** EXP-04 step 1.
- **Acc:** schema documented; trace ≤ 2 GiB for 4K.
- **Ev:** B/E.
- **Rec:** **do early.**

### OPP-16 Offline expert-cache simulator
- **B:** live cache A/Bs are expensive.
- **Src:** MoE-Infinity `benchmarks/cache_simulator` (Apache-2.0: ~20 policies, Belady, oracle prefetchers; `.pt` trace format `[layers, seq, topk]`); Palm-Infra ideas; FlashMoE.
- **Mech:** replay traces against policies and budgets.
- **Comp:** new `scripts/` tool, offline.
- **Reuse:** ADAPT. Reuse MoE-Infinity's simulator by converting traces into its format, then add byte-weighted cost and Strata's tiers.
- **Dep:** torch + numpy for the upstream simulator (whether they are installed locally is not checked; installing torch needs approval), or a small pure-numpy port of the policies used.
- **Compat:** pure Python; Windows-feasible (C).
- **Gain:** decides whether caching is a lever at all.
- **Risk:** simulator–engine mismatch; calibrate first.
- **Eff:** M.
- **Exp:** EXP-04 step 2.
- **Acc:** ±5 pp hit rate, ±20 % ms/token vs live.
- **Rb:** n/a (offline).
- **Ev:** C.
- **Rec:** **ADAPT.**

### OPP-17 Verify-time expert-union measurement
- **B:** DFlash2 ~5 % despite 90 % acceptance.
- **Src:** Cascade, SpecFit, DraftExpert, MoE-Infinity route-ahead prefetch.
- **Mech:** count distinct experts per layer at verify vs decode.
- **Have:** the trace from OPP-05.
- **Eff:** S.
- **Exp:** EXP-04 with drafting on.
- **Acc:** a reported ratio; if ≥ 2×, file an upstream Strata issue with the trace.
- **Ev:** D → A.
- **Rec:** **do.**

### OPP-09 InferSSD `--ssd-decode-probe`
- **Mech:** a bounded per-row verify-cost table.
- **Eff:** XS.
- **Exp:** EXP-09.
- **Ev:** B.
- **Rec:** **do** (feeds the cost model).

### OPP-06 Strata `--plan` in dry-runs and receipts
- **Mech:** record the resolved launch without starting.
- **Eff:** XS.
- **Ev:** B.
- **Rec:** **ADOPT.**

## Tier 3: code in hermeslab, P0/P1

### OPP-10 Broker v0 (WP-07)
- **B:** split inference authority; no HTTP-level concurrency limit.
- **Src:** llama-swap config model (MIT); ADR-019.
- **Mech:** loopback OpenAI proxy, FIFO queue, concurrency 1, task tags, prefix injection, per-request telemetry.
- **Comp:** new `hermeslab/broker.py`; daemon integration.
- **Have:** lease, daemon, engine.
- **Reuse:** ADAPT the design; do not run llama-swap as an authority.
- **Dep:** none (stdlib http + existing).
- **Gain:** safety + the data for OPP-11.
- **Risk:** streaming and tool-call fidelity; latency.
- **Eff:** M.
- **Exp:** WP-07 acceptance (< 50 ms overhead, serialisation, canaries pass).
- **Rb:** clients point at the engine port again.
- **Ev:** B/C.
- **Rec:** **ADAPT.**

### OPP-11 Measured routing cost model
- **B:** fixed switch costs; no prefix term.
- **Src:** FrugalGPT cascade; RouteLLM calibration (study).
- **Mech:** T = switch + uncached prefill + decode + P(fail)·escalation.
- **Comp:** `router.py`.
- **Dep:** OPP-10 telemetry.
- **Eff:** M.
- **Exp:** offline replay over broker logs.
- **Acc:** the predicted time-to-verified ranks models the same as the measured one in ≥ 80 % of logged steps.
- **Rb:** the rule table (kept as the hard-constraint layer).
- **Ev:** C/E.
- **Rec:** **ADAPT, staged.**

### OPP-14 Repository map
- **B:** smallest-first context omits key files.
- **Src:** Aider `repomap.py` (Apache-2.0), tree-sitter-language-pack, ripgrep.
- **Mech:** tag graph + personalised PageRank within a token budget.
- **Comp:** `context.py`.
- **Reuse:** ADAPT (vendor with attribution or reimplement).
- **Dep:** grep_ast, networkx, diskcache (new Python deps: approval for installation size).
- **Gain:** better localisation at equal budget.
- **Risk:** dependency weight; language coverage.
- **Eff:** M.
- **Exp:** EXP-13.
- **Acc:** +20 pp recall@budget.
- **Rb:** feature flag.
- **Ev:** C.
- **Rec:** **ADAPT.**

### OPP-19 Agentless-shaped bounded-repair workflow
- **Src:** Agentless (MIT).
- **Mech:** hierarchical localisation → K sampled patches → regression + reproduction filtering → vote.
- **Comp:** `workflows.py`, runner step kinds.
- **Dep:** OPP-14, WP-02.
- **Eff:** M.
- **Exp:** 4 held-out tasks vs the current Build workflow.
- **Acc:** hidden-check pass ≥ current with ≤ 1.5× wall time.
- **Ev:** C.
- **Rec:** **ADAPT the shape.**

### OPP-08 n-gram / lookup speculation for edit steps
- **Src:** InferSSD/llama.cpp `--spec-type ngram-*`.
- **Mech:** training-free drafts from the prompt and history.
- **Comp:** InferSSD launch args per step class.
- **Eff:** S.
- **Exp:** EXP-08 (offline predictability first).
- **Acc:** +15 % decode on edit steps, identical tokens.
- **Risk:** the verify union cost (keep the draft at 2–4).
- **Ev:** C/E.
- **Rec:** **test.**

### OPP-15 llama.cpp `--moe-cache-mib` baseline
- **Src:** llama.cpp v1.1.1 (MIT), PR #29887/#33133.
- **Mech:** GPU LRU expert cache for host experts plus a CPU-share split.
- **Dep:** binary download approval.
- **Risk:** mmap paging when the model > RAM.
- **Eff:** S.
- **Exp:** EXP-11.
- **Acc:** informational.
- **Ev:** C/D.
- **Rec:** **STUDY / benchmark once.**

## Tier 4: assurance, P0 (safety)

### OPP-20 T0 gap fixture (measurement, not hardening)
- **Mech:** the EXP-12 fixture in the offline tests, using synthetic disposable state and credentials. Records which probes T0 allows. Workspace copies are **not** a write-denial boundary, so no write-denial claim is made for T0.
- **Eff:** S.
- **Acc:** the fixture records gaps; the tests pass.
- **Ev:** B.
- **Rec:** **ADOPT.**

### OPP-21 MXC ProcessContainer
- **Src:** microsoft/mxc (MIT); codex-rs/mxc-sandbox (Apache-2.0).
- **Mech:** FS policy + loopback-only network, no elevation.
- **Compat:** build 26300.9974 ≥ 9550 (B).
- **Dep:** download approval; telemetry acceptance.
- **Risk:** alpha API.
- **Eff:** M.
- **Exp:** EXP-12.
- **Acc:** all probes blocked, tests pass.
- **Rb:** T0.
- **Ev:** C.
- **Rec:** **STUDY → ADAPT.**

### OPP-22 Dedicated offline user + firewall (Codex elevated design)
- **Dep:** user approval for a security-setting change.
- **Eff:** M.
- **Rec:** **fallback only.**

## Rejected or deferred (recorded so they are not re-proposed without new evidence)

| Item | Reason |
|---|---|
| Palm-Infra port | Linux/macOS only; NVFP4 second copy of weights (duplicate weights, prohibited) |
| SSD-LLaMA reimplementation | No code; io_uring; 32 GiB VRAM all-GPU strategy |
| FlexGen, PowerInfer direct use | Large-batch only / ReLU models only |
| HOBBIT low-precision miss substitutes | Changes outputs; effectively partial pruning; no code |
| `--kv-grow` | Requires all experts in RAM |
| RouteLLM server | Arena-trained, cloud embeddings |
| SGLang / vLLM runtime | Not native Windows |
| Windows Sandbox, WSL/Docker isolation | Home edition / native-only policy |
| Sandboxie-Plus | Kernel driver, GPL/mixed licence |
| FATE llama-moe-cache | AGPL, prefill regression |
