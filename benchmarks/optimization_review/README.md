# Continuous optimization: pre-implementation review fixtures (O01/O02)

Status: **design-only executable synthetic review**, not a search implementation, experiment result or approval. [#27](https://github.com/reverez/Athena/issues/27) requires demonstrated simple-search limitations after E01/E02; [#28](https://github.com/reverez/Athena/issues/28) additionally requires A09, I05, E01/E02 and the A08 isolation decision. These gates are unchanged.

## Reuse and activation

The existing experiment engine supports sequential search and durable evaluation reservations. Keep it as the authority for experiment execution, evidence and budget accounting. See [engine](../../docs/experiment-engine.md), [workflow proposals](../../docs/strategy/workflows.md) and [strategic backlog](../../docs/strategy/backlog.md). This fixture neither imports nor modifies that engine.

Before a real comparison, document a repeated sequential-search limitation on a useful bounded task (plateau, narrow exploration or poor quality-adjusted cost), with complete baseline and fresh-seed receipts. Only then consider tree/evolutionary alternatives. Review pinned upstream AIDE/OpenEvolve licenses, native-Windows compatibility, integration overhead, dependency footprint, recovery semantics and broker routing. Do not install or import them merely to prepare the milestone. Keep conventional deterministic search when sufficient.

## Proposed comparative protocol

Freeze baseline, evaluator, allowed change scope, environment/conditions, common search seeds, disjoint fresh seeds, positive integer metric units, direction, minimum useful relative gain and equal evaluation/wall/inference budget ceilings. Preserve all attempts, including failures, and compare the retained candidate on fresh seeds. Include baseline evaluation, search, failed evaluations, reproduction, initialization, recovery and all task-attributable costs in the actual arm budget. Record physical resource and supervisor outcomes separately. Repeat across independent targets/seeds before selecting a method; one synthetic fixture cannot establish empirical benefit.

The synthetic review helper checks exact declared pins, common conditions, lineage, nonduplicate candidates, lower bounds on declared attempt/reproduction evaluation cost, passing search candidate reference, fresh score count and final correctness gate. It suppresses comparative eligibility if any arm is incomplete or over budget. A candidate must exceed both original baseline and the best valid sequential result by the predeclared gain threshold. If sequential has no valid reproduced candidate, compare against original baseline; actual review still requires explaining why sequential failed. The result is a list of strategies eligible for further review, never an adoption decision.

Important: hashes and costs are declarations; the helper does not read or authenticate ledger bytes, verify actual path scope, evaluate code, measure resource usage or prove fair budget accounting. The evaluation lower bounds are intentionally partial checks, not proof that all baseline/repeat costs were included. Positive integer metrics and three fixed strategies are synthetic fixture constraints, not a proposed permanent experiment schema.

## O02 promotion review packet (design only)

A future integrator should attach the approved request/scope, exact current baseline and candidate Git revisions and content digests, changed-path manifest, immutable evaluator/spec pins, all regression and fresh-seed receipts, complete budget/supervisor accounting, cleanup result, known limitations, rollback reference, independent reviewer and separate human approval referencing the exact candidate. A stale baseline, candidate/evaluator drift, forbidden path, missing evidence, budget breach, failed regression, unresolved cleanup or missing approval blocks promotion. Recheck on every changed revision.

Do not let a candidate alter lease, supervisor, approval, evaluator, test, permission, budget or promotion logic; no candidate can approve itself. Start with benign non-runtime fixtures only. Disposable workspaces are not security boundaries. The existing owner-controlled Git process remains the only promotion authority. This fixture never calls Git, modifies files, starts inference, invokes tools or executes candidates. Long-horizon trials require separately approved stages and independently demonstrated isolation/recovery.

## Synthetic test command

From repository root (Python 3.12):

```powershell
python -B -m unittest discover -s benchmarks/optimization_review -p "test_*.py" -v
```

Eight test methods exercise material gain over sequential, minimize/maximize, correctness failures, incomplete or over-budget arms, pin drift, invalid seeds/scores, lineage and declared cost checks. All example scores are invented. The test helper always returns no promotion authority; incomplete results carry no eligibility recommendation.

No live trials, candidate modification, download, third-party dependency, additional scheduler or milestone closure are authorized.

## Executable synthetic O02 packet review

`promotion_packet.review_packet` exercises the proposed promotion review fields without implementing promotion. It checks declared exact plan/baseline/candidate/evaluator/spec/scope/rollback pins, explicit changed paths in a deliberately narrow benign fixture namespace, budget ceilings, regression/reproduction receipts, settled recovery and rollback rehearsal. A separate synthetic owner decision binds the exact packet digest and candidate/baseline/scope. A changed packet, stale baseline, missing decision or unresolved recovery blocks the fixture. A consistent result is **review required** and always reports `promotion_authorized: false`.

The nine added tests use invented declarations only. No actual Git diff, receipt bytes, human identity, expiry, approval authenticity, evaluator execution, durable budget history or recovery state is verified. The helper is not a permission check, state machine, path sandbox, production policy or authorization mechanism; do not wire it to apply or release. The existing integrator, owner-controlled Git process and #28 prerequisite gates remain authoritative.
