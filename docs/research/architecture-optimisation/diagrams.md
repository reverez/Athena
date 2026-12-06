# Architecture diagrams

Ten diagrams for the research directive. "Today" shows what runs on the main checkout as of 2026-12-05. "Target" is **proposed**: each target element names the opportunity (OPP-xx, [register](implementation/opportunity-register.md)) or decision (ADR-xxx) that would introduce it. Mermaid renders on GitHub.

## D1. Current runtime (today)

```mermaid
flowchart LR
  U[User / hermeslab.ps1] --> CLI[hermeslab __main__]
  CLI --> RUN[runner: task.json step graph]
  RUN --> ROUTE[router: rule table + RAM admission]
  RUN --> CTX[context: tree + BM25]
  RUN --> SBX[sandbox: Job Object, clean env, dead proxy]
  ROUTE --> DMN[daemon: lease + supervisor tick]
  DMN --> ENG{Engine}
  ENG -->|qwen-flash-next| STRATA[strata.exe  --tune skip, conv-cache 0, DFlash2]
  ENG -->|gemma-e4b| INFER[inferssd serve  prompt-cache 64 MiB]
  RUN --> HERMES[Hermes Agent profile, OpenAI-compatible loopback]
  HERMES --> STRATA
  HERMES --> INFER
  SUP[resource_supervisor] -.samples.-> DMN
```

## D2. Target layering

```mermaid
flowchart TB
  subgraph Orchestration
    WF[Workflows: Build / Engineer / Research / Experiment / Optimize]
    HER[Hermes Agent: tools, memory, delegation=1]
  end
  subgraph Control
    BRK[Inference broker  ADR-019 / OPP-10]
    CM[Cost model: prefill, decode, switch, cache state  OPP-11]
    LEASE[Lease + supervisor  unchanged]
  end
  subgraph Engines
    S[Strata  tuned preset OPP-01, conv cache OPP-02]
    I[InferSSD  disk prefix cache OPP-07, n-gram spec OPP-08]
  end
  subgraph Assurance
    SB[Sandbox tiers  OPP-20..22]
    VER[Verifier-owned checks  WP-02]
  end
  WF --> BRK
  HER --> BRK
  BRK --> CM
  BRK --> LEASE
  BRK --> S
  BRK --> I
  WF --> SB --> VER
```

## D3. Memory hierarchy for one MoE token (Qwen3.8-Flash-Next on this laptop)

```mermaid
flowchart LR
  G[GPU 8 GiB: dense + attention + hot experts  ADAPT_FETCH tier] -->|miss| R[RAM resident tier  resident-budget-gib]
  R -->|miss| P[Windows page cache / mmap]
  P -->|miss| SSD[NVMe 4.13 GB/s  experts.bin 42.9 GB]
  SSD -. prefetch next layer .-> R
  R -. CPU expert compute  PREFILL_CPU_SHARE / pool .-> CPU[Core Ultra 9 285H]
```

## D4. Context hierarchy (target, R06)

```mermaid
flowchart TB
  L0[L0 static prefix: system prompt + tool schema  ~10K tok  → disk prefix cache OPP-07]
  L1[L1 repository map: symbols + signatures  OPP-14]
  L2[L2 task working set: files being edited, failing test output]
  L3[L3 conversation history  → engine conversation park OPP-02]
  L4[L4 durable memory: receipts, decisions, Hermes memory]
  L0 --> L1 --> L2 --> L3
  L4 -. retrieved on demand .-> L2
```

Order matters: stable content first so that prefix reuse survives across turns. Volatile content (tool output) goes last.

## D5. Broker request path (target, R07)

```mermaid
sequenceDiagram
  participant C as Client (Hermes / runner)
  participant B as Broker
  participant M as Cost model
  participant L as Lease/Supervisor
  participant E as Engine
  C->>B: chat request + task/step tags
  B->>M: candidates(model, loaded, prefix hash, ctx)
  M-->>B: est. time: switch + prefill(uncached) + decode
  B->>L: admit (RAM, lease holder)
  alt admitted
    B->>E: forward (concurrency 1)
    E-->>B: stream
    B-->>C: stream + timings
    B->>M: record actuals
  else refused
    B-->>C: 503 + reason (no fallback to cloud)
  end
```

## D6. Offline trace replay (target, R03)

```mermaid
flowchart LR
  RUN[Supervised run with route dump / layer events  OPP-05] --> TR[(trace.jsonl: layer, token, expert ids)]
  TR --> SIM[Cache simulator: LRU / LFU / ARC / Belady / pin-by-need]
  CFG[Budgets: GPU slots, RAM GiB] --> SIM
  SIM --> REP[Hit rate, bytes read, predicted ms per token]
  REP --> DEC{Worth a live A/B?}
  DEC -->|yes| AB[EXP-04 live arm under lease]
  DEC -->|no| STOP[Record negative result]
```

## D7. Speculation decision (target, R05)

```mermaid
flowchart TB
  T[Step type] -->|edit / echo code| NG[n-gram / lookup spec  OPP-08]
  T -->|free reasoning| DF[DFlash2 / MTP  existing]
  T -->|tool JSON| CON[Constrained / short output, no spec]
  NG --> V[Verify window cost from decode probe  OPP-09]
  DF --> V
  V --> ACC{acceptance × window > cost?}
  ACC -->|no| OFF[drafting off for this class]
```

## D8. Hermes ownership boundary (R08)

```mermaid
flowchart LR
  subgraph Hermes owns
    LOOP[agent loop, tool calls, approvals UI, memory, skills]
  end
  subgraph Athena owns
    ENGS[engine lifecycle, lease, broker, admission]
    TASK[task graph, verification, receipts, sandbox for acceptance]
    PROF[profile generation: delegation=1, no paid fallback]
  end
  LOOP -->|OpenAI-compatible loopback only| ENGS
  PROF --> LOOP
  TASK -->|launches one-shot / agent| LOOP
```

## D9. Sandbox tiers (target, R11)

```mermaid
flowchart TB
  T0[T0 today: Job Object + clean env + dead proxy] --> T1[T1 + restricted token / low integrity  OPP-20]
  T1 --> T2[T2 + AppContainer-LPAC: no network capability, brokered FS  OPP-21]
  T2 --> T3[T3 dedicated low-privilege local user + ACL'd workspace  OPP-22]
  RT[Red-team fixture  EXP-12] -.gates each tier.-> T1
  RT -.-> T2
  RT -.-> T3
```

## D10. Experiment / optimisation loop (R12)

```mermaid
flowchart LR
  H[Hypothesis + acceptance  docs/ideas] --> P[Protocol EXP-xx]
  P --> PRE[Preflight: lease free, RAM, no other engine]
  PRE --> RUN[Supervised run, fixed seed, receipts]
  RUN --> GATE[Independent quality gate]
  GATE -->|pass| KEEP[Promote setting + ADR]
  GATE -->|fail| LOG[Negative result recorded]
  KEEP --> H
  LOG --> H
```
