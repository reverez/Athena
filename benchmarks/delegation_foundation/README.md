# Scoped delegation foundation (S03 / #15)

Offline deterministic prototype, not a native Hermes adapter or accepted S03. See [#15](https://github.com/reverez/Athena/issues/15), [runtime interfaces](../../docs/runtime-interfaces.md) and [target architecture](../../docs/strategy/target-architecture.md).

## Reuse decision and boundary

The existing #15 read-only compatibility checkpoint reports installed Hermes revision 1bd4a9154b58, native delegation, persistent goals, Kanban and checkpoints, with default ten children, gateway dispatch and opt-in CLI checkpoints. This PR relies on that reported inspection; it does not independently inspect the installed machine. Reuse Hermes native facilities, with child concurrency one and no uncontrolled gateway dispatch, behind the existing approved profile and broker. Do not build a second scheduler or introduce a separate editing worker absent measured need. Existing Hermes-Lab task state and verifier remain authoritative. The test fixture reuses the existing context.collect helper for bounded repository context.

## Prototype

The contract takes an in-memory mapping of approved portable source paths to immutable bytes, a trusted parent ID, a frozen ordered set of child tasks and their returned deltas. All children work from the same pinned base; the parent consumes results in declared order. Serial order is checked in returned results, not enforced on running processes. Dependencies requiring one child's output must be replanned against a new parent revision.

Each child task declares a stable ID, parent ID, base digest, exact writable paths and elapsed-time budget. Results carry matching IDs/base, outcome, actual elapsed milliseconds and explicit bytes (add/replace) or null (delete). No globs or implicit writes. The parent rejects overlaps, Windows case aliases, file/directory collisions, traversal, reserved/protected names, unknown paths, stale base, missing/out-of-order results, failed/cancelled/timed-out children and child/aggregate budget breaches. Failure returns no candidate; baseline is not changed. The path grammar is deliberately narrow for trusted fixtures, not a general Windows path validator.

Successful integration returns candidate bytes and a deterministic digest over sorted path/content-hash pairs. This digest is prototype-local; map to the existing independent verifier's candidate digest before integrating. A separate review function requires matching candidate/evaluator pins, a receipt digest and an explicitly passing verdict; it returns review_required, never accepted or applied. Digests are declarations unless verified by a trusted verifier. No process launch, disk write, patch application, scheduler, live inference or cloud fallback is implemented.

## Run on Python 3.12

From repository root:

```powershell
python -B -m unittest discover -s benchmarks/delegation_foundation -p "test_*.py" -v
```

The synthetic fixture changes two disjoint modules (parser and reporting), uses a temporary repo with existing compact context collection, merges the deltas, and checks integrated behavior against independently pinned trusted fixture bytes. A bad candidate is refused before code execution. Tests never execute arbitrary generated code. Negative controls cover conflicting scopes, stale base, cancellation/timeouts, path escapes, budgets, invalid changes, file-directory clashes, and failed/mismatched verification.

## Remaining integration gates

- Confirm exact installed API, supported settings and license from pinned upstream source and approved installed profile. Broker activation remains on #17.
- Map to existing task/step identities, runner budget/cancel authority, verifier digest and independently verified receipts. No parallel state store.
- For a real contained pilot, use trusted disposable workspaces and independently verify actual changed paths, reparse points, filesystem permissions and provenance; do not assume in-memory path validation or worktree copies are security isolation.
- Obtain owner approval for attended execution and preserve single-engine admission. Capture actual broker/request/child evidence and independent integration verdict. No acceptance or claim of unattended execution from these synthetic controls.

No source apply, merge or live run authorized by this prototype.

## Observed snapshot and runtime verifier bridge

`adapter.derive_result` derives the exact child delta from complete evaluator-observed source bytes instead of accepting a child-reported patch. Existing contract checks refuse scope violations, implicit missing files, stale base, no-op changes and unsafe paths. `adapter.assemble` accepts ordered observations and uses the original aggregate-budget merge. It still does not establish actual serial execution or capture snapshots itself.

`adapter.check_runtime_digest` uses two fresh observations of the assembled workspace and compares each complete mapping against the in-memory candidate; each observation calls the existing `hermeslab.tasks.candidate_digest` through the same trusted read-only snapshot callback, and the bridge checks the runner's actual independent-verifier result shape (`sha256`, `candidate_sha256`, `all_passed`). The test uses real `context.files` and `tasks.candidate_digest` on a trusted temporary fixture, including a post-verdict drift refusal. This is not a new verifier, apply authority or proof of independence. The two digest schemes remain distinct even if equal for a simple fixture. Do not assume Python path sorting matches across all platforms.

The current mapping policy deliberately excludes protected paths even from the baseline: before real integration, design a complete immutable inventory for tests, verifier files, metadata and other excluded/protected paths, ensure actual Windows containment, verify source snapshot capture and reparse points, and preserve existing task/runner authority. The callback must obtain the inventory and runtime digest from the same quiescent workspace on each observation. Two reads are not a race-proof snapshot. No native delegation, child launch, workspace apply or accepted task is implemented here.

Six additional synthetic test methods run under the existing dedicated CI workflow; it now installs the same existing test dependency (psutil) as the general workflow to import the runtime digest helper. No new project dependency is introduced.
