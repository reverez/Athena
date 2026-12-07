# Hermes-Lab developer instructions

> **Current implementation priority (7 December 2026):** use the [foundation-first execution order](docs/strategy/foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29) before historical roadmap numbering. Preserve all existing release and safety gates.

Start with docs/README.md, docs/status.md and docs/roadmap.md. Read focused docs and exact experiment receipts as needed instead of loading the whole history. manifest.json and reports/development-journal.md record the latest known state; inspect live processes before editing or running inference.

Native Windows inference only, no WSL/Linux/Docker, cloud fallback, expert pruning, duplicate weights, unreviewed unrestricted generated code or weakened approvals. Keep work within Hermes-Lab and isolated profiles. Do not interrupt other agents or unrelated processes. Use supervised scripts, independent quality gates and bounded resources. Record actual flags, raw results and failures. Preserve evidence and update relevant docs, manifest and journal when milestones change.

Current suggested next work: realistic Qwen CPU-worker/prefill and stability investigation, lifecycle optimization and original held-out multi-file tasks. Architecture can evolve with evidence; use docs/decisions and docs/ideas rather than treating the current implementation as permanent.

Repository: Athena (github.com/reverez/Athena); this directory stays named Hermes-Lab for now. See AGENTS.md (shared agent rules) and docs/git-workflow.md (branches, worktrees, shared files, commits). Live inference only from this main checkout; models, runtimes, state, logs and raw experiment material are local-only and never committed (docs/reproducibility.md). No force-push; inspect staged files before every commit.
