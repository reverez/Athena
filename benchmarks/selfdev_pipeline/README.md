# Self-development pipeline: one custody record (review only)

Refs #110, #29. Lead-side composition of the review-only self-development steps integrated in #110
(#104 task pack, draft, delivery and receipt; #106 Git capture, staging and native-copy handoff; #108
settlement). The #110 integration contract chained these steps inside a test, with the reviewer's
binding of the capture to the requested revision written as test glue. `pipeline.py` makes that chain
the one Lead entry point, in three calls around the owner-authorized live task:

| Call | When | What it does |
|---|---|---|
| `prepare` | before the slot | checks the pack against its reviewed pin before querying Git; captures the pack's own `base_sha` and source paths; refuses a capture of another revision or with other bytes before anything is written; builds the reviewed draft; stages and reviews the stage; returns the **custody record** and its SHA-256 |
| `check_copy` | after task creation copies the stage | checks the record pin, then the runtime workspace and baseline against the record's commit, manifest and receipt pins |
| `settle` | after the task finishes | checks the record pin; requires the same pack, draft and private reference (held in the record as a hash); proves the observed baseline equals the frozen source; runs the existing final receipt review, or the combined delivery/settlement review when session and observer evidence is supplied |

Every pin a step consumes comes from the record, never from the caller or the candidate. The record holds
pins only: no source bytes and no evaluator digest. The Lead retains the record and its pin outside
candidate custody. Every result keeps submission, publication, promotion and cleanup authority false.

Between `check_copy` and `settle` the owner-authorized operator creates and runs the task from the draft
through the managed launcher; this module never creates, publishes, runs or applies a task, starts
inference or cleans up.

## With the #97 scope history

With #97 integrated, five more calls cover the created task, the coordinator's inspect step and the
single agent attempt:

| Call | When | What it does |
|---|---|---|
| `freeze_task` | right after task creation, before any step runs | replaces `check_copy`: requires the task to be the recorded draft with its independent check, sourced from the record's stage, with the verifier bytes matching the private pin and exactly one agent step with one attempt; requires `task.workspace` and `task.source` to be exactly the strings the runtime writes (`hermeslab.tasks.TASKS/<id>/workspace` and the resolved stage), not aliases such as junctions or relative paths, and runs the copy review there and on its `baseline`, so it cannot be skipped or pointed at another root, even one with the same task id and identical bytes; freezes the pristine static plan (#97 `freeze_plan`: identity, source, workspace, `source_copy`, steps); returns the **prepared-task record** and its pin |
| `open_attempt` | at the supervised decomposition gate (inspect done, agent not started, gate unapproved, no runner) | requires the prepared record's pin, the same task, and the task still matching the frozen plan; records #97's exact inspect transition from the record's frozen source to the observed workspace (only `.hermeslab/context.md` may appear) and opens the write-once agent start receipt; returns the **run record** (with the resolved transition and attempt receipt directories, which must be distinct, existing and outside the task directory) and its pin |
| `close_attempt` | after the task finishes | on the pinned final task receipt bytes (strict JSON, same task, frozen plan, one integer attempt), writes the agent finish receipt from the settled final workspace into the attempt directory recorded in the run record |
| `review_history` | then | #97 finished-task review (`terminal=True`) of the exact final task receipt bytes under the reviewer's pin; returns `history_sha256`, the pin of {run record, receipt bytes, report} |
| `settle_projected` | then | requires `history_sha256` for these exact receipt bytes and the frozen static plan, then `scope_projection.project` from the full inventory (source plus the context file only, unchanged between two captures) to source-only bytes, then `settle` |

`before_delivery` and `after_delivery` are the reviewer's two captures of the workspace after the
runtime's deliver step, at the start and end of the delivery review; they are not a capture before
native delivery.

Supervised mode pauses only before the agent step, so the finish receipt and history review run after
the task finishes. Any write outside the agent's allowed files by later steps, including verification
bytecode, makes the attempt ineligible. Retry histories are not supported: the profile admits one attempt.

Not covered: task-lock and workspace custody; authenticated receipts; physical cleanup; a pre-delivery
pause; Release A/T0 acceptance. The tests supply workspace byte maps (their tree reader follows file
links); a bounded live inventory capture that refuses links and hardlinks is separate pilot wiring.

## Attended-pilot wiring (`pilot.py`)

`pipeline.py` reviews byte maps that a trusted caller supplies. `pilot.py` is that caller for one attended
task. It observes everything from disk and keeps each result in a write-once custody directory:

| Step | Operator before it | What it does |
|---|---|---|
| `start` | reviewed pack, policy, registry, private reference and their pins | `prepare`; retains the inputs, record, draft and stage |
| `create` | none | native `tasks.create` from the reviewed draft (the Lead creates the task, not the agent), then `freeze_task` on the published `task.json` |
| `gate` | `hermeslab task run <id>` to the decomposition gate | bounded capture of the workspace, `open_attempt` on the published task; retains the context bytes and run record |
| `review` | `hermeslab task approve <id>`, run to completion | `close_attempt` and `review_history` on the published final `task.json` bytes; retains those bytes |
| `settle` | none | requires the published task unchanged since review, captures the workspace, the native deliverables and candidate digest, the baseline, and the workspace again, then `settle_projected` |

    python benchmarks/selfdev_pipeline/pilot.py start --custody <dir> --pack pack.json --pack-sha256 <pin> --policy policy.json --registry registry.json --registry-sha256 <pin> --private-reference private.json --repo <repo> --scratch <dir>
    python benchmarks/selfdev_pipeline/pilot.py create --custody <dir> --verifier verifier.py
    python benchmarks/selfdev_pipeline/pilot.py gate --custody <dir> --verifier verifier.py
    python benchmarks/selfdev_pipeline/pilot.py review --custody <dir> --verifier verifier.py
    python benchmarks/selfdev_pipeline/pilot.py settle --custody <dir> --verifier verifier.py --python-executable <interpreter>

Capture uses `factory.inventory` (two bounded passes, refusing links, reparse points, hard links and
case aliases), then reads each file's bytes, checks them against the inventory and captures once more.
Single files (task, verifier, deliverables, custody entries) are read only as plain single-link files.
The custody directory must be disjoint from the task store, the repository and the staging parent.

Not provided: protection of the custody directory from other local writers (it is a plain directory),
process quiescence during a step, runner execution, gate approval, inference, cleanup and promotion.
This wiring was not run live. 15 offline tests (`test_pilot.py`) drive it against the native task store
on disk:
- real `tasks.create`, `runner.do_inspect`, `runner.do_deliver` and `tasks.save`;
- a scripted agent edit and scripted verification verdicts.

They refuse:
- custody inside the task store;
- a repeated step, or a step run out of order;
- a hard link in the workspace;
- a task edited after `create`;
- an out-of-scope edit;
- a task re-published after review;
- workspace drift after review;
- edited deliverables;
- edited retained context, or an edited custody entry;
- a published task carrying another task's ID;
- capture races (simulated);
- hard-linked single files.

Each of the nine checks in `pilot.py` was disabled in turn, and a test caught every one.

Run from the repository root (the history tests also need `psutil`, as in CI):

    python -B -m unittest discover -s benchmarks/selfdev_pipeline -p "test_*.py" -v

Twenty history tests (`test_history.py`) run the same chain with the actual `tasks.create` from the
reviewed draft and the actual `runner.do_inspect`. They refuse:
- at freeze: wrong verifier bytes; a task that is not the draft; two attempts; a substituted source; a
  workspace outside the native task root (even with the same task id and identical workspace and
  baseline bytes); workspace drift (the copy review
  runs inside freeze); a task that already has a gate, a runner or an attempt;
- at the gate: plan drift after freeze (workspace, source, `source_copy`, instructions); other verifier
  bytes; another task's or an edited prepared record; an approved gate, a runner or no gate; other
  workspace changes; a second open;
- after the run: an out-of-scope edit; verification bytecode; an unfinished task; a foreign or edited run
  record; unpinned receipt bytes;
- at settlement: another final receipt with the same candidate files (changed workspace, source or
  timestamps); a receipt of another plan or task even under a history pin computed for it; inventory
  change after review; extra files; a forged history report; changed context.

Each of the eight bindings of the first history change and the twelve binding checks added for the
frozen plan, receipt and native task root were disabled in turn, and each change made a test fail. Sixteen further synthetic tests on
temporary Git repositories (`test_pipeline.py`) cover the full prepare → native copy → check_copy →
settle chain, with and without settlement evidence. Negative controls:
- a wrong pack pin, refused before Git is queried;
- a capture of another revision with identical bytes, a capture with other bytes, and a pack manifest
  that is not the commit, all refused with no staging directory created;
- policy paths that differ from the pack;
- an edited record, and workspace drift before publication;
- a mismatched pack, draft, private reference or baseline at settlement;
- an out-of-scope edit, a stale receipt, and failed cleanup evidence.

Each of the pipeline's own nine bindings was disabled in turn, and each change made at least one test
fail. Candidate generation is a scripted edit and terminal check verdicts are fabricated, as in the #110
contract. There is no runner, model or live evidence.
