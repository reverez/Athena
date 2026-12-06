# P0 incident: active sessions stopped by a false idle timeout (2026-12-06)

Status: fixed in the main checkout (uncommitted at time of writing), offline regression suite and live check passed.
Interactive Hermes itself was not driven live (it needs a real console); its wrapper was tested with a fake Hermes.

## Evidence
| Session | Ready | Stopped | Reason | Engine at stop |
|---|---|---|---|---|
| `state/sessions/20261205-224649-qwen-flash-next` | 22:47:17 | 23:11:41 | idle for 20.0 min | busy 22:54:13-23:11:09 (stopped 32 s after work ended, while idle timer counted from ~22:51) |
| `state/sessions/20261206-021723-qwen-flash-next` | 02:18:00 | 02:38:33 | idle for 20.0 min | busy without a break 02:18:27-02:38:00; last sample 2,291 MiB/s engine reads, GPU 100 % |

Supervisor abort: null in both. Hermes then hit repeated connection errors and, with its default retry settings
(3 Hermes retries around 2 SDK retries, then up to 5 auto-recovery cycles of 15-60 s), kept retrying a dead
loopback endpoint for minutes. The engine stop command also timed out in the 02:17 session because the engine
was mid-request; cleanup by ownership records then terminated 6 processes, refused 0, port free.

## Root cause
`hermeslab/daemon.py` measured idleness only from `state/session.activity` mtime. `hermes.interactive()`
launched Hermes with `subprocess.call()` and never touched it; `session.chat()` touched it only at the start and
end of a blocking request. `run_agent()` (task steps) touched it every 30 s and was not affected.
Side defect found in review: `subprocess.call()` kills its child on KeyboardInterrupt, so a Ctrl+C meant for
Hermes could kill Hermes through the wrapper.

## Fix
Design: `hermeslab/activity.py`; loop: `daemon.serve()`.
1. **Engine-busy signal** (daemon): owned engine processes reading >= 32 MiB/s count as activity. Evidence: the
   two failed sessions' 1,142 serve samples were exactly 0 MiB/s idle or >= 32 MiB/s busy (987 >= 256), nothing
   in between; the live check (2026-12-06 03:02) again 27 idle, 33 busy, 0 in between.
2. **Client registration and heartbeat**: `activity.Client` writes `state/clients/<id>.json` bound to one
   session (daemon owner record + receipt dir) and its own process (owner record, plus the Hermes child for
   interactive). Heartbeat every 30 s, session check every 5 s. The record is removed when the client exits;
   the daemon deletes records whose owner died or whose session is gone, and ignores heartbeats older than
   120 s (hung client).
3. **Interactive Hermes**: registered as a client with a progress probe (Hermes wrote its session store, or a
   tool process is running under it). An attached but idle Hermes window does not hold the session, so genuine
   idle still unloads. On exit, its last activity is folded into `session.activity` (forward only), leftover
   owned processes are ended, and Ctrl+C is left to Hermes.
4. **Blocking requests** (`session.chat`): registered as in-flight clients that hold the session until the
   request returns or its own deadline (timeout + 60 s).
5. **Race at the deadline**: the daemon stops only after the engine meter has shown a quiet interval that ended
   after idle first said stop, so a request started between meter samples is never cut off; a meter that stops
   reporting cannot hold the session more than 30 s past that point.
6. **Unchanged authorities**: order in `serve()` is supervisor (abort raises), explicit stop, maximum lifetime,
   then idle. Activity can never override those three.
7. **Prompt loss detection and local recovery**: interactive Hermes profiles set `agent.api_max_retries: 1` and
   `agent.auto_recovery_cycles: 0` (lab profile only; task-step profiles keep Hermes defaults). The wrapper
   prints local recovery steps within ~5 s of a session loss and again when Hermes exits;
   `session.chat` raises with the same text. The advice is local only: `hermeslab start --model <m>`, an open
   Hermes reconnects on the same port at its next message, `hermeslab agent --continue` resumes the
   conversation, `hermeslab stop` first if the daemon was lost. No cloud or other provider is suggested.
8. **Observability**: the daemon publishes its activity decision to `session.json` every 30 s (shown by
   `hermeslab status`), the receipt keeps `last_activity_check`, telemetry has `engine_read_mib_s`.
9. **State preservation**: project files are untouched; the Hermes conversation stays in `state/agent-home`
   (resume with `hermeslab agent --continue`, verified that the lab Hermes `chat` accepts `--continue`).

## Tests
`scripts/Test-SessionActivity.py` (37 checks, accelerated: idle 1 s, heartbeat 0.2 s, fake engine, stub HTTP
endpoint, fake Hermes; added to `hermeslab selftest`): active work beyond the idle timeout, genuinely idle,
client termination (killed process), stale heartbeats, multiple clients, long blocking request, explicit stop,
supervisor abort and maximum lifetime during active work, request starting just before the deadline, broken
meter bound, session loss during interactive Hermes, recovery text, retry profile. Repeated 3 times: 37/37 each.
Existing suites: Test-HermesLabRuntime 68/68, Test-ResourceSupervisor 45/45, selftest all passed.

Live (2026-12-06 03:02-03:05, Qwen 64K, auto 6 GiB, `--idle-minutes 1`): a 73 s, 450-token request completed
on the 1-minute-idle session (published decision: "1 request(s) in flight", engine 2,175 MiB/s); the session
then unloaded by policy 60 s after the work ended ("idle for 1.0 min (last activity: engine busy)"); 0 warnings,
min available 5.96 GiB, stop command exit 0, 0 refused, port free, no client records, no engine, lease free.

## Residual risks
- Interactive Hermes was not exercised live; first real use should be watched (`hermeslab status` shows the
  activity decision and client count).
- A Hermes thinking long without engine reads and without tool processes or store writes is not possible in
  practice (every model step streams experts from the SSD), but the engine signal depends on that.
- Rollback: `backups/{daemon,session,hermes,__main__}-20261206-pre-activity.py`; delete `hermeslab/activity.py`.
