# G1/G2 cross-PR compatibility checks

Refs #16, #97, #100. This test imports actual implementations from exact reviewed topic snapshots, not copies of their algorithms. Hosted Windows CI temporarily overlays only four Python modules from two exact checkout pins on this PR's base tree:

- #97 `8f8a72175bfdbfeaab2be44635356418bf7e8189`: `factory/inventory.py`, `factory/scope_audit.py`.
- #100 `e1ad60faacfbb3480aaab1e3fb86c509a6bae221`: `factory/spec_review.py`, `factory/spec_submission.py`.

CI checks both checkout SHAs before overlay. This is disposable hosted integration evidence, not an integrated merge or a modification to either dependency branch. Once both reviewed implementations are on one tree, replace the overlay with ordinary imports and rerun. Recheck the current accepted heads if either moves.

Six test methods cover actual two-pass inventory capture and submission binding, copied baseline identity and drift, document and verifier drift, actual mapped allowed_files scopes over successive edits, out-of-scope document modification and unexpected deletion/addition. Tests create only tiny temporary synthetic source trees and a public verifier fixture. No command execution, model invocation, actual task submission, runner mutation or local machine use.

The copied baseline uses standard-library shutil.copytree, not the runtime's task.create; this does not prove runtime copy fidelity or atomicity. Inventory observations assume trusted quiescent roots. Scope reports detect net file-content changes, not transient writes, alternate streams or actual confinement. The reviewer must still bind the real task creation and independent verifier, enforce runtime stop/recovery, and retain existing approval gates.

On an already integrated tree:

```powershell
python -B -m unittest discover -s benchmarks/factory_handoff_integration -p "test_*.py" -v
```

No new dependencies or issue acceptance.
