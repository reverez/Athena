# Runtime interfaces (v1, 2026-12-05)

Shared contracts for the operational runtime (`hermeslab/`). Any developer (Claude, Codex or a person)
changing one side of a contract updates this file first. File ownership for parallel work is listed at
the end.

## State directory
All runtime state lives under `state/` (git-ignored, inside Hermes-Lab):

| Path | Writer | Purpose |
|---|---|---|
| `state/lease.json` | lease holder only | exclusive inference lease |
| `state/session.json` | session daemon only | live session status |
| `state/session.stop` | anyone | request the daemon to stop |
| `state/session.activity` | clients (touch) | last-use time for the idle timeout |
| `state/sessions/<stamp>/` | session daemon | telemetry.jsonl, receipt.json, engine logs |
| `state/tasks/<id>/task.json` | task runner (atomic replace) | durable task state |
| `state/tasks/<id>/events.jsonl` | task runner (append) | progress log |
| `state/tasks/<id>/cancel` | anyone | cancellation request |
| `state/tasks/<id>/workspace/` | task steps | disposable copy of the source |
| `state/tasks/<id>/deliverables/` | task steps | reports, plans, `changes.patch` |

## Lease (`state/lease.json`)
Created with an exclusive create (O_EXCL). Holds `{purpose, owner: {pid, create_time, name}, acquired}`.
A lease is stale only when its owner record no longer matches a live process (pid, create time and name).
Every inference user takes it: the session daemon (`session:<model>`) and the benchmark launcher
(`bench:<label>`). Nobody deletes a live lease.
The session daemon releases its lease only after `stop_and_verify_engine` proves the engine, its owned processes
and the port are gone and the session receipt is written; otherwise it keeps the lease and writes the recovery
barrier `state/recovery-required.json` first (issue #5). `acquire()` refuses while the barrier exists.

## Session (`state/session.json`)
`{schema, status: starting|ready|stopping|stopped|failed, model, model_id, engine, port, context,
ram_budget_gib, admission, daemon: owner-record, engine_processes: [owner-record], started, ready_at,
idle_timeout_s, max_lifetime_s, reason, receipt_dir}`, plus after shutdown `{stopped_at, cleanup_ok,
lease_released, recovery_required, cleanup_problems, recovery_barrier_error, receipt_error}` (additive; status
values unchanged). `lease_released: null` means the daemon published its final session state before
attempting release. Read the per-session receipt for the settlement result and the lease API for
current ownership and recovery status. A failed cleanup or settlement exits with code 3. Clients talk to `http://127.0.0.1:<port>/v1`
(OpenAI-compatible) only when `status == ready`, and touch `session.activity` on use.

## Task (`state/tasks/<id>/task.json`)
`{schema, id, created, updated, objective, workflow, mode: plan|supervised|autonomous, source,
workspace, acceptance: [{kind: command, command: [...], description}], criteria: [text],
permissions: {workspace_only, apply_to_source: false, network: false, max_agent_turns, max_attempts},
status: queued|running|awaiting-approval|needs-review|done|failed|cancelled|interrupted,
runner: owner-record|null, steps: [Step], result, error}`

Step: `{id, title, kind: inspect|agent|generate|decompose|verify|review|deliver, depends_on: [ids],
instructions, model: null|qwen-flash-next|gemma-e4b|deterministic, route_reason, status:
pending|running|done|failed|skipped, attempts, max_attempts, started, finished, result}`

Event line: `{utc, task, step, event, detail}`.

## Ownership
Processes are terminated only through owner records `{pid, create_time, name}` that still match
(`hermeslab/ownership.py`). Windows reuses PIDs quickly (see the 2026-12-05 journal).

## Parallel file ownership
| Area | Files | Owner |
|---|---|---|
| Hermes integration, routing, workflows, planner | `hermeslab/hermes.py`, `router.py`, `workflows.py`, `planner.py`, `runner.py` | Claude |
| Runtime, lifecycle, persistence, safety, regression tests | `hermeslab/daemon.py`, `engine.py`, `lease.py`, `ownership.py`, `tasks.py`, `sandbox.py`, `scripts/Test-*.py` | Codex (Claude until Codex joins) |
| CLI | `hermeslab/__main__.py` | shared; coordinate per change |
