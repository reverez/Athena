# Interactive restart characterization (F3/F4/F6)

Refs #4, #12; based on main 3b40d79 and the attended P0-1 report. L1–L5 were reported passing with cleanup. These tests characterize source behavior without repeating a live run. They do not reproduce the observed 180.6-second command or prove its cause.

## Source-level distinction

- `HermesProgress.__call__` already detects database writes **and** visible non-Hermes descendants. Therefore "tool execution is not activity" is too broad: a registered client with an observable tool descendant does refresh activity. Some tools may not be visible descendants or may be filtered by name/command substring. Do not replace this mechanism blindly.
- `activity.Client._session_ok` binds the client to the daemon identity and receipt directory. On session loss, its heartbeat returns permanently and removes its record. An open Hermes process can reconnect at the same endpoint after restart without a new registration; the live report explicitly notes clients=0. This is a plausible explanation for F4 in the restarted session, not an independently reproduced diagnosis.
- `profile_env` writes empty fallback lists, a null fallback model and loopback routes for the known auxiliary task list. This is configured routing, not network enforcement, and cannot rule out new upstream routes (#63). Generic upstream fallback and resume suggestions are not Athena instructions.

## Tests

`python -B -m unittest discover -s benchmarks/interactive_restart_foundation -p "test_*.py" -v`

Uses psutil (already a hosted CI test dependency), synthetic child identities and temporary profile data only. No process spawn, real credentials, network request or model. Tests document baseline behavior; they do not implement reconnection or claim that F4 is fixed.

## Recommended Lead handoff

For Release A: communicate that the managed local profile is the only supported path. Never follow an upstream fallback-provider suggestion or direct Hermes resume command. After a lost/restarted session, exit the stale managed wrapper and use the documented local start and `hermeslab agent --continue` path; keep the default idle timeout during attended tasks and do not treat it as a guaranteed hold for arbitrary tool execution. Review these mitigations against the owner-approved T0 boundary before release.

For a durable fix: keep registration session-bound (never let old records hold a replacement session), distinguish a successful same-profile reattachment from mere readiness at the same port, and only register against a newly verified ready session after explicit user/wrapper recovery. Retain current stop/abort precedence and lease ownership. Exercise a stubbed restart with an old attached client, a long tool, genuine idle, failed registration, replacement with differing model/endpoint, explicit stop and supervisor abort. No autonomous restart, infinite hold, relaxed supervisor threshold or implicit inference authorization. Lead decides whether to implement reconnection or require explicit relaunch; no runtime or policy change is made by this PR.
