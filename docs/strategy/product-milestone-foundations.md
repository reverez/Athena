# Product milestone foundations — implementation and acceptance preparation

> **Implementation order (7 December 2026):** Follow the [foundation-first execution order](foundation-first-execution-order.md) and [master tracker #29](https://github.com/reverez/Athena/issues/29). The original milestone, phase and package IDs below are retained for traceability; their numerical sequence is not a dispatch queue. Existing evidence, acceptance criteria and safety/owner gates remain unchanged.

Status: **proposed implementation preparation**, 2026-12-06. This is not a release verdict, authorization to run inference, or an alternative tracker. The canonical product roadmap and ownership remain in [#29](https://github.com/reverez/Athena/issues/29); existing issue acceptance criteria take precedence. The historical [roadmap](../roadmap.md) uses different numbering. Read [target architecture](target-architecture.md), [evaluation](../evaluation.md), [Git workflow](../git-workflow.md) and [safety policy](../safety-policy.md) before implementation.

## 1. Integration spine and order

The unit of delivery is an independently accepted task, not a generated artifact or tokens/s. Reuse Hermes as executive, Hermes-Lab as durable execution/verification authority, and the loopback broker as the proposed sole inference authority (offline implementation exists; live activation remains a separate gate). Deterministic tools never require an inference slot.

```mermaid
flowchart TD
  A["M1: supervised runtime / Release A"] --> B["M2: verified software factory"]
  A --> C["M3: efficient intelligence"]
  A --> D["M4: reproducible experiments"]
  C --> B
  D --> E["M5: research laboratory"]
  D --> F["M6: controlled optimization"]
  C --> F
  A --> F
```

Edges represent operational dependencies, not a requirement to finish an entire milestone before offline work begins. For example, M2 requires the broker contract/activation as applicable, not all M3 benchmarks. M5 source-store design can proceed once E01 interfaces are stable, while research pilot execution waits for E01/E02 acceptance. M6 needs its issue-specific safety gates; unrestricted execution is never implied.

| Milestone | Prepare offline now (subject to claim and existing work) | Activation/acceptance gate |
|---|---|---|
| M1 Operational Alpha | Evidence map, release record template, review isolation limitations | Attended #4, reconciled #5–#8/#10, explicit scope decision #11 and #12 release authorization |
| M2 Software Factory | Delegation interface and fixtures; review existing spec/verifier/pilot work | #13–#15, broker/profile dependency, A09 and approved live pilot #16 |
| M3 Efficient Intelligence | Paired RIEF protocol; actual-context fixtures; trace calibration design | Phase 0, broker gates, explicit owner approval for each live/download action |
| M4 Autonomous Experimentation | Review evaluator/ledger contracts; deterministic reproduction recipe | #23 acceptance, A09 and #24 acceptance; existing pilot PRs reviewed/integrated |
| M5 Research Laboratory | Source/claim data contract, fixture corpus design, citation validation | Stable E01 contract, #25 acceptance; #26 additionally needs E01/E02 |
| M6 Continuous Optimization | Search protocol and promotion/rollback proposal only | Evidence of simple search limitations for #27; A09/I05/E01/E02/A08 decision for #28 |

The 6 December tracker checkpoint reports #58 merged and canonical offline selftest passed; #67 targeted repeats completed. This does not prove attended #4 or Release A accepted. Consult current issue comments and exact heads rather than treating this dated note as machine state.

## 2. Shared foundation: cross-workflow contract and evidence

Prefer adapting existing types in the runtime and experiment engine over creating a second scheduler, job store, or ledger. The following are conceptual fields, not a mandated new schema or permission to change shared runtime files. Map to existing versioned contracts first; any breaking change requires agreement from the owning agent and an ADR.

| Contract | Required semantic fields | Authority |
|---|---|---|
| Work request | task ID, workflow, spec revision/hash, allowed workspace and actions, deadline, budgets, acceptance reference | Existing durable task runner |
| Inference request | request ID, task/step ID, model profile, requested context/output budget, outcome, measured timings | Existing broker/session |
| Candidate | candidate ID, parent/baseline ID, changed paths, input and artifact hashes, tool outcomes, resource observations | Workflow/experiment manager |
| Verdict | evaluator ID/version/hash, candidate hash, criterion-level results, failure reason, elapsed time, limitations | Independent verifier |
| Evidence | run ID, exact source revision, config/model/engine hashes where relevant, actual execution parameters, receipt paths, cleanup state | Owning workflow; index points to receipts |
| Promotion | candidate and baseline hashes, verified decision, approver, scope, rollback reference | Owner/integrator |

Invariants: no candidate can set its own accepted verdict; cancellation and failure cannot masquerade as success; retries cannot reset cumulative budget; no cloud inference; one live engine/lease and one in-flight request unless an independently approved broker change proves otherwise; no unapproved external retrieval/download, privilege escalation or deployment. An unavailable measurement is explicitly unknown, never zero. Do not publish raw prompts, secrets, private sources or hidden test answers. A hash alone proves neither confidentiality nor security isolation.

### Common handoff package (for every issue)

Record the issue and claim, source SHA and branch, permitted file scope, dependency contracts and versions, assumptions, fixture inputs and expected independent outputs, offline test commands and results, known negative cases, proposed attended test (if any), sanitized evidence links, cleanup/rollback and the next owner action. Distinguish **designed**, **implemented**, **offline verified**, **live verified**, and **accepted**. Do not close on an offline design alone.

## 3. M1 — Operational Alpha (#4–#12)

Goal: a dependable supervised local runtime, not unrestricted autonomy.

- #4 lifecycle: independently observe an attached interactive session beyond idle threshold, attached-idle behavior, genuine idle stop and explicit stop. Use the existing approved runbook, not a second live launcher. Capture lease, heartbeat, process identity, port and stop disposition before/after. Record timeout or interruption as such.
- #5–#8 ownership/recovery: reference exact accepted source and offline regression receipts, including PID identity mismatch, stale lease/recovery barrier and cleanup refusal paths. Reconcile #67 evidence; do not rerun heavy checks concurrently with the attended slot.
- #10 canary: separate operational safety from model/tool-task success; preserve the model-negative tool call rather than treating it as an operational failure or model acceptance.
- #11 execution boundary: review #72 and record explicit owner scope decision. Job Objects, disposable workspaces, scrubbed environment and approvals do not enforce filesystem/network confinement. Any hardened isolation trial needs a separate approved benign fixture and no credentials, real source or live lease.
- #12 release: use existing [release readiness](../release-readiness.md), [operations](../operations.md), and integration runbook. Reconcile manifest/status/journal only through their owners. Do not tag or merge without authorization.

**Starter release evidence record:** release candidate SHA; PR/CI links; issue-by-issue acceptance verdict and receipt; exact attended slot/operator; pre/post ownership/lease state; supported operations and limitations; recovery/rollback revision; explicit owner release decision. An unknown or failed mandatory gate blocks the release; no percentage substitutes for it.

## 4. M2 — Software Factory (#13–#16)

Goal: reproducible requirements-to-delivery software engineering, with verification outside the candidate's authority.

### S01/S02: specification and acceptance map

Reuse the existing Spec Kit adapter, offline blueprint and verifier introduced through #58. A spec should provide stable requirement IDs, observable expected behavior, architecture/file ownership, dependencies, prohibited changes, build/test commands and deliverables. The verifier owns a mapping from each requirement to one or more independent checks, with an explicit reason for manual-only criteria. Distinguish implementation bugs, invalid fixtures, verifier infrastructure failures and false failures; do not hide a failed gate. Retain the previously verified candidate if an optional correction worsens it.

Prepare regression cases for the parcel-ledger cross-module message and whitespace misses, plus two fresh held-out specs not exposed to candidate workers. Compare with/without verifier checks on the same frozen inputs; record hidden acceptance, false alarms, total elapsed time and interventions. Existing fixture #64 is a reference/negative-control test, not model-generated success. Approve pinned Spec Kit installation separately; do not install dependencies opportunistically.

### S03: delegation adapter foundation (#15)

Proposed boundary to verify against the installed Hermes API before coding:

- Parent owns goal, spec and integration decision; child receives subtask ID, read-only input revision, explicit writable path set, deadline, allowed tools and acceptance references.
- Child returns candidate artifact/patch, touched paths, summary and outcome. Runner/verifier independently checks artifacts; Hermes child completion is not acceptance.
- Use native delegation and compact repository context first. Keep child concurrency at one and use only the approved broker/profile. CPU-only deterministic tasks bypass inference but remain resource bounded.
- Conflict policy: two children never silently overwrite each other's changes; overlapping writes or stale parent revision cause explicit rejection/replan.
- Offline fixture: a two-module CLI with disjoint parsing and reporting edits, plus a deliberately overlapping edit, child timeout/cancel, path escape refusal, and integration test failure. Stub delegation/broker, use temp directories, no network or engine launch. Assert no accepted status for failed integration. Native isolation limitations still apply.

Next implementation deliverable: reviewed compatibility note (installed revision, API feature, upstream license), proposed adapter mapping to existing task IDs, and these fixture tests. Don't introduce Aider/Pi until a bottleneck and paired improvement justify it.

### S04: factory pilot (#16)

Freeze a fresh held-out application specification, starting workspace, approved dependencies, scoring and task time budget before model execution. Require spec, plan, multi-file implementation, tests, package/build, README, operating/deployment instructions and reproducible offline build. Verifier checks both positive and negative behavior, dependency boundaries and completeness. Report candidate acceptance and agent completion separately, interventions, retries, failures, time and recoverability. No external deployment. The CPU numerical pilot is not a software factory pass.

## 5. M3 — Efficient Intelligence (#17–#22)

Goal: improve verified completions per elapsed time on the existing laptop, without sacrificing safety or quality.

### I01/I02: broker and model selection

Reuse broker stub implementation from #58; reconcile #62 activation follow-ups. Test streaming, cancellation/disconnect, queue and admission refusal, heartbeat, recovery, local profile route coverage and absence of cloud fallback. Activation only after the required gates; compare direct vs broker matched overhead, including failures. Do not introduce a second inference authority.

Model candidate card: exact model/revision/quantization and artifact hash, native Windows backend and graph support, context/KV and tool compatibility, licensing, disk footprint and free-space reserve, expected latency, rollback, current viability status. Compare Qwen3.6/GPT-OSS only after authorized compatibility/download and feasible latency; same tasks/quality bar as baseline. Keep rejected models and reasons. Do not infer tool competence from safe launch.

### I03/I04: optimization and calibration (#19/#20)

Use existing matrices and simulator rather than duplicate tuning. Freeze prompt/model/engine hash, effective flags and a baseline for each comparison; isolate one variable. Warm/cold trials must be reported separately. Record prefill, TTFT, decode, cache hits, actual occupancy, expert traffic versus physical system I/O, RAM/VRAM, elapsed time, cleanup and correctness. Abort on existing supervisor warning policy; resolve #70 protocol discrepancy before relevant runs. Skipped arms remain skipped, never imputed.

For real trace calibration, pin trace format and capture limitations, replay the actually measured baseline, compare predicted versus observed cache misses and traffic, declare tolerance before looking at results and hold out a separate trace. If trace access/telemetry is unavailable, explicitly retain synthetic-only status. Only then rank policies and propose the smallest reversible live comparison. No raw storage queries or engine modification without approved ADR. 10 tok/s remains a target, not a gate or guarantee.

### I05: actual context and endurance (#21)

Offline fixture generator design: deterministic corpus at several target token lengths; multiple evidence locations (front/middle/end), decoys, exact retrieval, cross-fact composition and continuation. Record actual tokenization by the selected engine, not approximate character count or configured window. Hold retrieval and reasoning verdicts separately; include overflow/truncation and missing-evidence cases. Do not promise a particular occupancy if the engine cannot admit it.

Proposed staged sequence: bounded 4K control → actual 16K → 32K → 64K only if previous correctness/admission holds. Record resource headroom, I/O, available thermal readings and faults, step-boundary re-admission; unavailable temperature stays unknown. Endurance stages only as explicitly approved attended slots within current limits, no automatic escalation to unattended runs.

### I06: paired RIEF protocol (#22), offline-actionable

Pre-register original held-out tasks (not AstraFlow), initial workspace hashes, spec/evaluator hashes, allowed tools and time/attempt ceilings. Suggested strata: multi-file repair, feature/integration build, repository analysis, document reasoning and recovery; choose sample size and repetitions before evaluation, report any quota-induced censoring. Do not reveal private evaluator cases to either arm. Athena arm uses local inference only; Claude Code + Opus is a separately authorized comparator, never an Athena fallback.

- Pair by task and seed/workspace; alternate or predeclare arm order; no cross-arm reuse of solutions or extra help. Document differences in native tool environment and available time.
- Start wall clock at task start (include task-attributable model startup, tools, retries, checks, recovery); report setup separately if shared. End at verified acceptance, failure or declared cap.
- Primary metric: independently accepted tasks / total wall-clock hours, including failed attempts. Also publish paired acceptance, wall-time differences, timeout/failure categories, interventions, token/request data where available, and local resource usage with coverage limits.
- Report per-stratum counts, median/range and paired differences; if sample supports uncertainty estimation, resample at task rather than individual-check level. Zero accepted tasks means zero throughput, not a fabricated speedup. Do not derive general intelligence or Opus parity from a tiny benchmark.
- Next artifact: frozen protocol, task manifest (IDs/hashes not hidden contents), evaluator ownership and empty receipt template. No comparator or local run authorized by this document.

## 6. M4 — Autonomous Experimentation (#23/#24)

Goal: independently reproducible hypothesis → bounded candidate → evaluation → retain/discard, with durable provenance.

Reuse the versioned experiment engine and ledger already integrated through #58. Verify #65/#66/#71 integrity fixes and #59/#69 pilot evidence against actual merged revisions. The proposed minimal experiment record contains baseline ID/hash, hypothesis, allowed changes, independent evaluator ID/hash, metrics and direction, correctness gate, fixed seeds, candidate/time/inference/resource budgets, stop and retention policy. A result contains candidate hash, evaluator verdict, measurements, reason to retain/discard, costs, parent lineage and receipt. Record interrupted, invalid and negative outcomes too.

Offline negative controls: malformed spec, evaluator drift, candidate outside allowed paths, failed correctness despite faster runtime, crash during ledger append, altered/truncated committed record, budget exhaustion and resume after interrupted attempt. Ensure an independent reviewer can reproduce retained results from pinned inputs; do not treat hash chains as adversarial protection against a writer able to replace both log and head.

Pilot: reuse deterministic numerical optimization fixture and its independent evaluator; conventional CPU search first, no LLM for numerical parameters unless justified. Compare matched baseline and fixed-budget candidate search; fresh seeds, a negative control, failure cost, uncertainty and actual work counts. CPU fixture results are not evidence of autonomous LLM experimentation. Any attended/local-model extension is a distinct approved experiment.

## 7. M5 — Research Laboratory (#25/#26)

Goal: source-grounded research and reproducible computational findings; no automatic novelty claim.

### R01: source/claim foundation (#25)

Proposed v1 semantic contract (choose storage only after reviewing existing utilities and E01 interface; no new dependency required by this proposal):

| Entity | Minimum fields and invariants |
|---|---|
| Source | stable source ID, title, authors if known, canonical locator/DOI, publication/retrieval dates if known, revision/content hash, access/license and retrieval method |
| Excerpt | excerpt ID, source ID and revision/hash, page/section/offset or equivalent locator, text or local-only reference and hash, permitted quotation status |
| Claim | claim ID, text, kind (literature / hypothesis / observation / interpretation / unsupported), supporting and contradicting evidence IDs, uncertainty rationale, review status |
| Observation | experiment/run ID, evaluator verdict reference, metric/value/unit, seed/environment and receipt hash |
| Report | report revision, claim IDs, unresolved gaps, limitations, source list and review verdict |

A source ID is not evidence by itself: link a locatable excerpt or observation to a claim. Preserve contradictory evidence; unsupported claims remain explicitly marked, never silently promoted. If source content is restricted, keep local references/hashes and permissible metadata rather than copying it into Git. External retrieval permission is separate from local inference permission. Reuse Hermes research skills/tools through an adapter, no parallel executive.

First offline implementation candidate: a small standard-library synthetic corpus, fixed versioned JSON fixtures and independent validator, with storage choice documented after comparing existing stores. Include one supported literature claim, one contradicting source, an uncited assertion, an unknown publication date, a revision mismatch, a dangling excerpt ID, a hypothesis correctly marked unverified, and a computational observation linked to an E01 receipt. Validator reports structural failures and unresolved claims separately; semantic entailment remains a human review task. Freeze expected results outside the candidate workspace. Tests for malformed/duplicate IDs, dangling references, wrong hashes, missing locators, unavailable sources and deterministic report export. No live research or external source downloads required.

Next: issue claim by Research Laboratory implementer once E01 interface stable; propose schema and fixture PR, independent review, then integrate with research workflow. No generated citations, automatic acceptance or new state authority.

### R02: research reproduction pilot (#26)

Pick a bounded published result only after checking availability of lawful inputs, method detail, deterministic reproducibility, CPU feasibility on Windows and evaluator independence. Pre-register original result/citation, target metric and tolerance, fixed seeds and environment, deviations, negative controls and resource budget. Separate numerical reproduction from scientific validity and novelty. Use E01 for attempts and R01 for evidence. Deliver method, result, independent metric, discrepancies, exact reproduction instructions and limitations; obtain human scientific review. A fixture or illustrative simulation is not reproduction of a published claim.

## 8. M6 — Continuous Optimization (#27/#28)

Goal: controlled improvement of tasks and experiments, not a self-authorizing runtime.

### O01: advanced search feasibility (#27)

Require a documented limitation of sequential/simple search on a fixed evaluator before considering AIDE/OpenEvolve. Review license, dependencies, native compatibility, state ownership, checkpoint/restart semantics, broker integration and resource overhead. Compare sequential, tree and evolutionary policy on identical initial candidates, allowed mutation scope, evaluator and total wall/evaluation/inference budget. Use common seeds and hold out fresh cases. Report best verified result, verified candidates per cost, invalid/failing candidates, recovery and overhead. Keep the simplest method unless repeated verified improvements justify adoption; no new inference provider or second executive.

### O02: controlled self-optimization (#28)

Proposed candidate lifecycle: request → approved bounded spec → isolated branch/workspace → candidate patch → independent regression/evaluation → reviewed accept/reject recommendation → explicit human promotion or rollback. This is a proposal over existing runner/experiment contracts, not a new agent.

Start with non-runtime fixtures and benign changes; never allow candidates to rewrite safety, lease, approvals, evaluator, tests, budget enforcement or their own promotion policy. Candidate workspace is not a security boundary. Require actual independently validated containment before unattended/unrestricted claims. Freeze baseline, authorized paths, prohibited paths, regression gates, total time/retry/resource budget and rollback ref. Negative fixtures: forbidden change, evaluator mutation, stale baseline, crash, budget breach, failed hidden regression and promotion without explicit approval. Every rejected or interrupted candidate remains auditable. Promotion cannot be an implicit side effect of scoring, restarting or improving a metric.

Long-horizon progression: deterministic recovery offline → attended bounded single task → attended multi-step run with deliberate cancellation/recovery → separately reviewed endurance. No automatic progression or unattended release; stop on unresolved safety/cleanup fault. Owner approves each sensitive change and release.

## 9. Suggested next claims (not assignments)

1. Lead finishes the current M1 attended acceptance and release decisions; no foundation work may interrupt it.
2. When an implementation slot is authorized, choose one of #15 (delegation adapter fixture) or #25 (source/claim fixture, once E01 interface stable); both are offline-first and avoid runtime shared files if scoped correctly.
3. Evaluation owner can review/freeze #22 paired protocol and #21 context fixtures without launching a model; coordinate hidden task ownership with #14/#16.
4. Existing M4 pilot/ledger and M3 broker/performance work follows the current integration queue. M6 remains design-only until its prerequisites and evidence are satisfied.

Use [#29](https://github.com/reverez/Athena/issues/29) to claim, update and hand off work. This document proposes no new dependencies, model downloads, system changes, issue closures, release approval or live slot. Independent Lead review and owner-controlled merge are required.
