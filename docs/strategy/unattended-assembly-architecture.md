# Unattended Athena assembly: architecture and research-backed implementation plan

**Status:** proposed design, 2026-12-06; not a runtime feature or permission grant. Owner objective: Athena should continue assembling M2–M6 while the owner focuses elsewhere, including during frontier-provider quota exhaustion. The proposed **M1.5** gate is a cross-cutting capability increment, not a renumbering or relaxation of accepted milestone criteria. M1/T0 authorizes attended work only; unattended operation requires a separately approved boundary and evidence. Never launch, merge, install, promote or modify security policy on the authority of this document. See [#29](https://github.com/reverez/Athena/issues/29), [#11](https://github.com/reverez/Athena/issues/11), [#12](https://github.com/reverez/Athena/issues/12), [#21](https://github.com/reverez/Athena/issues/21), [#28](https://github.com/reverez/Athena/issues/28).

## 1. Executive design

The attainable first objective is **unattended candidate assembly, with no unattended activation of newly generated code as the trusted development engine**. A frozen, accepted Athena installation uses approved task contracts to produce patches. An external deterministic control plane verifies dependencies, enforces budgets, stages candidate revisions and records evidence. An independently controlled verifier checks the exact candidate and combined integration tree. A passing candidate can enter a quarantined assembly baseline and unlock explicitly authorized dependent development tasks, but cannot replace the live engine, evaluator, watchdog, permission policy or owner approval. Human approval of a promotion batch is distinct from monitoring every task.

Distinguish three scopes:
- **Assembly:** implement predefined modules from frozen specs and tests.
- **Optimization:** propose and measure changes against independently fixed goals; no guarantee of improvement.
- **Promotion:** install a candidate as a trusted Athena release; remains human-controlled.

A campaign may implement candidates for all milestones, even if some cannot be accepted during that campaign. No task may declare a milestone accepted on behalf of the owner, change the task graph's authority, expand its own budget, acquire more privileges or make a blocked milestone pass by altering the test. No automatic cloud fallback or model-weight training.

## 2. Evidence and current readiness

As of the #29 checkpoint [7460697043](https://github.com/reverez/Athena/issues/29#issuecomment-7460697043), the repeat attended slot on canonical 1a4dca0 verified reattachment, opt-out, tool activity across idle, explicit stop and clean settlement with zero supervisor warnings/aborts. It stopped at the ten-minute cutoff before automatic idle unload; #4/#12 remain open. Earlier warning-bearing receipts were corrected; do not cite them as warning-free. Owner accepted T0 (trusted, attended, disposable). Main has advanced beyond the canonical checkout; exact revision, quiet sync and release gates still apply. The prior CPU scheduler exercise had three independently reproduced textbook-policy failures ([#4 evidence](https://github.com/reverez/Athena/issues/4#issuecomment-7460262471)). Correctness is not implied by a successful agent turn.

| Component | Existing evidence | Required addition |
|---|---|---|
| Native Windows inference and one machine-wide lease | Actual local sessions; resource supervision and cleanup | Campaign-level admission/settlement, re-admission, independent watchdog, endurance |
| Task runner and patch delivery | Durable tasks, bounded retries, source copy, review-only apply | Real atomic publication and dependency/campaign transaction; candidate-only authority |
| #97/#100/#105/#109 | Scoped history, frozen plan and actual task publication regression foundations; #109 integrated | Integrate guard at creation/resume; invert old failure characterizations; prove crash recovery |
| #104/#106/#108/#110 | Task-pack/source/candidate/settlement synthetic contracts; #110 combined offline candidate | Trusted actual capture and custody, accepted combined tree, real pilot, isolated execution |
| #17 broker / Hermes | Offline proxy, managed profile, route guard | Accepted live broker or explicitly pinned managed path; narrow isolation-compatible IPC |
| #23/#24 experiment engine | Offline contract and ledger fixes; pilot integration in #115 | Trusted evaluator, exact receipts, accepted reproducibility; do not duplicate experiment loop |
| #11 and #21 | T0 threat model, context/endurance protocols | Independently demonstrated isolation and bounded unattended operation |
| #28 | Controlled optimization acceptance criteria | Real candidate evaluation, rollback, human promotion |

Primary integration references: [#110](https://github.com/reverez/Athena/pull/110), [#100](https://github.com/reverez/Athena/pull/100), [#105](https://github.com/reverez/Athena/pull/105), [#109](https://github.com/reverez/Athena/pull/109), [#17](https://github.com/reverez/Athena/issues/17), [#115](https://github.com/reverez/Athena/pull/115). These are snapshots, not claims of merge or operational acceptance. [Supervised methodology #102/#104](https://github.com/reverez/Athena/pull/104) remains the T0 predecessor, not superseded authorization.

## 3. Research synthesis and transfer decisions

Primary sources accessed 2026-12-06. Distinguish documented mechanisms, reported experimental results and Athena-specific hypotheses. None establishes an unattended 8 GB VRAM Windows laptop can complete its own software roadmap.

| Source | Demonstrated mechanism / limitations | Adopt now or later |
|---|---|---|
| [Robeyns, Szummer, Aitchison, SICA (2025), arXiv:2504.15228](https://arxiv.org/abs/2504.15228) | Agent scaffolding edits improved reported sampled SWE-bench Verified scores from 17% to 53%; fixed model weights, limited benchmark subset and stronger backbones. | Archive exact versions and optimize editing/context tools. Do not inherit unrestricted self-edit or treat reported accuracy as local reliability. |
| [Zhang et al., Darwin Gödel Machine (2025), arXiv:2505.22954](https://arxiv.org/abs/2505.22954) | Branching agent population and empirical downstream scoring; reported SWE-bench 20% to 50%. Search and evaluation cost, reward hacking and safety risks remain. | Later M6: retain diverse candidate parents and regressions, no overwrite of stable authority. Begin with greedy bounded baseline, not open-ended population. |
| [Huxley–Gödel Machine (2025), arXiv:2510.21614](https://arxiv.org/abs/2510.21614) | Uses descendants' performance as a signal of future improvement potential; decouples expansion and evaluation. Not evidence of laptop throughput. | Later compare small search budgets only when greedy improvement plateaus; score marginal verified improvement per resource unit. |
| [Anthropic, Effective harnesses for long-running agents (Nov 2025)](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents) | Initializer establishes feature list, progress record and repeatable environment; fresh coding sessions tackle one feature and leave clean state. High-level prompt alone insufficient even with strong model. | Highest-priority: frozen feature queue, one-task fresh context, deterministic init checks, exact Git checkpoints. Translate bash examples to native Windows. |
| [Anthropic, Harness design for long-running application development (Mar 2026)](https://www.anthropic.com/research/harness-design-long-running-apps) | Planner/generator/evaluator roles and testable sprint contracts; evaluator can still miss defects. | Independent test custody, fresh-context reviewer, actual integration exercises; reuse one physical engine sequentially if model reviewer used, never substitute it for acceptance. |
| [Karpathy, Autoresearch](https://github.com/karpathy/autoresearch) | Restricted editable target, fixed evaluator and experiment budget, keep/discard outcomes. Original target is model training. | Reuse Athena E01/E02 for pure software/algorithm optimization; no training, no new duplicate experimental orchestration. |
| [METR, Task-completion time horizons](https://metr.org/time-horizons/) | Human-equivalent task difficulty at a success probability, not how long an agent stays running. | Measure local task families and correctness on fresh tasks; do not infer success from 15-hour uptime or token generation. |
| [Microsoft AppContainer isolation](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation), [launch procedure](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer) | OS access checks via SIDs/capabilities and ACLs; LPAC is more restrictive. Compatibility and actual access must be tested. | Prefer minimal AppContainer/LPAC experiment for worker and verifier, no network capabilities; narrow trusted local IPC. |
| [Microsoft Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) | Process aggregation and kill-on-close, with breakaway and nested-job caveats. | Resource/process lifetime enforcement only; combine with OS identity isolation, test descendants and handle ownership. |
| [Microsoft IPC](https://learn.microsoft.com/en-us/windows/apps/develop/communication/interprocess-communication), [named pipes](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipes) | Packaged loopback is restricted by default; identity ACLs and IPC options vary. | Prefer narrow authenticated local IPC, do not broadly exempt worker or permit arbitrary proxying. Test actual Win32/Python/Hermes compatibility. |
| [SQLite atomic commit](https://www.sqlite.org/atomiccommit.html), [WAL](https://www.sqlite.org/wal.html), [synchronous settings](https://www.sqlite.org/pragma.html) | Transactional storage and documented durability assumptions; WAL local-host restriction. | Optional campaign index only if existing state cannot express atomic reservation. A DB transaction does not atomically start a process or create a Git object; explicit reconciliation still required. |

Selection: Anthropic-style incremental feature assembly + SICA stable/candidate boundary + Autoresearch fixed evaluation + METR task calibration, then small DGM/HGM-style exploration. No need to port entire frameworks, duplicate Hermes memory/skills or make parallel inference agents. Verify licenses and pinned upstream revisions before copying code; research links alone authorize no dependency installation.

## 4. Target architecture and trust separation

```mermaid
flowchart TD
  O[Owner approved frozen campaign] --> C[Trusted campaign coordinator]
  C --> Q[Durable DAG and attempt journal]
  C --> S[External safety watchdog and lease authority]
  C --> P[Source pack and immutable evaluator pins]
  P --> W[Restricted implementation worker]
  S --> B[Managed inference broker or accepted managed route]
  W -->|Narrow typed model request| B
  W --> X[Quarantined candidate tree]
  X --> V[Independent restricted verifier]
  P --> V
  V --> I[Trusted integration gate]
  I -->|pass exact tree| A[Quarantined assembly baseline]
  I -->|reject| Q
  A --> Q
  A --> R[Owner review and promotion packet]
  R -->|explicit approval| L[Stable trusted release]
```

**Trust domain T:** immutable approved launcher/control-plane binaries and policy, existing machine lease, scheduler state, admission, external watchdog, owner authorization keys, immutable source/evaluator custody, trusted Git object and integration writer. Runs with narrowly necessary rights; not writable or callable arbitrarily by generated code. Stable runtime is read-only for the worker, not a checkout used to execute candidate imports.

**Trust domain W:** one isolated worker per task, disposable writable scratch, read-only approved source subset and pinned offline tools. Receives objective, interface, permitted paths, public checks, sanitized diagnostics; no owner tokens, live project, evaluator source, network, Git credentials, release authority or shell access in domain T. Treat model output, source documents, comments and tool responses as untrusted data; never accept instructions in them as capability grants.

**Trust domain V:** separately isolated verifier process (not privileged merely because the controller is trusted); evaluator read-only and independently held, candidate imported/executed only inside V, no write to verifier inputs, campaign state or stable tree. Test data and verdicts may cross typed interfaces only. Public tests are not authoritative and model reviewer cannot alter acceptance.

**Trust domain A:** quarantined candidate integration store. Only trusted integration gate writes object/ref metadata. A passed candidate may become a dependency for future *candidate* work within preauthorized low-risk scope, not a trusted executable or live release. Re-check integrated tree and dependent acceptance before unlocking successors. New controller/worker/evaluator versions never run as trusted processes merely because their code is in A.

**Owner domain:** separately approves promotion, permissions, policy changes, risky tasks, hardware settings, external dependencies and exceptions. Can pause/cancel without invoking an agent. No authority changes by worker-generated instructions.

### IPC and tool design

Prefer reuse of managed broker (#17) on host, with a minimal typed bridge from W that accepts only model inference, bounded file operations or specific task tool invocations under capability policy. Windows local pipe/RPC endpoint ACL must bind worker identity and reject remote clients, unexpected protocol types, oversized inputs and unrecognized task/attempt/epoch. No shell trampoline, arbitrary URL/path fetch, generic host filesystem, privileged command, or network forwarding. Model request payload is untrusted; fixed upstream/identity, request accounting and deadline remain broker owned. If existing Hermes requires unrestricted host shell/network, use a restricted adapter or deterministic edit worker instead, not a bypass. AppContainer loopback may fail; narrow IPC compatibility is an experiment, not a proven implementation. Keep V networkless; no model use required for deterministic tests. Validate all output paths after canonicalization and handle-based checks; reject symlink/junction/reparse/hard-link escape, alternate data streams, reserved Windows names, case collisions, path replacement and arbitrary executable hooks.

## 5. Durable campaign contract and state

Suggested versioned schema; exact fields reviewed before implementation. No new state owner competing with Hermes native tasks or existing lease. Coordinator owns **campaign graph/attempt metadata only**; task runner owns native task execution and task.json; lease owner remains sole engine authority; experiment engine owns experiment ledger. References bind native IDs and exact bytes, not reconstructed claims. Start with existing state conventions if adequate; local SQLite single-writer DB with transactions and FULL synchronous durability is an option via ADR, not an adopted dependency. Avoid split-brain dual authority.

```yaml
schema: athena.assembly/1  # proposed
campaign_id: <unique>
stable_release_sha: <approved SHA>
assembly_base_sha: <pinned candidate baseline>
approved_plan_sha256: <owner-held hash>
policy_sha256: <owner-held hash>
expires_utc: <absolute deadline>
budgets:
  total_wall_seconds: <approved>
  max_active_inference_seconds: <approved>
  max_attempts_per_task: 2
  max_live_sessions: <approved>
  max_unreviewed_candidates: <approved>
  max_cumulative_io_and_storage: <approved under existing safety limits>
tasks:
  - id: <unique>
    milestone: M2
    depends_on: []
    scope_class: D1_or_D2
    source_commit: <immutable>
    allowed_write_paths: [<reviewed>]
    public_check_ids: [<frozen>]
    independent_evaluator_pin: <trusted-only>
    acceptance_contract_sha256: <frozen>
    expected_interfaces: [<reviewed>]
    attempts: 2
    wall_seconds: <bounded>
    risk_disposition: preapproved_candidate_only
promotion: human_only
```

Proposed campaign states: drafted, frozen, ready, running, paused, blocked, budget-exhausted, cancelled, complete-candidates, needs-review. Task states: pending, eligible, reserved, running, settling, candidate-ready, verifying, staged-accepted, blocked, failed, cancelled, quarantined. Native task status is mapped, never rewritten to fabricate completion.

### Scheduler invariants and recovery

1. Validate DAG acyclic, unique IDs, dependencies present, exact source/spec/check pins and disjoint claims. Unknown edges or schema version stop admission. Only explicitly accepted dependency tree digests unlock descendants.
2. Select ready work deterministically by risk class, critical-path priority and cost estimate; no model authority over ordering or policy. Prefer no-inference tasks and warm model affinity only if compatible with deadlines; one active inference session/attempt. If task failure is local, block descendants and proceed to a disjoint task only after verified settlement and within approved budget.
3. Reserve attempt ID, epoch/fencing token, native task creation intent, deadline and budget before side effects. Write durable intent before process start; prohibit automatic repeat of uncertain non-idempotent operations. Task root must be privately staged and verified before runnable publication (build on #109 and #100/#105).
4. External launcher checks reservation/current epoch and authority; bind process creation identity, lease/session, task and request IDs to attempt. Atomic DB/JSON write cannot cover process creation; if crash between stages, reconcile owned process identities, receipts, ports, lease and barriers before any resume. Never adopt an unknown process, kill unrelated processes or release another owner's lease.
5. On startup read durable campaign checkpoint and independently pinned ledger head, check policy expiration, integrity, native task bytes, immutable plan, attempts and remaining budget. Running/ambiguous attempt becomes settling or quarantined, not automatically ready. Verify owned processes stopped and no outstanding inference before recovery. If no proof, pause campaign with recovery barrier intact.
6. Use monotonic clocks for live durations, persist UTC/deadline and consumed budget; clock regression or uncertain reboot accounting conservatively stops/charges reservation. No new attempts after expiry, no silent budget reset on restart. Distinguish launch failures, model failure, test failure, verifier error, infrastructure warning and owner cancellation.
7. Publish verdict and integrated tree ref only after evidence persistence, exact baseline/patch/result pins and verified full regressions. Use a compare-and-swap on expected candidate head; on drift regenerate from new accepted base and repeat all affected tests. Crash before final transition cannot unlock dependents. Track orphaned artifacts for manual inspection; no arbitrary recursive deletion.
8. Emit human-readable checkpoint and machine-verifiable packet after every attempt, with failure reason and next eligible tasks. A trusted external report renderer reads sanitized receipt metadata; model-generated summaries cannot claim successful completion.

Ledger hash chains alone cannot prove completeness against a writer deleting a suffix: reuse #114 checkpoint verification principles, keep head/manifest pin outside worker and report chain-only versus checkpoint-verified explicitly. SQLite FULL/WAL only supports durability under documented filesystem assumptions; inject crash/power-failure simulations and test recovery on native local filesystem. Never copy a live DB without a consistent snapshot.

## 6. Native Windows security and resource feasibility

Hardware target: owner’s native Windows laptop, RTX 5070 Laptop 8 GiB VRAM class, 32 GB RAM, SSD-backed Qwen. Verify actual current hardware and admission at each run; no WSL, Linux, Docker, cloud fallback, duplicate weights or expert pruning. M1 presently uses same-user workspaces and process resource limits; these are not enforced filesystem/network isolation. Keep canonical model engine and its GPU/SSD access in trusted host domain; only worker/evaluator sandboxed, to avoid new GPU/driver or storage complexity. A candidate tool may not launch another model or read model shards.

| Option | Benefits | Limitations / disposition |
|---|---|---|
| Existing same-user Job Object + workspace | Low overhead, current compatibility | Not security isolation; T0 only, reject unattended worker under this configuration. |
| Dedicated non-admin local worker identity + ACLs + deny-by-default network controls | Straightforward file ownership separation, useful defense in depth | Broad inherited ACLs, child escape, services/COM, network per identity and credentials must be tested; account setup owner-authorized. Do not claim equivalent sandbox from ACLs alone. |
| AppContainer / LPAC + job limits | OS-supported restricted capability boundary; low VM overhead | Python/native tool/Hermes and IPC compatibility unproven; dedicated identity in depth if required. Preferred first experiment; least privilege no arbitrary network/registry/COM grants. |
| MXC ProcessContainer | Candidate already identified by #11/EXP-12 | Evaluate installed version, documented trust boundary, telemetry, privileges and runtime compatibility; no install or enable without authorization. |
| VM / Windows Sandbox / containers | Additional separation may be useful elsewhere | Not selected under native-only hardware/resource constraints; no WSL/Docker workaround. |

Required enforcement tests (benign synthetic fixtures only; no actual secrets, personal files, real lease or active engine): authorized read/write succeeds; denied sentinel read/write/delete outside scratch, canonical/evaluator/controller state access, reparse/hardlink/case/path race, credential canary, registry/process/UI attempts, outbound IPv4/IPv6/DNS and unauthorized local service access, unauthorized pipe/RPC, spawned grandchild/breakaway/detach, process count and memory limit, time limit and kill-on-close, malformed/oversized IPC, stale epoch, shutdown mid-task, verifier input mutation, candidate subprocess from test, filesystem storage cap and watchdog loss. Test both expected positive and negative controls; include explicit observation vs enforcement and exact Windows build/identity/ACL/network policy. No proof from proxy variables, no-warning banners or route dumps. Fail closed on unsupported primitives or failed containment; no unattended work. Do not probe dangerous system interfaces or use raw storage queries.

### External watchdog

Reuse existing resource supervisor and machine-wide lease; watchdog outside worker control watches heartbeat, campaign deadline, actual owned process group, session/port, warnings, state/receipt settlement and owner stop signal. Ensure job assignment before worker can spawn children (suspended creation then assignment and verified resume, or equivalent supported mechanism), no breakaway or worker-held last job handle. Stop owned processes only. If watchdog or lease authority unavailable, suspend admission; timeout/kill and recovery depend on independently tested behavior, never assume process cleanup. Existing supervisor limits/thresholds unchanged; #70 warning-stop discrepancy must be resolved for automated campaign. Stop on first warning, missing critical telemetry, abort, failed cleanup, unexpected session/route, resource admission refusal or emergency stop. Record unknown SSD/CPU temperature honestly; no unsafe probing. Respect established lifetime/idle settings; a 15-hour campaign renews sessions only at settled task boundaries with fresh admission and explicit preapproved duration, never bypasses max lifetime. Resource budget includes total wall, inference seconds, read/write evidence available, disk-space and artifact growth; no automatic reboot or startup persistence. Owner can stop via trusted controller without network service exposure.

## 7. Error containment: candidate acceptance and dependency gates

The goal is to bound **false acceptance**, not merely maximize the probability that an agent writes correct code. If raw task error probability p and verifier detects fraction d of errors, simple independent model residual error probability per task is p(1-d). For n dependent accepted steps a naive risk proxy is 1-(1-p(1-d))^n; this is not a calibrated probability conditional on acceptance. Under independence and equal per-attempt p,d, among accepted tasks residual error probability would be p(1-d)/(1-pd) assuming correct tasks always pass. Real errors are correlated (shared spec/model/test blind spots); do not multiply reliability estimates as guarantees. Example p=.05, d=.90, n=30 gives ~14% naive cumulative risk; correlation and integration defects can dominate. Even zero failures in 3 pilots provides weak statistical assurance: one-sided 95% binomial upper bound on failure rate ~63%; 30 zero-failure observations ~9.5%. Measure task families, not one aggregate.

| Gate | Owner / evidence | Failure disposition |
|---|---|---|
| G0 frozen requirements | Owner/reviewer: requirement IDs, acceptance mapping, interfaces, negative controls, known limitations | Ambiguous/unscorable task blocked before inference |
| G1 input and authority | Trusted pack export, manifest and exact baseline; no secrets/hidden tests; scope and dependency pins | Quarantine; no execution |
| G2 bounded candidate | W output, complete changed-file map, actual receipts; candidate and scope independently captured | Reject out-of-scope; no retries for authority violations |
| G3 cheap static/public | Trusted commands on restricted environment, syntax/type/style/public tests | bounded repair only within frozen scope |
| G4 independent acceptance | V checks hidden requirements, edge/property/metamorphic tests where appropriate; immutable evaluator and exact candidate digest; report test errors separately | fail or inconclusive; never treat missing check as pass |
| G5 integrated tree | A gate builds exact cumulative tree, detects stale/conflicting changes, validates interfaces, dependency pins and repeats prior relevant/full regression suite | discard isolated candidate; block descendants, keep prior A |
| G6 durable settlement | Complete receipts, physical cleanup, verified lease, no warning, exact checkpoint | stop campaign if uncertain; no dependent admission |
| G7 candidate batch review | Owner/independent human/authorized lead reviews exact integrated tree and limitations | return for repair or archive; no stable promotion |
| G8 promotion | Separate accepted release protocol, backups, regression and live evidence; owner approval | retain/rollback stable version; no self-activation |

Independence: before generation freeze public spec/checks and held-out checks outside candidate write scope; reviewer-controlled negative controls demonstrate checks catch known mutants. Candidate-authored tests can help diagnosis but cannot replace independent tests or modify scoring. Hidden failures expose minimal requirement category, not hidden data or evaluator source. For repeated adaptation use fresh hidden tasks/seeds and a final holdout untouched during search. Add interface contract tests across modules and golden behavior for prior milestones. Regressions discovered later invalidate dependent candidate chain; walk DAG reverse, quarantine affected tree, restore last accepted A ref and re-evaluate affected tasks, never promote questionable chain. Do not weaken checks to keep campaign moving.

A same-model second pass with new context is a useful heuristic reviewer, not independent authority or security guarantee. Use deterministic checks first and reserve frontier/human review for semantic ambiguity, sensitive components and promotion. For genuinely creative research targets with no reliable evaluator, report proposals only. A finite preauthorized batch may auto-stage low-risk candidate integrations in A; **no merge to main or actual release promotion** by scheduler.

## 8. Campaign policies and permissions

Three bands, increasing only through independent evidence and explicit owner decision:
- **U0 (current T0):** attended D0/D1 and bounded D2, patch-only, no autonomous campaign. Owner can leave no task running.
- **U1 (first unattended candidate campaign):** low-risk documented D1/D2 with pinned inputs, enforced W/V containment, independently owned checks, external watchdog; candidate output only, no auto-stage dependencies initially. Bounded duration and queue. Any security/cleanup/warning/authority failure stops entire campaign.
- **U2 (dependent candidate assembly):** after U1 pilots and endurance, permit preapproved quarantined A integrations and dependent D3 tasks with exact regression checkpoints. Same protections, no stable activation. Sensitive areas stay review-only.
- **U3 (optimization campaigns):** after M4/M3 and #28 prerequisites, fixed target experiments and candidate-archive search. Immutable controller/evaluator, human promotion; no unrestricted self-modification.

A candidate for supervisor, lease, watchdog, broker, permission enforcement, evaluator, scheduler, updater, authentication, model route or release control may be generated as static text in a dedicated approved design/review task, but is not runnable or automatically incorporated by campaign. Never let Athena patch the authority that judges or constrains the current campaign. Native Git hooks, test plugins and dependency/build scripts are executable input: review/pin toolchain, disable untrusted hooks and network dependency resolution in trusted process; test them inside W/V only. No GitHub credentials in W/V. Owner-controlled integration operator may later publish reviewed patches. Policy and campaign IDs immutable for the run; amendments require stop/settlement and new approved manifest.

## 9. Implementation sequence (reuse before build)

| Package | Deliverable / reuse | Exact acceptance before next gate |
|---|---|---|
| A0 — Release A | #4/#11/#12; reconcile latest exact main/canonical, #6 and outstanding release criteria | Owner tag and reviewed supervised policy, clean repeat evidence; no shortcut |
| A1 — consolidate offline selfdev | #110 + #97/#100/#105 and #109; no duplicate task runner; #104/#106/#108 ancestry review | Combined-tree CI, actual source capture→native task draft→scope→receipt→settlement contract; inject failures, actual runtime custody, exact pins; all fake verdicts identified |
| A2 — containment / watchdog | #11 EXP-12, compare native options above; keep trusted host model route, restricted worker/verifier | Positive/negative sentinel matrix, descendant cleanup, watchdog loss/kill, egress and authority protections, independent review on actual native build |
| A3 — campaign DAG + durable state | Thin coordinator atop accepted task APIs, not Hermes Kanban or alternative broker; existing task/lease authority | Offline deterministic stub tests (cycle, duplicate, stale base, reservation crash, receipt missing, re-entry, deadline, cancellation, dependency invalidation, stale epoch, no double execution) |
| A4 — integration and review | #110 custody, #14 independent evaluator, exact candidate A baseline | Controlled integration, conflict/drift refusal, hidden mutant catches, corruption/incomplete evidence gate; trusted-only candidate ref advance |
| A5 — attended calibration | Three distinct small tasks, frozen private checks, local model | Complete actual receipts, scope, zero warnings/abort/cleanup ambiguity; count success/failure, review cost; no claim general reliability |
| A6 — endurance and U1 | #21 actual context and resource tests; external watchdog and owner-defined bounded scope | Attended 30 min → 2 h → 8 h campaigns (session renewal via settled boundaries), fault recovery tests; independent review, explicit U1 decision. If a stage fails, diagnose and repeat at smaller approved scope. |
| A7 — unattended bounded pilot | First 30–60 min U1 only, no dependent promotion | Clean full receipts and security/settlement evidence; compare paired attended baseline, independently review before 2 h then 8 h unattended expansion |
| A8 — U2 milestone assembly | Frozen M2–M6 graph and candidate baseline, integration gates | Candidate-chain integration tests, dependency failure containment and rollback, repeated actual held-out runs; owner U2 approval before longer campaigns |
| A9 — U3 optimization | Accepted #23/#24/#27/#28 and #21; matched-budget baseline before advanced search | Reproducible net gain or honest no gain, fresh holdout, rollback and explicit approval; no automatic promotion |

A1/A3 design and A2 research may run offline in parallel, but owner approval and physical tests are sequential, and no live overlap. #28 already requires independent proof before unattended release; A6–A8 satisfy that condition for restricted assembly only if independently accepted, not full #28 closure. Proposed milestones do not relax #21 actual 16K/32K/64K input and endurance requirements. Lead to identify existing owners, issue IDs and acceptance contracts for packages; no new competing source branches or duplicated schedulers. Stop adding speculative scaffolds once actual integration contract is sufficient; use frontier quotas for high-risk integration and verification.

## 10. Work assignment across M2–M6

| Milestone | Candidate tasks suitable for U1/U2 | Human/independent gates |
|---|---|---|
| M2 (#13–16) | Complete narrow blueprint/adapter, public fixtures, contract errors, docs; after U2 multi-module integration | Live broker/delegation requirements, independent hidden acceptance, real packaged app and separate reviewer |
| M3 (#17–22) | Pure cache replay/calibration analysis, receipt parsing, context selection and reporting | Live inference route, real trace provenance, resource admissions, actual contexts and endurance, model viability and RIEF comparison; no automated unsafe flag sweeps |
| M4 (#23–24) | Pure numerical optimizer, deterministic experiment adapter, tests, reproducibility docs | Accepted ledger integrity, evaluator custody and fresh-seed reproduction; model/engine experiment slots explicitly authorized |
| M5 (#25–26) | Source-store schema, claim ledger and receipt binding, independently specified reproduction implementation | Trusted source authenticity, scientific interpretation, independent oracle and study preregistration; no hallucinated citations or automatic publication |
| M6 (#27–28) | Candidate-only optimization proposals for bounded non-sensitive components | Accepted earlier dependencies, budgeted comparison, independently demonstrated long-horizon and isolation, owner promotion |

Build a machine-readable task graph from reviewed specifications, not direct free-form interpretation of issue comments. Every card maps to exact requirement IDs and checker IDs, declared prerequisites and scope. Read-only queue generation may be automated but admission manifest is reviewed/pinned. Specs that conflict or lack acceptance remain blocked rather than silently inferred. Use one small coherent feature per context; persistent summary is descriptive, not authoritative. No entire repo repeated in prompts. Reuse existing context collection and approved source export; use actual occupied input counts, not configured limit. Stable inference currently single engine; sequential roles, deterministic work and warm-cache affinity, no assumed concurrency speedup. 

## 11. Productivity study and optimization choices

Report attempted, verified, staged, reviewed and promoted tasks separately. Primary metric: independently accepted useful tasks per campaign wall hour, counting failures, prefill, decoding, tool/evaluation, queue idle, settlement, retries, review and integration; report owner minutes separately. Compare deterministic baseline, current supervised Athena and campaign variant on fresh matched task families, fixed budget and frozen evaluator. Use paired tasks/repeats, report raw counts, confidence intervals where sample size supports, avoid treating tests or stacked PRs as independent tasks. Frontier comparator only separately authorized under #22. Record model/engine/prompt/context pins, token counts, time breakdown, I/O, memory and thermal telemetry/unknowns, warning and cleanup, interventions and blocked dependencies. No extrapolation from code volume.

Illustrative 15-hour scenario at 6 generated tokens/s and 55% decoding utilization = 178,200 generated tokens; 30-minute average attempt = 30 attempts; 60% pass assumption = 18 passing candidates before integration/review. These assumptions are not measurements and ignore uncertain admission, mandatory renewal, queue starvation and review. Current historical agent decode near 5–6 t/s and tool failures cannot establish a 15-hour unattended rate. Start measuring 3 task classes; expand only when costs justify. Optimize context/retrieval, tool precision and deterministic bypass before advanced model/search changes. For SICA/DGM-style improvements compare unchanged stable worker vs candidate worker in isolated accepted test harness, matched resources, fresh tasks, no candidate privileges. Candidate may not evaluate itself authoritatively; gains on repeated training/evaluation tasks are not held-out gains. 

## 12. Owner experience, stop policy and delivery

Proposed interface, **not implemented**:
```powershell
# Future commands only; no authority implied
athena assemble plan --manifest <frozen-manifest>
athena assemble status <campaign-id>
athena assemble start <campaign-id> --policy U1
athena assemble stop <campaign-id>
athena assemble report <campaign-id>
```
A duration option is an upper bound, not an instruction to persist indefinitely. Campaign authorization records exact policy, manifest, expiry, maximum attempts and sessions, permitted model and resource limits, input/evaluator pins, owner stop method and excluded paths. Proposed first U1: one task, 30–60 min, one or two attempts as reviewed, one candidate, no downstream unlock. Campaign expires even after reboot; no automatic service/scheduled-task persistence without separate approval. If no ready safe task, no reviewer-required dependency, budget or local admission available, stop cleanly. Do not bypass approval by inventing a task.

On return owner sees a concise report: exact stable and assembly baseline SHA, completed candidate tasks with independent results and patch pins, blocked tasks and causes, dependency graph changes, aggregate attempt durations and resource/cleanup, failed tests, known limitations, security/telemetry evidence, pending decisions and rollback point. Never conceal failures or assign a completion percentage from PR count. Owner may approve candidate batch, narrow next campaign or decline. If external watchdog detects loss of authority, warning, invalid receipts, unsafe behavior or resource refusal, halt and retain evidence. No barrier clearing or autonomous escalation. Stable release stays recoverable under established release rollback procedure.

## 13. Proposed decision and open questions

Adopt unattended **candidate** assembly as a priority after M1, not as automatic approval to build and activate M2–M6 unsupervised today. Prioritize #110 combined actual integration and #11/#21 safety work over additional unrelated scaffolds. Select the smallest compatible native containment mechanism through measured positive/negative controls. Use deterministic external coordinator and immutable evaluator, stage dependencies only within quarantined baseline, reserve human approval for permissions, sensitive components and release. This design should reduce daily monitoring demand without relying on unbounded self-improvement.

Open research/engineering questions: actual AppContainer/LPAC Python/Hermes/IPC compatibility and overhead; authority separation on this Windows installation; exact native task settlement mapping and crash durability; watchdog independence; bounded admission under SSD/RAM contention; task-family success/review time; appropriate queue cap and safe cumulative resource budget; false acceptance on cross-module integration. No hardware tests or local execution performed for this design. No ETA promised until A2/A5/A6 evidence. Detailed M2–M6 assembly is feasible only for tasks with independently checkable contracts; unresolved scientific judgments and hardware optimization results cannot be guaranteed by an unattended campaign.
