# Prioritized implementation backlog (proposed)

> **Implementation order (7 December 2026):** Follow the [foundation-first execution order](foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29). The original milestone, phase and package IDs below are retained for traceability; their numerical sequence is not a dispatch queue. Existing evidence, acceptance criteria and safety/owner gates remain unchanged.

Status: **proposed** (Deliverable I). Ordering favours what can be reused immediately and what directly improves verified work. Nothing here is authorised to run; each package that downloads, installs or runs inference needs the usual approval and the lease. Owner suggestions follow [runtime-interfaces ownership](../runtime-interfaces.md#parallel-file-ownership).

| ID | Package | Phase | Value | Effort |
|---|---|---|---|---|
| WP-01 | Constrain Hermes profile defaults for one engine | I | High (safety) | XS |
| WP-02 | Spec-derived acceptance checks (spec self-check) | II | High | S |
| WP-03 | Spec Kit trial with the `hermes` integration | II | High | S |
| WP-04 | Qwen3.6-35B-A3B intermediate trial | III | Very high | M (download) |
| WP-05 | Experiment contract v1 (sequential, Autoresearch-style) | IV | High | M |
| WP-06 | Family-B paired baseline versus Claude Code | eval | High | S |
| WP-07 | Broker proxy v0 | I/III | Medium–High | M |
| WP-08 | Hermes worktree-isolated delegation trial | II | Medium | S |
| WP-09 | Sandbox hardening study (restricted token / low-privilege user) | cross | Medium (safety) | M |
| WP-10 | Python/CLI blueprint v1 | II | Medium | S |
| WP-11 | Optuna as proposer for Strata flag sweeps | IV/M1 | Medium | S |
| WP-12 | Editing-worker comparison (Aider architect/editor or mini-swe-agent) | II+ | Uncertain | M |
| WP-13 | gpt-oss-20b compatibility check | III | Uncertain | S (read-only) |
| WP-14 | OpenEvolve trial | V | Uncertain | M |
| WP-15 | Research-lab claim ledger | VI | Medium | M |

---

**WP-01 Constrain Hermes profile defaults.** *Objective:* make Hermes' parallel/cloud-oriented defaults safe on one local engine. *Reuse:* Hermes `config.yaml` keys. *Integration:* in Hermes-Lab-created profiles set `delegation.max_concurrent_children: 1`, keep `subagent_auto_approve: false`, `checkpoints.enabled: true` (optional), no Kanban gateway dispatcher, auxiliary blocks pointed at the session endpoint. Keep credential stripping on every launch path, including interactive `agent`. *Deps:* none. *Risks:* an auxiliary call may still pick a fallback; verify. *Acceptance:* a profile dump shows the values; a live one-shot with a `delegate_task` sees one in-flight request in the engine log and zero non-loopback connections. *Smallest test:* offline config generation plus one Gemma session canary.

**WP-02 Spec-derived acceptance checks.** *Objective:* close the visible-tests-vs-spec gap (parcel-ledger 11/13). *Reuse:* existing runner verify step and acceptance commands. *Integration:* before implementation, a step turns each written requirement into a check file stored outside the workspace (verifier-owned); the implementer sees the check names but cannot edit them. *Deps:* none. *Risks:* model-written checks can be wrong. Review them, or treat check failures as `needs-review`. *Acceptance:* on 2 **new** held-out tasks, hidden-check pass rate ≥ the current runs, with no increase in false failures. *Smallest test:* replay parcel-ledger spec → generated checks and see whether they would catch the two known misses (no inference beyond check generation).

**WP-03 Spec Kit trial.** *Objective:* reuse mature spec/plan/tasks templates instead of writing our own. *Reuse:* `specify-cli` (MIT, v1.4.8), `--integration hermes` (or `generic`). *Integration:* install into a Hermes-Lab-local uv tool directory; init a scratch project; inspect the generated Hermes commands and templates; map `spec.md`/`plan.md`/`tasks.md` onto task.json steps. *Risks:* weekly churn (pin the version); PowerShell 5.1 deprecation (use pwsh if needed); template verbosity on small models. *Acceptance:* one small Build-mode task completes S1–S8 with templates, and template token count fits the context budget. *Smallest test:* `specify init` in scratch plus a read of the generated files. No inference.

**WP-04 Qwen3.6-35B-A3B trial.** *Objective:* test whether a memory-resident intermediate model dominates Flash-Next on verified work/time (IDEA-016, ADR-014). *Reuse:* installed Strata `q36` engine path; InferSSD catalog entry; existing supervisor, admission and held-out suite. *Integration:* registry entry `candidate → trial`, its own admission overhead estimate. *Deps:* **user authorisation for one ~22.4–22.9 GB UD-Q4_K_XL file**: InferSSD-pinned plain GGUF (SSD streaming, fits RAM) or Strata-pinned MTP GGUF (hybrid mode, likely needs ~20+ GiB free RAM). No IQ4_XS option exists for Qwen3.6 in either engine. *Risks:* RAM headroom with dense + hot experts; tool-call format (`qwen3_coder`) through Hermes. *Acceptance:* on the same held-out tasks, success ≥ Flash-Next and median time-to-verified ≤ 50 % of Flash-Next, with no supervisor aborts. *Smallest test:* load, one tool-call canary through Hermes, then one multi-file task.

**WP-05 Experiment contract v1.** *Objective:* first-class Experiment/Optimize mode ([workflows](workflows.md#2-generalized-experiment-contract-experiment--optimize-modes)). *Reuse:* Autoresearch method; runner step graph; sandbox; receipts. *Integration:* new workflow template + `experiment.json` validation + ledger; sequential search only. *Risks:* evaluator escape (mitigate with hash pins and the sandbox); inference cost. *Acceptance:* on target 1 (a pure-Python hot path) the loop finds a gate-passing improvement or correctly reports none, the evaluator hash is unchanged, the ledger is complete, and a fresh-seed reproduction passes. *Smallest test:* deterministic stub proposer (no model) exercising keep/discard/crash/invalid paths offline.

**WP-06 Family-B paired baseline.** *Objective:* first measured productivity gap versus Claude Code + Opus. *Reuse:* existing held-out multi-file tasks and hidden checks. *Deps:* the user runs or authorises the C arm (quota). *Acceptance:* a report per the [evaluation strategy](evaluation-strategy.md) reporting rule. *Smallest test:* 1 task × 1 repeat per arm.

**WP-07 Broker proxy v0.** *Objective:* a single inference authority Hermes and workers point at. *Reuse:* session daemon and lease. *Integration:* a loopback OpenAI-compatible proxy that queues, tags task/step IDs, enforces concurrency 1 and refuses when not ready. *Risks:* streaming and tool-call passthrough fidelity; added latency. *Acceptance:* existing live canaries pass through the proxy with < 50 ms overhead; two concurrent clients serialize correctly. *Smallest test:* proxy against the stub OpenAI server from `Test-HermesLabRuntime.py`.

**WP-08 Worktree-isolated delegation.** *Objective:* CAID-style isolated subtasks using what Hermes already has. *Reuse:* `delegation.worktree_isolation`. *Acceptance:* a two-subtask fixture yields two branches merged by the coordinator with the hidden tests passing. *Smallest test:* Gemma or stub, two trivial subtasks, inspect `.worktrees/` and archive refs.

**WP-09 Sandbox hardening study.** *Objective:* filesystem and network denial for acceptance and evaluator commands without VMs. *Options:* restricted token / low integrity; a dedicated low-privilege user; firewall rule; AppContainer. *Acceptance:* a red-team fixture (write outside the workspace, read `%USERPROFILE%`, open a socket, spawn 200 processes) is blocked or contained, and the existing 54 tests still pass. *Smallest test:* the fixture against today's job object, to record the current gap (level A).

**WP-10 Python/CLI blueprint.** uv + pytest + Ruff template, validated on this machine. *Acceptance:* clean scratch build and tests pass offline from a cached wheel set.

**WP-11 Optuna proposer.** Use Optuna for M1 flag sweeps (workers, RAM budget) under the lease and supervisor. *Acceptance:* the same or better best configuration as the manual P0-01/02 trials in fewer runs.

**WP-12 Editing-worker comparison.** Only if WP-06 or held-out failures show *edit application* or context overload as a top failure cause. Compare Hermes alone, Aider `--architect` (Qwen architect, Gemma editor) and mini-swe-agent on identical tasks, in the sandbox.

**WP-13 gpt-oss-20b check.** Read-only: confirm engine loader support and Harmony tool calls through the Hermes custom provider; decide whether it is worth a download versus WP-04 results.

**WP-14 OpenEvolve trial.** After WP-05 shows diminishing returns on a target. Workers 1, the evaluator in the sandbox, OpenAI-compatible `api_base` pointing at the broker.

**WP-15 Research-lab claim ledger.** Source store + claim ledger + report checks on top of Hermes research skills; the first target is family C.

### WP-04 progress log
- 2026-12-05 17:11–19:11: InferSSD-pinned `unsloth/Qwen3.6-35B-A3B-GGUF` @ `a483e9e6…` UD-Q4_K_XL downloaded with the user's authorisation. 22,360,456,160 B, SHA-256 verified (`models/qwen36-35b-a3b/…download.json`, script `scripts/Get-LabModelFile.py`, lease-aware).
- 2026-12-05 19:17 load canary (`scripts/Invoke-Qwen36Canary.py`, receipt `experiments/qwen36-canary-20261205-191730/canary.json`), InferSSD, 64K context, host cache 3,943 MiB, lease held, supervised. **3/4 probes passed.** Ready in 13.7 s. P2 exact answer 391 ✓. P3 OpenAI tool call ✗: with thinking off the model answered "6912" directly and made no call. This was a model choice; no parse error was involved, and it is untested with `tool_choice: required`. P4 Hermes one-shot ✓: 2 terminal tool calls, result.txt = 1985, independently checked, 77.9 s. Supervisor: 54 samples, 0 warnings, min 7.97 GiB available, max GPU 61.6 °C, 0.41 GiB writes, **76.6 GiB system reads** in ~2 min (heavy expert streaming with a 3.9 GiB host cache). Cold P2 timings (27-token prompt 3.6 t/s, 4-token decode 6.1 t/s) are too small to compare. Clean stop: 7 owned processes terminated, none refused, port free, lease released. Single run. Next: repeat P3 with `tool_choice` and with thinking on; then the held-out multi-file suite against Flash-Next; measure read volume against host budget.
- 2026-12-05 20:43–21:10 trial (`experiments/qwen36-trial-20261205-204304/`). Started after waiting 81 min for the implementation agent's Flash-Next session to release the lease. InferSSD, 64K, **host cache 1,582 MiB** (9.55 GiB available at start).
  - Tool calls: **both variants passed.** `tool_choice: required`, thinking off: exact `add(1234, 5678)`, answer 6912, 24.1 s. Auto, thinking on: exact call, answer 6912, 48.5 s. Together with the canary's Hermes probe, tool calling works. The canary's P3 failure was the model choosing to skip the tool.
  - Multi-file: **parcel-ledger did not complete. The first Hermes request never returned** within the 1,500 s task limit (Hermes logged an `APIConnectionError` and retried). The run stopped before shift-roster and sensor-refactor.
  - Disk: sustained 0.82–1.05 GB/s reads; **1,464 GiB system reads** in 27 min (≈74× the ≈19.7 GB of experts). Writes 1.35 GiB. Supervisor: 750 samples, 0 warnings, min 5.36 GiB, max GPU 64 °C. Engine stop clean (7 owned processes, port free, lease released).
  - **Diagnosis (probable, not isolated):** a tiny host expert cache makes prompt processing stream nearly every routed expert from SSD. InferSSD runs one prefill pass per prompt with `-ub` = context. Client timeouts and retries probably restarted that prefill repeatedly.
  - **Not a quality result:** the model produced no code, so this says nothing about Qwen3.6 coding versus Flash-Next.
  - **Harness defect found and fixed:** `subprocess.run(timeout=)` killed only the harness and left 2 Hermes processes running. They were identified by command line (port 18082, the trial workspace) and terminated manually at 21:1x. `run_tree` now terminates the owned process tree on timeout (tested: grandchild gone).
  - **Next, smallest discriminating test:** one direct request with a fixed ~5K-token prompt (no Hermes, client timeout ≥ 1 h), measuring prefill seconds and GiB read at host budgets of ~1.5 GiB and the largest admissible (needs ≥ 15 GiB free, i.e. a quieter machine). If prefill at the largest admissible budget is still above ~60 s, Qwen3.6 on this host needs Strata's q36 path (MTP file, experts in RAM, ≥ 20 GiB free) or should be dropped for agent work.
