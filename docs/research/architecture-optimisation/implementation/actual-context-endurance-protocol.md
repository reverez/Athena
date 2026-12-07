# I05 — Actual context and attended endurance: preregistration foundation

Status: proposed design only, refs #21 and #29. No model runs, configuration changes or new authorization. This is a supplement to [experimental protocols](experimental-protocols.md), [Phase 0](phase-0-work-package.md) and [experiment evidence](../../../evidence.md). The model/evaluation owner implements and freezes the actual fixtures. The lead and owner approve each live slot. Do not confuse product milestone M3 with architecture phase numbering.

## 1. Questions and evidence classes

- Can the selected installed route admit, preserve and use actual 16K, 32K and 64K input tokens while meeting correctness and resource limits?
- Where does degradation occur: admission, retrieval, cross-evidence composition, latency, or interruption/recovery?
- Does step-boundary admission reject a new request safely when resource headroom changes, without losing prior accepted work?

Configured maximum context is configuration evidence only. Tokenizer counts of a serialized prompt are planned occupancy; backend-confirmed input count is measured occupancy. Neither successful admission nor a correct short output alone establishes long-context reasoning. Report effective context, truncation, and output reservation separately. Preflight-only and simulator results are not live acceptance.

## 2. Freeze before execution

Record a study ID, exact repository commit, engine/version/model artifact and tokenizer hashes, chat-template revision, route and client revision, effective flags, approved context and output budget, hardware/OS, supervisor policy revision, initial state, fixture-generator version and seed list. Pin full serialized input hash and independent evaluator hash per task and arm. Keep the evaluator and held-out seed mapping outside candidate-controlled paths. No hidden answers or evaluator contents in prompts or public receipts.

For each target define nominal input count (4096, 16384, 32768, 65536 tokens), proposed tolerance ±1% (evaluation owner may revise before freeze), expected backend token-count semantics including special/tool/template tokens, and required generation reserve. The context limit must fit input plus reserve and actual overhead; never quietly shorten the target. If incompatible with approved backend/context, record not admitted or not tested, with reason. Unknown backend occupancy cannot be counted as a measured pass.

Predeclare repetitions, route/arm ordering, cold/warm conditions and caps. Suggested minimum for a first bounded correctness screen is one fixed seed per target and a separate held-out seed per admitted target; this is not sufficient to estimate population reliability. More repetitions require separate budget/approval. The 4K short control is a prerequisite, not a substitute for 16K+ acceptance.

## 3. Offline fixture contract (to implement, not implemented here)

Use deterministic synthetic documents without personal data, network access or third-party dependencies. Each fixture has a manifest (generator revision, seed, target, task ID, serialized prompt SHA-256, tokenization metadata, case type), public prompt and private expected-answer record.

Generate records with unique IDs, controlled values and deterministic distractors from a frozen seed. Insert facts near the first, middle and final input bands; log positions in actual token offsets (proposed bands 5–15%, 45–55%, 85–95%). Verify uniqueness and absence of accidental answer leakage after serialization. Add harmless filler and verify token lengths via the actual pinned tokenizer; generator character count is not a token count.

| Case | Expected evidence | Independent check |
|---|---|---|
| Retrieve early/middle/late | Exact value and record ID | Strict field equality, per location |
| Compose distant facts | Join two/three IDs and compute deterministic result | Recompute from private fixture |
| Distractor / conflicting near-match | Choose correct ID/version based on explicit rule | Exact ID, value, rule outcome |
| Missing evidence | Explicit insufficient-evidence response | No invented value or citation |
| Continuation | Correct prior state after one bounded next step | Pinned prior state and exact transition |
| Overflow/truncation | Refusal or explicit documented truncation handling | No silent pass, no unsafe retry |

Do not include an intentionally oversized live request without an approved safe test plan; exercise synthetic overflow/admission controls offline first. Test generator determinism, distinct held-out seeds, all position bands, no duplicate answer IDs, evaluator rejects wrong values/IDs, missing/extra fields, malformed responses, invented citations and wrong joins. A correct retrieval with incorrect reasoning stays a retrieval pass and a reasoning failure; do not average it into a pass. Allow equivalent structured encodings only if normalized by predeclared deterministic rules.

## 4. Staged run matrix (not authorized)

| Stage | Prerequisites | Outcome / decision |
|---|---|---|
| C0 offline | Review fixture, scorer, existing admission and cleanup paths | Deterministic fixture checks, dry receipt, negative controls |
| C1 attended 4K | Phase 0 accepted, exact route approved, quiet-host clearance | Control correctness, count and cleanup |
| C2 attended 16K | C1 pass and separately authorized slot | Retrieval/composition at measured occupancy |
| C3 attended 32K | C2 pass, budget/headroom review and new approval | Same controls, separate receipt |
| C4 attended 64K | C3 pass, context capacity plus reserve confirmed, new approval | Same controls; unsupported is reported, not forced |
| E1 attended repeated steps | Approved context route; correctness and cleanup reviewed | Bounded workload, re-admission checks at each boundary |
| E2 attended interruption/recovery | E1 reviewed, separate approved operator scenario | Cancel, preserve receipts, verify cleanup and explicit recovery |

Do not advance automatically. A supervisor warning/abort, unresolved ownership, unexpected process/port, count ambiguity, resource-limit breach, timeout, correctness regression or unverified cleanup blocks progression until reviewed; distinguish safety failure from model-quality failure. The existing supervisor and authority set actual limits; this document grants no overrides. No synthetic exhaustion of host RAM, no unattended endurance, no parallel engines, no use of noncanonical live checkout. Never infer clearance from a gap between runs.

## 5. Receipt and reporting contract

One immutable receipt per attempt, including failures. Include:

- study/task/seed/arm ID, immutable input/evaluator/config pins, target and actual input tokens with count source and coverage; output count and reserved tokens; truncation evidence.
- UTC start/end, monotonic elapsed, task-attributable startup, prefill, TTFT, decode and end-to-end timing where measurable, actual generated tokens and number of requests/retries. Distinguish cold/warm and setup.
- retrieval verdict by position, composition, distractor, missing evidence and continuation verdicts; evaluator identity, exact output digest and sanitized independent result.
- minimum available RAM, VRAM peak/coverage, actual system read/write deltas and units, process-specific or expert traffic if independently available, thermal samples or explicit unknown, sampling coverage, supervisor status/warnings/abort reason, admission decisions.
- session/lease identity, cleanup and port/process evidence, recovery barrier status, disposition (pass, quality-fail, safety-stop, timeout, not-admitted, occupancy-unverified, skipped), reason, operator and approval reference.

Capture system I/O separately from logical expert traffic; do not interpret global counters as engine-exclusive physical reads. Do not infer missing thermals or token counts. Preserve partial timing and resource evidence after a failure; no zero imputation. Aggregate per target and case with denominators, skipped/failed arms, median/range for observed repeats, no fabricated speedups. Distinguish raw decode from verified useful output per wall time; a longer prompt is not an improvement by itself.

At each attended endurance step record pre-admission status, requested budget, decision, and post-step resources, committed state hash and remaining approved wall budget. For refusal, verify no new request/process was admitted, prior committed state remains available and the operator can see the reason. At cancellation/termination preserve last accepted step, record cleanup proof and require explicit operator action before resume. Test synthetic refusal/recovery with stubs first, not deliberate resource pressure on AC-Laptop.

## 6. Review and handoff

1. Model/evaluation owner: review count instrumentation per installed route, build the deterministic fixtures and private scorer in isolated offline work, record exact commit and negative-control results.
2. Lead: reconcile actual supervisor limits and #17 broker/lease behavior, verify #4–#12 release prerequisites and quiet-host rules. No change to current runtime is implied.
3. Owner: authorize each named attended slot, model/engine/config and caps.
4. Independent reviewer: inspect raw sanitized receipts and exact pins, verify measured occupancy and correctness separately, record remaining coverage and acceptance decision on #21.

Acceptance remains all criteria on #21: actual 16K/32K/64K retrieval/reasoning, bounded attended endurance and resource evidence, and step-boundary re-admission. This foundation supplies a reviewable protocol only; none of those live gates is met by its existence.
