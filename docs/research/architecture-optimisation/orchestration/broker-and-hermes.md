# R07 / R08: inference broker, routing cost model and Hermes integration

Status: **research**. llama-swap, RouteLLM, FrugalGPT and Hermes docs were read on 2026-12-05 (level C). Local code was read the same day (level B).

## 1. R07: the broker

**Today (B).** Inference authority is split across several components:
- `hermeslab/lease.py`: O_EXCL `state/lease.json`.
- `hermeslab/daemon.py`: the session daemon, with a supervisor tick every ~2 s.
- `hermeslab/engine.py`: the launch.
- `hermeslab/router.py`: a rule table, plus RAM admission and fixed `SWITCH_COST_S`.

Hermes and the runner talk directly to the engine port. ADR-019 already proposes one broker, and WP-07 its v0. Nothing enforces concurrency 1 at the HTTP level today. Hermes' `delegation.max_concurrent_children` defaults to 10.

**llama-swap** (MIT, Go, v279, 2026-12-04) is the closest open-source design:
- Model-to-command config with `cmd`/`cmdStop`, run without a shell.
- `checkEndpoint` readiness.
- `ttl`/`globalTTL` idle unload.
- `exclusive` swap groups.
- Matrix/capacity routers with evict costs.
- Per-model `concurrencyLimit`.

On Windows it starts children with `CREATE_NO_WINDOW`, stops them with `taskkill /t` (graceful, then forced) and puts itself in a kill-on-close Job Object.

**Why not adopt it as-is:**
1. **Overflow handling.** It answers overflow with an **immediate 429**, while Athena needs a wait queue with task tags.
2. **Duplicate authority.** Its process tree and Job Object would duplicate the lease, the admission check and the ownership records. Two authorities over the same engine is exactly what ADR-019 forbids.
3. **No admission rule.** Admission must use the supervisor's RAM policy, which llama-swap knows nothing about.

**Recommendation: build broker v0 in hermeslab (ADAPT, OPP-10), copying llama-swap's configuration vocabulary.**

| Concern | Broker v0 behaviour |
|---|---|
| Surface | Loopback OpenAI-compatible `/v1/chat/completions` (streaming pass-through), `/v1/models`, `/health`, `/running` |
| Authority | The only client of the engine port. It acquires the lease through the existing daemon and never spawns engines itself. |
| Concurrency | Hard limit 1 per engine. A FIFO wait queue with a priority by task class. The timeout returns 503 plus a reason, **never a cloud fallback**. |
| Tags | `X-Athena-Task`, `X-Athena-Step` headers are logged with timings (prompt_n, cached tokens, prompt ms, decode t/s). |
| Prefix | Injects `strata_prefix` / keeps the profile's static block hash and records whether the engine reused it. |
| Telemetry | One JSONL per request. This becomes the cost-model training data (OPP-11). |

An alternative to evaluate (cheap): llama-swap in front with `cmd` = a thin Athena wrapper that acquires the lease and blocks, and `cmdStop` = the release path. It still lacks queueing, so it is only acceptable if the 429 is retried by the client.

## 2. R07: routing cost model

The quantity to minimise is not dollars but **expected wall time to a verified result** under the one-engine lease:

`T(model) = switch(loaded→model) + prefill(prompt − cached_prefix(model)) / pp_rate(model, ctx) + decode(out) / tg_rate(model) + P(fail | model, step) · T(escalation)`

- `switch` is measured per pair. Today it is a constant (35 s / 15 s), and real starts vary with budget and page-cache state.
- `cached_prefix` comes from the broker's prefix records (R06). It is often the dominant term.
- `P(fail)` comes from Athena's own receipts (pass/fail per model per step kind).

What to borrow:
- **RouteLLM** (Apache-2.0): its routers are trained on Chatbot Arena pairs, and `mf`/`sw_ranking` need cloud embeddings (`OPENAI_API_KEY`). **Reject the server.** Study only its threshold calibration (pick a threshold for a target share of strong-model calls).
- **FrugalGPT**: a cascade with a cheap acceptance scorer. **Adapt the cascade**, with the scorer replaced by Athena's deterministic verifiers (tests, lint, patch applies, hidden checks). Run the cheap model, accept when the verifier passes, otherwise escalate.
- Route at **task/phase granularity**, not per request. Every flip can cost a model swap of tens of seconds.

**Proposed staging (OPP-11):**
1. Record the inputs (broker telemetry) with no routing change.
2. Fit `pp_rate`/`tg_rate`/`switch` per model from the records and replace `SWITCH_COST_S`.
3. Add the `cached_prefix` term.
4. Only with ≥ 30 receipts per (model, step kind) add `P(fail)`.

The router stays rule-first: hard constraints (tool calling verified only on Qwen) are never overridden by the cost model.

## 3. R08: Hermes integration and ownership boundary

Hermes Agent (NousResearch, MIT) had v0.23.6 stable on 2026-12-02. The isolated install here is v0.23.5+2511.g1bd4a91 (docs, B). **Upgrading is not urgent.** The v0.23.6 notes are about plugins and memory-provider removals.

**Ownership (D8):**
- **Hermes owns:** the agent loop, tool execution UI and approvals, skills, memory, checkpoints/rollback, worktree delegation.
- **Athena owns:** engine lifecycle, lease, broker, admission, task graph, verifier-owned acceptance checks, receipts, sandbox for acceptance and evaluator commands, and **profile generation**.
- Athena never forks Hermes code. Integration happens only through `config.yaml`, the OpenAI-compatible endpoint and documented CLI flags.

**Cloud-egress hazard (C, verified in docs).** Hermes has **no global off switch** for cloud fallback:
- With no main provider set, text discovery tries OpenRouter → Nous Portal → custom → Codex OAuth → API-key providers.
- An explicit auxiliary provider that hits capacity errors walks `fallback_chain`, **then the main agent model**.
- `goal_judge` errors count as "continue".

**Required profile settings (OPP-18, extends WP-01).** Generated by Athena, verified by a test that dumps the effective config:

```yaml
model: {provider: custom, base_url: http://127.0.0.1:<broker>/v1}   # main provider always set
fallback_providers: []
auxiliary:            # every documented task pinned to the broker
  vision|compression|mcp|approval|title_generation|review|triage_specifier|goal_judge:
    provider: custom
    base_url: http://127.0.0.1:<broker>/v1
    fallback_chain: []
delegation:
  max_concurrent_children: 1
  max_spawn_depth: 1
  fallback_providers: []
  worktree_isolation: true      # git repos only
checkpoints: {enabled: true}
kanban: {dispatch_in_gateway: false}
```

Plus: strip cloud keys from the environment on **every** launch path (already done for one-shot; extend it to interactive `agent`), and run an **egress assertion** in the canary (zero non-loopback connections from the Hermes process tree during a session). The assertion is **evidence from a test run, not enforcement**: it detects a fallback path but cannot prevent one. Prevention needs sandbox tier T2/T3 ([R11](../assurance/windows-sandboxing.md)).

**Useful Hermes features to adopt rather than rebuild:**
- `delegation.worktree_isolation` (CAID-style subtasks, WP-08).
- `checkpoints.enabled` + `/rollback` (shadow git, cheap undo).
- `/goal` with a **local** judge, but only with `goals.max_turns` bounded and judge failures treated as stop, which Athena enforces via its own step limits.
- The `holographic` (SQLite, fully local) memory provider if persistent memory is wanted.
- Kanban only with `dispatch_in_gateway: false`, because the gateway dispatcher spawns processes outside the lease.
