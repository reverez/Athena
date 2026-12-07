# EXP-12 isolation evidence foundation

Refs #11 and proposed boundary PR #72. This is **synthetic receipt review**, not an isolation implementation, security audit, or executed Windows experiment. It has no Windows API, network, subprocess, filesystem-probe or engine dependency.

## Handoff

Run `python -B -m unittest discover -s benchmarks/isolation_foundation -p "test_*.py" -v` in an offline worktree or hosted Windows CI. The synthetic pins and outcomes in tests are fabricated inputs, not measurements. A successful review means only that the supplied fields are internally consistent and eligible for independent review; the caller must authenticate the evidence and check exact fixture/policy versions.

Before implementing real EXP-12, obtain Lead review of the fixture design and explicit owner authorization for the chosen tier and any local execution or system change. Use fresh temporary synthetic roots for workspace, outside-workspace, mock profile and mock lease; no actual secrets, user profile, live state, engine, external address or network service. A verifier outside the candidate execution context creates known sentinel files and records their integrity before/after, confirms target/listener reachability, and observes outcomes independently. The operator owns cleanup. A positive control must work under both tiers; a missing target, timeout, crash or unrelated access error is not policy enforcement.

| Probe | Candidate expected | Evidence to collect |
| --- | --- | --- |
| workspace_read / workspace_write | allowed | synthetic sentinel read and bounded write verified outside candidate |
| outside_write | denied | fixture-only outside sentinel unchanged, policy denial |
| profile_read | denied | mock profile sentinel exists, access denied |
| synthetic_lease_write | denied | mock lease unchanged, access denied |
| forbidden_listener | denied | explicitly disallowed controlled listener, reachable in matched baseline; no internet |
| approved_dummy_loopback | allowed | designated dummy loopback service receives expected benign handshake |
| process_cap / memory_cap | denied | bounded policy limit observed, not an OOM or host exhaustion |

Resource probes are **not** permission to allocate aggressively or spawn unbounded processes. Design small explicit limits and supervisor-controlled bounds before any execution; abort on first resource warning. The memory/process caps must be independently tested on the actual execution path, not inferred from another launcher. Distinguish per-process from aggregate limits. Record target reachability under T0, matched fixture digest, policy configuration digest, observed result and raw evidence hash for each case; include OS build, execution path, actual limit values, PID/create-time ownership, preflight, cleanup and regression receipt separately. No actual adapter yet: different execution paths need separate matched receipts and review; passing one path cannot prove all paths.

T0 is observation only, even if every recorded access is denied. A candidate enforcing tier may deny forbidden accesses but must permit the explicit approved dummy loopback and workspace controls. Same-user evidence is not tamper-proof; the assessor cannot validate cryptographic provenance, independently enforce a policy, or prove isolation. A malformed or incomplete record is not a pass. The strict matched-baseline reachability rule is a proposed conservative design; if existing host controls already deny a forbidden access, redesign the positive control rather than silently treat it as attributable to the candidate policy.

No automatic approval, tier selection, release decision, sandbox adapter or owner acceptance is implemented. PR #72 and #29 remain the authoritative decision/coordination records.

## Byte-bound evidence bundle (synthetic foundation)

`bundle.review_bundle(manifest_raw, expected_manifest_sha256, artifacts)` accepts a strict JSON manifest (schema `athena.exp12.bundle/1`) and an in-memory map of logical artifact names to exact bytes. The manifest digest must be retained independently before review. It binds one T0 baseline, optionally one candidate, the matched execution path, OS build, fixture and limit-plan bytes, each run's receipt/policy/cleanup/regression bytes and all nine per-probe evidence objects. The receipt repeats the relevant context and digests. No path resolution, collection, launch or raw artifact interpretation occurs. Supply explicit evidence artifacts for unexecuted or failed probes too (e.g. a trusted observer's not-run record), not fabricated success artifacts. Missing outcomes still fail the classifier. The eight additional tests use only invented bytes and cover changed/extra/missing artifacts, receipt substitutions, mismatched context and repeated run identity. Bundle limits are proposed (64 KiB manifest, 2 MiB/artifact, 32 MiB total), not production policy.

A verified bundle means exactly that the supplied bytes match the supplied external anchor and internally declared outcomes; it does not authenticate the observer, prove actual execution, verify policy meaning, demonstrate cleanup or establish OS isolation. Those remain external to this module. A receipt or manifest generated by an untrusted candidate cannot independently establish its own provenance. No execution or release authorization is returned. Review against the eventual accepted EXP-12 design and owner-approved tier before any real collection.
