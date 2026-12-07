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

Not covered yet: the #97 pre-delivery history review and full-inventory scope projection
(`selfdev_taskpack/scope_projection.py`) until #97 is integrated; task-lock and workspace custody;
authenticated receipts; physical cleanup; Release A/T0 acceptance.

Run from the repository root:

    python -B -m unittest discover -s benchmarks/selfdev_pipeline -p "test_*.py" -v

Sixteen synthetic tests on temporary Git repositories cover the full prepare → native copy → check_copy →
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
