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
