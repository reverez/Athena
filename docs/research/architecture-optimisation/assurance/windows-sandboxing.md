# R11: native Windows sandboxing (safety-critical)

Status: **research, P0**. Sources were read on 2026-12-05 (level C). This machine's build is from `ver` and registry `UBR` (level B). **No sandbox mechanism was exercised on the live host for this document.** Destructive tests on the live host are prohibited. EXP-12 is non-destructive by construction.

## 1. Current tier (T0, B)

`hermeslab/sandbox.py`:
- A Job Object with a per-process memory limit, an active-process limit and kill-on-job-close.
- A credential-stripped environment (`SECRET_ENV` regex).
- `HTTP(S)_PROXY`/`ALL_PROXY` pointed at `127.0.0.1:1`.
- `PYTHONDONTWRITEBYTECODE`.
- Timeouts.

**Gaps:**
- **Filesystem.** The child runs as the user with the user's token, so it can read `%USERPROFILE%` and write anywhere the user can.
- **Network.** Blocking is **advisory**: raw sockets ignore proxy variables.
- **Lease.** It can modify `state/lease.json` and other Athena state.

OpenAI describes the same advisory pattern as the weakness of Codex's original unelevated Windows mode.

## 2. Options

| Option | Isolation | Elevation | Home edition | Licence | Status / fit |
|---|---|---|---|---|---|
| **Microsoft MXC** (`microsoft/mxc`, `wxc-exec.exe`, Rust/.NET/Node SDKs), ProcessContainer backend | FS read/write/deny policy ("strictest wins"); **loopback allowed, non-loopback egress and inbound denied**; the child starts suspended in a kill-on-close job | None found in docs | Not stated | MIT | **Best fit.** ProcessContainer needs 26H2 ≥ 26300.9550, and **this machine is 10.0.26300.9974** (B), so the build qualifies. Concerns: some required telemetry events "cannot be blocked by policy" (a conflict with local-only, to evaluate); `--audit` disables enforcement (never use outside tests); alpha contracts. Codex's `codex-rs/mxc-sandbox` (Apache-2.0) shows an integration. |
| **Codex elevated design** (`codex-rs/windows-sandbox-rs`, Apache-2.0) | Dedicated local users (offline/online), firewall rule blocking the offline user's outbound traffic, read ACLs on profile/Windows/Program Files, write-restricted token + synthetic write SID on the workspace, deny on `.git` and agent dirs | **One-time UAC setup** | Yes (users + firewall) | Apache-2.0 | **Fallback.** Proven in production per OpenAI's post. The setup changes security settings (new users, firewall rules), so it needs explicit user approval. Extracting the crate is untested. |
| Restricted token + low integrity (hand-rolled) | Blocks writes to medium-integrity objects; no network control | No | Yes | — | T1 stepping stone only. MIC alone is "too broad" (OpenAI) and breaks toolchains. |
| `Experimental_CreateProcessInSandbox` (processmodel.dll) | AppContainer, bound FS, capabilities, network policy | No | Windows 11 (experimental) | — | **Track, don't build on.** No public header, subject to change, requires AppContainer, no handle inheritance. |
| AppContainer / LPAC direct | Strong FS and network denial | No | Yes | — | Too narrow for general toolchains (OpenAI's experience); MXC wraps the practical subset. |
| Windows Sandbox | VM | — | **Not available on Home** | — | Reject (this is Windows 11 Home). |
| Sandboxie-Plus | Driver-based | Driver install | Yes | GPL-3.0 / mixed | Reject (kernel driver, licensing). |
| WSL / Docker / VMs | — | — | — | — | Out of policy (native-only). |

## 3. Recommendation (ADR-029, proposed and **conditional**: it stays proposed until EXP-12 passes under the chosen tier, toolchain compatibility is shown, and the user accepts or rejects the MXC telemetry behaviour)

1. **T0 measurement now, no new dependencies (OPP-20):**
   - **A copy-on-task workspace is not a security boundary.** The runner's baseline/workspace copies protect the user's project from accidental edits. They do not stop a sandboxed command from writing to Athena `state/`, `config/`, `.git` or anywhere else the user's token can write, because the child runs with the user's full token. T0 makes no file write-denial claim. Write denial arrives only with T2 (MXC file policy) or T3 (ACLs for a separate user).
   - Keep the dead proxy, documented as advisory. It defeats well-behaved HTTP clients only; raw sockets ignore it.
   - Add the EXP-12 fixture to the offline tests to **record the current gaps** (level A), so later tiers have a baseline. The fixture uses **disposable synthetic state and credentials only** (see EXP-12). It never touches real credentials, the real `state/lease.json` or a live engine.
2. **MXC ProcessContainer evaluation (OPP-21):**
   - Approval is needed to download `wxc-exec.exe` / the SDK.
   - Run EXP-12 under MXC with policy: workspace read/write, toolchain read-only, deny the user profile, loopback only. Loopback-only is compatible with the local broker.
   - Accept only if every probe is blocked, the existing runtime tests pass, and the telemetry concern is documented and accepted by the user.
3. **Dedicated low-privilege user fallback (OPP-22):** only if MXC fails. It needs the user to approve a one-time security-setting change (local accounts + firewall rule) and must be reversible by a documented uninstall.

**Loopback policy.** MXC's "loopback allowed" means a sandboxed command can still reach any local listener, including the engine port and (later) the broker. Required rules:
- Engines bind 127.0.0.1 only, which is already the case.
- Acceptance and evaluator commands get **no** loopback access to inference unless the task needs it; MXC can deny loopback per policy, to be verified in EXP-12.
- The broker, when it exists, is the only loopback inference endpoint any sandboxed process may reach, and it authenticates by a per-task token.

**Observing is not enforcing.** Connection logging, such as the Hermes egress assertion (ADR-030) or psutil connection scans, is **evidence after the fact**, not prevention. It detects a breach in a test run; it does not stop one in production. Only T2/T3 enforcement (MXC network policy or a firewall rule for a dedicated user) prevents egress.

Whichever tier is used, sandboxing applies to **acceptance, evaluator and agent-generated commands**, never to the engines themselves (the engines run under the supervisor, not the sandbox). Approval protections in Hermes stay on. The sandbox is defence in depth, not a replacement for approvals.
