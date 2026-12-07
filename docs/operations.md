# Native Windows operations

## Environment and artifact inventory
Canonical root: C:\Users\arnav\Documents\dev\Projects\Hermes-Lab. AC-Laptop: ASUS ROG Zephyrus G16 GU605CP, Core Ultra 9 285H, RTX 5070 Laptop 8151 MiB, 31.43 GiB usable RAM, Micron NVMe SSD. Recorded driver 621.01. See [hardware](../config/hardware.json); recheck live state.

Native Hermes: C:\Users\arnav\AppData\Local\hermes\bin\hermes.exe; source in AppData\Local\hermes\hermes-agent. Isolated lab homes in config/hermes-home and experiment directories. Native Git Bash smoke test passed. Do not alter normal profile.

| Artifact | Location / provenance |
|---|---|
| Qwen IQ3_XXS two shards | models/qwen-flash-next/IQ3_XXS; revision ed59f92082b1e93c0e96d60a8b11aab089b52f09; [hash receipt](../config/qwen-verification.json) |
| Gemma Q4_0 | models/gemma-control; [metadata](../config/model-gemma-4-E4B-it-qat-q4_0-gguf.json) |
| Qwen expert pack | models/packs/iq3_xxs/experts.bin, 42,912,972,800 bytes, auto-derived during first launch; reuse |
| Drafter | models/dflash2; existing prepared selector pack |
| InferSSD | runtimes/inferssd-261203.454; archive hash in manifest |
| Strata | runtimes/strata-0.2.24; engine/0.1.72-windows-x86_64-cuda-cuda13; signed component verified |
| Isolated engine state | config/strata-state and config/runtime-state |

No duplicate downloads. Rehash changed files or on deliberate integrity audit; use verified receipt for unchanged artifacts.

## Operational entry point (v0.1, 2026-12-05)
Day-to-day use goes through `.\hermeslab.ps1` (or `hermeslab.cmd`): `status`, `start [--model qwen|gemma]`,
`ask`, `chat`, `agent`, `task submit|list|show|run|approve|cancel|recover|apply`, `stop`, `selftest`.
See the [user guide](user-guide.md) and [runtime interfaces](runtime-interfaces.md). Sessions are owned by
a supervised daemon (`hermeslab/daemon.py`) holding the shared inference lease (`state/lease.json`); the
benchmark launcher takes the same lease, so a benchmark refuses to start while a session is live and vice
versa. Stop the session (`hermeslab stop`) before running benchmark arms. Runtime state is in `state/`.

## Preflight
Read manifest, status and journal tail. Inspect existing processes, port ownership, RAM/VRAM/disk and active collaborators. Avoid overlapping inference. Do not shut down the Claude process or other unrelated applications. WSL can restart; coordinate closure if necessary, never use it for inference.

~~~powershell
Set-Location -LiteralPath 'C:\Users\arnav\Documents\dev\Projects\Hermes-Lab'
$p = (Resolve-Path runtimes\strata-0.2.24\control\python\python.exe).Path
Get-CimInstance Win32_OperatingSystem | Select FreePhysicalMemory,TotalVisibleMemorySize
nvidia-smi --query-gpu=memory.free,memory.used,temperature.gpu --format=csv
Get-NetTCPConnection -State Listen -LocalPort 18080 -ErrorAction SilentlyContinue
Get-Process -Name strata,inferssd-server,vmmemWSL -ErrorAction SilentlyContinue
~~~

## Reproducible commands
Read-only regressions and help:
~~~powershell
& $p -B scripts\Test-RepairRoutingState.py
& $p -B scripts\Test-RestrictedStatements.py
& $p -B scripts\Test-RoutedReplay.py
& $p -B scripts\Test-RiefPrimaryBatch.py
& $p -B scripts\Invoke-StrataThroughput.py --help
~~~
Specialist suites, run separately:
~~~powershell
& $p -B scripts\Invoke-ControlRepairSuite.py
& $p -B scripts\Invoke-ControlRepairSuite.py --suite verified --verified-cases 6 --language statements
~~~
Primary direct repair. Recommended Qwen memory arm since 2026-12-03 20:13: a hot-expert RAM budget, which also switches the rest of the file tier to unbuffered reads (~4x faster prefill; see manifest `hotExpertRamTier`). The plain mmap arm stays the historical baseline:
~~~powershell
& $p -B scripts\Invoke-StrataThroughput.py dflash2 --context 4096 --working-set-gib 16 --ram-budget-gib 8 --suite repair
& $p -B scripts\Invoke-StrataThroughput.py dflash2 --context 4096 --working-set-gib 12 --suite repair
& $p -B scripts\Invoke-StrataThroughput.py dflash2 --context 65536 --kv q4_0 --working-set-gib 12 --suite repair
~~~
Routing and batching:
~~~powershell
& $p -B scripts\Invoke-RoutedProgram.py --language expression
& $p -B scripts\Invoke-StrataThroughput.py dflash2 --context 4096 --working-set-gib 16 --ram-budget-gib 8 --suite primary-batch --prior gemma-verified-suite-20261203-192924 --batch-limit 2
~~~
`Invoke-RoutedProgram.py` launches Qwen with `--working-set-gib 16 --ram-budget-gib 8` by default; `--primary-ram-budget-gib 0` restores the old arm. One-variable engine experiments: `--engine-set KEY=VALUE --tag NAME` (forwarded as `strata launch --set`; check the arm's engine log that the engine acknowledged it; `STRATA_PROMPT_DIRECT` is silently ignored outside the resident RAM mode). Note that `strata launch --set` for a `STRATA_*` variable is saved in the launch config's `env`. Summarize an arm with `scripts\Summarize-StrataArm.py --table RUN...`; drive capability with `scripts\Measure-DriveReads.py` (read-only).
Full Hermes 64K agent, lean prompt (clean pass 2026-12-05; use `--ram-budget-gib 6 --working-set-gib 14` when at least ~17 GiB is free):
~~~powershell
& $p -B scripts\Invoke-StrataThroughput.py dflash2 --context 65536 --kv q4_0 --working-set-gib 12 --ram-budget-gib 4 --suite hermes --hermes-variant terminal-lean
~~~
Supervised runs (recommended since 2026-12-05; see [safety policy](safety-policy.md)): `--ram-budget-gib auto` chooses the budget from free RAM, `--max-runtime-s` bounds the arm, and every arm writes `telemetry.jsonl` and `supervisor.json`. Original multi-file task (validate the task offline first):
~~~powershell
& $p -B scripts\Test-MultiFileTask.py --task parcel-ledger
& $p -B scripts\Invoke-StrataThroughput.py dflash2 --context 65536 --kv q4_0 --ram-budget-gib auto --suite hermes-multifile --task parcel-ledger --max-runtime-s 2700
& $p -B scripts\Test-ResourceSupervisor.py
& $p -B scripts\Test-LauncherOwnership.py
~~~
Never run `Get-NvmeHealth.py` (raw NVMe query; crashed this laptop).

Full Hermes native file-tools option (implemented, live untested):
~~~powershell
& $p -B scripts\Invoke-StrataThroughput.py dflash2 --context 65536 --kv q4_0 --working-set-gib 12 --suite hermes --hermes-variant file-tools
~~~

InferSSD legacy controls: Get-LabStatus.ps1, Get-LabStatus.ps1 -Verify, Start-LabServer.ps1 -Model control -Context 65536, Test-LabApi.ps1. For Qwen use supervised diagnostic, not indefinite raw launch. Original 18 GiB performance admission; 12 GiB Qwen diagnostic gate. Strata requires >=12 GiB startup RAM, control suite >=8 GiB. Strata watchdog stops after six seconds below 2 GiB available. Use 12 GiB working-set cap for baseline; not a universal safe allocation. Confirm actual flags, loopback only, expected model ID and no overlapping processes. Inspect current CLI source before use.

## Resource accounting and benchmarks (2026-12-05)
- Session `receipt.json` has `engine` (owned engine working set, peak, private, read/write, GPU dedicated/shared) and `memory_accounting` (drop at admission vs minimum, engine non-budget peak, other processes and cache, prediction error). `supervisor.json` of benchmark arms has the same.
- Re-admission decisions: `state/readmission.jsonl`.
- Engine log metrics (read-only): `python -B scripts/Analyze-EngineLogs.py <engine.log>`.
- Session lifecycle (read-only, roadmap M2): `python -B scripts/Analyze-SessionLifecycle.py [--since 20261206] [--json out.json]` splits each `state/sessions/<id>` receipt into startup and serve time, and serve time into observed busy (owned-engine reads at or above the daemon's 32 MiB/s busy threshold), observed quiet and unknown (telemetry holes, missing rates, unsampled edges), with coverage, observed and uncertain gaps, idle tail and a what-if table for candidate idle timeouts. No telemetry is reported as unknown, never as idle. Shutdown time is reported only when the receipt records verified cleanup. The gaps count engine reads only, so tool runs and typing show as gaps; treat the what-if as an upper bound, not a prediction of user impact. It never changes a timeout.
- Resource matrix: `python -B scripts/Run-ResourceMatrix.py --plan benchmarks/resource-matrix/plan-20261205.json [--only A1-base,...]`; sequential, waits for no lease and no engine, skips (never forces) budgets admission would not select.
- Results and recommended configuration: [reports/resource-optimisation-20261205.md](../reports/resource-optimisation-20261205.md).

## Troubleshooting and recovery
| Symptom | Response |
|---|---|
| Hermes shows connection errors / `[hermeslab] Local inference ... is not available` | The session stopped (see `hermeslab status` for the reason). Restart locally: `hermeslab start --model <m>`; an open Hermes reconnects at its next message, or leave it and run `hermeslab agent --continue`. If the daemon was lost, `hermeslab stop` first. No cloud fallback. |
| Session stays loaded although nobody uses it | `hermeslab status` shows the activity decision (source, clients); `state/clients/*.json` are the registered clients (records of dead clients are removed automatically); `hermeslab stop` always works |
| Lease free but an engine still runs (daemon died) | `session.recover()` / `hermeslab task recover` terminate only the recorded, still-matching engine processes and clear the stale lease |
| A session relaunched between task steps | Step-boundary re-admission; see `state/readmission.jsonl` for the measured inputs and reason |
| Port occupied / running engine | Identify owner; coordinate, no indiscriminate termination |
| Low RAM / watchdog | Preserve logs, stop owned experiment, recover memory with consent |
| CPU expert stall | Preserve flags/logs; isolate reproducible failure, do not hide with longer timeout |
| Bad hash | Verify exact saved bytes; line endings matter; re-review changed candidate |
| Approval blocked | Respect guard; use native file tools or approved deterministic operation |
| Missing model | Inspect pinned metadata; don't duplicate source/pack |
| Prompt exceeds context | Compact context; never fake capability |
| Malformed output | Record failure, bounded retry, escalation or review |
| Legacy record lacks language | Use explicit validated planner language; never alter historical evidence |
| Telemetry sharing failure | Use bounded retry; don't let logging disable watchdog |

At end confirm owned processes stopped or explicitly leased, port free and RAM recovered. Preserve raw responses, configuration, verification, failure and cleanup receipts. Append journal, update relevant manifest fields and docs. No indefinite service without authorization.
