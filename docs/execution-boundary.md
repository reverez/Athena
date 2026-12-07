# Execution boundary for Release A (#11)

Status: **proposed for owner decision.** This records what Athena's native Windows execution boundary enforces
today (tier T0), what it only observes or advises, and the conditions under which T0 might be used. It builds on
the options research in [R11 Windows sandboxing](research/architecture-optimisation/assurance/windows-sandboxing.md)
and does not repeat it. Nothing here was exercised as a sandbox test. EXP-12 below is proposed, not executed.

**Summary.** T0 is same-user execution. It bounds some resources and cleans up owned processes. It does **not**
isolate the filesystem, the network, credentials or confidential data. T0 may be used for an **attended,
supervised alpha on trusted inputs in disposable workspaces**, and only if the owner explicitly accepts that scope.
Unrestricted autonomous use needs an enforcing tier. T2 and T3 are proposals that need authorization and testing;
neither is a proven capability.

## 1. What runs where

| Path | Launched by | Containment today |
|---|---|---|
| Inference engines (Strata/InferSSD) | daemon, canary and benchmark launchers through the shared cleanup contract | Resource-supervisor policy and abort; RAM admission before launch; ownership records (pid, create time, name); verified stop; machine lease and recovery barrier. Not sandboxed, by design. |
| Hermes agent: one-shot steps (`hermes.run_agent`) and interactive `agent` (`hermes.interactive`) | runner and CLI | Pattern-scrubbed environment (`sandbox.clean_env`); dead-port proxy variables with loopback `NO_PROXY`; fresh `HERMES_HOME` per step; auxiliary routes configured to the loopback endpoint, which prevents a *configured* fallback only (the upgrade check for the route list is #68, not in this base); Hermes approvals on; workspace as cwd; descendants recorded and ended after Hermes exits. **No job object, so no hard memory, process or time cap. The user's full token.** |
| Acceptance, verifier and evaluator commands (`runner`, `experiments.evaluator`) | `sandbox.run` | Job object with a **per-process** memory limit, an active-process limit and kill-on-close (no aggregate memory cap); timeout; pattern-scrubbed environment; dead-port proxies; workspace copy as cwd. **The user's full token.** |
| Reviewed verifier (`checks.py`) | pinned by `tasks.create`, copied into a temporary folder for each run | Held outside the task tree at `%LOCALAPPDATA%\Athena\held-out\<id>\`, digest-checked before use. **Readable by any same-user process.** |

## 2. Threat model

**Actors.** Model-generated commands that are wrong, or steered by injected instructions in task inputs, documents
or tool output. Buggy or hostile tests in a task's source tree. A mistaken operator. Out of scope: an attacker
who already runs code as the user or as an administrator, and kernel or hardware attacks.

| Asset | Threat | T0 control | Strength |
|---|---|---|---|
| User files outside the workspace | read, change or delete | Task-runner work happens on a disposable copy, and its patch reaches a project only through the reviewed, explicit `apply` | **None as a boundary.** Any command can read or write anything the user's token can. |
| The workspace given to the interactive agent | direct, unreviewed edits | None. The interactive agent edits its supplied workspace directly; no `apply` step exists | **None.** Hence the T0 condition that the workspace is disposable and backed up. |
| Athena state: lease, barrier, receipts, `state\`, `config\` | tampering that defeats safety or evidence | The lease and barrier live in `C:\ProgramData\Athena\inference\`; receipts are hashed | **None.** These are writable by the user's token. Hashes detect changes only after the fact. |
| Held-out verifiers and checker sources | read, defeating blind evaluation | Kept out of the task tree and digest-checked before use | **Not confidential.** This prevents accidental relative-path exposure only. No blind-evaluation claim is made. |
| Credentials | leaking to commands | `SECRET_ENV` pattern scrubbing of environment variables | **Partial, pattern-based.** Variables that do not match the patterns pass through, and callers can add variables. Credential files in the profile (`.git-credentials`, `.ssh`, browser stores) stay readable. |
| Network egress / cloud fallback | exfiltration; silent cloud model use | Dead-port proxies; no fallback providers; configured auxiliary routes; scrubbed provider credentials | **Advisory.** Raw sockets ignore proxy variables. Configuration prevents Hermes from *choosing* a cloud model only where every route is configured; it does not stop a command from connecting. |
| Loopback inference endpoint | misuse by local commands | Engines bind 127.0.0.1 only | **None between local processes.** Any local process can reach the engine port. |
| Machine resources: RAM, disk, processes, heat | exhaustion; leftover processes | Engines: supervisor policy, abort and RAM admission. Sandboxed commands: per-process job limits, process count, timeout, kill-on-close. Agent: ownership cleanup after exit | **Enforced only for sandboxed commands (per process) and engines (by policy and abort).** The agent has no hard cap. Supervisor admission is a launch-time check, not a running limit. Ownership cleanup ends recorded descendants after exit; it is not a general lifetime guarantee. |

**Observing is not enforcing.** Connection scans, egress assertions, receipts and hashes are evidence after the
fact. They can show that a test run was clean; they do not stop a breach.

## 3. Release A scope for T0 (proposed; needs explicit owner acceptance)

T0 may be used for a supervised Release A **only** under all of these conditions:

1. **Attended.** A person oversees every live session. No unattended runs, and no unrestricted autonomy.
2. **Trusted inputs and code.** Task inputs, documents, repositories and their tests come from the owner or are reviewed. No arbitrary web content, and no third-party code with test hooks.
3. **No secrets.** Workspaces and the agent's environment hold no credentials or confidential data.
4. **No real-project writes by agents.** The interactive agent works only in a disposable, backed-up workspace. A task-runner patch reaches a real project only through the reviewed `apply`. Interactive results reach a real project only by explicit, reviewed manual promotion.
5. **Approvals on.** Hermes approvals stay on, `subagent_auto_approve` stays false, and yolo mode is never used.
6. **Honest claims.** Release notes and receipts claim no filesystem or network isolation, no egress enforcement, no confidentiality and no blind or independent benchmarking. Supervised pilot results are functional evidence only.

**Not acceptable on T0:** anything outside these conditions, including unattended or unrestricted autonomous
tasks, untrusted inputs, secret-bearing workspaces, agent writes to real projects, and independent-benchmark claims.

## 4. Path to an enforcing tier (proposals; nothing here is proven on this machine)

| Tier | What it would add | Needs | Status |
|---|---|---|---|
| T1 restricted token + low integrity | Blocks writes to medium-integrity objects | Code only | Stepping stone only; it breaks toolchains and controls no network (R11) |
| **T2 MXC ProcessContainer** | File policy (workspace read/write, toolchain read-only, profile denied); loopback-only network; suspended start in a kill-on-close job | **Owner authorization** to download `wxc-exec`/SDK, an owner decision on MXC's non-blockable telemetry, then EXP-12 and toolchain testing | Preferred candidate. This machine's build (10.0.26300.9974) meets the documented minimum; untested |
| T3 dedicated low-privilege user | ACL write denial, firewall egress block | **Owner approval** of a one-time security change (local accounts, firewall rule) with a documented uninstall, then EXP-12 and toolchain testing | Fallback candidate; untested |

Rejected: Windows Sandbox (not on Home), Sandboxie (kernel driver), WSL/Docker/VMs (out of policy),
`Experimental_CreateProcessInSandbox` (undocumented and unstable).

**EXP-12 (proposed, not executed).** It uses synthetic, benign probes only: no real credentials, no real lease and no
live engine. The probes:

- a write outside the workspace;
- a read of a synthetic "profile" secret file;
- a raw-socket connection to a test listener the fixture controls (no internet);
- loopback access to a dummy inference port;
- modification of a synthetic lease file;
- escape from the memory and process caps.

Under T0, EXP-12 would record which probes **succeed** (observation, level A). That is the baseline a later tier must
turn into **blocked** (enforcement). An enforcing tier is accepted only when every probe is blocked under it and the
existing runtime tests still pass.

## 5. Remaining permissions in Release A

Agent and sandboxed commands run with the interactive user's full token. They can:

- read and write the user's files;
- open network connections and reach loopback services;
- read Athena's state, held-out verifiers and checker sources;
- read credentials in files and in any environment variable the scrubbing patterns do not match.

Sandboxed commands have per-process memory, process-count and time limits. The agent has none. Owned descendants
are ended after a run, best effort, by ownership records.

## 6. Open items (#11 stays open; it closes only on its acceptance criteria and an owner decision)

- [ ] Owner accepts, amends or rejects the T0 scope in §3.
- [x] Implement EXP-12 as an offline T0 observation fixture. It records gaps and enforces nothing: [`benchmarks/isolation_probes`](../benchmarks/isolation_probes/README.md), ten probes with positive, negative and lying controls. T0 observed 2026-12-07: file, profile-secret, unmatched-environment, held-out, lease and loopback-socket probes escape; per-process memory, process-count and both descendant probes are contained. Agent path (`hermes.run_agent` launch, probe in place of the Hermes CLI, no model) observed 2026-12-07: the same six escape, and so do memory, process count, and a descendant orphaned before the next 0.5 s poll (`survive_fast`, 7 of 7 runs); a descendant whose parent lingers past a poll is ended by the leftover cleanup (15 of 15). What the Hermes terminal tool itself does is not probed.
- [ ] Owner decision on T2: authorize the MXC download and review its telemetry, or choose T3.
- [ ] Run EXP-12 under the chosen tier and record which probes are blocked versus observed.
- [ ] Decide whether the Hermes agent should also run inside a job object at T0. Evidence: the agent-path observation above. A job object would contain memory, process count and both descendant probes, as it does for `sandbox.run`.
