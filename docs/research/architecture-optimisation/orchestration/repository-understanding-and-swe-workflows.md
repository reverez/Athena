# R09 / R10 / R12: repository understanding, efficient SWE workflows, autonomous experimentation

Status: **research**. Aider, Agentless, ripgrep, zoekt and tree-sitter were read on 2026-12-05 (level C). Local code was read (B).

## 1. R09: repository understanding

**Today (B).** `hermeslab/context.py` has two parts:
- `collect` builds a file tree, README head, detected test commands, and the smallest text files first up to 30,000 characters.
- `retrieve` is BM25 over 1,200-character chunks.

It is deterministic and has no symbol awareness. On a multi-file task, the files that matter are often large, so the smallest-first rule can omit exactly the code to change.

**Aider repo map** (Apache-2.0, `aider/repomap.py`):
1. tree-sitter tag queries (`*-tags.scm` via `grep_ast` / tree-sitter-language-pack) extract definitions and references.
2. It builds a `networkx` graph with an edge from referencer to definer, weighted by √refs. Mentioned identifiers get ×10, long identifiers ×10, private or widely-defined names ×0.1, and chat files ×50.
3. Personalised PageRank ranks the graph.
4. A binary search over the tag count fits the rendered map within 15 % of a token budget (default 1,024).
5. The map is cached in SQLite, keyed by mtime.

Dependencies are pure Python (grep_ast, networkx, diskcache, pygments), so it is Windows-feasible (untested).

**Recommendation (OPP-14, ADAPT):** add a `repomap` stage to `context.py`, either vendored with attribution or as a ~400-line reimplementation.
- Personalise it from the task text and the failing test's identifiers.
- Merge its ranked files into the BM25 retrieval.
- Replace "smallest first" with "ranked first".
- Gate it with EXP-13 (offline recall@budget against the files the accepted patches touched).

**Search backends:** adopt **ripgrep** (MIT/Unlicense, first-class Windows) for lexical search tools. Study zoekt's symbol-boosted ranking, but reject it as infrastructure (Windows unverified).

## 2. R10: efficient SWE workflows and verification

**The Agentless shape** (MIT, arXiv 2407.01489) is designed around few, batched model calls with deterministic filtering:
1. **Hierarchical localisation:** file → class/function → line, with sampled candidates merged.
2. **Repair sampling:** 1 greedy + N sampled patches per location set, in diff format.
3. **Validation:** regression tests that pass on the original code, plus generated reproduction tests kept only if they fail before the fix. Patches are normalised and chosen by majority vote.

This suits a single local engine. Each stage batches calls to one model, so it minimises swaps, and the expensive part (testing) runs without the model. **Adapt the shape (OPP-19), not the code** (SWE-bench and Docker oriented; its retrieval uses OpenAI embeddings, which would be replaced with the local repo map + BM25).

**Mapping to existing Athena pieces:**

| Agentless stage | Athena today | Change |
|---|---|---|
| Localisation | context.collect / retrieve | Repo map (OPP-14) + one localisation call producing a file/function list |
| Repair | Hermes agent loop or direct repair step | Add a "sample K patches" step kind for bounded repairs (K = 2–4 on this hardware) |
| Regression tests | Runner verify step | Collect tests passing on baseline first, so they are not blamed on the patch |
| Reproduction tests | WP-02 spec-derived checks | Verifier-owned and stored outside the workspace |
| Selection | Single candidate | Normalised-diff vote, then the independent checks |

**Budgeting (protects the slow engine):**
- Qwen3.6 `--reasoning-budget` / Hermes per-step limits by step class.
- Viewer/editor subagents (IDEA-025) only if the context measurements show the main context is the bottleneck.
- Escalation via the FrugalGPT-style cascade in [broker-and-hermes](broker-and-hermes.md#2-r07-routing-cost-model).

## 3. R12: autonomous experimentation

**Already proposed** (ADR-023, WP-05): an Autoresearch-style experiment contract with an evaluator outside the candidate's control and sequential search. This research adds two concrete rules:
1. **Offline before live.** Every inference experiment first asks whether a replay can answer it: trace replay for caching (OPP-16), transcript replay for prefix reuse (EXP-02), recorded outputs for n-gram speculation (EXP-08), recall replay for context (EXP-13). Live arms are reserved for confirming a replay's winner. This is what makes autonomy affordable under the one-engine lease.
2. **The proposer is cheap; the gate is not negotiable.** The candidates are Strata's own tuner (OPP-01), then Optuna (IDEA-023, WP-11) for flags the tuner does not cover. The quality gate and supervisor stay outside the loop's control, and every arm, kept or discarded, is written to the receipt ledger.

Rejected for now: OpenEvolve-style program evolution on engine code. It requires changes to engine source and an unbounded loop. Revisit after WP-05 (WP-14).
