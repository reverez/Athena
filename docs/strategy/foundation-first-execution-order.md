# Foundation-first execution order — 7 December 2026

**Owner direction:** prioritize durable, model-independent foundations and quality-adjusted performance before broad feature expansion. This is the current implementation-priority overlay requested by the owner, not a change to release acceptance, experimental evidence, model defaults or execution authority. Planning snapshot: main `9a3f14d2f4410e9d78ac2e21cd363797e36fd835`; candidate #128 `895e637` (prior tested snapshot `e8ee0df`; recheck latest CI); see live [#29](https://github.com/reverez/Athena/issues/29). Reconcile changed heads/claims before editing. Stable-main promotion remains owner-gated.

## 1. One roadmap, three numbering systems

Keep product M1 Operational Alpha, M2 Software Factory, M3 Efficient Intelligence, M4 Autonomous Experimentation, M5 Research Laboratory, M6 Continuous Optimization as **outcome groupings**, not a serial implementation sequence. M1.5 is the cross-milestone self-assembly gate (proposed A0–A9 in [#116](https://github.com/reverez/Athena/pull/116)), not a renumbered GitHub milestone. The historical M0–M6 in [roadmap](../roadmap.md), WP-01–15 in [backlog](backlog.md), research Phase 0–8, OPP/PB/EXP and MS0–4 are preserved reference IDs. Their old numerical orders no longer decide what to implement next. This document and #29 govern priority; original issue acceptance and live/safety gates still govern release.

**Primary metric:** independently verified useful completions per total wall hour, including failures, model load/switch, queue, prefill, decode, tools, tests, repairs, cleanup and review. Count actual task outcomes, not PRs, tokens or synthetic checks. Separate infrastructure failure, candidate failure and incomplete evidence. Compare frozen unseen tasks with identical evaluator and matched resource settings; no gain claimed until measured.

## 2. Dependency-first stages

| Stage | Outcome | Implementation order / gate |
|---|---|---|
| F0 — trustworthy baseline (P0) | Release A supervised runtime and true verification | #136 owned-process cleanup; #137 fail-closed test/cleanup status; #139 verifier import-path fix + stronger isolation; #4 corrected lifecycle #117; #6 launcher inventory; #12 owner release decision. Preserve #5/#7/#8/#9/#10/#70 closure evidence, #118/#124 and canonical backup/ff-only/selftest. New #136/#137 are P0 for managed/unattended readiness; do not silently redefine existing Release A gate; direct path remains T0 supervised. |
| F1 — common contracts and measurement (P1, offline now) | Model-agnostic request, task, tool, receipt and evaluator interfaces | #17/#62 single lease-aware broker/profile; #14/#137 independent acceptance; #22/#133 pinned baseline/fixtures; #132 request-purpose timing/cache/duplicate-probe attribution. Freeze compatibility and quality contract **before** qualification or changing routes. #23 experiment ledger reused for controlled studies where appropriate. |
| F2 — lean execution and model ecosystem (P1, parallel offline) | Fastest admissible quality-qualified route; less inference | #13/#135 deterministic blueprints, .py/.pyw compile, persistent tests; #15 focused localization/edit/serial delegation; #141 small resident coding specialist; #18 intermediate qualification; #131 cost-aware routing on the F1 contract; #19/#20 cache, context and engine measurement. Qualification and route stubs may proceed in parallel; actual registry selection requires measured evidence and rollback. #17/#62 gates live broker activation, not direct/offline routing prototypes. |
| F3 — autonomous execution foundations (P0 critical path, offline now) | Bounded safe self-assembly | #11 enforcing native worker **and verifier** isolation + protected custody; #128 exact candidate integration (#110/#126/#127/#129/#134/#130, #97 ancestry); #116 design -> #143 durable coordinator/watchdog/quarantine. First attended task can use T0 after owner Release A decision; actual U1 requires F0, F1 contract, chosen verified baseline, A1–A6 and #21 endurance. F2 can improve in parallel; no requirement to exhaust every model experiment to run one safe pilot. |
| F4 — measured deployment | First attended and then bounded unattended development | #144 pilots, #21 actual context/endurance, #22/#133 matched throughput, exact integration regression. One attended D1/D2 one-attempt task; three distinct tasks; 30min -> 2h -> 8h attended; only then owner-approved 30–60min U1; review before extended/U2 candidate chains. Freeze model/runtime/evaluator per campaign; compare baseline and optimized variant in separate authorized slots. |
| F5 — application capability | Build on stable primitives rather than reimplementing them | #16 real Software Factory application pilot (M2); #23/#24 deterministic experiment engine/reproduction (M4); #25 source/claim ledger then #26 scientific reproduction (M5). Existing offline PRs may be consolidated now if they don't distract from F0–F4 or change contracts; new features wait for dependencies. |
| F6 — controlled growth | M6 advanced search and long-horizon improvement | #27 only if sequential search plateau established; #28 after A09/#11/#21/E01/E02, verified candidate chain and owner promotion; no autonomous changes to trusted control/evaluator/security, no uncontrolled recursive self-modification. |

F0, F1/F2 and F3 are lanes, not unrestricted parallel sessions. Maintain one Lead plus at most one additional substantial implementation assignment under #29; serialize shared-file changes and live slots. If an owner-gated task is blocked, work on the next eligible offline task. Prioritize actual integration over more synthetic scaffolds. Never re-run a failed identical live experiment without a discriminating correction.

## 3. Model and execution foundation — decide before downstream features

The current installed baseline is Gemma E4B for qualified bounded generation and Qwen Flash-Next for complex agent/tool steps, sequential under one lease. Existing five-tier proposal is a capability model, not a requirement for five residents. Deterministic rule-based controller first; a tiny learned controller is optional only if MS1 beats rules. Do not promote Gemma to native tool calling on speed alone.

1. Freeze task-family quality floor, model capability schema, parser/format contract, effective profile, owner/lease/cancel interface and independent verifier. Use the existing registry, router, session.ensure, broker and runner. Include load/switch/pre-fill/decode, actual context/KV/cache, resident memory, expected retries and escalation; unknown evidence defaults to qualified route or refusal.
2. Measure the existing models on identical compatible bounded-generation, greenfield and repair tasks, alongside a deterministic no-model baseline. Preserve direct fixed-Qwen mode for comparisons. No live runs until the existing owner/admission gates pass.
3. #141: evaluate smallest memory-resident coding specialists (including candidate SWE-agent-LM-7B / dense 7–8B comparator only after compatibility/license/quant/actual residency review). Use structured text/patch worker rather than assuming native tool calls. Weight-only arithmetic is not memory admission. #18: evaluate installed Qwen3.6 with targeted prefill diagnosis, GPT-OSS-20B compatibility and Qwen3-Coder-30B-A3B/Gemma26 only when justified; no redownload, new model or backend without explicit approval. Prior Qwen3.6 timed out on first multi-file request; not a quality result. LFM3 remains controller/extraction only, no native support demonstrated. Read [model registry](../model-ecosystem/candidates.md), [reconciliation](../model-ecosystem/reconciliation.md), [compatibility](../model-ecosystem/gpt-oss-20b-compatibility.md).
4. #131: deterministic-first, then fastest *eligible* qualified specialist, intermediate if justified, Flash-Next for difficult cases; direct route when switching/retries would dominate. No midstream model swap, no simultaneous engines, bounded escalation, hysteresis/batch at settled boundaries, actual route reasons and estimates in receipts. Keep default unchanged until paired quality and performance acceptance + owner promotion. Fallback is local and qualified only; no cloud.
5. #135/#13/#15: generate boilerplate deterministically, compact repository map/FTS/search, small patch tasks, structured diagnostics, in-memory compile for .py/.pyw, persistent independent assertions. Reuse Spec Kit/Agentless/Aider methods; optional worker only if same-model ablation proves net benefit. Hermes retains UI/goal/interaction; runner owns durable task execution, broker/lease owns inference, verifier owns acceptance, campaign coordinator owns reviewed campaign reservations only. Resolve ADR-015/016/019 boundary before extending; no competing general executive.
6. #132: classify main/auxiliary/tool request timing, cache stable profile/prefix and bounded metadata, deduplicate probes, avoid unnecessary model calls, measure main→aux→main vs main→main. Preserve approval decisions, fail closed, no blanket auto-approval. Cache keys include model/build/profile/permissions/workspace/input; no raw prompt/secret logs.
7. #19/#20: retain PB and EXP protocols, follow measured bottleneck; current Qwen large-model decode remains costly. PB-1/2 historical results and incomplete PB-3 attribution are not a universal preset. Start with already installed flags and read-only analyses, no forced RAM, no expert pruning. Reserve advanced speculative/engine/alternative-worker trials for demonstrated bottleneck.
8. Acceptance: matched A–G arms in #142; distinguish harness/model/template/cascade effects; report verified work/time, quality, failure, thermal/RAM/I/O, interventions and cleanup. Initial target ≥2x on eligible tasks, not guarantee. #138 completed calculator: 1462.5s, 4525 main output tokens, 3.82 decode t/s, 13/21 exploratory widget checks; 99.1% inference share. Not a standard frozen benchmark. Fix #136/#137 before comparing speed. No raw SSD queries. Use #133 for new held-out GUI tasks, not the incident output.

## 4. Issue-by-issue execution queue

Ranks are precedence within actionable work, not a directive to reopen/close issues. Closed work is retained as a regression dependency. All original acceptance criteria and owner boundaries remain.

| Order | Issue | Stage | Next actionable outcome / dependency |
|---:|---|---|---|
| 01 | #29 | governance | Keep canonical rank, claims, integration pins and owner approvals current. |
| 02 | #136 | F0 | Owned process smoke helper; reject image-wide cleanup. |
| 03 | #137 | F0 | Separate test/cleanup exit and structured verdict; #139 fix + #14; no false success. |
| 04 | #4 | F0 | #117 merged; canonical exact-head selftest and attended lifecycle/idle/tool/cleanup evidence. |
| 05 | #6 | F0 | Confirm all launchers use ownership cleanup; link existing integration evidence. |
| 06 | #12 | F0 | Reconcile Phase 0 with receipts, owner approval/tag; supervised only. |
| 07 | #11 | F3/P0 | T0 scope previously accepted; #130 observed gaps, #84 evidence. Select enforcing tier with owner, actual positive/negative sentinel tests on worker and verifier, ACL/egress/control/descendant protections. |
| 08 | #14 | F1 | Immutable verifier, known mutants and fresh held-out check quality; coordinate #137/#139. |
| 09 | #22 | F1/F4 | Freeze equivalent baseline and oracle; compare frontier only if separately authorized; actual paired acceptance after F0. |
| 10 | #133 | F1/F4 | GUI/repair fixture + timing/receipt and matched ablation design first, live later. |
| 11 | #17 | F1 | Effective local routes, broker/profile ownership, stub tool streaming/cancel; measured canary later. |
| 12 | #62 | F1 | Disconnect cancel, metadata slot and failed-broker recovery before activation. |
| 13 | #132 | F1/F2 | Purpose timing, safe dedup/cache continuity and deterministic metadata; #131 interface for specialist. |
| 14 | #23 | F1/F5 | Existing deterministic ledger/contract foundation can support optimization measurements early; full acceptance before #24/#26/#27. |
| 15 | #13 | F2 | Reuse existing Spec Kit mapping/offline blueprint; pinned install decision only if necessary. |
| 16 | #135 | F2 | Generic deterministic GUI scaffold, .py/.pyw syntax, held-out tests. |
| 17 | #15 | F2 | Compact repository map, bounded patch worker, safe serial Hermes delegation, #17/#14 contract. |
| 18 | #141 | F2 | Small coding specialist shortlist/adapter offline now; qualified real comparison after approvals. |
| 19 | #18 | F2 | Intermediate compatibility/prefill diagnosis; preserve negative results; no speculative download. |
| 20 | #131 | F2 | Cost-aware router/managed interactive path; stubs now, qualify and measure before default change. |
| 21 | #19 | F2 | PB/EXP measured cache/prefill/decode/physical-I/O optimization; after Phase 0 for live. |
| 22 | #20 | F2 | Existing simulator + actual trace calibration, no unvalidated policy promotion. |
| 23 | #143 | F3 | Durable campaign DAG/watchdog/quarantine, reuse pilot/runner and F1 contracts. |
| 24 | #21 | F4 | Actual 16/32/64K and staged endurance; separate from configured context; #12 and isolation for unrestricted campaign. |
| 25 | #144 | F4 | First attended and later bounded unattended pilot; #128 (including #140 D1 pack), #139 verifier fix, #11, #143, #21 and #12 gates. |
| 26 | #16 | F5 | End-to-end application, independent held-out acceptance and packaging; #13–15/#135/#17/#12. |
| 27 | #24 | F5 | Reuse merged ODE pilot; independently reproduce and accept; no need for new proposer before baseline. |
| 28 | #25 | F5 | Consolidate #90 source/claim implementation after stable E01 interface. |
| 29 | #26 | F5 | Pinned computational reproduction and fresh-seed oracle, #23/#24/#25. |
| 30 | #27 | F6 | Advanced search only after baseline plateau; same budget. |
| 31 | #28 | F6 | Long-horizon optimization only after earlier acceptance; #143/#144 do not close this. |

Closed issues #5 (daemon cleanup), #7 (recovery visibility), #8 (lease), #9 (unique receipts), #10 (Qwen canary operational only), #61 (ledger tail), #63 (route inventory), #66 (ledger suffix), #70 (matrix warning stop) remain evidence/regression obligations. Do not reopen solely to reorganize.

## 5. Open PR integration / disposition queue (snapshot)

Review exact heads and ancestry against current base; do not assume a similar filename means equivalence. Retain historical source PRs until integration verified. Owner approval still required for stable main.

| Lane | Existing PRs | Disposition |
|---|---|---|
| F0 | #139, #99, #138 | #139 priority verifier defect; targeted tests and review; #99 lifecycle evidence/reconcile; #138 incident record, not benchmark acceptance. |
| F1/F2 | #78, #96, #101, #88, #79, #83, #81, #142 | #78 paired RIEF; #96 independent quality; #101 prefill receipt; #88 speculation cost; #79 delegation; #83 consolidated context/evidence vs #81 ancestry; #142 external reuse study. Review/reconcile relevant foundations before new code; no direct safety promotion. |
| F3 | #128, #110, #126, #127, #129, #134, #130, #97, #104, #106, #108, #102, #116, #84 | #128 is combined candidate, not stable release; #140 first D1 pilot pack merged into candidate (not main), still no live model run; exact #97 included, #104/#106/#108 sources via #110; #102 methodological provenance compare separately; #130 T0 observation independent, #84 synthetic evidence not enforcement; #116 strategy for #143/#144. Reuse candidate and avoid duplicate merges. |
| F5/M2 | #64, #100, #105 | Factory pilot/spec handoff; review actual #16 dependencies, avoid duplicate task publication. |
| F5/M4/M5 | #77, #85, #89, #90, #87, #91, #92, #93, #94 | #90 consolidates research source/claim stack; exact ancestry/equivalence review; riffle-shuffle, oracle, E02 paired evidence and observation receipt remain offline foundations. No scientific claim from fixture alone. |
| F6 | #80 | Gated search and promotion fixtures; preserve, defer new search until prerequisites. |

## 6. Crosswalk: preserve the complete research backlog

- WP-01/07 -> F1 #17/#62; WP-02 -> F0/F1 #14/#137/#139; WP-03/10 -> F2 #13/#135; WP-04/13 -> F2 #18/#141; WP-06 -> F1/F4 #22/#133; WP-08/12 -> F2 #15/#131; WP-09 -> F3 #11; WP-05 -> F1/F5 #23; WP-11 -> F2/F5 #19/#24; WP-15 -> F5 #25; WP-14 -> F6 #27/#28.
- OPP-06/18/10 -> F1 actual flags/profile/broker; OPP-11 -> F2 route cost; OPP-14/19 -> F2 repository localization/repair; OPP-02/07 -> F2 reuse (#132/#19, cache capacity after measured RAM allocation); OPP-05/16/17/09 -> F2 measurement/calibration; OPP-01/03/04/12/13 -> F2 conditional engine tuning; OPP-08/15 -> F2 later gated optional baseline; OPP-20/21/22 -> F3 isolation. Preserve rejected/deferred mechanisms in opportunity register.
- EXP-12 -> F3 isolation first (T0 observation #130, actual enforcement pending); EXP-13 -> F2 context/worker; EXP-03 -> F2 intermediate prefill; EXP-02/05 -> F2 cache; EXP-04 -> F2 trace/simulation; EXP-01/06/07/09 -> F2 engine; EXP-08/10/11 -> conditional later engine alternatives. Do not run all experiments by default.
- PB-1/2 prior measurements retained; PB-3 physical vs logical attribution, PB-4/5 context/RAM, PB-6 trace replay, PB-7 cache, PB-8 intermediate, PB-9 specialist routing, PB-10 tuner, PB-11 speculative cost. Move PB-8/9 qualification **early** in parallel with cheap measurement and router work; do not claim all engine work must finish first. PB-7 memory safety dependency stays; PB-10/11 evidence gated. Keep supervisor warning stop and PB protocols.
- MS0 inventory first; MS3 installed Gemma and small coding specialists + MS2 intermediate early; MS1 optional controller vs deterministic rules (do not block other work); MS4 matched marginal value/cascade after quality evidence. Preserve all candidate registry entries as candidates, not deployments.
- CAP-A01 containment F3; A02 profile F1; A03 verification F0/F1; A04/A05 repository context F2; A06 blueprint F2; A07 structured outputs F1/F2; A08 cache F2; A09 experiment F1/F5; A10/A11 source/claim F5; A12 prompt/skills F2 only if matched benefit; A13 scientific/data blueprint F5; A14 UI automation F5 only after safety; A15 report F5; A16 worker ablation F2 conditional; A17 semantic retrieval conditional on FTS failure; A18 local evaluation interoperability F1/F4; A19 complex search F6; A20 external integrations deferred pending explicit scoped owner policy. Original adoption-plan conditions remain authoritative.
- Research alternatives, ideas, source register, evidence and decision history are retained, not automatically implemented. Native-only/no-training/no-pruning/no duplicate weights/no second scheduler remain hard constraints.

## 7. Definition of ready / handoff

For each work package, record exact input contract and scope, chosen dependency, existing reusable code, change, positive and negative tests, independent or fresh-context self-review (label honestly), combined CI, changed docs and rollback. Stop adding duplicate wrappers once actual integration is sufficient. Pending owner approval must not halt unrelated safe offline work. Keep stable main/canonical runtime separate from candidate branches; no live launch, download, security change, owner promotion or release tag authorized by this plan.

Priority order is intentionally not a completion percentage. A later issue can have offline code ready while an earlier live gate is blocked. A safety gate cannot be bypassed by a high estimated speedup. 

## 8. Audit coverage and limitations

At the pinned main commit, the complete tracked Markdown/manifest inventory was read from Git objects in a read-only scan: 98 documents, 730833 bytes. The planning, governance, release, model, research, evidence and work-package registers were cross-referenced; key priority/acceptance sources and current candidate/incident PR descriptions were inspected substantively. The [machine-readable audit index](foundation-first-audit.json) records each document path/blob and every returned issue/PR, including closed records, with execution-lane mapping for every open item. This is a dependency/planning audit, not a line-by-line source security audit of every file or a reproduction of every raw benchmark. Historical receipts/templates/closed diffs are inventoried, not rewritten or revalidated. Main remains unchanged. The candidate is moving concurrently; #140 is an example of new work incorporated during this audit. Recheck live #29 and exact branch heads before implementation. No runtime, model, config or evidence was changed.
