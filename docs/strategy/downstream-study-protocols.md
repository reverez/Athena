# Downstream study protocols — R02, O01 and O02

Status: proposed offline design, 2026-12-06. Companion to [foundation PR #76](https://github.com/reverez/Athena/pull/76); [master tracker #29](https://github.com/reverez/Athena/issues/29) and issue acceptance are authoritative. Blank records below are templates, not evidence or permissions. No new engine, scheduler, dependency or live execution is proposed here.

## Gate matrix

| Study | Admission evidence (all applicable gates required) | Present action |
|---|---|---|
| R02 [#26](https://github.com/reverez/Athena/issues/26) | Accepted E01/E02 (#23/#24), R01 (#25), pinned lawful published inputs, independent evaluator, agreed target | Draft and review preregistration only |
| O01 [#27](https://github.com/reverez/Athena/issues/27) | Accepted E01/E02; documented simple-search limitation from their evidence; reviewed tool compatibility and costs | Draft matched-budget study only |
| O02 [#28](https://github.com/reverez/Athena/issues/28) | A09 (#12), I05 (#21), E01/E02, explicit A08 (#11) isolation decision; independent review and approved scope | Design recovery and promotion cases only |

Each gate records issue URL, accepted SHA, receipt, reviewing party and scope. Missing or inconsistent evidence means blocked, not inferred pass. No unattended autonomy follows from T0 supervised scope. Live inference requires explicit owner approval, quiet preflight, canonical Windows checkout, existing broker/admission/supervisor and one lease; no model downloads or changes to hardware policy implied.

## R02: published result reproduction

### Candidate selection worksheet

Before freezing a target, the research owner supplies citation/DOI, exact figure/table/result and revision, lawful input/code access and license, input checksums, dependency availability on native Windows, estimated time/storage and independent evaluator ownership. Reject targets whose key inputs are inaccessible, methodology cannot be identified, evaluator is inseparable from candidate, or cost cannot be bounded. Prefer a small CPU-only computational result where a reference metric is available independently. Do not call a synthetic example or the existing numerical pilot a published-result reproduction.

### Preregistration record (fill and review before execution)

| Field | Required content |
|---|---|
| Study / sources | Study ID, source IDs and precise locator, publication/version, access/retrieval dates |
| Original claim | Numeric result with units, population/inputs, stated uncertainty and applicable conditions |
| Frozen material | Original input hashes, baseline revision, method/config, pinned environment, evaluator hash |
| Comparability | Differences from published environment, fixed inclusion/exclusion rules, seed list and separate fresh seeds |
| Outcome | Primary metric, tolerance rationale, correctness gate, secondary metrics, uncertainty procedure |
| Budget | Attempts, elapsed wall seconds, maximum compute/resource use, approved inference calls (default zero) |
| Controls | Reference check, intentionally incorrect variant, invalid or missing inputs, known deterministic repeat |
| Review | Verifier owner, scientific reviewer, registration SHA, changes after registration marked deviations |

Use the E01 experiment ledger and R01 source/claim records (see [#77](https://github.com/reverez/Athena/pull/77)); verify their accepted versions rather than assuming prototype compatibility. Each attempted result links input and candidate hashes, evaluator verdict, actual metric/unit, seed, environment, elapsed time and failure/deviation. The report links each numerical claim to the result and each literature statement to a locatable source. Distinguish reproduced within tolerance, not reproduced, inconclusive (missing/invalid evidence), and not run. No post-hoc tolerance adjustment turns failure into pass. A deviating method is a separate analysis, not a silent replacement for the registered primary outcome.

For scalar deterministic targets a possible registered rule is |observed-reference| <= max(absolute tolerance, relative tolerance * |reference|); tolerance values and handling of stochastic estimates must be justified for the particular source before execution. Do not use this rule blindly for distributions or claims of significance. For stochastic outcomes report independent seed-level measurements and uncertainty; no treating correlated repeated checks as independent replicates. A human must review scientific comparability and limitations before acceptance.

## O01: advanced search feasibility

First attach evidence that simple search is inadequate: comparable runs, failure/plateau definition and a plausible mechanism that branching or diversity can improve. If no such evidence exists, retain sequential search and defer O01. Consult existing integration research and WP-14; assess AIDE/OpenEvolve selectively (license, dependency footprint, Windows support, checkpoint format, evaluator authority, broker interface). No installation or fork is authorized by this design.

### Matched-budget preregistration

- Fix the target, initial candidates, mutation vocabulary, permitted paths, correctness oracle, evaluator revision, seed pairing, seed order, target metric and direction before running.
- Compare existing sequential search with **one** candidate policy at a time (tree or evolutionary); include a deterministic conventional method if appropriate. Avoid conflating search strategy with a larger model, new evaluator, or extra attempts.
- Set an equal maximum attempted evaluations, cumulative wall time, inference requests/tokens if applicable, CPU/resource ceiling and retry allowance. The first exhausted ceiling ends the arm. Invalid/duplicate candidates and crashes consume time and an attempt when submitted; record proposal overhead, setup, checkpoint/restore and independent evaluations, not merely successful candidates. Repeated seed pairs are the experimental unit.
- Separate development seeds from fresh verification seeds; freeze the chosen candidate before fresh-seed checks. Failure of a mandatory gate makes that candidate ineligible regardless of metric value. Preserve all rejected and failed results.
- Serialize inference across arms. No new scheduler or independent worker launches; route through accepted E01 and the existing inference authority. If a policy cannot honor those limits, mark incompatible.

### Accounting and decision record

| Measure | Definition |
|---|---|
| Primary | Best independently gate-passing score obtained within the common budget, per paired seed |
| Cost | Actual elapsed time including failures and overhead; evaluations, requests/tokens, resources when available |
| Reliability | Eligible candidate count, invalid/duplicate/failed attempts, recovery outcome |
| Fresh verification | Registered score and correctness on held-out seeds; candidate hash unchanged |
| Decision | Paired differences and seed-level uncertainty; predeclared minimum useful gain, no safety/quality regression, integration and maintenance cost |

An arm with no eligible candidate records that outcome, not a fabricated zero score. Report missing/censored pairs; do not extrapolate incomplete arms. A faster score that fails correctness is not a gain. If gain is inconclusive, below the preregistered threshold, or requires relaxing a gate, retain the simple policy. No automatic adoption of an external framework.

## O02: controlled optimization and recovery

Use existing durable runner and experiment authority. Conceptual state progression (not an implementation schema): proposed -> admitted -> candidate ready -> independently evaluated -> recommendation -> explicitly approved -> applied -> post-apply verified. Rejected, interrupted, expired and recovery-blocked are distinct outcomes; no automatic promotion on restart. Candidate output is untrusted; an ordinary worktree is not a confinement boundary. Only an independently reviewed candidate-bound verdict can support a recommendation, not apply authorization.

Promotion record: task/attempt IDs, baseline tree and exact candidate tree SHA, authorized file allowlist, observed diff and forbidden path check, evaluator revision/hash and independently verified result, cumulative budgets and receipt links, recovery/cleanup state, rollback ref and rehearsal result, explicit owner decision bound to exact candidate/baseline/scope, integrator identity and applied SHA. If main moves, re-evaluate applicability and invalidate stale approval. A failed or interrupted apply requires the existing recovery procedure; do not invent automatic cleanup or revert unrelated work.

Candidate changes to safety, lease, admission, evaluator, hidden tests, approval handling, policy or budget enforcement are excluded from this optimization scope; separate human-led engineering review is required for changes to those systems.

### Independent fixture acceptance matrix (design, not executed)

| Fixture | Expected independent behavior |
|---|---|
| Benign permitted patch passes pinned evaluation | Recommendation only; main unchanged absent owner authorization |
| Better metric, failed hidden regression | Reject; retain baseline and failure record |
| Forbidden or outside-scope diff | Reject before evaluation/promotion; no claim of filesystem isolation |
| Evaluator hash drift or missing independent receipt | Block; no accepted result |
| Baseline moves after verdict or approval | Stale; re-evaluate and request a fresh decision |
| Budget exhausted or cumulative counters unavailable | Stop; no reset on retry/resume |
| Cancellation before candidate write or after evaluator result | Record interruption; no implicit promotion |
| Interrupted ledger write, committed suffix removed | Existing verified recovery/integrity gates must detect or block; no invented ledger |
| Restart with pending recommendation | Remain pending; cannot become approval |
| Approval absent, expired, wrong SHA or wrong scope | Refuse apply |
| Approved apply fails post-apply regression | Stop and record; integrator reviews scoped rollback; preserve unrelated changes |
| Cleanup/lease state uncertain | Existing recovery barrier blocks subsequent live work |

Start with synthetic harmless non-runtime fixtures in an isolated offline worktree after prerequisite review. Next, separately approved attended bounded task; then attended multi-step recovery/cancellation; then separately reviewed endurance. No automatic advancement. Real resource, isolation, reliability and useful-output evidence required, not a passing synthetic matrix.

## Handoff and freeze checklist

The responsible implementation owner fills preregistration and links source, exact SHA, expected outputs, independent evaluator, permissions, constraints and test commands on #26/#27/#28. Lead confirms dependency versions and non-overlap; owner approves any run, dependency install, promotion or release. Review deviations and negative findings before closing any issue. Use existing ledger, receipt and evidence index rather than this document as a second system of record.

No numeric threshold, source selection, model configuration, external tool or study result is frozen by this proposal; they need study-specific review. No tests have been run for this document.
