# Step-scope audit (Software Factory G2)

Refs #16 and #64. This is an implementation candidate for a **postcondition**, not an OS-level write restriction or milestone acceptance. The existing Spec Kit mapper supplies `allowed_files` on each agent step; the runner currently does not enforce them. This utility consumes that reviewed exact-file list and complete trusted inventories supplied by the runtime owner. It neither runs agents nor touches task state.

## Example

```python
from factory.scope_audit import Scope, audit

# Inventories must be captured by a trusted coordinator, not supplied by an agent.
scope = Scope.freeze(step["allowed_files"], before_inventory)
report = audit(scope, before_inventory, after_inventory)
if report["status"] != "net_changes_within_scope":
    # Preserve evidence and stop for operator review.
    ...
```

Inventories are dictionaries of exact portable relative file paths to SHA-256 content digests. The scope must be a nonempty explicit file list approved before the attempt. Missing scopes require clarification/review, not implicit all-file authority. The narrow ASCII path grammar excludes wildcards, traversal, absolute paths, alternate data streams, trailing dots and reserved device names. Windows case aliases (including directory prefixes) and ambiguous file-directory conversions are refused. Protected metadata (.git, .hermeslab, __pycache__) may appear unchanged in an inventory but cannot be authorized by an agent step. Public project tests may be changed only if explicitly included; independent held-out checks are never candidate-controlled.

A report binds both inventory digests and sorted allowed paths and lists every net addition, deletion and content modification. No-op steps are not considered completed by this audit. Scope/baseline drift and malformed inventories raise ScopeError; out-of-scope changes return scope_violation. Even a passing report requires independent task verification. Digest format is specific to this inventory; do not assume equivalence to the runtime verifier's filtered candidate digest. This is not a signed receipt or authorization token.

## Integration instructions for Lead/Runtime

1. Freeze reviewed step scope and trusted full inventory before each attempt. Capture after child/agent exit and process settlement; protect the scope and capture metadata outside the writable tree. Reject missing/incomplete inventories and changed baseline before starting. Capture all relevant files, not merely `context.files` (which excludes metadata and bytecode). Independently address reparse points, hard links, alternate streams, permissions, transient writes and other filesystem effects.
2. Run the audit before marking the step successful, allowing retries, or delivering any candidate. On invalid audit or violation, preserve both inventories and evidence, stop for review, and use the existing task recovery/rollback process. Do not automatically delete unexpected files or widen allowed paths. A retry needs a trusted baseline and separate approval policy.
3. Integrate with the existing independent verifier (candidate and evaluator pins); keep task state/approval and delivery authority unchanged. If #79 is adopted, reuse its child coordination contract rather than running an alternate dispatcher. This utility covers individual mapped steps including nondelegated ones.
4. Apply scope auditing only after the coordinator defines how runtime-generated metadata is accounted for. Do not hide candidate writes via broad exclusions. A same-user process can evade net-change checks by writing and restoring bytes, modifying paths outside the captured tree, or rewriting the evidence itself. Filesystem isolation and the EXP-12 decision are separate gates.

## Tests

```powershell
python -B -m unittest factory.tests.test_scope_audit -v
```

Eight synthetic methods exercise explicit file lists, modifications/additions/deletions, protected metadata, Windows aliases, stale baseline, malformed inventories and deterministic reporting. Included automatically by existing portable Factory test discovery; no new workflow or dependency. No live pilot, actual enforcement or merge is authorized.

## Bounded workspace inventory helper

`factory.inventory.capture(root, limits=Limits())` provides the read-only file inventory for a coordinator-approved, quiescent workspace. It performs two bounded full traversals; checks every ancestor of the root for links/reparse points; refuses nonregular files, hard links, unsupported relative names, incomplete reads, and detected drift in file identity/content or directory metadata. The default caps are 10,000 files, 20,000 entries, 5 MiB per file and 200 MiB total per pass. No files are intentionally excluded. This is deliberately conservative; unsupported repositories need a reviewed policy, not silently omitted files.

```python
from factory.inventory import capture
from factory.scope_audit import Scope, audit

before = capture(approved_workspace)
scope = Scope.freeze(step["allowed_files"], before["inventory"])
# Existing supervised runner executes and settles the process here.
after = capture(approved_workspace)
report = audit(scope, before["inventory"], after["inventory"])
```

The caller must ensure quiescence and protect the root, policy and receipt custody. Double capture is not atomic or safe against a hostile concurrent writer; there are still path race windows. Empty directories are checked for stability within capture but are not included in the file-content manifest. ACLs, alternate data streams, directory-only changes, restored transient edits and outside-tree writes are not detected. The helper does not enforce isolation or execute, repair, delete, or promote anything. Existing task/approval and independent verifier authority remains unchanged.

Ten additional portable tests use temporary directories to check real file hashing, protected metadata, limits, hard links, symlink/reparse rejection, drift and incomplete reads. Symlink/hard-link creation controls may skip if the host disallows creation; the reparse-attribute control is mandatory. The existing Factory CI discovers them.

## Attempt receipt persistence

`factory.scope_receipts` now provides an offline, write-once receipt API for the trusted task coordinator. Use a separately approved, existing receipt directory outside the writable workspace. Retain the returned digests in trusted coordinator state; do not reconstruct expected pins from potentially modified files.

```python
from factory.inventory import capture
from factory.scope_receipts import begin, finish, review

key = {"task_id": task["id"], "step_id": step["id"], "attempt": attempt}
before = capture(approved_workspace)["inventory"]
start_pin = begin(receipt_directory, **key, allowed_files=reviewed_files, before=before)
# Persist start_pin in coordinator state BEFORE starting the agent.
# Existing coordinator executes and confirms process settlement.
after = capture(approved_workspace)["inventory"]
end_pin = finish(receipt_directory, **key, start_sha256=start_pin,
                 after=after, outcome=settled_outcome)
# Persist end_pin in coordinator state; independently recapture before review.
result = review(receipt_directory, **key, start_sha256=start_pin,
                finish_sha256=end_pin, current=capture(approved_workspace)["inventory"])
```

Start records bind exact task, step and attempt identity, the reviewed scope, and the full before inventory. Finish records bind the start receipt digest, full after inventory, settled outcome and recomputable audit. Each file is exclusively created, flushed and fsynced, never overwritten. If writing fails, a partial file may remain: preserve it and block retry. On resume, require externally retained start and finish pins, verify both receipt bytes and recompute the audit. Missing, partial, stale or tampered receipts require operator review; a fresh baseline must not legitimize an unfinished attempt. Successful completion within scope is only eligible for existing independent verification, not retry or delivery authorization. Failed/cancelled/interrupted outcomes or violations require review.

This helper does not implement the runner state transaction, exclusive writer ownership, durable external pin persistence, discovery of historical attempts, or process-settlement verification. The coordinator must serialize attempts and reject any unfinished prior attempt before opening a new one. File fsync is not a Windows power-loss durability qualification; same-user modification of receipts and external pins remains outside this trust boundary. No runtime launch, task submission, cleanup, rollback or source apply is performed. The receipt directory, receipt files and inventories may disclose source paths and must remain local under approved retention/permissions.

Ten additional tests use temporary actual receipt files for exclusive creation, round trip, incomplete attempts, cancellation, stale state, corruption and scope violations. Existing Factory CI discovers them.

## Ordered attempt history and restart review

`factory.scope_history.check_history` adds a read-only recovery check over a dedicated task receipt directory. The coordinator supplies an independently retained ordered list of expected attempt identities and start/finish digests, the approved original inventory digest, and a fresh trusted current inventory. The directory must contain exactly those receipt files, not arbitrary agent outputs.

```python
from factory.scope_history import check_history

result = check_history(
    receipt_directory, task_id=task["id"],
    expected=trusted_attempt_history,
    initial_sha256=approved_initial_inventory_sha256,
    current=capture(approved_workspace)["inventory"],
)
```

The check refuses missing or extra files, unsupported receipt objects, incomplete or invalid pins, sequence gaps, noncontiguous step histories, any prior failed/cancelled/interrupted or out-of-scope attempt, baseline discontinuities, tampered bytes and drift from the latest settled inventory. Each prior audit is recomputed using the pinned receipts. An empty history is consistent only when the directory is empty and the current inventory matches the approved original digest.

A consistent history is not permission to resume, retry, deliver or execute. The coordinator must retain the authoritative step ordering and attempt list durably, check the task lock and settlement, bind the actual approved task scope, and make a separate operator-controlled recovery decision. This conservative initial policy does not handle legitimate coordinator writes between audited attempts or recovery from a failed historical attempt; those require separately reviewed transition records or a fresh explicitly authorized task. It cannot detect coordinated alteration of both the directory and the external trusted state, and directory inspection is not atomic against a hostile writer.

Ten additional actual-file synthetic test methods cover multi-step continuity, empty history, missing and unfinished attempts, cancelled and violating outcomes, reordering, stale inventories and tampered or foreign objects. Existing Factory CI discovers them.

## Strict supervised task-state reconciliation

`factory.scope_task.review_task` connects the existing task.json step shape with the independently retained scope and history records. It is a read-only recovery precondition, not a task runner.

```python
from factory.scope_task import review_task

report = review_task(
    task, receipt_directory, approved_task_id=reviewed_task_id,
    approved_steps=reviewed_ordered_scopes, expected=trusted_attempt_history,
    initial_sha256=approved_initial_inventory_sha256,
    current=capture(approved_workspace)["inventory"],
)
```

The initial profile permits supervised mapped agent steps with explicit reviewed scope, deterministic inspect/verify/deliver steps, and exactly one successful attempt per completed scoped step. It reconciles the actual step IDs, order, scope, dependency statuses, attempt counts and recorded decomposition gate with the externally approved scoped step list and receipt history. Pending steps with historical attempts, failed/running/skipped steps, changed scopes, missing gates, repeated agent attempts, unsupported self-check/decompose steps and receipt mismatches are refused. It returns settled and pending scoped step IDs without mutating task state or authorizing resume, retry, delivery or execution.

The approved scope list must come from the independently reviewed draft, not from current task.json. The coordinator must independently bind the complete reviewed draft (including instructions, dependency graph, permissions, acceptance commands and verifier), retain trusted pins, hold the task lock, verify quiescence and authorize recovery. The helper is not a full task-draft validator or state-machine implementation. Legitimate retries, coordinator writes between scoped steps, interrupted deterministic steps and other workflows require separate reviewed policies. Do not silently broaden this profile or interpret a consistent result as permission to launch. Ten additional tests cover the existing task-shaped dictionaries and real temporary receipt files.

## Full prepared-plan binding on resume

After independent review of the prepared task (see #100 create guard), but before publishing it, retain the plan digest from `factory.scope_plan.freeze_plan` in trusted coordinator state. Bind the exact prepared task identity, source/workspace paths, initial inventory digest, acceptance commands, criteria, permissions, complete static step payloads (instructions, dependency edges, scope, attempt caps) and independent verifier bytes. This is a new scope-recovery pin, not a replacement for #100's submission/approval pins.

```python
from factory.scope_plan import freeze_plan, review_pinned_task

plan_pin = freeze_plan(prepared_task, initial_sha256=approved_initial_inventory_sha256,
                       verifier_bytes=reviewed_verifier_bytes)
# Retain plan_pin independently, before publication; existing authorization unchanged.
report = review_pinned_task(
    current_task, receipt_directory, expected_plan_sha256=plan_pin,
    initial_sha256=approved_initial_inventory_sha256,
    verifier_bytes=current_trusted_verifier_bytes,
    expected=trusted_attempt_history,
    current=capture(approved_workspace)["inventory"],
)
```

The strict v1 projection permits only the current supervised project task schema and known static/dynamic fields. The canonical digest excludes runtime progress (status, attempt counts, route observations, timestamps and results); the existing task-history bridge separately reconciles relevant step progress. Unknown control fields, model override/feedback, unreviewed schema extensions and changed static fields are refused. Verifier bytes must match the original reviewed pin even if current task metadata has been coherently changed. The retained digest itself must not be reconstructed from the current task at recovery.

This is intentionally a narrow review-only profile; no authorization, runtime mutation, actual task lock, verifier execution, permission enforcement, or trusted external pin persistence. The coordinator must still verify the entire original draft before freezing, establish process settlement, capture actual root and verifier bytes under trusted custody, and independently recheck relevant state before continuing. A consistent report does not prove the truth of runtime result metadata or authorize execution, delivery or retry. Eight additional tests use actual workflow step construction and real temporary receipt files.

## Initial deterministic inspection transition

The native `runner.do_inspect` writes `.hermeslab/context.md` inside the workspace. Without a separate coordinator transition, this legitimate file addition breaks the original baseline-to-agent-history continuity. `factory.scope_inspect` admits precisely one initial context-file addition; protected metadata remains forbidden in agent scope.

The trusted coordinator must capture the pristine workspace before inspect, independently establish successful inspect completion and capture the actual output bytes (including platform-specific line endings) and complete post-inspect inventory, before starting any agent. Record the transition using `record_inspect` with the original plan pin, original inventory digest, verifier bytes and both inventories. Store its returned digest and original context bytes independently. The write-once transition receipt must be outside the dedicated agent-attempt receipt directory.

At recovery, call `review_inspected_task` with the original prepared-plan pin, baseline digest, current independently checked verifier bytes, independently retained transition pin/context bytes, expected agent history and fresh current inventory. It validates the original plan, recomputes the exact context-only transition, and uses its derived candidate digest as the initial agent-history digest. It refuses changed original files, other metadata writes, preexisting context, changed plan, missing evidence, late recording and current drift. There is no general rebaseline API, no permission to alter protected metadata and no authorization to execute or resume. The caller must still serialize operations, verify process settlement, hold task/receipt custody and persist trusted state. Actual runtime inspect execution and interruption transaction remain external; the separate #105 compatibility fixture characterizes the real runner inspection. Nine new synthetic tests cover the receipt and continuity behavior.

## Self-development profile (#110 integration)

The reviewed self-development draft (#110) uses the `feature` workflow with one `from_decompose`
implementation step limited to exact `allowed_files`, so the same supervised decomposition gate applies.
`scope_plan` accepts `project` and `feature` and binds the inspect step's `retrieve` setting as a static
field. `review_task` and `review_inspected_task` take `terminal=True` to review a finished task (status
`done`, no runner, every step done): supervised mode pauses only before the agent step, so the agent
finish receipt and history review happen after the task finishes, and any later write by verification
or delivery outside the agent's allowed files makes the attempt ineligible. `terminal=True` never makes a
task resumable. The default (`terminal=False`) keeps the recovery profile unchanged. The Lead pipeline in
`benchmarks/selfdev_pipeline` drives these calls; the history profile admits one agent attempt. It
freezes the plan with `freeze_plan` right after task creation, on the pristine task, after reviewing the
workspace and baseline copies in the native task directory (`hermeslab.tasks.TASKS/<id>`), and requires that pin at the gate; the finished-task review
reads the exact final task receipt bytes, and settlement requires those same bytes.
