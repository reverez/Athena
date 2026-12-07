# Runtime interfaces (v1, 2026-12-05)

Shared contracts for the operational runtime (`hermeslab/`). Any developer (Claude, Codex or a person)
changing one side of a contract updates this file first. File ownership for parallel work is listed at
the end.

## State directory
Session and task state live under `state/` (git-ignored, inside Hermes-Lab).

| Path | Writer | Purpose |
|---|---|---|
| `state/session.json` | session daemon only | live session status |
| `state/session.stop-<session-key>` | session client | stop request for one daemon identity and receipt directory, checked during startup and serving |
| `state/session.activity` | clients (touch) | last-use time for the idle timeout |
| `state/sessions/<stamp>/` | session daemon | telemetry.jsonl, receipt.json, engine logs |
| `state/tasks/<id>/task.json` | task runner (atomic replace) | durable task state |
| `state/tasks/<id>/events.jsonl` | task runner (append) | progress log |
| `state/tasks/<id>/cancel` | anyone | cancellation request |
| `state/tasks/<id>/workspace/` | task steps | disposable copy of the source |
| `state/tasks/<id>/deliverables/` | task steps | reports, plans, `changes.patch` |

## Inference lease

The authority lives at `%ProgramData%\Athena\inference\lease.json`. It records the launch
purpose, owner identity (PID, creation time and image name), acquisition time, known ports and the
originating checkout. Daemon records include the absolute path of that checkout's session state.
The lease API also checks legacy records in the checkout and registered Git worktrees. Use the
upgraded canonical checkout for inference during migration. A Windows account without access to
the authority cannot launch inference. `ATHENA_LEASE_DIR` and `HERMESLAB_STATE` redirect
offline tests to temporary state.

`lease.inspect()` reports the authority path, verified holder, stale or unknown owner,
recovery barrier, corruption and checked locations. It is advisory. A Windows file lock serializes
`acquire`, `transfer`, `release` and recovery writes and clears. A stale or unreadable owner
blocks acquisition.

The daemon releases ownership after the shared cleanup contract verifies processes, engines and
ports, writes the session receipt and finishes shared session state. If cleanup or settlement
fails, the lease is retained and recovery is recorded in `recovery-required.json`, with a
separate `recovery-fallback` directory if the primary marker cannot be written. If both writes
fail, the durable lease still blocks acquisition after its owner exits.

Run `python -B scripts/Clear-InferenceRecovery.py` from the canonical checkout to inspect recovery.
After inspecting the listed records and processes, run the same command with
`--clear --inspected <token>`. The lease API verifies the token under its lock.
Clearing requires no active holder, recorded survivor, running inference engine or occupied
recorded port. A stale daemon requires an originating session record that matches its lease
owner and port. Recovery checks that record's tracked descendants, even when the clear command
runs from another checkout. If both barrier writes failed, this same origin check still applies.
A checkout-relative legacy daemon lease uses its adjacent session record. A machine-wide legacy
daemon lease without origin information, missing or mismatched evidence, and an engine-only
launcher whose owner left no linked recovery marker all require operator investigation. The
guarded clear retains such records. Successful barrier clears archive the record beside its
original location.

## Session (`state/session.json`)
`{schema, status: starting|ready|stopping|stopped|failed, model, model_id, engine, port, context,
ram_budget_gib, admission, daemon: owner-record, engine_processes: [owner-record], started, ready_at,
idle_timeout_s, max_lifetime_s, reason, receipt_dir}`, plus after shutdown `{stopped_at, cleanup_ok,
lease_released, recovery_required, cleanup_problems, recovery_barrier_error, receipt_error}` (additive; status
values unchanged). `lease_released: null` means the daemon published its final session state before
attempting release. Read the per-session receipt for the settlement result and the lease API for
current ownership and recovery status. A failed cleanup or settlement exits with code 3. Clients talk to `http://127.0.0.1:<port>/v1`
(OpenAI-compatible) only when `status == ready`, and touch `session.activity` on use.

## Inference broker preview

`hermeslab.broker.Broker` forwards to one fixed IPv4 loopback upstream. Its loopback listener
exposes `GET /v1/models`, `POST /v1/chat/completions`, and `GET /health` or `GET /running`.
Health reports admission readiness, queued requests, in-flight activity and monotonic
heartbeat timestamps. Requests receive a broker-generated `X-Request-Id`. Payloads pass
through as request bodies or streaming events, with no payload logging.

One slot serves the upstream. A bounded FIFO queue rejects overflow and expiration with HTTP
503. A queued client disconnect removes its request. During a forwarded request, the broker
holds the slot while it consumes the upstream response, including after a downstream disconnect.
An upstream transport failure or successful SSE response ending without a complete OpenAI
`data: [DONE]` event blocks further admission in that broker instance. The engine
owner verifies cleanup before replacement. Redirects and proxy discovery are disabled for
Athena's fixed loopback requests.

Session clients accept an optional `broker_port` from the owning session. Sessions without this
field use the engine `port`. The current daemon publishes the engine port. Portable coverage
uses a loopback stub, including streaming tools, bounded admission, disconnects, and generated
Hermes routing. Daemon activation, experimental launcher migration and real-model overhead
remain on [issue #17](https://github.com/reverez/Athena/issues/17).

## Task (`state/tasks/<id>/task.json`)
`{schema, id, created, updated, objective, workflow, mode: plan|supervised|autonomous, source,
workspace, acceptance: [{kind: command, command: [...], description}], criteria: [text],
permissions: {workspace_only, apply_to_source: false, network: false, max_agent_turns, max_attempts},
status: queued|running|awaiting-approval|needs-review|done|failed|cancelled|interrupted,
runner: owner-record|null, steps: [Step], result, error}`

Step: `{id, title, kind: inspect|agent|generate|decompose|verify|review|deliver, depends_on: [ids],
instructions, model: null|qwen-flash-next|gemma-e4b|deterministic, route_reason, status:
pending|running|done|failed|skipped, attempts, max_attempts, started, finished, result}`

Optional reviewed verification: task field `independent_check: {sha256}` pins
the held-out copy `%LOCALAPPDATA%\Athena\held-out\<id>\checks.py` (outside the task tree, so an agent in the
workspace cannot reach it by a relative path; tasks created earlier keep `state/tasks/<id>/verifier/checks.py`). The corresponding independent-verify step records
`candidate_sha256` and `all_passed` in its result. The digest covers candidate file paths and bytes
excluding workspace metadata and bytecode. Delivery and apply require a matching candidate and verifier
digest; failures stop for operator review rather than entering the correction loop.
The disposable verification copy and digest checks are not a same-user security boundary.

Event line: `{utc, task, step, event, detail}`.

## Ownership
Processes are terminated only through owner records `{pid, create_time, name}` that still match
(`hermeslab/ownership.py`). Windows reuses PIDs quickly (see the 2026-12-05 journal).

### Owned application smoke tests (#136)
An agent that wants to check that a program starts runs `python -I hermeslab/smoke.py [--expect running|exit0]
-- COMMAND...` (the task prompt gives the absolute paths). Standard library only.
- The command starts suspended, joins a new job object (no breakaway, kill-on-close, per-process memory and
  process-count limits) by its original process handle, and then runs. The helper allows up to 120 seconds
  of observation, 15 seconds of graceful wait, 2,048 MiB per process and 32 job members.
- Closing: `WM_CLOSE` to the visible top-level windows of job members (each window's process is checked with
  `IsProcessInJob`), a grace period, then `TerminateJobObject`. Every recorded member is then checked by PID,
  creation time and image path.
- Receipt `athena.owned-smoke/1` (JSON on stdout, optionally `--receipt FILE`): `root` and `processes.members`
  identities, `app` {verdict, reason, root_returncode, output_tail}, `cleanup` {status confirmed |
  not-confirmed | unknown, method none-needed | graceful | forced, windows_asked, remaining, error}.
- Exit status: 0 program passed and cleanup confirmed; 1 program failed and cleanup confirmed; 2 usage;
  3 cleanup not confirmed, whatever the program did. A nonzero launcher exit is a failure even with a surviving
  descendant. The smoke receipt records process behavior. Functional acceptance still requires independent tests.
- Not covered: programs a member gets another service to start (COM, WMI, task scheduler, an already running
  instance). They are outside the job and are left alone, so they can outlive the test.

Every managed Hermes profile (`hermes.profile_env`, task steps and interactive) writes
`approvals.deny = PROCESS_TERMINATION_DENY`: `taskkill`, `tskill`, `pskill`, `killall`, `pkill`, `kill`,
`Stop-Process`/`spps`, `wmic … process`, `Win32_Process`, `TerminateProcess`, `Get-Process … Kill` and encoded
PowerShell. Hermes matches them case-insensitively against the whole command and each command word's projection
after quote and escape removal, before any approval mode or the smart guardian. `config_drift` reports missing
rules. The test suite checks direct command forms against the installed Hermes matcher when it is available.
Shell expansion and commands run indirectly through scripts or interpreters can still act with the user's token.
The enforcing boundary remains work on #11.

## Parallel file ownership
| Area | Files | Owner |
|---|---|---|
| Hermes integration, routing, workflows, planner | `hermeslab/hermes.py`, `router.py`, `workflows.py`, `planner.py`, `runner.py` | Claude |
| Runtime, lifecycle, persistence, safety, regression tests | `hermeslab/daemon.py`, `engine.py`, `lease.py`, `ownership.py`, `tasks.py`, `sandbox.py`, `scripts/Test-*.py` | Codex (Claude until Codex joins) |
| CLI | `hermeslab/__main__.py` | shared; coordinate per change |
