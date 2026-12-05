# Hardware safety policy and admission

Status: introduced 2026-12-05 (R0). Implementation: [resource_supervisor.py](../scripts/resource_supervisor.py), tests: [Test-ResourceSupervisor.py](../scripts/Test-ResourceSupervisor.py) (31 simulated-telemetry cases), wired into [Invoke-StrataThroughput.py](../scripts/Invoke-StrataThroughput.py).

## Hard rules
- **Never send raw storage or NVMe IOCTL queries on this machine.** On 2026-12-05 an NVMe identify-controller query through `IOCTL_STORAGE_QUERY_PROPERTY` crashed the laptop twice (bugcheck 0x139). `Get-NvmeHealth.py` is gated behind `--allow-raw-nvme-query` and must not be run without the user's explicit agreement. See the journal incident entry.
- Only read-only, supported interfaces are used for telemetry: psutil, PDH performance counters, `GetPerformanceInfo`, `nvidia-smi`.
- A sensor that cannot be read is recorded as `null` with a reason; values are never guessed.
- Policy limits below are **temporary lab investigation limits** chosen from measured receipts and OS behaviour. They are not manufacturer-certified thresholds.
- Do not disable the pagefile. Do not terminate unrelated processes. Never overlap two inference engines (the launcher refuses if `strata.exe` or `inferssd-server.exe` is running).

## Sensors
| Signal | Source | Status |
|---|---|---|
| Available RAM | psutil | available |
| Commit charge / limit | GetPerformanceInfo | available |
| System disk read/write bytes | psutil (cumulative), PDH (rates) | available, system-wide |
| Page writes / pages input | PDH `\Memory\Pages Output/sec`, `Pages Input/sec` | available |
| Pagefile usage | PDH `\Paging File(_Total)\% Usage` | available |
| Free disk | `shutil.disk_usage` | available |
| GPU temperature, memory, utilisation, throttle reasons | nvidia-smi (every 10 s) | available |
| Per-process logical writes | psutil `io_counters` | available; logical, includes cached writes |
| SSD temperature | — | **unavailable** (raw query forbidden; reliability counters need admin) |
| CPU temperature | — | **unavailable** (no supported non-admin interface) |

SSD health reference (single SMART read, 2026-12-05 14:52, before the identify query was found to crash the machine): healthy, 6% used, 100% spare, 22.35 TB host written, 0 media errors, 32 °C, 0 warning/critical temperature minutes.

## Policy (defaults; override with `--policy file.json`)
| Check | Warn | Abort |
|---|---|---|
| Available RAM | < 3.0 GiB | < 2.0 GiB sustained 6 s |
| Commit / commit limit | ≥ 90% | ≥ 97% |
| System-wide writes this session | ≥ 4 GiB | ≥ 12 GiB |
| Page writes | ≥ 64 MiB/s | — |
| GPU temperature | ≥ 83 °C | ≥ 90 °C |
| Free disk | — | < 20 GiB |
| Telemetry gap | — | > 15 s (cannot supervise) |
| Unreadable RAM | — | abort |
| Runtime | — | `--max-runtime-s` |

The older inline guard (2 GiB for 6 s, 12 GiB startup gate) remains as a fallback.

## Idle reference
`experiments/idle-baseline-20261205-151642` (60 s, no inference, Claude and WSL running): 0.25 GiB system writes = **264 MiB/min**, mostly `SearchIndexer.exe` (87 MiB logical). Run receipts report `system_write_mib_per_min` next to this reference. Writes are system-wide and include every process.

## RAM-budget admission
`--ram-budget-gib auto` selects the largest tested budget (8, 6, 4, 1 GiB) for which

    available − budget − overhead ≥ 3.5 GiB reserve,  overhead = 5.0 GiB at 4K (measured 3.5–4.85), 6.0 GiB at 64K (measured 4.15–5.98)

and sets `--working-set-gib` to budget + 8. If none fits, the launch is refused. An explicit number is treated as a ceiling only through the `admit_ram_budget(requested=N)` API; the CLI's explicit number is used as given (with the startup gate). Every arm records the requested, selected and predicted values in `arm.json`.

## Receipts
Each arm writes `telemetry.jsonl` (one line every ~2 s with the decision), `disk-stages.json`, and `supervisor.json`: policy, admission, abort reason, warnings, system writes and rate versus idle, minimum RAM, maximum GPU temperature, page writes and commit ratio, owned PIDs, leftover engine processes and port state after cleanup, unavailable sensors and the top logical writers over the run.
