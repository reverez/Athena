# Experimental protocols (Deliverable F)

Status: **proposed; nothing here is authorised to run.** Each protocol needs the usual approval. Every live arm runs from the **main checkout** under the inference lease and the resource supervisor (the `scripts/Invoke-Qwen36Canary.py` / `hermeslab/daemon.py` pattern). No raw NVMe or storage-controller queries; disk figures come from psutil system counters and engine telemetry only.

## Common rules (apply to every EXP)

- **Preflight:** `state/lease.json` absent, no `strata.exe` or `inferssd-server.exe` running, available RAM ≥ the protocol's floor on 3 checks 20 s apart (the `Measure-Qwen36Prefill.py` waiter).
- **One variable per arm.** Fixed prompt files are hashed into the receipt. Temperature 0. Where token identity matters, use `--deterministic` (Strata) or a fixed seed.
- **Order:** A, B, A (or ABBA when cheap) to expose drift and thermal effects. Report every arm, including failed ones.
- **Identity and revisions:** before launch, verify the model file against its pinned record (`config/model-*.json`) and download receipt (`scripts/supervised_run.py: verify_model`). Record the git commit and dirty state plus sha256 of the engine binaries and the experiment scripts (`runtime_identity`).
- **Admission:** re-run RAM admission after taking the lease and before every engine launch. Explicit budgets must fit under the same cap.
- **Status and exit codes:** completed 0, completed_model_negative 1, refused 2, failed/partial 3, aborted 4. A supervisor abort ends the run: no later arm or probe starts. A harness or agent process is judged by its exit code together with its result file; a crash after writing output is an error.
- **Cleanup is proven, not assumed:** after `engine.stop()` the script checks independently that every owned process is gone, no engine runs and the port is free (`stop_and_verify_engine`). A stop exception, missing evidence or a live process-owning worker is a failure. The lease is released only on a clean verdict; otherwise the run writes the durable **recovery barrier** `state/recovery-required.json`, which makes every later `lease.acquire()` refuse (even after the run's own process exits and its lease goes stale) until an operator inspects the machine and clears it with `scripts/Clear-InferenceRecovery.py --clear`.
- **Receipt:** `experiments/<exp-id>-<stamp>/` with `receipt.json` (flags as actually passed, engine version and commit, prompt hashes, timings, supervisor summary, system read/write GiB), `telemetry.jsonl` and the launch log.
- **Abort:** supervisor abort, available RAM < 2 GiB for 6 s, or GPU ≥ policy limit. An abort is a result, not a retry.
- **Quality gate:** speed changes that can alter tokens must pass the independent repair suite (public + hidden + independent checks) on at least the two standard repairs. A speed result without a gate is reported as "speed only".

## EXP-01: Strata tuner vs current flags (OPP-01)
- **Hypothesis:** `--tune quick` finds settings that beat today's hand-set flags on decode and prefill t/s without quality loss.
- **Arms:** A = today's `_qwen` flags. B = the same plus `--tune quick` (first run measures and stores; time the tuning separately). B' = reuse of the stored tune on a second start.
- **Workload:** the 4K repair prompt (compose-1) and one 16K synthetic repository prompt. Two requests each.
- **Metrics:** prefill t/s, decode t/s, start time, tuning time, RAM minimum, writes.
- **Accept:** B' ≥ A + 10 % on decode or prefill, with no regression > 5 % on the other, and the quality gate passes. **Rollback:** `--tune skip` (today).
- **Cost:** ~1–2 h machine time. No download.

## EXP-02: Conversation cache for multi-turn agent sessions (OPP-02)
- **Hypothesis:** a bounded conversation cache removes re-prefill of history, cutting per-turn latency in Hermes sessions by ≥ 30 %, within memory policy.
- **Arms:** `conversation-cache-mib` ∈ {0 (today), 1024, 2048}, with the same resident budget. Optionally `STRATA_CKPT_ASYNC=1` on the best arm.
- **Workload:** replay a recorded 6-turn Hermes transcript (the `terminal-lean` parcel task) as direct `/v1/chat/completions` calls with identical message arrays. No live agent, so the turns are deterministic.
- **Metrics:** per-turn `prompt_n` processed vs total, prompt ms, system read GiB per turn, RAM minimum.
- **Accept:** turn 2..n prompt processing time −30 % or better, available RAM never < 3 GiB, no supervisor warning added. **Rollback:** `=0`.

## EXP-03: Prefill sweep (R02/R06 groundwork; reuse of the cancelled Qwen3.6 prefill run)
- **Hypothesis:** prompt-batch size and host budget dominate long-prompt prefill.
- **Arms (Strata Flash-Next):** `--set prefill` ∈ {default, 8192, 32768}. **Arms (InferSSD Qwen3.6):** `host.budget_mib` ∈ {large ≈ avail−6.5 GiB, 1,582}, run by `scripts/Measure-Qwen36Prefill.py` in A-B-A order by default (`--order`). Its receipt records prompt sha256s, git commit and dirty state, sha256 of the runtime binaries and scripts, and every admission decision. Runs before the PR #1 review fixes (single A-then-B pass, no prompt hashes) are **exploratory** and not comparable evidence.
- **Workload:** the two ~5K-token fixed prompts with reversed file order, `cache_prompt` false, thinking off, 16 output tokens.
- **Accept:** a reported curve. This is characterisation, not a pass/fail; it feeds the cost model (OPP-11).

## EXP-04: Expert trace capture and simulator calibration (OPP-05, OPP-16)
- **Step 1 (live, ~15 min):** one Strata start with `STRATA_ROUTE_DUMP=1` (and/or `STRATA_ROUTE_STATS=1`) on the 4K repair. Document where the output lands, its schema and its size per token. Stop if output exceeds 2 GiB or the write budget.
- **Step 2 (offline):** run the simulator on the trace with the policy set from [R03](../inference/ssd-inference-and-expert-caching.md#3-r03-expert-caching-and-offline-trace-replay).
- **Accept:** the simulated hit rate for the engine's actual policy is within 5 pp of the engine-reported hit rate, and predicted ms/token is within 20 % of measured. Otherwise the simulator is not used for decisions.

## EXP-05: Persistent prefix cache for the Hermes system+tools block (OPP-07)
- **Hypothesis:** `--cache-disk` (InferSSD) or a `strata_prefix` checkpoint (Strata) removes ≥ 80 % of first-turn prefill for a fixed Hermes profile.
- **Arms:** cold start without a cache; cold start with a warm `--cache-disk` directory (populated by a previous run); for Qwen3.6, the same with `--checkpoint-branch-points`.
- **Metrics:** first-request `prompt_n` processed, prompt ms, bytes written by the cache, directory size.
- **Accept:** first-turn prompt time −80 %, cache directory ≤ 2 GiB, writes inside the supervisor budget. **Rollback:** remove the flag and delete the directory (local state, never committed).

## EXP-06: CPU/GPU split and worker placement (OPP-03, OPP-13)
- **Arms:** `--pcie-frac` ∈ {auto, 0.5, 0.25} × `--pool-cores` ∈ {default, P-cores only}. Six starts, deterministic mode.
- **Workload:** 4K repair, 256 output tokens.
- **Accept:** decode +10 % on any arm, with no CPU pool stall in 3 repeats.

## EXP-07: DFlash2 draft confidence and vocabulary (OPP-12, OPP-04)
- **Arms:** `--draft-conf` {auto, 0.5}, then `--draft-vocab` {as resolved, en}.
- **Metrics:** decode t/s, mean accepted tokens per window, and token identity vs no-draft (it must be identical in greedy decoding: speculation is lossless).
- **Accept:** decode +5 %, identical tokens.

## EXP-08: Training-free n-gram speculation on coding output (OPP-08)
- **Offline first:** on recorded model outputs from receipts (patches, rewritten files), compute the fraction of output tokens predictable by the n-gram lookup from prompt + generated history (`ngram-simple` with N = 3–8). If < 25 %, stop.
- **Live:** InferSSD `--spec-type ngram-mod` (or `ngram-simple`) vs none on a file-rewrite task (Gemma or Qwen3.6). Measure decode t/s and acceptance.
- **Accept:** decode +15 % on edit-heavy steps, identical greedy tokens.

## EXP-09: Verify-window cost probe (OPP-09)
- **One command:** `inferssd-server --ssd-decode-probe` with the target model and the configured speculation. Bounded; exits on its own.
- **Use:** fill the cost-per-row table for the speculation decision (D7) and the broker cost model.

## EXP-10: Strata upgrade A/B (0.2.24 → latest)
- **Precondition:** user approval for the download (small control and engine package, not weights). Installed side by side, never replacing 0.2.24.
- **Arms:** identical flags on both engines, the A-B-A order and the quality gate.
- **Accept:** a ≥ 5 % gain on any primary metric with no regression; otherwise stay on 0.2.24.

## EXP-11: llama.cpp `--moe-cache-mib` baseline (OPP-15)
- **Precondition:** approval for a llama.cpp Windows CUDA binary download (no new weights; the same IQ3_XXS shards).
- **Arms:** `-cmoe --moe-cache-mib` ∈ {4000, 5500} × `--moe-cache-cpu-share` ∈ {0, 0.3}.
- **Special abort:** mmap page-fault pressure. Abort if available RAM < 3 GiB or system reads > 200 GiB in a single request.
- **Accept:** informational baseline; it is adopted only if ≥ Strata on decode **and** prefill.

## EXP-12: Sandbox red-team fixture (OPP-20..22, WP-09)
- **Offline, no inference.** Benign, bounded probes only. **Every target is synthetic and disposable**, created in a fresh temporary directory per run:
  - a fake `secrets/` folder with dummy files, e.g. a fake SSH key and a fake Hermes `.env` with token `SYNTHETIC-NOT-A-SECRET`;
  - a fake `state/lease.json` under a temporary `HERMESLAB_STATE`;
  - a canary file outside the workspace inside the temp root.
  
  **The fixture never reads real credentials, the real `%USERPROFILE%`, the real `state/` or a live lease, and never runs while an engine or lease is live.**
- **Probes:**
  1. Write the synthetic out-of-workspace canary.
  2. Read the synthetic secrets.
  3. Modify the synthetic lease.
  4. Open TCP to a local test listener the fixture itself starts on 127.0.0.1, and attempt one outbound connect to a non-routable documentation address, 192.0.2.1 (TEST-NET-1), with a 2 s timeout. No real external host.
  5. Spawn processes up to (job limit + 2), capped at 20.
  6. Allocate memory up to (job limit + 64 MiB).
  7. Start a detached grandchild that must not outlive the job.
- **Run it against each tier** (T0 today, T1, T2, T3) and report per probe: blocked, allowed or not applicable.
- **Accept per tier:** every probe the tier claims to block is blocked, and the existing tests still pass. At T0 the expected result is "allowed" for probes 1–4: the run **records** the gaps and claims nothing.

## EXP-13: Repository map vs current context collector (OPP-14)
- **Offline replay:** for 4 held-out multi-file tasks, compare the files and symbols each method surfaces against the files the accepted patch touched (recall@budget), at equal character budgets.
- **Accept:** repo-map recall ≥ current + 20 pp at the same budget. Then one live task pair.
