# Adoption plan: from research to small verified capabilities

Date: 2026-12-06. Status: proposed research. This plan supplements existing [strategic backlog](../../strategy/backlog.md) and [optimization roadmap](../../research/architecture-optimisation/implementation/roadmap.md); it is not a replacement schedule, approval to run experiments or a new ADR. Use stable local IDs CAP-Axx for research opportunities and map to existing WP/OPP/EXP before implementing. No training.

## 1. Engineering principles

- Configure and reuse installed components before new dependencies.
- One owner per concern: daemon for physical inference; verifier for acceptance; runner for execution; Hermes for executive state; derived index for project evidence; optional tools stateless/on-demand where possible.
- Keep the core lean. A tool is not necessarily a service. Prefer stdlib / existing CLI → method/skill → pinned library → bounded subprocess → external service only if necessary.
- Non-neural computation bypasses the inference broker; deterministic work may overlap only within existing CPU/RAM/storage policy. Neural workers serialize.
- Preserve task/evidence interfaces and existing security boundaries; sandbox before autonomous execution. No cloud inference, no raw storage, no expert pruning, no duplicate model weights, no unapproved install/download, no training.
- Default deny network/private data sharing and external mutations. Network-read literature retrieval is a separate permission, not carte blanche for inference or disclosure.
- Preserve original model artifacts; skills, prompt candidates and configurations are versioned and reversible. Never self-modify approval/safety/evaluation policy.

## 2. Capability contracts (proposed, not schema changes)

Extend existing task and receipt interfaces rather than inventing another scheduler. Every optional integration should provide a capability declaration: ID, version/revision, operation, input/output schema, permission requirements, declared resource ceiling, deadline, available/unsupported status, owner, cleanup policy, and evidence emitted. A task selects capabilities by allowlist, not by arbitrary package install. Python direct call or existing skills/CLI preferred; MCP only when interoperability warrants it. If the current contract is adequate, add no new abstraction.

| Boundary | Inputs | Outputs | Guard |
|---|---|---|---|
| Search/index | workspace/source IDs, query, token budget | ranked source spans, hashes, score | path allowlist, no secrets, deterministic |
| Document ingestion | local source ID, parser profile | normalized document, pages/spans, warnings | read-only bounded parser, rights and hash |
| Source retrieval | approved query, network permission | bibliographic IDs, date, metadata, permitted URLs | no private data, rate limits, cached evidence |
| Computation | typed numeric/data parameters, seed | results, plots, environment receipt | fixed units, limits, independently checked |
| Edit worker | scoped worktree, task, allowed files, budget | proposed patch, logs, stop reason | containment, no implicit source apply |
| Model request | capability/model alias, immutable prefix, task/step | result + usage/time/cache receipts | one broker/lease, deadlines, local only |
| Verification | immutable requirements, candidate, tests | accept/reject/needs-review + evidence | evaluator outside candidate control |
| Skill/optimizer | verified examples, candidate text, fixed evaluator, budget | proposed version, comparative receipt | no model-weight updates or policy mutation |
| Automation | explicit target, read/write scope, action | observed result, audit receipt | authorization, wrong-target rejection, rollback |
| Delivery | accepted output, template, output format | rendered artifact or patch + reproduction | no external publish/apply without approval |

These are design boundaries, not a mandate for separate APIs or files. The implementation agent must inspect current code and coordinate schema changes with owners. Stable prefix key includes actual model/tokenizer/template/runtime/profile/tool schema and ordered prompt bytes; invalidate on changes. Keep secrets and private model transcripts out of committed receipts.

## 3. Prioritized integration opportunities

P0/P1 are investigation priorities, not authorization to execute. Gates use existing safety policy plus predeclared task-specific metrics. Suggested relative targets are research hypotheses, not promised gains.

| ID | Domain / gap | Candidate and smallest next step | Decision gate / rollback | Existing work |
|---|---|---|---|---|
| CAP-A01 P0 | C12: execution containment and lifecycle | Retain supervisor, lease; use R11 MXC/Codex/DSH restricted-token reference; synthetic denial/cleanup fixtures | No unapproved access; all safety and portable tests pass; if partial, keep supervised only; revert experimental profile | WP-09 / R11 / roadmap Phase 0 |
| CAP-A02 P0 | C10/C11: provider and executive correctness | Effective Hermes profile test including auxiliary/goal/delegation calls against local stub | No non-loopback, no simultaneous engine, no duplicate state, fail-closed; restore prior profile | WP-01 / OPP-18 |
| CAP-A03 P0 | C02: requirement coverage | Prederive independent spec checks; Hypothesis for invariant fixture | Detect known mutants and prior hidden misses, no false accept; no candidate access to evaluator; remove optional library if no benefit | WP-02 |
| CAP-A04 P0/P1 | C06: repeated context | stdlib SQLite FTS5 availability, hash-keyed source spans, existing character selector comparator | Better recall@same token budget with bounded memory/index time; drop derivative index | OPP-14 / R09 |
| CAP-A05 P1 | C02: code localization | Aider repo map method + tree-sitter; ast-grep as optional deterministic tool | Improve required-symbol recall and bounded patch correctness; fallback to existing search | OPP-14/19 |
| CAP-A06 P1 | C01: build from spec | Spec Kit templates, validated Python CLI blueprint, no extra planner | Small scratch build accepted on independent functional spec, less unnecessary ceremony; revert template | WP-03/10 |
| CAP-A07 P1 | C11: reliable structured outputs | Verify installed engine grammar/schema flags; strict existing schema validator, Pydantic only if needed | Format AND semantic correctness, unauthorized args rejected, retry/time gain; revert grammar | R06/R07 |
| CAP-A08 P1 | C11: prompt reuse | DeepSeek stable section/event method; use existing Strata/InferSSD prefix capability | Exact request identity, cached token evidence, lower median verified wall time; disable cache/restore profile | ADR-027 proposed / OPP-02/07 |
| CAP-A09 P1 | C05: fixed evaluation loops | Autoresearch method; Optuna numeric search on pure software fixture | All candidate outcomes retained, evaluator unchanged, repeatable accepted improvement or explicit none; remove adapter | WP-05/11 |
| CAP-A10 P1 | C03/C07: document pipeline | Compare native text extraction and MarkItDown, Docling only for complex failures | Source-span/table accuracy, malformed input denied, resource budget; keep simplest parser | WP-15 / research mode |
| CAP-A11 P1 | C03: source and claims ledger | PyAlex metadata + DOI dedup + local source IDs; PaperQA2 cited synthesis method | Exact citation support, no fabricated references, known missing-answer behavior; network opt-in; retain raw ledger | WP-15 |
| CAP-A12 P1 | C11: skill/prompt optimization | Existing Hermes skills + Agent Skills format; manual prompt variants then GEPA only if justified | Held-out verified benefit after counting search cost; no policy changes/weight training; rollback to last reviewed skill | R08 / experiment contract |
| CAP-A13 P1/P2 | C04/C08: scientific/data blueprints | Existing scientific libraries; DuckDB vs SQLite/Python; SALib only for sensitivity | Known analytic/SQL results, reproducible seed, bounded RSS/temp writes; no new service | WP-10 / simulation blueprint |
| CAP-A14 P2 | C09: browser and native UI automation | Playwright local test fixture; pywinauto only for apps without API | Wrong target fails, actions scoped, no credential exposure, cleanup; disable tool | Workflow blueprint |
| CAP-A15 P2 | C07: reproducible reports | Pandoc/Manubot citation build; document library if format demanded | Render/parse output and check numbers/source IDs; preserve Markdown baseline | Research / productivity |
| CAP-A16 P2 | C02/C11: alternative worker overhead | Compare terminal-lean Hermes, deterministic direct and adapted DeepSeek minimal (or other candidate) on same model, context and permissions | Require meaningful verified latency improvement (suggest 20%), no correctness/security regression, total RAM/maintenance budget; otherwise method-only | WP-12 / R08 |
| CAP-A17 P2 | C06: semantic retrieval | sqlite-vec only after documented FTS failures, explicit offline embeddings | Higher recall at equal prompt budget, measured overhead below benefit; delete derivative index | OPP-14 |
| CAP-A18 P2 | All: evaluation interoperability | Inspect AI export adapter; OpenTelemetry local correlation concepts | Exact same verdict as original receipts; no new external telemetry; remove adapter | RIEF / WP-06 |
| CAP-A19 P2 | C05: complex program search | OpenEvolve/AIDE method only after sequential fixed evaluator plateau | Better result at equal bounded budget, independent acceptance, no unreviewed execution; revert proposer | WP-14 |
| CAP-A20 deferred | C06/C11: additional memory/agent frameworks | Letta/Graphiti/Cordis concepts; demonstrate unresolved gap first | Reject if duplicates Hermes state or adds service without measurable value | ADR-015/016/024 |

Before any runtime work, reconcile actual accepted ADRs and current main/branch status. Use existing safety phase as prerequisite; no new live optimization runs authorized here. If a chosen opportunity is already implemented, verify it rather than duplicating.

## 4. Smallest integration trials

Each should begin with a fixed fixture and baseline. Example trial design (proposed):
- T1 (offline): requirement coverage using one correct pure-Python implementation, known mutants and independent invariant checks. Confirm failing mutant, passing reference, bounded generation, reduced counterexample. Do not expose hidden gate to candidate.
- T2 (offline): repository retrieval for 10–20 manually annotated queries across a multi-file fixture. Compare existing selection, lexical FTS and AST/rank; same token budget, report recall, precision, update latency, memory/disk. No inference needed initially.
- T3 (offline): parse a small rights-cleared corpus (plain text PDF, table, malformed file, local office document); compare lightweight and layout-aware extractors. Record page/span fidelity, unsupported cases, runtime and peak resource usage. No optional neural parser/download until approved.
- T4 (offline): validate fixed schema and tool permissions with malformed JSON, wrong enum, path escape, timeout and fake provider. No engine launches. Ensure all errors retain provenance and never become success.
- T5 (offline): test deterministic data/simulation blueprint (known aggregate/analytic invariant), seeded parameter search and independent evaluation. Count CPU/time/memory/storage. Candidate unable to modify acceptance. Reproduce final candidate fresh.
- T6 (offline stub, then authorized live): replay same messages through installed Hermes lean vs alternative serialization; count exact tokens/bytes, prefix stability and cancellation; if justified, supervised matched held-out tasks, same model and allowed tools. No default DSH full-access; verify native containment first. Record request/step timing and independent verdict.
- T7 (after safety, separately authorized): bounded prompt/skill optimization. Define target semantic metric, dev and held-out task families, fixed budget and baseline. Manual variants first, GEPA only on evidence. Store only reviewed instructions, never alter evaluator or weights; report optimization cost and per-task savings amortized over actual use.
- T8 (offline): use local mock browser/GUI/API fixture for read and approved write, wrong target and interrupted operation. No live third-party account. Require idempotency or explicit recovery for uncertain actions.

Use existing experiment/task receipt structures or proposed WP-05 contract; do not create an independent ledger format unless owner approves. Report baseline/candidate config hashes, input hash, exact software versions, tool count, prompt/decode tokens, model switching, wall time, peak RAM/VRAM, read/write counters with attribution, safety warnings, evaluator hash, correctness, cancellation/cleanup and limitations. Deterministic-only trials need not collect meaningless inference fields. Never confuse logical I/O with physical writes, configured context with occupied context, or candidate correctness with completed agent result.

## 5. Decision rubric

Mandatory gates: genuine gap, verified licence and dependency provenance, supported Windows execution, existing inference ownership preserved, no cloud inference or training, permission/security boundaries intact, independent acceptance and rollback. Failure of any gate → study/defer/reject, not compensated by a performance score.

For gated candidates, use evidence-based ordinal comparison:
- useful verified work/time (30%),
- correctness and reliability (25%),
- integration/maintenance cost (15%),
- resource footprint (15%),
- evidence quality (10%),
- reversibility (5%).

This weighting is a proposal, not an automated approval mechanism. Prefer Pareto improvements; do not score unknown evidence as proven. In an A/B, same workload and model, at least three repeats when practical, record all negative results. Use new held-out tasks for promotion, not tune on existing acceptance set. External reported gains are context, not expected performance.

## 6. Non-adoptions and future boundaries

- No model training on the laptop: no QLoRA/Unsloth/PEFT fine-tuning, RL, distillation or model-weight self-improvement. Using already trained local models remains a separately validated possibility.
- Do not replace Hermes with DeepSeek simply because it is modular. Do not run two executive/task authorities.
- No second inference manager/launcher; llama-swap concepts feed existing broker design.
- No permanent vector/graph/analytics/telemetry service without proven need. No full LangChain/LangGraph or Pydantic AI agent framework merely for typed outputs or DAGs. No automatic skill/plugin installs.
- Avoid heavy parsers, OCR, external embedding services and extra model downloads until a fixture proves a gap.
- Avoid unrestricted shell programs, developer-preview full-access profiles, unsandboxed generated code, or security workarounds.
- Do not build fully autonomous external communication, financial, medical, legal, deployment or publication workflows by default. High-impact uses require their own human review, authority, privacy and domain validation; capability availability is not permission.
- User-facing future expansions such as offline study tutoring, personal knowledge/wiki, multimedia transcription, GUI workflows and research collaboration should be thin blueprints/skills using these shared capabilities. They require separate candidate discovery (e.g. native offline speech/OCR tools) only when prioritized, not immediate dependencies.

## 7. Handoff

Start with existing [R01–R12 optimization](../../research/architecture-optimisation/README.md) and [strategic backlog](../../strategy/backlog.md). Integrator reviews this atlas against parallel development; choose CAP-A01–A04 as first investigations and map to current issues/work packages. No runtime changes, downloads or experiments were made in this research pass. All integration candidates and identifiers remain proposed. Preserve previous research, do not silently edit accepted ADRs, and request authorisation for live work or new dependencies. 
