# Workflow proposals: software factory, experiments, research laboratory

Status: **proposed** (Deliverables E, F, G). They extend the existing hermeslab workflow templates, task schema ([runtime interfaces](../runtime-interfaces.md)) and modes. They do not replace them.

## 1. Software factory (Build mode) — first flagship

### Stages and reuse
| Stage | Output | Reuse first | Hermes-Lab adds |
|---|---|---|---|
| S1 Product definition | objective, functional/non-functional requirements, scope, **acceptance criteria**, target, constraints | Spec Kit `specify` template (and its clarify step) | acceptance criteria become executable checks (S7) |
| S2 Reuse investigation | candidate libraries/templates, licences, security notes, build needs | Hermes web/arxiv tools; blueprint registry | licence + Windows check rules |
| S3 Architecture | components, interfaces, data model, test strategy | Spec Kit `plan` template + constitution (project principles) | blueprint selection |
| S4 Task graph | DAG with scope, inputs, outputs, **allowed files**, deps, completion criteria, tests, strategy | Spec Kit `tasks`; Hermes Kanban `decompose` (alternative) | maps to `task.json` steps (`depends_on`) |
| S5 Implementation | changes per task | Hermes agent; worktree-isolated delegation for independent tasks (CAID pattern) run **sequentially** on one engine | allowed-files enforcement, budgets |
| S6 Integration | merged tree | git merge by the coordinator; `agent-merge-conflict-arbiter` skill as reference | interface and regression checks |
| S7 Verification | acceptance report | pytest/Ruff/type check/Playwright/build | **spec self-check**: each requirement → a check written *before* implementation, held by the verifier, not editable by the implementer |
| S8 Delivery | source, reproducible build, install/user docs, limits, acceptance report | blueprint docs scaffolding | `deliverables/`, `apply` stays explicit; no external deploy without approval |

**Lightweight vs comprehensive spec.** Use the full S1–S4 only when ≥ 2 of these hold: more than about 3 files, more than one component, a new external dependency, a user-facing interface, or an estimated time above about 30 min. Otherwise, use a one-paragraph spec plus acceptance checks (Engineer mode). This keeps trivial work out of the ceremony.

**Directly addresses the known failure.** The 11/13 hidden-check misses came from spec rules that visible tests did not cover ([release readiness](../release-readiness.md)). S1 acceptance criteria → S7 independent checks is exactly the "spec self-check" next step. Prioritise it (backlog WP-02).

### Blueprints
A curated library of validated starting points reduces generated boilerplate. Each blueprint records its use cases, pinned dependencies, licence, native-Windows status, build, test and deploy commands, known limits, security notes and a reference implementation. A blueprint enters the library only after a scratch build and its tests pass on this machine (level A).

| Blueprint | Candidate stack | Priority |
|---|---|---|
| Python app / CLI | uv, pytest, Ruff | P0 (matches current held-out tasks) |
| Backend API | FastAPI, Pydantic, SQLite, httpx tests | P1 |
| Simulation | NumPy, SciPy, SimPy, pytest + property checks | P1 (Domain 4) |
| Research framework | Jupyter/py scripts, Pandas, Matplotlib | P2 |
| Web app | Vite, React, Playwright | P2 (Node toolchain + browser download: authorisation) |
| Desktop app | PySide6 (Python-only) or Tauri (Rust toolchain) | P3 |
| Obsidian plugin | official sample plugin, TypeScript | P3 |
| Documentation | Markdown, MkDocs, Pandoc | P2 |

Selection process: the user's target, then the smallest stack that meets the non-functional requirements, then an existing blueprint, then a new blueprint candidate (needs a scratch validation). Hermes' `/blueprint` is a different thing (cron automations). Do not conflate the two.

## 2. Generalized experiment contract (Experiment / Optimize modes)

Method source: Autoresearch (`program.md`). It runs a fixed baseline first; edits only the permitted file(s); runs each experiment in a fixed time budget; parses one metric; keeps the commit on improvement and resets otherwise; logs every attempt (`keep|discard|crash`) to an untracked TSV; and treats the evaluator as read-only. Generalized for Hermes-Lab with two deliberate changes: **no "never stop"** (budgets and the supervisor end runs), and **the evaluator runs outside the candidate's control**.

### Contract (`experiment.json`, proposed)
```json
{
  "schema": "hermeslab.experiment/1",
  "id": "exp-…", "parent": null,
  "question": "…", "objective": {"metric": "wall_s", "direction": "minimize"},
  "hypothesis_space": "free text the proposer may explore",
  "baseline": {"ref": "git sha or path", "hash": "sha256"},
  "permitted_paths": ["src/solver.py"], "prohibited_paths": ["eval/**", "data/**"],
  "fixed_conditions": {"inputs": "data/v1", "seeds": [1,2,3], "env": "uv.lock sha256"},
  "evaluator": {"command": ["python","eval/run.py","{candidate}"], "hash": "sha256", "timeout_s": 300,
                "correctness_gates": ["tests pass", "max_abs_err <= 1e-9"], "primary": "wall_s", "secondary": ["peak_rss_mb"]},
  "repeats": 3, "acceptance": "median improves by >= 2% and all gates pass on all repeats",
  "budget": {"iterations": 20, "wall_s": 3600, "inference_requests": 60, "ram_gib": 4},
  "search": "sequential | tree | evolutionary | optuna",
  "retention": "best + all receipts", "stop": ["budget", "3 consecutive crashes", "target reached"],
  "approval": "none inside budget; any path outside permitted → stop"
}
```
### Ledger (per candidate, append-only `ledger.jsonl` + human `results.tsv`)
Records candidate id, parent, diff hash, source hashes, config, environment, evaluator hash checked before and after, raw metric per repeat, gate results, resource use (from the supervisor), status `keep|discard|crash|invalid`, reproduction status and the acceptance decision.

### Cycle
Baseline (always run first, ≥ repeats) → proposer (LLM via broker, *or* Optuna for numeric spaces) → candidate in a disposable worktree → sandboxed evaluator → gates → keep/discard → ledger → next. Tree search (AIDE-style drafts/debug/improve) and evolutionary search (OpenEvolve MAP-Elites with `evaluate(program_path)`) are `search` strategies added only after the sequential loop shows diminishing returns.

### Anti-gaming
- Evaluator files and data are read-only and hash-pinned. A hash mismatch makes the candidate `invalid`.
- The candidate diff must touch only `permitted_paths`. The check is deterministic.
- Correctness gates always run before the metric counts.
- Promoting the best candidate requires a fresh-seed re-run (the reproduction gate).
- The proposer never sees hidden evaluation inputs, only metric summaries and designated counterexamples.

### First targets (cheap, local, no new models)
1. Hermes-Lab itself: optimise a pure-Python hot path (e.g. BM25 context retrieval) for wall time, with the existing tests as the gate.
2. Strata flag sweeps (CPU workers, RAM budget) with Optuna as proposer. This replaces ad-hoc P0-01/P0-02 trials and uses the supervisor as resource gate. It runs inference, so it must hold the lease.

## 3. Research laboratory (Research mode)

**Phases** (adapted from Agentic Scientist; run as sequential logical roles on one engine):
1. **Question & scope.** The human sets the question, baseline and rubric, as Sakana also requires.
2. **Retrieval.** Hermes `arxiv`, web and `grounded-citations` skills. Store sources with URL, date and hash.
3. **Organization.** A claim ledger: each claim carries its source, quoted span location and evidence level (A–E).
4. **Gap & hypotheses.** Generator → critic → ranker roles in the Co-Scientist style. A tournament is optional and bounded.
5. **Computational reproduction.** Hand off to the Experiment contract.
6. **Synthesis.** A report that separates existing evidence, hypotheses, observations, interpretations, speculation, replications and negative results.
7. **Review.** Automated checks (every claim cites a ledger entry; every number traces to a receipt), then **human review** for novelty, validity and interpretation.

**Rules.** Passing computational tests does not establish novelty or publishability. A paper draft keeps provenance and uncertainty, and discloses agent contribution. No submission or publication without an explicit user action.

**What not to copy.** Agentic Scientist runs agents with `--allow yolo` inside Docker. Hermes-Lab keeps approvals, uses the native job-object sandbox and runs execution phases under the Experiment contract budgets.
