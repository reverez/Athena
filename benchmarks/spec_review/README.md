# G1 requirements-to-draft review scaffold

Refs [#16](https://github.com/reverez/Athena/issues/16), [#13](https://github.com/reverez/Athena/issues/13), [#64](https://github.com/reverez/Athena/pull/64). Uses the existing `factory.speckit` parser and `factory.mapping.to_draft`, not another mapper or agent. The integration is deliberately read-only.

The owner/reviewer freezes the original requirements byte digest, stable source requirement IDs, exact allowed acceptance commands in order, approved spec prefix and max agent turns. Stage A may produce the three document byte snapshots and an explicit source-ID → spec-ID/task-ID mapping. The trusted review caller passes these to `factory.spec_review.prepare_review`. All source IDs must map to existing spec requirements and tasks; all spec requirement IDs must be linked; duplicate IDs, unchecked clarifications/placeholders, completed tasks in a fresh build, changed original inputs, unapproved command content and invalid dependencies are refused. Unmapped helper tasks are allowed; the reviewer checks their necessity and scope. This verifies structural traceability, not semantic completeness or truth of an asserted relationship.

The function hashes the exact byte inputs and parses those same bytes, returns the existing supervised task draft with its existing decomposition flags, and binds the registration, document hashes, coverage and draft to a review packet. The packet always says review_required/approved=false. It neither writes a workspace nor runs or approves commands. Exact command matching is not command safety; the independent reviewer must judge commands and actual paths. The proposed max 32 turns / 128 tasks / 128 KiB per document limits and restricted spec prefix grammar need Lead review, not a new runtime policy.

## Claude integration handoff

1. Keep the existing two-stage pilot until evidence justifies G1 automation. Stage A authoring remains the existing task runner; no new executive.
2. Freeze source IDs and commands from the original approved requirements. Have an authorized reviewer confirm semantic coverage (including negative cases, non-functional requirements, dependencies, task scope, acceptance and deliverables). Do not infer that a generated ID mapping is proof of completeness. Hold hidden checks separately.
3. Capture immutable input bytes from a trusted quiescent snapshot. Call prepare_review; review and independently pin the exact packet digest and draft. Returned dictionaries are mutable; recalculate the canonical digest and recheck current document/source bytes and scope before using them. A digest is not an authorization or a signature.
4. At the authorized Stage B submission boundary, verify the reviewed exact draft and source/workspace lineage. Preserve the existing decomposition approval and independent verifier and route any change back to review. Do not send private checker material to the model. G2 file scope and #11 containment remain separate.
5. Only after existing pilot gates and owner authorization, evaluate a bounded actual workflow; record prep overhead, failures, interventions and independent hidden acceptance. This scaffold does not run the pilot.

Offline synthetic checks (repository root):

```powershell
python -B -m unittest discover -s benchmarks/spec_review -p "test_*.py" -v
```

No new dependencies, runtime integration, task authoring automation or model execution.

## Submission-boundary binding extension

`factory.spec_submission.check_submission` rebuilds the review packet from current exact requirements and feature bytes, compares independently retained packet/draft pins and the exact proposed runtime draft, checks the separately reviewed verifier bytes, and binds the full #97-compatible trusted capture to its externally retained inventory digest. It verifies that the captured spec/plan/tasks hashes match the reviewed documents at the registered prefix. The inventory digest uses the same sorted path/hash pair encoding as #97; the trusted capture provider owns path/alias validation and complete capture. Tests here use synthetic captures, not actual #97 filesystem integration. After dependency review, use the accepted #97 capture API and shared manifest_digest rather than maintaining format assumptions.

This returns review_required/submission_authorized=false; it does not call tasks.create or approve a gate. Lead must bind the actual source root and copied baseline to the same inventory, recheck verifier bytes and exact mapped arguments in the real create boundary, reject CLI overrides, and handle drift without starting work. There is no atomicity guarantee across separate capture and create calls; external authorization, actual source/approval custody, scope enforcement and existing independent verification remain required.

## Strict task-create pre-publication contract

`factory.spec_create_guard.preflight` reuses the actual runtime copy exclusions and refuses reviewed trees containing excluded file-bearing directories or excessive total copy size. It deliberately selects strict full-copy-compatible inputs, not a filtered inventory policy. The capture provider must enforce per-file caps, path rules and completeness. `check_prepared` rechecks exact source, workspace and baseline inventories, pinned verifier bytes, effective permissions, mapped steps including the runtime's independent-check insertion, unstarted/unapproved state and copy report. It always returns publication_authorized=false. Seven synthetic tests exercise positive matching and negative drift. The original #105 actual task-create tests characterize the gaps this contract addresses; they do not yet invoke this guard.

Lead-owned integration order: (1) verify separately authorized review and trusted source root, capture limits and verifier identity; (2) run preflight; (3) prepare copies, verifier and task payload in a private staging transaction without publishing task.json; (4) capture both staged trees and check_prepared before publishing; (5) atomically publish only after the existing approvals and ownership checks, or quarantine incomplete staging on failure. Revalidate actual roots and bytes at the boundary. Existing task.create writes task.json before baseline snapshot; do not wrap the published task and claim atomicity. No shared runtime edits here, no scheduler or new authorization. Exact copied identity does not prove confinement. Runtime owners must decide staging/cleanup semantics and add interruption/race tests.

## Immutable reviewed-plan recovery guard

`factory.spec_plan_guard.check_plan` verifies the current task against an independently retained full draft digest, verifier digest, exact task ID and source/workspace identity strings. It reuses the runtime's independent-check insertion and compares all static step fields, order, dependency edges, instructions, scopes and attempt caps, excluding only the seven known mutable execution fields. New feedback/override fields and unknown step fields fail closed in this strict initial profile. Six public synthetic tests cover valid runtime progression and draft/graph/permission/identity/verifier drift. This complements #97 scope history rather than replacing it: invoke both under the existing task lock with independently verified roots, receipt custody, settled processes and current inventory. The guard does not check mutable status/counters/results, approve a gate, authorize resume, or establish path identity from strings alone. Strict recovery after retries or intervening coordinator writes requires a separate reviewed policy. The Lead owns actual runner wiring and combined-tree verification. No runtime or state changes.
