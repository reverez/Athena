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

With #97 integrated, four more calls cover the coordinator's inspect step and the single agent attempt:

| Call | When | What it does |
|---|---|---|
| `open_attempt` | at the supervised decomposition gate (inspect done, agent not started, gate unapproved) | requires the task to be the recorded draft with its independent check, the verifier bytes to match the private pin, and exactly one agent step with one attempt; records #97's exact inspect transition from the record's frozen source to the observed workspace (only `.hermeslab/context.md` may appear) and opens the write-once agent start receipt; returns the **run record** and its pin |
| `close_attempt` | after the task finishes | writes the agent finish receipt from the settled final workspace |
| `review_history` | then | #97 finished-task review (`terminal=True`) of plan, inspect transition and attempt history |
| `settle_projected` | then | `scope_projection.project` from the full inventory (source plus the context file only, unchanged between two captures) to source-only bytes, then `settle` |

Supervised mode pauses only before the agent step, so the finish receipt and history review run after
the task finishes. Any write outside the agent's allowed files by later steps, including verification
bytecode, makes the attempt ineligible. Retry histories are not supported: the profile admits one attempt.

Not covered: task-lock and workspace custody; authenticated receipts; physical cleanup; a pre-delivery
pause; Release A/T0 acceptance.

Run from the repository root (the history tests also need `psutil`, as in CI):

    python -B -m unittest discover -s benchmarks/selfdev_pipeline -p "test_*.py" -v

Twelve history tests (`test_history.py`) run the same chain with the actual `tasks.create` from the
reviewed draft and the actual `runner.do_inspect`. They refuse: wrong verifier bytes; a task that is not
the draft; an approved gate; two attempts; other workspace changes at the gate; a second open; an
out-of-scope edit; verification bytecode; an unfinished task; a foreign or edited run record; inventory
change after review; extra files; a forged history report; changed context. Each of the eight new
bindings was disabled in turn, and each change made a test fail. Sixteen further synthetic tests on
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
