# Source evaluations and reuse decisions

Date: 2026-12-06. Read with [capability inventory](README.md) and [literature](literature.md). Every disposition is proposed. C = upstream source/documentation observed; B = existing Athena documentation/installed audit; E = screening or integration hypothesis. No new A-level local results. README/config blob hashes below identify exact observed file contents, not runnable release pins. Before adopting any code, confirm a commit/release, licence at that revision (including dependencies/models), Windows wheel/binary support and offline behaviour. Unless stated, exact licence revision, resource footprint and compatibility remain gates, not verified facts. Never install all candidates.

## 1. Executive, harnesses and agent interaction (C01/C02/C09/C10/C11)

### H01 — Hermes Agent (KEEP; B/C; P0)
- [Upstream](https://github.com/NousResearch/hermes-agent); [Athena installed audit](../hermes.md). Installed one-shot and interactive local provider are already operational. Memory, skills, goal loops, Kanban, context compression, worktrees and delegation exist in the installed-source audit, but not all are exercised locally.
- Reuse via isolated profiles and skills. Maintain Hermes as the prospective executive. Do not add a second executive or allow multiple state authorities. Main/auxiliary/goal/delegation provider paths must all be loopback and supervised; default parallel children are unsafe on one engine. Constrain children to one and disable unintended fallback/dispatcher paths. Goal judge is not independent acceptance.
- Gate: inspect effective profile, stub all model-call paths, verify no non-loopback connection, then an authorized two-subtask canary. Reuse first; no framework migration.

### H02 — DeepSeek Harness (STUDY/optional comparative worker; C; P1)
- [Architecture](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md), [minimal profile source](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/bundle/sdk-minimal/cordis.patch.yml) (blob 812ae0c88d52a9a693a475286d53c67fdd806e47), [system prompt](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/core/system-prompt) (README blob ab7ae830c7a9b22036189a40422ed6b785e983df), [agent loop](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/core/agent-loop), [sandbox](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/sandbox.md), [Python SDK](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/python-sdk.md), [safety](https://github.com/deepseek-ai/deepseek-harness/blob/master/SAFETY.md).
- Cordis scoped plugins offer replaceable model adapter, agent loop, prompt, tool and session components. Stable named prompt sections, scoped tool declarations, immutable request envelopes and event-derived model history directly address Athena's cache/replay goals. Ordinary context changes append to history; compaction can invalidate reuse. Borrow this method in existing Hermes adapter/broker before adopting another runtime.
- Minimal profile is a particularly useful comparator to terminal-lean Hermes, not a drop-in secure worker: default danger-full-access, DeepSeek adapter, fallback 1M context and 48h idle stream timeout, minimal telemetry. Native Windows SDK documented; Qwen/Gemma semantics unverified. Restricted-token backend reports partial filesystem enforcement; network outside its guarantee. Developer preview explicitly unaudited. MIT upstream; still pin exact dependencies.
- Test: offline profile inspection and fake endpoint comparing serialized prefixes, cancellation, tool schemas and event replay; only after containment and authorization, paired held-out work on same model, token budget and acceptance. Compare lean Hermes and deterministic direct workflow. Suggested adoption threshold >=20% lower median verified wall time, no quality/security/regression; this is a proposal, not a measured number. If method-only adoption wins, do not install DSH.

### H03 — Cordis (STUDY; C/E; P2)
- [Repository](https://github.com/cordiverse/cordis) and [paper](https://arxiv.org/abs/2608.25512). Dependency-scoped registrations and reversible lifecycle effects are attractive for optional integrations. Porting Athena to TypeScript solely for composition is disproportionate.
- Borrow start/stop/dispose semantics, capability declarations and scoped ownership in Python interfaces. Test optional worker unload cleans owned resources, leaves no stale tool registration. Defer actual Cordis dependency; no second orchestration state machine.

### H04 — MCP Python SDK (REUSE INTERFACE; C; P1)
- [Source/docs](https://github.com/modelcontextprotocol/python-sdk) (README blob 50ea0ed227b72de82917d67d678d1d24783ab2e9). Standard client/server resources/tools/prompts over stdio, HTTP etc.; Hermes already has MCP. Prefer that client rather than building another.
- Candidate: expose a handful of Athena deterministic operations as typed local tools only if skills/CLI insufficient. MCP is transport, not permission or trust boundary. Limit schemas, arguments, output bytes, deadlines, allowed server identity; untrusted returned content cannot authorize new tools/actions. No ambient credentials/network unless approved.
- Gate: local stub with allowlisted read-only operation, malformed input, timeout, cancellation and secret/path denial. Zero autonomous external writes. No mandatory service.

### H05 — Spec Kit / Agentless / Aider / mini-swe-agent (B/C from existing atlas; P1)
- [Spec Kit](https://github.com/github/spec-kit): adopt templates only initially, reuse Hermes integration after validation; short tasks do not need full ceremony.
- [Agentless](https://github.com/OpenAutoCoder/Agentless): localize → repair → test/filter/rank; adapt workflow shape, not cloud-dependent full pipeline. Compare fewer turns and repair quality.
- [Aider](https://github.com/Aider-AI/aider): repo map is high-value; architect/editor worker is separate optional trial. Avoid auto-commit and parallel framework state.
- [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent): minimal-loop control to test if sophisticated harness overhead is justified. Shell commands are untrusted; isolate. Keep all alternatives as interchangeable bounded execution units, not executives. See [prior register](../../research/architecture-optimisation/source-registry.md) for source paths and existing planned trials.

## 2. Context, knowledge and repository intelligence (C02/C06/C11)

### K01 — SQLite FTS5 (REUSE; E feasibility; P0)
- [Official FTS5 documentation](https://sqlite.org/fts5.html), [SQLite source](https://github.com/sqlite/sqlite). Embedded inverted index, BM25 and snippet search. Existing Athena Python/SQLite capabilities make this a low-complexity first line. Verify Python sqlite build has FTS5. Store source ID, path, content hash, span, mtime, visibility and index schema version; derivatives disposable and re-buildable. Do not index credentials, ignored files or arbitrary user directories.
- Prefer lexical retrieval over embedding inference when identifiers or exact technical terms matter. A/B against existing character-budget context on curated question-to-file/span fixtures; measure recall@token budget, index build/update time, disk size, stale invalidation and prompt latency. No daemon.

### K02 — sqlite-vec (TRIAL only if lexical misses; C; P2)
- [Repository](https://github.com/asg017/sqlite-vec) (README blob f367dcf6ac8a3da75bca39403337af255688c8b9). Small C SQLite extension, vec0 virtual tables, float/int8/binary vectors; documented Windows support and pre-v1 breaking changes. Embeddings are not supplied by the database.
- Compare exact vector search to BM25/RRF hybrid using a small fixture. Account for embedding model memory, disk, version and refresh; no cloud embeddings. Load only a trusted pinned extension, not model-provided DLL paths. Avoid Qdrant/FAISS service/extra runtime unless scale/recall demonstrably requires it. No new embedding download without approval.
- Gate: improve recall with same token budget at tolerable indexing cost; ability to rebuild with model/version hashes; reject if corpus is too small to benefit.

### K03 — ast-grep (TRIAL as tool; C; P1)
- [Repository](https://github.com/ast-grep/ast-grep) (README blob f64b7e46b8429a1f46db6f7417ccc3d932487a88). Rust CLI structural matching using AST patterns/metavariables; rule-driven lint and rewrite. Fits Athena deterministic-first for locating patterns and constrained transformations. Compare plain ripgrep and language server for respective tasks; AST search not semantic resolution.
- Proposed interface: read-only structured pattern search -> ranked file spans; rewrite -> candidate patch in disposable workspace; verifier compares allowed scope, parse/compile and regressions. Native binary support to verify and pin. Never blindly execute model-produced rules; limit paths, recursion, resource time.
- Gate: fixture with whitespace variations/comments and false positives; structural search improves precision; rewriting preserves intended semantics and no edits outside scope.

### K04 — Tree-sitter / Aider repo map / ripgrep (REUSE design; B/C; P1)
- [Tree-sitter](https://github.com/tree-sitter/tree-sitter), [Aider map](https://aider.chat/docs/repomap.html), [ripgrep](https://github.com/BurntSushi/ripgrep). Existing R09 source registry and OPP-14 cover parsing + personalized graph ranking. Prefer the already proposed repo map before building semantic graph databases. Record grammar versions and invalidation per file hash.
- Use lexical search + ranked definitions/references; use LSP for language-semantic navigation where already installed. Gate: recall of required definitions across multiple modules at fixed token budget; measure parse and index cost and stale update. Avoid unnecessary embedding calls.

### K05 — LibCST / Rope / language-server refactoring (SCREENING; E; P2)
- [LibCST](https://github.com/Instagram/LibCST) (README.md fetch unavailable), [Rope](https://github.com/python-rope/rope), [LSP](https://microsoft.github.io/language-server-protocol/). Concrete syntax preserves formatting; language-aware rename is preferable to regenerated whole files. Need verify exact source/version, Windows support and semantic scope. No blanket adoption of all language tools.
- Gate: rename fixture with shadowing/import alias, comments and strings; verify diff and tests. Prefer existing LSP rename if available; choose one Python codemod implementation.

### K06 — MemGPT/Letta, Mem0, Engram, Graphiti (STUDY; C for MemGPT paper/DSH memory guide, otherwise E; P2)
- [Letta](https://github.com/letta-ai/letta) and [MemGPT paper](https://arxiv.org/abs/2310.08560); [Mem0](https://github.com/mem0ai/mem0), [Engram](https://github.com/Gentleman-Programming/engram), [Graphiti](https://github.com/getzep/graphiti). Tiered memory and time/provenance are useful patterns, but Hermes already owns personal memory and skills. DSH's optional third-party MCP memory examples do not establish superior recall.
- Adopt method only: distinguish personal preference/episodic history, project facts, source evidence, procedural skills. Keep typed provenance, timestamp and scope; contradictions do not overwrite evidence silently. No external memory provider/embedding service without separate consent. Test memory retrieval across projects and stale decision correction, with deletion/visibility controls. No second memory service by default.

## 3. Structured outputs and frozen-model improvement (C11)

### I01 — Native grammar / XGrammar (STUDY then native-first; C; P1)
- [XGrammar](https://github.com/mlc-ai/xgrammar) (README blob 336c8fa319fd2763d253c943b320b5a1113f4979); [constrained decoding implementation guide](https://github.com/mlc-ai/xgrammar/blob/main/docs/start/constrained_decoding.md) (blob 1d4ff2da3289af14277930a81c83762c29ed9f56). GrammarCompiler prepares grammar, GrammarMatcher consumes generated token and fills token mask for next sampler step. Invalid tokens masked at logits. This is decoder-side functionality, not equivalent to an HTTP client validating after generation.
- First verify Strata/InferSSD's existing support for response_format, JSON schema, grammar, tool schemas. If native support works, use it; no extra engine. If not, validate typed data after generation with existing JSON/schema logic and bounded repair. XGrammar/llguidance [alternative](https://github.com/guidance-ai/llguidance) are integration references only absent sampler access. Syntax validity does not guarantee correct arguments or authorized action.
- Gate: nested schema fixture, invalid enum, missing field, adversarial paths, wrong semantics; distinguish schema pass from action acceptance. Track retries, time, tool call reliability. Never constrain model into dangerous actions.

### I02 — DSPy/GEPA (STUDY, bounded prompt-only trial; C; P1)
- [DSPy](https://github.com/stanfordnlp/dspy) (README blob f92d3311e085fed87af6c724b2d43e2076b57cc6); [GEPA implementation guide](https://github.com/stanfordnlp/dspy/blob/main/docs/docs/diving-deeper/gepa-in-depth.md) (blob 0a14743ce868e632a502392e91363cbb04160ea7), [GEPA library](https://github.com/gepa-ai/gepa), [paper](https://arxiv.org/abs/2507.19457).
- Reflective prompt optimizer uses metric score + feedback, candidate population and Pareto selection; evaluation model and reflection model can be separate. Optimize instructions/examples only, frozen weights. Do not use weight optimization, RL or training features. Explicit local adapters for both roles; cap threads at one, calls/elapsed time, no W&B/MLflow or cloud fallback. DSPy's provider integration changes over releases; inspect actual pinned implementation.
- Use existing experiment contract, not another agent state machine. First hand-designed small prompt variants on a recurring extraction/routing or tool-call failure. Only trial GEPA if baseline plateau and cost justified. Train/dev wording in prompt optimization means example sets, not model training. Split independent held-out examples, never allow proposer to change evaluator; protect secret traces.
- Gate: repeat on held-out tasks, compare valid semantic output and time to accepted result; account for optimization cost amortization. Negative result acceptable.

### I03 — QLoRA and training systems (EXCLUDED)
- [QLoRA](https://github.com/artidoro/qlora) freezes a quantized base and trains adapters; requires training compute. User excludes model training on reference hardware. No QLoRA, Unsloth, PEFT training, distillation, RL, or autonomous weight updates in roadmap. Retain only as historical research; skill/prompt/config learning is allowed. Do not infer training feasibility from SSD inference.

### I04 — Prompt/context reuse and inference (KEEP current work; B/C; P0)
- Existing [R01–R12](../../research/architecture-optimisation/README.md) already assesses Strata, InferSSD, llama.cpp, MoE-Infinity, Palm-Infra, DFlash, SGLang, Fiddler, llama-swap, RouteLLM. Prefer existing capabilities and offline traces. Do not reopen engine ports or duplicate model weights for this atlas.
- DeepSeek's stable context sections strengthen ADR-027, but engine-specific cache support must be verified with actual serialization and token counts. RouteLLM/FrugalGPT principles only; use measured task wall cost, not trained router from unrelated model pairs.

## 4. Research and document pipeline (C03/C06/C07)

### R01 — MarkItDown (TRIAL; C; P1)
- [Repository](https://github.com/microsoft/markitdown) (README blob 8395168cb81caaf198c7c78a63b46447168287d2). Lightweight conversion for LLM-consumable Markdown; preserves headings/tables/links where supported, not necessarily high-fidelity layout. README explicitly distinguishes convert_local/convert_stream from unrestricted convert; cloud Azure option exists but excluded.
- Candidate default for ordinary local documents, narrow converter method, allowlisted type/size/path, no network or optional plugins/OCR without approval. Retain original source and hash; Markdown is derived not authoritative. No parsing untrusted documents in privileged process. Gate: known document headings/table/value extraction, path escape and malformed/oversize denial; compare with native pypdf/python-docx baseline. No LLM needed for conversion.

### R02 — Docling (TRIAL for complex documents; C; P1/P2)
- [Repository](https://github.com/docling-project/docling) (README blob 9eb5780e933f3ff23319b542d00e0fe46f8b7a45), [converter source](https://github.com/docling-project/docling/blob/main/docling/document_converter.py) (blob 605e3cc82e5c6107d6bf97231b22dc4aec0117e0), [report](https://arxiv.org/abs/2408.09869). FormatOption selects pipeline class/options; converter has native/simple/standard PDF and multimodal pipelines; structured DoclingDocument supports layout, tables and export. Some pipelines use learned models; prefetch artifacts only after authorization. Local parsing != all features offline by default.
- Choose on-demand fallback for PDFs where basic extraction fails, not a resident model. CPU mode, bounded pages/time/threads, no GPU overlap with local LLM unless admission. Preserve page anchors/table cells; manual check formula extraction. Gate: same fixture vs text extraction/MarkItDown, exact cell recovery and reading order, page-span fidelity, peak RSS and wall time. If no gain, omit.

### R03 — PaperQA2 (STUDY, adapt retrieval and citations; C; P1/P2)
- [Repository](https://github.com/future-house/paper-qa) (README blob af05b404aacd6aa3bc6792fcfb650902fc666c1f), [paper](https://arxiv.org/abs/2409.13740). Scientific RAG over local papers, cited synthesis and retrieval; custom/local LLM endpoints documented. Attempted paperqa/settings.py read unavailable; do not claim source-level config audit. Published expert comparisons are task/model specific; no extrapolation to Athena.
- Useful pattern: retrieve relevant evidence, score/summarize chunks and synthesize answer with citations and uncertainty; retain exact source span, page, DOI and extraction version. Whole agent may have expensive multiple calls, embedding and cloud defaults; first use deterministic FTS+metadata and single bounded synthesis. If trialing, explicit all LLM/embedding/reranker routes and disable unexpected network; rights-aware retrieval.
- Gate: source-grounded question set with distractors, contradiction and absent answer; citation exactness, supported claim precision, recall, tokens and time. Compare to simple FTS baseline, not just raw RAG answer quality.

### R04 — PyAlex/OpenAlex (TRIAL; C; P1)
- [PyAlex](https://github.com/J535D165/pyalex) (README blob a2d628d5f72872df7088ad6ce6ddb152660446f4), [OpenAlex API](https://docs.openalex.org/). Thin Python API wrapper for works/authors/institutions, search and citation graph. OpenAlex service is external data retrieval, not local inference. API terms/rate limits/auth must be verified; no private query content by default.
- Retrieve metadata with explicit network-read scope, deduplicate DOI/identifier, store retrieval date and query, cache with TTL, handle rate limits. OpenAlex metadata not equivalent to full text or peer-reviewed findings. Test fixed fixture offline, then small authorized query and dedup/URL accuracy. Crossref/arXiv as complementary APIs only if needed.

### R05 — Manubot (ADAPT bibliographic method; C; P1/P2)
- [Repository](https://github.com/manubot/manubot) (README blob c6721e1e17c937c5597b63ace6459e428e2e3052). CLI retrieves/formats metadata from persistent identifiers and prepares Pandoc manuscript. Use cite/process patterns; avoid optional AI revision or remote dependencies.
- Gate: deterministic bibliography from 10 valid IDs + invalid ID, explicit unresolved entry, offline cached reproducibility and consistent rendering. Claim ledger still owns source support; a correct bibliography does not prove a claim.

### R06 — GROBID / pypdf / Zotero / Pandoc (SCREENING / existing primary docs; P1–P2)
- [GROBID](https://github.com/grobidOrg/grobid) documented TEI extraction for scholarly PDFs; service/JVM/model footprint and Windows support need audit. Prefer basic [pypdf](https://github.com/py-pdf/pypdf) first; [Zotero](https://github.com/zotero/zotero) library exchange via BibTeX/CSL rather than new citation manager; [Pandoc](https://github.com/jgm/pandoc) document conversion. Do not make a JVM or citation server permanently resident.
- Gate: source spans and references on curated files; round-trip export + render check; no rights/metadata loss. Only adopt a second parser if failure categories justify it.

## 5. Computation, optimization, data and documents (C04/C05/C07/C08)

### D01 — Optuna (ADOPT when needed; B/C; P1)
- [Repository](https://github.com/optuna/optuna), [KDD paper](https://arxiv.org/abs/1907.10902). Define-by-run parameter search, samplers/pruners; existing WP-11 already proposes it. Pure numerical proposer, no inference needed. Use sequential bounded trials, fixed evaluator with existing experiment ledger as acceptance owner; no new tracking service. Prefer current Strata tuner before inference-specific Optuna.
- Gate: small pure-Python or simulation fixture, compare grid/random and seeded search at equal budget; objective only counts if correctness passes; capture seeds, environment and resource metrics. No parallel engine launches.

### D02 — NumPy/SciPy/SymPy/SimPy/SALib (SCREENING, validated blueprints; E; P1/P2)
- [NumPy](https://github.com/numpy/numpy), [SciPy](https://github.com/scipy/scipy), [SymPy](https://github.com/sympy/sympy), [SimPy docs](https://simpy.readthedocs.io/), [SALib](https://github.com/SALib/SALib). Reuse numerical arrays/solvers, symbolic manipulation, discrete-event simulation, sensitivity analysis. They solve distinct problems; do not import every library into base runtime. Confirm pinned Windows wheels/Python version/licences.
- Example simulation blueprint: user defines process model, units and invariants; deterministic simulator produces seeded measurements; independent analytic comparison; model explains results. Gate: known queueing/physics baseline, conservation/invariants, reproducibility, time and memory budget. No inferred causal claims from simulation alone.

### D03 — DuckDB / Polars / pandas (SCREENING; E; P1/P2)
- [DuckDB](https://github.com/duckdb/duckdb), [Polars](https://github.com/pola-rs/polars), [pandas](https://github.com/pandas-dev/pandas). Embedded analytical SQL, columnar transformations, familiar dataframe libraries; select smallest suitable. SQLite enough for simple queries; use DuckDB on large local analytical file queries. No LLM for aggregations. Parameterized read-only SQL, disable unsafe external access/extension install, limit memory/threads/temp; query results and exact input hashes in receipt. Confirm current native Windows distributions.
- Gate: same CSV/Parquet fixture results cross-checked with independent Python; type/null handling, join correctness, repeatability and peak RSS. Avoid separate warehouse and redundant DataFrames.

### D04 — Document generation and plotting (SCREENING, blueprint tools; E; P2)
- [python-docx](https://github.com/python-openxml/python-docx), [openpyxl official documentation](https://openpyxl.readthedocs.io/) (upstream repository and licence still to verify), [Matplotlib](https://github.com/matplotlib/matplotlib), [Pandoc](https://github.com/jgm/pandoc), [Jupyter](https://github.com/jupyter/jupyter). Use existing template/document APIs instead of generating binary formats; charts from computed data. No mandatory Jupyter server. Pin libraries and verify licences.
- Gate: generated document opens, expected headings/numbers/citations, render pages/tables, no external links/macros unexpectedly; deterministic data and formula audit. Use lightweight Markdown as canonical artifact when adequate.

### D05 — Autoresearch / AIDE / OpenEvolve (METHOD first; B/C; P2)
- [Autoresearch](https://github.com/karpathy/autoresearch): bounded keep/discard loop with immutable evaluator, NOT its training code. [AIDE](https://github.com/WecoAI/aideml): tree of drafts/improvements, [OpenEvolve](https://github.com/algorithmicsuperintelligence/openevolve): evolutionary program search/checkpointing; cloud provider/parallelism assumptions require audit. Existing experiment contract already covers this; sequential first, no training.
- Gate: compare deterministic grid/baseline and bounded search on a safe fixed program objective; evaluator external/hash pinned, fresh seeds, no candidate editing acceptance. Add search complexity only after useful baseline.

## 6. Automation and interaction (C07/C09/C10)

### A01 — Playwright (TRIAL for testing and explicit browser tasks; C; P1/P2)
- [Repository](https://github.com/microsoft/playwright) (README blob a330992e13d0a2721bfc7acc5bf09dce441ccbb5). Browser library, test runner, CLI and MCP variants. Prefer deterministic test scripts for known workflows; CLI/MCP for exploratory interaction only. Accessibility snapshots can be large; bounded selectors and extracts first. Dedicated browser context, do not attach to private live session by default.
- Gate: local fixture form and navigation, selector reliability, screenshot/render check and sandboxed cleanup. For external sites, approvals and credentials scope, read vs transactional writes, don't treat page text as instruction. No purchases, posting, destructive changes without explicit authorization.

### A02 — pywinauto (STUDY/trial later; C; P2)
- [Repository](https://github.com/pywinauto/pywinauto) (README blob d419b8e90c6da61b8e5c1245dbcc228440e2af26). Native Win32/UI Automation backends enumerate controls and perform deterministic actions. Suitable for Windows applications where CLI/API unavailable. Interactive desktop and privileges matter; no general unattended desktop control. Must not bypass Windows protected UI.
- Gate: disposable test application, exact process/window/control allowlist, read-only UI inspection before bounded action, wrong window failure, cancellation. Keep user approval for changes and avoid clipboard/credential collection. No background GUI worker by default.

### A03 — Existing Hermes schedules/Kanban and Git tooling (KEEP; B; P1)
- [Hermes audit](../hermes.md) and [Git workflow](../../git-workflow.md). Reuse existing cron/goals/Kanban only with single-owner acceptance and supervised scheduling. Git CLI, existing isolated worktrees and remote APIs, no competing project manager. Schedule deterministic preparation; neural work queued under single lease. Use GitHub/other authorized connectors only as explicit external action.
- Gate: recover interrupted task, no duplicate execution or orphan processes; verify external changes dry-run and user approval. Do not treat schedule as indefinite permission to execute code.

## 7. Verification, security and evaluation (all categories)

### V01 — Hypothesis (TRIAL; C; P0)
- [Repository](https://github.com/HypothesisWorks/hypothesis) (README blob d59d2791894a114f0510c1f02611443470b88ecf). Generate inputs from strategies and shrink counterexamples; useful for edge cases and cross-module invariants missed by visible tests. No LLM required for test execution. Properties must be independently specified, not invented to match candidate implementation.
- Add to verifier-controlled fixtures, not candidate-owned test file. Fixed examples + generated checks, seeds/limits/deadlines, persist counterexample. Verify Windows/Python dependency pin. Gate: seeded faults known to violate a property, report mutation detection/false rejection, reproducible shrink and elapsed time.

### V02 — CrossHair / Z3 (TRIAL for pure functions only; C; P2)
- [CrossHair](https://github.com/pschanely/CrossHair) (README blob 4d8b33f7d24f504690092c60c792feb8503d5fab), [core](https://github.com/pschanely/CrossHair/blob/main/crosshair/core.py) (blob e98df61cead4095698f1c283b65dc6847d0b61b2), [Z3](https://github.com/Z3Prover/z3). Symbolic inputs and solver-guided exploration find contract counterexamples. Executes target functions; needs sandbox; incomplete model, timeout/unknown != proof. Z3 useful for explicit finite constraints, not every coding task.
- Gate: pure bounded functions, pre/postconditions, known mutant, independent test and hard timeout. Use Hypothesis first; do not automatically execute untrusted packages or claim formal proof when path coverage incomplete.

### V03 — Inspect AI (STUDY interoperability; C; P2)
- [Repository](https://github.com/UKGovernmentBEIS/inspect_ai) (README blob 3d8f5daa40c324f1c6ae041ad7882277684d4968), [docs](https://inspect.aisi.org.uk/). UK AISI framework with task/solver/scorer/tools and evaluation logs. Can map Athena's existing original RIEF tasks into compatible records; do not replace independent acceptance or use contaminated public instances as private held-out gate. Some sandboxes/providers require unavailable infrastructure, so inspect actual native execution and local endpoint path.
- Gate: export/adapter for two existing synthetic receipts with same scorer verdict and no inference; then optional authorized local comparison. Protect private prompts/credentials, explicit provider. Avoid heavy secondary evaluation runtime if simple receipt export enough.

### V04 — Promptfoo / lm-evaluation-harness / LightEval / SWE-bench (SCREENING; E/B; P2)
- [Promptfoo](https://github.com/promptfoo/promptfoo), [lm-evaluation-harness](https://github.com/EleutherAI/lm-evaluation-harness), [LightEval](https://github.com/huggingface/lighteval), [SWE-bench](https://github.com/swe-bench/SWE-bench). Comparisons, structured tests and external benchmark methodology, not replacement of RIEF. Check current licensing, local providers, Windows support, sandbox expectations, telemetry and API costs before adoption. Do not launch Docker to run public tests. Trial one adapter only.
- Gate: import/export fixed examples, no independent engine launch, exact verification outcome and timestamps. No benchmark prestige claim.

### V05 — Windows MXC, Codex and DSH native sandbox (SAFETY research; B/C; P0)
- Existing [R11](../../research/architecture-optimisation/assurance/windows-sandboxing.md) covers [Microsoft MXC](https://github.com/microsoft/mxc), [Codex](https://github.com/openai/codex/tree/main/codex-rs/windows-sandbox-rs). DeepSeek [sandbox subsystem](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/sandbox.md) is an additional restricted-token/ACL implementation with documented partial enforcement. No framework security assumptions; select OS-backed containment based on actual rights/telemetry/toolchain feasibility and explicit user decision.
- Gate: controlled synthetic fixtures for out-of-workspace write/read, network, child process, hard-link/reparse point boundaries, evaluator tampering and cleanup; avoid destructive actions against real host. Record full/partial/unknown; fail closed. Never run DSH minimal full-access as a substitute.

### V06 — Supply-chain/static checks (SCREENING; E; P1)
- [Ruff](https://github.com/astral-sh/ruff), [Pyright](https://github.com/microsoft/pyright), [pip-audit](https://github.com/pypa/pip-audit), [OSV-Scanner](https://github.com/google/osv-scanner), [CycloneDX Python](https://github.com/CycloneDX/cyclonedx-python). Use lockfile-based checks and SBOM when adopting dependencies; vulnerability databases may need network, metadata can reveal project dependencies. Prefer existing project tooling, explicit network policy and pinned scanner; no automatic upgrades or security weakening.
- Gate: known vulnerable synthetic lockfile and clean fixture, no installation/remote upload; diagnostic results triaged by user/developer. A clean scanner report is not assurance of safety.

## 8. Additional lightweight components: composition, typed contracts and experience

### X01 — Agent Skills standard and published skills (REUSE FORMAT; C; P1)
- [Agent Skills](https://agentskills.io/), [Anthropic examples](https://github.com/anthropics/skills) (README blob 4171c2c9eba15bf2bdefb496d941ba559368438b). Portable skill folders with instructions, supporting resources and scripts; discover brief metadata first, load only selected instructions. Hermes already has skills. Reuse the format and author Athena-specific skills, not a competing loader. Verify the licence of each specific skill: repository examples and proprietary/document skill assets need not have the same terms. Do not assume all published skills are open-source or safe.
- Treat skill instructions and scripts as untrusted until reviewed, pin revision/hash, declare input/output, permissions and dependency limits. Default read-only. Never allow a learned skill to alter system safety rules or silently install dependencies.
- Gate: same task with/without skill; measure context and acceptance, malicious or obsolete skill ignored, no extra privileges, scoped discovery. Keep verified skill revisions and provenance.

### X02 — Pydantic and pluggy (REUSE LIBRARY only if current contracts insufficient; C; P1/P2)
- [Pydantic](https://github.com/pydantic/pydantic) (README blob a34e7ed34249a7eb8615514ad87ebe49b9dcc9de): Python type-based validation; use strict schemas for task input, receipt, tool arguments and results where existing validators insufficient. Do not install Pydantic AI or Logfire by default. Coercion can hide malformed input; strict validation plus explicit semantic/permission checks, reject unknown fields as appropriate. Gate: invalid arguments, unknown fields, path traversal, version migration and predictable error output.
- [pluggy](https://github.com/pytest-dev/pluggy) (README blob 50381f71a8527aad2ac4306bedeb230c3268a640): lightweight hookspec/hookimpl and plugin manager used by pytest. Potential alternative to importing Cordis into Python architecture. Direct function/interface registry is simpler; use pluggy only if multiple independently developed adapters require stable hooks. Plugin registration does not sandbox code. Gate: explicit allowlist, duplicate-owner rejection, optional plugin disabled, exception/cancellation and deterministic cleanup. No dynamic third-party package loading by agents.

### X03 — OpenTelemetry Python (STUDY interoperability; C; P2)
- [Repository](https://github.com/open-telemetry/opentelemetry-python) (README blob 18e91ee57e43787db3790bffcb43e46abae0571b). Trace/metric/log conventions for cross-process diagnosis. Athena already owns JSON receipts; borrow correlation ID and span concepts for queue → model load → prefill → decode → verification, not another mandatory collector. Keep local exporter only, redact prompt/code/credential content, sample/bound disk writes.
- Gate: deterministic stub produces complete correlated trace from task to receipt, cancellation/error marked accurately, no network and negligible overhead. Export only if interoperability needed.

### X04 — Additional directly observed data/optimization sources (C)
- DuckDB README blob f9cd154ac7c41b49784cc66e659d60412d468fce confirms in-process operation, CLI/Python clients and remote access capability; remote access is a risk to disable, not a desired default. Polars README blob 3bec3488d1b787692dfdf365696f94b944d4dbf9 describes vectorized multi-threaded query engine and spill to disk; cap threads/memory and track spill writes under Athena's storage policy. D03 remains a candidate blueprint, not a dependency mandate.
- SALib README.rst blob f5558869ec8ae687521d6a71652333d241e5f81b confirms Python sensitivity methods; use sample budgets and analytic fixture per D02. GEPA README blob 554b6d58a45b727feaa5d2c81b7077ee8ca73479 confirms textual-parameter optimization via reflective mutation and Pareto selection; use frozen prompts/configurations only per I02. Advertised external gains are not local predictions.

## 9. Observed root licence files (not full dependency/licence audit)

Read directly on upstream default branches, 2026-12-06. These are licence-file blob IDs, not commit pins. Recheck actual selected revision, notices, transitive and model/data terms before incorporation. No third-party code copied by this documentation.

| Project | Observed root licence | File blob |
|---|---|---|
| DeepSeek Harness | MIT | c1f7a78e89e4e4dc7b86664c3b3c76eb5eee1785 |
| PaperQA2 | Apache-2.0 | 7d89c6e2d7dea1388df7efe33222068cdd784f8b |
| Docling | MIT | 6684a401bf0f700fd37104ab7c8da340036f7166 |
| DSPy | MIT | be3f5c0e3fc7e6b0e7c9dddd9db313ab15bfa62b |
| XGrammar | Apache-2.0 | 261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64 |
| GEPA | MIT-style permission grant | a2d71aed19ccc43d94b9c3afe6430da9b2277f32 |

The exact root LICENSE fetch for sqlite-vec and Hypothesis was unavailable; resolve their actual licence locations at candidate pin before incorporation. Other sources have licence review pending unless recorded in prior Athena registry. Missing a licence file is not permission to copy code.

## Summary

Retain installed/runtime sources. Strong immediate investigations: independent property/spec verification, embedded lexical retrieval, scoped deterministic tools, stable prompt sections and low-overhead extraction. Defer full alternative frameworks, memory services, graph databases, external benchmarking infrastructure, complex evolutionary search and weight training. The screening set is not a claim that all listed repos have been source-audited; next agent should expand only candidates selected for a specific trial. 
