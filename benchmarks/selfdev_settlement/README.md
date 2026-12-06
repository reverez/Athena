# Self-development resource settlement evidence (review only)

This isolated offline scaffold consumes original externally pinned `task.json` and daemon `receipt.json` bytes from the existing runner/daemon shapes. It also requires a **proposed** independent observer declaration (not a native receipt) binding both hashes, task identity, session receipt reference, complete single-owned-session slot, and post-slot clearance. It refuses pre-release placeholders, warning/abort, unresolved recovery, missing process/port detail, multi-session or preexisting-session declarations and incomplete temporal coverage.

The current runner's `_finish_owned_session` reports only the final owned session, not a complete historical session list. Do not infer single-session ownership from that result. Actual independently captured complete coverage is necessary; multi-session tasks require a separate reviewed runtime evidence contract. The observer fields are declarations, not an authenticated observer or physical verification; even a consistent packet returns `cleanup_verified:false` and `promotion_authorized:false`. A matching digest does not prove provenance or current machine clearance. No lease acquisition/release, recovery action, task execution, filesystem reads, inference or promotion. The caller must independently verify custody, hardware state and existing approval gates.

Run synthetic controls:

    python -B -m unittest discover -s benchmarks/selfdev_settlement -p "test_*.py" -v

This deliberately conservative first-pilot profile complements #104 final task receipt review, not a replacement for native runtime cleanup or the operator's mandatory checks.
