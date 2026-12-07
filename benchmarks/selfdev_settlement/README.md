# Self-development resource settlement evidence (review only)

This isolated offline scaffold consumes original externally pinned `task.json` and daemon `receipt.json` bytes from the existing runner/daemon shapes. It also requires a **proposed** independent observer declaration (not a native receipt) binding both hashes, task identity, session receipt reference, complete single-owned-session slot, and post-slot clearance. It refuses pre-release placeholders, warning/abort, unresolved recovery, missing process/port detail, multi-session or preexisting-session declarations and incomplete temporal coverage.

The current runner's `_finish_owned_session` reports only the final owned session, not a complete historical session list. Do not infer single-session ownership from that result. Actual independently captured complete coverage is necessary; multi-session tasks require a separate reviewed runtime evidence contract. The observer fields are declarations, not an authenticated observer or physical verification; even a consistent packet returns `cleanup_verified:false` and `promotion_authorized:false`. A matching digest does not prove provenance or current machine clearance. No lease acquisition/release, recovery action, task execution, filesystem reads, inference or promotion. The caller must independently verify custody, hardware state and existing approval gates.

Run synthetic controls:

    python -B -m unittest discover -s benchmarks/selfdev_settlement -p "test_*.py" -v

This deliberately conservative first-pilot profile complements #104 final task receipt review, not a replacement for native runtime cleanup or the operator's mandatory checks.

## Pinned combined delivery/settlement contract

`composition.review_completed_slot` calls the actual #104 final task receipt validator and this settlement reviewer with one exact task byte sequence, one external hash and one task ID. It returns a combined **review required** report only if both succeed and agree on the task identity; no partial success or authority is returned on refusal. This does not establish actual observation or cleanup. CI checks out exact #104 head `efe93656676e50dad99457e57d81312aa29f6b5f` and runs five synthetic integration tests using its actual receipt fixture and runtime digest. Controls cover failed cleanup, failed independent verification, stale observer binding, and attempted alternate task inputs. No task creation, runner execution, source export or machine access. After independent Lead review, replace the temporary pinned checkout with imports from the accepted combined tree and rerun all suites. The existing approval and settlement mechanisms remain authoritative.

## Combined-tree integration

The integration branch runs the composition contract against the same checked-out tree instead of the historical temporary pinned #104 checkout. The source commit parents are preserved for provenance; all evidence remains review-only.
