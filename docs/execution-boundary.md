# Execution boundary for Release A (#11)

Status: **proposed for owner approval.** This records what Athena's native Windows execution boundary
enforces today (tier T0), what it only observes or advises, and the conditions under which T0 is acceptable. It
builds on the options research in [R11 Windows sandboxing](research/architecture-optimisation/assurance/windows-sandboxing.md)
and does not repeat it.

**Summary.** T0 bounds resources and process lifetime. It does **not** isolate the filesystem, the network or
confidentiality. It is acceptable only for an **attended alpha with disposable workspaces**. Unrestricted
autonomous use needs an enforcing tier (T2 MXC or T3 dedicated user), which needs owner authorization.

## 1. What runs where

| Path | Launched by | Containment today |
|---|---|---|
| Inference engines (Strata/InferSSD) | daemon, canary and benchmark launchers through the shared cleanup contract | Resource supervisor and RAM admission; ownership records (pid, create time, name); verified stop; machine lease and recovery barrier. Not sandboxed, by design. |
| Hermes agent: one-shot steps (`hermes.run_agent`) and interactive `agent` (`hermes.interactive`) | runner and CLI | Scrubbed environment (`sandbox.clean_env`: credential variables removed, dead-port proxies, loopback `NO_PROXY`); a fresh `HERMES_HOME` per step; every auxiliary task pinned to the loopback endpoint (#63); Hermes approvals on; workspace as cwd; descendants recorded and ended after exit. **No job object; the user's full token.** |
| Acceptance, verifier and evaluator commands (`runner`, `experiments.evaluator`) | `sandbox.run` | Job object (per-process memory cap, active-process cap, kill-on-close), timeout, scrubbed environment, dead-port proxies, workspace copy as cwd. **The user's full token.** |
| Reviewed verifier (`checks.py`) | pinned by `tasks.create`, copied into a temporary folder for each run | Held outside the task tree at `%LOCALAPPDATA%\Athena\held-out\<id>\`, with a digest check before use. **Readable by any same-user process.** |

## 2. Threat model

**Actors.** Model-generated commands that are wrong, or steered by injected instructions in task inputs, documents
or tool output. Buggy or hostile tests in a task's source tree. A mistaken operator. Out of scope: an attacker
who already runs code as the user or as an administrator, and kernel or hardware attacks.

| Asset | Threat | T0 control | Strength |
|---|---|---|---|
| User files outside the workspace | read, change or delete | Work happens on a disposable copy, the user reviews the patch, and `apply` is explicit | **None as a boundary.** The copy protects against accidental edits only; any command can read or write anything the user's token can. |
| Athena state: lease, barrier, receipts, `state\`, `config\` | tampering that defeats safety or evidence | The lease and barrier live in `C:\ProgramData\Athena\inference\`; receipts are hashed | **None.** These are writable by the user's token. Hashes detect changes only after the fact. |
| Held-out verifiers and checker sources | read, defeating blind evaluation | Kept out of the task tree and digest-checked before use | **Not confidential.** This prevents accidental relative-path exposure only. No blind-evaluation claim is made. |
| Credentials in the environment | leaking to commands | `SECRET_ENV` scrubbing | **Enforced for environment variables only.** Credential files in the user profile, such as `.git-credentials`, `.ssh` and browser stores, stay readable. |
| Network egress / cloud fallback | exfiltration; silent cloud model use | Dead-port proxies; no fallback providers; auxiliary routes pinned; credentials scrubbed | **Advisory.** Raw sockets ignore proxy variables. The pinned routes and the missing provider credentials stop Hermes from choosing a cloud model, but they do not stop a command from opening a connection. |
| Loopback inference endpoint | misuse by sandboxed commands | Engines bind 127.0.0.1 only | **None between local processes.** Any local process can reach the engine port. |
| Machine resources: RAM, disk, processes, heat | exhaustion; leftover processes | Job memory and process caps; timeouts; kill-on-close; supervisor; ownership cleanup | **Enforced** for sandboxed commands and engines. The agent itself is bounded only by the supervisor's RAM admission and by cleanup after exit. |
| Unreviewed generated code reaching the user's project | silent change | Patches are reviewed by the user; nothing is applied automatically | **Enforced procedurally**, through `apply`. |

**Observing is not enforcing.** Connection scans, egress assertions, receipts and hashes are evidence after the
fact. They can show that a test run was clean; they do not stop a breach.

## 3. Release A decision (proposed)

T0 is acceptable for Release A **only** under all of these conditions:

1. Every live session is attended. There are no unattended or unrestricted autonomous runs.
2. Agents work in disposable workspaces with no secrets in them. The interactive test workspace is backed up first ([runbook](release-a-integration.md)).
3. Hermes approvals stay on. `subagent_auto_approve` stays false. Yolo mode is never used.
4. Release notes and receipts claim no filesystem isolation, network isolation, confidentiality or blind evaluation. Supervised pilot results are functional evidence only.
5. Changes reach the user's project only through a reviewed `apply`.

**Not acceptable on T0:** unattended autonomous tasks, tasks on untrusted inputs (such as arbitrary web content or
third-party repositories with test hooks), secret-bearing workspaces, or any claim of independent or blind
benchmarking.

## 4. Path to an enforcing tier

| Tier | What it adds | Needs | Status |
|---|---|---|---|
| T1 restricted token + low integrity | Blocks writes to medium-integrity objects | Code only | Stepping stone only; it breaks toolchains and controls no network (R11) |
| **T2 MXC ProcessContainer** | File policy (workspace read/write, toolchain read-only, profile denied); loopback-only network; suspended start in a kill-on-close job | **Owner authorization** to download `wxc-exec`/SDK, and an owner decision on MXC's non-blockable telemetry | Preferred. This machine's build (10.0.26300.9974) qualifies |
| T3 dedicated low-privilege user | ACL write denial, firewall egress block | **Owner approval** of a one-time security change (local accounts, firewall rule) with a documented uninstall | Fallback if T2 fails |

Rejected: Windows Sandbox (not on Home), Sandboxie (kernel driver), WSL/Docker/VMs (out of policy),
`Experimental_CreateProcessInSandbox` (undocumented and unstable).

An enforcing tier is accepted only when the EXP-12 fixture passes under it. EXP-12 uses synthetic, benign probes
only: no real credentials, no real lease and no live engine. The probes:

- a write outside the workspace;
- a read of a synthetic "profile" secret file;
- a raw-socket connection to a test listener on a non-loopback address the fixture controls (no internet);
- loopback access to a dummy inference port;
- modification of a synthetic lease file;
- escape from the memory and process caps.

Under T0, EXP-12 records which probes **succeed** (observation, level A). That is the baseline the next tier must
turn into **blocked** (enforcement).

## 5. Remaining permissions in Release A

Agent and sandboxed commands run with the interactive user's full token. They can read and write the user's files,
open network connections, reach loopback services, and read Athena's state, held-out verifiers and checker sources.
They cannot read credential environment variables or exceed the job caps, and they are bounded in lifetime by
kill-on-close and ownership cleanup.

## 6. Open items (#11 stays open)

- [ ] Owner approves or amends the Release A conditions in §3.
- [ ] Add the EXP-12 T0 observation fixture to the offline tests. It records gaps and enforces nothing.
- [ ] Owner decision on T2: authorize the MXC download and review its telemetry, or choose T3.
- [ ] Run EXP-12 under the chosen tier; record which probes are blocked versus observed.
