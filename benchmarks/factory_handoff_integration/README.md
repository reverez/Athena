# G1/G2 cross-PR compatibility checks

Refs #16, #97, #100. This test imports actual implementations from exact reviewed topic snapshots, not copies of their algorithms. Hosted Windows CI temporarily overlays only eleven Python modules from two exact checkout pins on this PR's base tree:

- #97 `49932aa97737dff52bbccef2148c79adb207b079`: `factory/inventory.py`, `factory/scope_audit.py`, `factory/scope_receipts.py`, `factory/scope_history.py`, `factory/scope_task.py`, `factory/scope_plan.py`, `factory/scope_inspect.py`.
- #100 `8db9b73f5c8273ab4c660cae9aebdfc2894c823b`: `factory/spec_review.py`, `factory/spec_submission.py`, `factory/spec_create_guard.py`, `factory/spec_plan_guard.py`.

CI checks both checkout SHAs before overlay. This is disposable hosted integration evidence, not an integrated merge or a modification to either dependency branch. Once both reviewed implementations are on one tree, replace the overlay with ordinary imports and rerun. Recheck the current accepted heads if either moves.

Six test methods cover actual two-pass inventory capture and submission binding, copied baseline identity and drift, document and verifier drift, actual mapped allowed_files scopes over successive edits, out-of-scope document modification and unexpected deletion/addition. Tests create only tiny temporary synthetic source trees and a public verifier fixture. No command execution, model invocation, actual task submission, runner mutation or local machine use.

The copied baseline uses standard-library shutil.copytree, not the runtime's task.create; this does not prove runtime copy fidelity or atomicity. Inventory observations assume trusted quiescent roots. Scope reports detect net file-content changes, not transient writes, alternate streams or actual confinement. The reviewer must still bind the real task creation and independent verifier, enforce runtime stop/recovery, and retain existing approval gates.

On an already integrated tree:

```powershell
python -B -m unittest discover -s benchmarks/factory_handoff_integration -p "test_*.py" -v
```

No new dependencies or issue acceptance.

## Actual task-create boundary characterization

Three additional tests invoke the existing `hermeslab.tasks.create` in a fresh subprocess with an explicitly asserted temporary `HERMESLAB_STATE` and separate temporary held-out directory. The task is created only in a disposable hosted test fixture and its runner is never invoked. These tests use the existing runtime test dependency psutil. They verify an ordinary source's copied workspace and baseline against the reviewed inventory, preserve agent steps and independent verifier gate, and document two negative controls:

- The runtime's source copy deliberately filters paths such as .git, so the full reviewed source inventory can differ from the created workspace. G1 must review an explicitly defined copy policy or require exact full-copy-compatible inputs; never silently treat the digests as interchangeable.
- The current create function pins verifier bytes at creation, not the previously reviewed pin. A changed checker between review and create is therefore detectable by the external guard but not refused by current create alone.

These are characterization tests, not fixes. The accepted runner integration must bind review, source/copy policy, actual copied baseline, verifier and task arguments before publishing a runnable task, with drift or failure routed to review. A successful fixture creation does not establish atomicity, hostile-writer protection or execution authorization. The original six tests continue using the exact G1/G2 pins above; newer #97 receipt persistence is separate and must be checked on the integrated tree.

## Strict create-guard compatibility

Five additional tests use the actual pinned #100 preflight/check_prepared utilities against #97 two-pass capture and real task-create fixtures, including the actual persisted task.json and held-out verifier bytes. They check exact prepared match, copy-excluded source refusal, a checker changed during creation even after the original checker is restored, workspace/baseline drift and persisted gate/permission drift. The runtime still publishes these disposable fixture tasks before the external guard is called. This is compatibility/negative-control evidence only, not atomic staging, runtime enforcement or permission to execute. No runner is invoked. Keep the original #97 inventory/scope snapshot fixed; newer receipt/history modules are outside this test's scope. Lead must retest the accepted combined tree and implement the real private transaction.

## Recovery pin composition and deterministic inspect gap

Two additional tests compose both actual plan guards, real temporary task-create fixtures and #97 durable receipts. The positive case uses simulated coordinator state transitions with no intervening filesystem write, actual start/finish receipts and full two-pass capture. Both guards accept the static plan for review only and reject changed instructions. The second invokes actual deterministic runner.do_inspect (not runner.run) in isolated temporary state. It characterizes the real addition of .hermeslab/context.md before the first agent attempt: the full inventory changes from the reviewed baseline and strict history correctly refuses recovery with no intervening transition receipt. Do not silently ignore .hermeslab or rebaseline after an unrecorded change. Lead must either place deterministic context outside the audited candidate tree or define a narrowly scoped, independently pinned coordinator transition and protect those bytes from agent changes. Inspect status progression is simulated in the fixture; no actual runner loop or inference.

For consolidation, use #100 initial external draft provenance and pre-publication validation, #97 prepared-plan pin/history as the persistent recovery contract, and avoid maintaining two independent authoritative plan schemas. #100 static comparison may be an additional check during integration, not a separate approval. Actual root/custody, process settlement, staging, deterministic-step transitions, receipt persistence and atomic runtime wiring remain Lead-owned. The checkout pins above supersede the previous intermediate test pins; all 16 tests are to be rerun together. No authorization or acceptance.

## Native inspect receipt and publication failure controls

The real deterministic inspect test now continues through the actual #97 `record_inspect` and `review_inspected_task` APIs, using the independently retained original inventory, actual context bytes and prepared plan pin. It records an actual first scoped attempt and confirms the resulting history; subsequent context modification fails closed. This verifies compatibility of the narrow transition, not runtime adoption. The task-state changes and source edit are fixture-controlled.

Two additional native task-create characterization tests inject deterministic OSError at snapshot or event, in separate temporary states. Current `tasks.create` writes the queued task before these operations: `all_tasks` and `load` still expose the failed creation, with no baseline in the snapshot case and no created event in either case. These tests deliberately capture current unsafe publication ordering; after the Lead implements transactional staging, invert the expected visibility assertions and require no runnable task after each failure. The Lead should prepare workspace, baseline, held-out verifier and creation evidence, validate approved pins and only then publish the atomic task.json marker, preserving incomplete staging for review. Treat this as a proposed implementation sequence, not authorization or protection against a hostile same-user process. No task runner or inference invoked. All 18 tests are rerun together at the new pins.

## Native verification boundary controls

Two additional hosted Windows fixtures invoke the actual deterministic `runner.do_verify` through the existing job-object sandbox in temporary task state. A trusted public unittest intentionally writes a harmless README change and returns success: the existing full-inventory history refuses that unrecorded modification. A separate real independent Python checker passes on the copied candidate both before and after protected context bytes are changed; native delivery candidate digest excludes .hermeslab by design, whereas full scope history detects the modification. These tests characterize distinct digest domains, not verifier bypass of an integrated guard. Do not use the filtered native delivery digest as the full audit identity. Strict G2 integration must require no unrecorded full-inventory change across public and independent checks (or run public checks in a separate verified disposable copy), then bind the delivered filtered digest to the exact audited candidate. Require process settlement and independently retained receipts. Only tiny prewritten public fixtures execute; no model, runner loop, actual operator task or local laptop work. Twenty integration methods total.
