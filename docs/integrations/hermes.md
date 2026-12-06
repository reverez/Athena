# Hermes Agent capability audit (installed build)

Evidence date 2026-12-05. **Level B**: read from the installed source tree, not exercised live unless stated. Installed build: the isolated install at `config/hermes-home/installs/f5ea8fa5bd2c6aab/environments/2bf36e95f66f4d7da5b5124a183877a4/workspace` (editable `hermes-agent`, package version field `0.0.0`; [architecture](../architecture.md) records v0.23.5+2511.g1bd4a91). The source has about 424 `agent/` modules and 196 `tools/` modules. Upstream: https://github.com/NousResearch/hermes-agent (MIT). An upstream diff was **not** performed. The open item is listed below.

Hermes-Lab currently drives Hermes as an isolated per-step one-shot (`hermeslab/hermes.py`: fresh `HERMES_HOME`, `--provider custom --base-url` loopback, credential env vars stripped) plus an interactive `agent` command.

## Capability map

Columns follow handoff §8: 1 = present in the installed build, 2 = upstream only, 3 = enabled by configuration, 4 = needs an extension, 5 = needs an upstream update, 6 = missing.

| Capability | Installed evidence | Class | Hermes-Lab use |
|---|---|---|---|
| Custom OpenAI-compatible provider | `--provider custom --base-url`; used by every Hermes-Lab run | 1 | In use (A: live runs) |
| Persistent memory | `tools/memory_tool.py`, `agent/memory_manager.py`; external providers (honcho, mem0 …) via `memory.provider` | 1/3 | Keep built-in only. External providers can send data off-machine, so they are not allowed |
| Conversation retrieval | `tools/session_search_tool.py` | 1 | Usable per profile |
| Skills + hub + curator | `tools/skills_*`, `skill_manager_tool.py`, `agent/curator.py` (archives, never deletes) | 1 | Package Hermes-Lab workflows as skills (see backlog WP-03) |
| Subagent delegation | `delegate_task`; `delegation.*`: per-child `model`/`provider`/`base_url`, `max_concurrent_children` (default **10**), `max_spawn_depth` 1, `max_iterations` 250, `oneshot_max_children` 2, `subagent_auto_approve` **false**, resumable children | 1/3 | Must be constrained for one local engine (below) |
| Git worktree isolation for children | `agent/subagents/worktree.py`, `delegation.worktree_isolation` (opt-in, git repos, local backend only); leftover work archived to `refs/hermes/archive/*` | 1/3 | Directly matches the CAID isolation pattern. Trial candidate |
| Kanban task graph | `hermes_cli/kanban*.py`: SQLite boards, `specify` (one-liner to spec), `decompose` (LLM task graph with root re-wake), worktree workspaces, failure limit 2, review dispatch, exact-head PR acceptance | 1/3 | Overlaps the hermeslab planner and runner. See ADR-016 proposal |
| Persistent goals (Ralph loop) | `hermes_cli/goals.py`: an auxiliary judge decides completion after each turn. Judge failures fail **open**. `goals.max_turns` 20 | 1/3 | Useful for long objectives. Hermes-Lab acceptance must stay the authority, not the judge |
| Loops / cron / automation blueprints | `/loop`, `cron/`, `/blueprint` | 1 | Note: Hermes "blueprints" are **automation (cron) blueprints**, not project templates |
| Filesystem checkpoints and rollback | `agent/checkpoints/manager.py` (shadow git store, per-turn snapshots). `checkpoints.enabled` **false** by default | 3 | Cheap rollback for supervised edits. Writes under the profile home |
| Context compression | `agent/context_compressor*`, many modules | 1 | Already active. Its auxiliary call hits the main endpoint |
| Approvals / permissions | `tools/approval*`, `write_approval`, `approval_yolo`, `auxiliary.approval` classifier | 1 | Keep current approvals. Do not use yolo |
| Programmatic interfaces | `hermes_cli.main chat --oneshot`, `batch_runner.py`, ACP adapter (`acp_adapter/`), web server / gateway (`hermes_cli/web_server*`), MCP client | 1 | One-shot is in use. ACP and gateway are untested here |
| External coding agents | skills `claude-code`, `codex` (bundled); optional `opencode` (Windows listed), `openhands` (linux/macos only); delegation backends pluggable (`agent/delegation_backends.py`) | 1/4 | Route to external agents through skills or backends, not a new framework |
| Multi-agent patterns | optional `dynamic-workflow` (fan-outs, adversarial verification), `subagent-driven-development` (two-stage review), `agent-merge-conflict-arbiter` | 4 | Reference prompts for the software factory |
| Evolution / optimization | optional `research/darwinian-evolver` (Imbue loop, **linux/macos only**); `mlops/research/dspy` | 4 | Reference only on Windows |
| Research | `skills/research/arxiv`, `grounded-citations`; optional `research-paper-writing` (linux/macos), `llm-wiki` | 1/4 | Research-lab workflow building blocks |
| LSP | `agent/lsp/*` | 1 | Code navigation for engineering workflows |
| Native file tools | `tools/file_tools*.py` | 1 | IDEA-010: implemented, not yet tested live |

Class 2 and 5 cannot be assessed until an upstream comparison is done. No genuinely missing (class 6) executive capability was found for the handoff's list. What Hermes lacks is **hardware awareness**: it does not know about leases, RAM admission, engine switching or SSD cost. It also has no independent acceptance gate it cannot itself bypass.

## Single-engine hazards (must be configured before exposing features)
1. **Concurrency defaults.** `delegation.max_concurrent_children: 10` and the Kanban gateway dispatcher (`dispatch_in_gateway: true`, spawns worker processes every 60 s tick) assume a provider that accepts parallel requests. On Strata a burst queues or fails, and worker processes sit outside Hermes-Lab ownership records. Proposed: `max_concurrent_children: 1` and no gateway dispatcher in Hermes-Lab profiles until the broker can admit more.
2. **Auxiliary calls.** Compression, approval classifier, goal judge, Kanban specify/decompose, title generation and curator use `auxiliary.*` blocks. `provider: auto` inherits the main model, so they hit the same leased session. The auto-chain also has an **OpenRouter fallback (paid, cloud)** that engages if `OPENROUTER_API_KEY` is present. `hermeslab/hermes.py` already strips `OPENROUTER*` and other credential variables, which closes this path for one-shot steps. The interactive `agent` path and any future gateway use must keep the same stripping (ADR-001: no cloud fallback).
3. **Goal judge fails open.** A judge error continues the loop. Hermes-Lab acceptance commands remain the only completion authority.
4. **Self-approval.** Keep `subagent_auto_approve: false`. Never enable `approval_yolo` in benchmark or task profiles.

## Generated local profiles

The generated profile pins the main route, the installed Hermes version's built-in auxiliary
tasks, the goal judge and delegation to the session's loopback endpoint. It sets empty fallback
lists, limits delegation to one child and disables Kanban's gateway dispatcher. The profile
uses the shared scrubbed process environment and retains Hermes's approval controls.
Tool processes run with the current user's filesystem and network permissions.
The attended canary supplies egress evidence.

The profile also pre-seeds Hermes's shared-metrics consent as off (`telemetry.shared_metrics`,
with the offer version read from the installed source). hermeslab rewrites the profile at every
launch, so without this the first-run offer appeared on every `agent` launch (P0-1, 2026-12-06).

### Interactive agent lifecycle

- An interactive Hermes is a client of the session. Sampled progress (session-store writes, visible
  non-Hermes descendant processes) can feed the idle timer; it does not guarantee arbitrary tool-turn
  survival. An attached but idle Hermes does not hold the session unconditionally.
- If the session stops, the wrapper prints local recovery steps at once. When a compatible session
  (same endpoint, model and context) is ready again, the wrapper attempts re-registration. The merged
  implementation has offline tests, but its exact-head review identified unresolved registration-race and
  route-validation gaps. For supervised use, follow the conservative [managed restart guidance](../user-guide.md#if-interactive-hermes-loses-its-model). Before this, a Hermes left open across a restart stayed unregistered, and in P0-1 a
  180.6 s tool run left the new session idle for about 182 s. If the session is still unavailable
  when Hermes exits, the steps are printed again with the latest stop reason.
- Hermes's own error text suggests `hermes fallback add`, and its exit text suggests
  `hermes --resume`. hermeslab's banner and recovery steps say not to add a backup provider or
  switch models, and to resume with `hermeslab agent --continue`. For supervised recovery, pass
  `--workspace` with the exact original disposable directory and verify the resumed conversation and
  workspace before issuing work; the bare command uses the default workspace. The runtime's recovery
  and reattachment assurances do not prove effective routing or network egress. During registered heartbeat sampling,
  the wrapper checks selected provider names and fallback configuration and may warn. It does not compare
  every effective endpoint/model/API field or require complete auxiliary route coverage; changes during
  loss or malformed configuration may evade detection. The next managed launch rewrites the profile.
  This is partial advisory detection, not egress enforcement or proof of a clean run (#11).

## Integration boundary (proposed, ADR-015)
- **Hermes owns:** conversation, objective intake, memory, skills, context compression, tool use, delegation mechanics, worktree isolation of children, checkpoints, and optionally Kanban/goal state for long projects.
- **Hermes-Lab owns:** the exclusive inference lease, admission, supervisor and receipts, engine/model lifecycle and switching, the inference broker endpoint Hermes points at, independent acceptance (commands outside the candidate's control, hidden checks), sandbox job objects, task deliverables and the evidence trail.
- **Interface:** Hermes sees one OpenAI-compatible loopback endpoint per session (today the Strata or InferSSD port; later a broker proxy that can queue, prioritize and switch). Hermes-Lab workflows become Hermes skills that call `hermeslab` commands or the verifier.

## Open items
- Upstream diff (installed commit vs `main`) and release notes for delegation, Kanban and goals.
- Live tests: native file tools (IDEA-010), worktree-isolated child on the local engine, auxiliary routing confirmation under a profile with `max_concurrent_children: 1`.
