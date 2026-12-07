# Release readiness: v0.1 supervised autonomous release

## Operational alpha release gate

The 5 December assessment below records the earlier supervised-use baseline. Release A still
requires the [Phase 0 exit gate](research/architecture-optimisation/implementation/phase-0-work-package.md)
and the [operational alpha review](https://github.com/reverez/Athena/issues/12).

- Verify the reviewed cleanup and lease stack in portable CI, then integrate with owner approval
  ([integration, rollback and attended live sequence](release-a-integration.md)).
- Preserve the earlier attended lifecycle and CPU scheduler evidence on [issue #4](https://github.com/reverez/Athena/issues/4).
  The remaining live check is [automatic attached-idle shutdown](release-a-integration.md#current-release-a-gate-attached-idle)
  on an owner-authorized canonical commit containing #117. Record clean shutdown and lease release, then return
  the exact-commit evidence for independent operational assessment.
- Run the separate supervised Qwen safety canary. Verify that the engine, owned processes and port
  are gone and capture the released-lease receipt. Track evidence in [issue #10](https://github.com/reverez/Athena/issues/10).
- Record the native Windows execution boundary before authorizing an operational alpha.
  Portable job containment bounds resources and process lifetime. The remaining isolation work is
  tracked in [issue #11](https://github.com/reverez/Athena/issues/11); the proposed boundary and its Release A
  conditions are in [execution boundary](execution-boundary.md).

## 5 December baseline

Assessed 2026-12-05 17:00 against the acceptance gates of the accelerated deployment directive. Evidence
is in `state/sessions/`, `state/tasks/`, `experiments/` and the journal. Verdict: **v0.1 ready for
supervised use**, with the limits below.

| Gate | Status | Evidence |
|---|---|---|
| Native local inference launches reliably | met | `hermeslab start` for Qwen (ready in ~28 s, auto admission 4 GiB) and Gemma (~12 s); 17 supervised Qwen launches today without a stall |
| Hardware supervision enforced | met | every session under the daemon's supervisor; receipts: Qwen 734 samples / 0 warnings / min 6.26 GiB / max GPU 75 °C / 0.67 GiB writes; lease prevents overlap with benchmarks |
| Hermes accepts user objectives | met | `task submit --objective`; `agent` opens Hermes's own interactive agent on the local model |
| Goals decompose into executable tasks | met | 9 workflow templates; model decomposition (`plan`, `project`) with JSON validation, retry and fallback; tested offline; plan gate in supervised mode |
| Models and deterministic tools perform tasks | met | live: multi-file agent task (Qwen + Hermes), doc generation (Qwen), deterministic inspect/verify/deliver |
| Task state persists | met | `state/tasks/<id>/task.json` (atomic) + `events.jsonl`; resume after interruption tested |
| Results independently verified where possible | met, with a caveat | acceptance commands run in a bounded job object; **caveat**: they verify only what they cover; the live parcel-ledger task passed its visible tests but an independent hidden check found 11/13 |
| Failed tasks handled transparently | met | bounded correction with failure feedback, specialist-to-Qwen escalation, `needs-review` with evidence (tested offline); runtime never reports beyond what it checked |
| User can cancel | met | live: cancel during an agent step stopped it in ~1 s, no orphaned agent processes, session kept |
| Owned resources cleaned up safely | met | ownership records (pid + create time + name) everywhere; live daemon-kill recovery terminated exactly 7 verified processes, cleared the stale lease |
| Operable without experimental scripts | met | single entry point `hermeslab.ps1` / `hermeslab.cmd`; [user guide](user-guide.md) |

## Tests
- Offline: `hermeslab selftest` runs 8 suites. `Test-HermesLabRuntime.py` has 54 cases (lease, ownership, sandbox limits, workflows, routing, stub-model end-to-end runs: gates, correction, escalation, cancellation, recovery, truncation continuation, delivery, apply). Supervisor 33, ownership 6, multi-file task validator 3/3.
- Live: Gemma start/ask/stop; Qwen start/ask; multi-file task; doc task (twice); live cancel; daemon-crash recovery.

## Known limits (honest)
- Coding quality: held-out multi-file tasks 3/4 benchmark runs passed hidden checks, and the CLI parcel-ledger run missed the same two spec rules (11/13) while passing visible tests. Treat results as drafts to review.
- Speed: Qwen decode 2–7 t/s (SSD-bound). Agent tasks take ~4–7 min; a 1,250-token document took 11 min on Qwen because the router keeps an already-loaded Qwen. Gemma would be much faster for bounded writing.
- Verification runs bounded but not filesystem-isolated; work is always on a copy, and `apply` is explicit.
- Gemma has no verified tool calling, so agent steps always need Qwen (12+ GiB free RAM).
- SSD and CPU temperature remain unavailable.
- Single developer; Codex parallel ownership is defined in [runtime interfaces](runtime-interfaces.md) but unused.

## Next (continuous optimisation through use)
1. Requirement self-check: implemented 2026-12-05 as opt-in `--self-check` (restore-and-warn when it cannot reach a consistent state). Two held-out runs: no real bug caught (first step already correct both times), one false alarm from a wrong model-written check, 3-7x the implementation time. Needs runs where the first step misses a rule before it can be judged; cheaper variants (checks without a fix loop, Gemma-written checks) are open.
2. Routing cost model: prefer the specialist for bounded writing even when Qwen is loaded if the expected decode time is much lower; measure.
3. Decode speed: STRATA_RAM_ADAPT / ADAPT2 and draft window experiments; LFM3-1.7B and Qwen3.6-35B-A3B compatibility research (downloads need authorisation).
4. More held-out tasks and repeats; endurance runs of multi-task sessions.
