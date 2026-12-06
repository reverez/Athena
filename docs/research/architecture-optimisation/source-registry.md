# Source registry and source-code atlas (Deliverable B)

All entries were read on 2026-12-05. `revision` records what was actually observed. **"not recorded" means the reader saw no commit hash** (web reads of a default branch). Before vendoring any code, pin a commit and re-read the licence file at that commit. Evidence levels: [README](README.md#evidence-levels).

## Local (installed) sources

```yaml
- id: SRC-L01
  name: Strata control + engine (installed)
  location: runtimes/strata-0.2.24/control
  revision: control 0.1.72, commit 70ac2f24647cbd6c645de9e8916ea30435aa9f86; engine 0.1.72-windows-x86_64-cuda-cuda13
  licence: see upstream repo (not re-read this pass)
  files: data/settings-register.json (1,615 settings); strata_cli/launch/cmd.py (flags: --tune :133, --draft-vocab :117, --pool-cores :152);
         strata_control/conversation_cache_size.py (cache sizing rule); strata_control/tune_knobs.py:118; docs/TERMINAL_LAUNCH.md
  evidence: B
  used_by: R01, R02, R05, R06
- id: SRC-L02
  name: InferSSD server (installed)
  location: runtimes/inferssd-261203.454/inferssd-261203.454-windows-x64-cuda/bin/inferssd-server.exe
  revision: 261203.454
  files: --help output (ssd-* settings, --cache-disk, --checkpoint-branch-points, --spec-type, --ssd-decode-probe, --ssd-telemetry);
         per-run settings.ssd receipts under config/runtime-state/inferssd-home/state/runs/
  evidence: B
- id: SRC-L03
  name: hermeslab runtime
  files: hermeslab/engine.py (_qwen :75-90, _gemma :92-102), router.py, context.py, sandbox.py, lease.py, daemon.py
  evidence: B
```

## Upstream code

```yaml
- id: SRC-C01
  name: Strata
  url: https://github.com/Niko1221/Strata
  revision: releases 0.2.25–0.2.28 (0.2.28 = 2026-12-05, control 0.1.75.1); DETAILS.md on main, commit not recorded
  key_items: --resident-budget-gib, --mmap-experts, --adapt-every/-swaps/-decay, --adapt-async, STRATA_RAM_ADAPT, --pcie-frac,
             --prompt-cache, --prompt-cache-spread, strata_prefix, --conversation-cache-mib/-slots/-gb, STRATA_CKPT_ASYNC, STRATA_PARK_ASYNC, --kv-grow
  issues: "#1837 (RAM adapt, RTX 3060 +9.6–14.3 %)", "#5807 (draft-conf 0.8 vs 0.5 on Flash-Next IQ3_XXS, owner recommends 0.5)"
  evidence: C (docs), D (numbers)
  rec: keep; config experiments; upgrade only by A/B (EXP-10)
- id: SRC-C02
  name: llama.cpp
  url: https://github.com/ggml-org/llama.cpp
  revision: release v1.1.1 (2026-12-04); pre-release b13019 (2026-12-05)
  licence: MIT
  files: tools/server/README.md; tools/server/server-context.cpp (checkpoints: pre_decode/create_checkpoint, get_reuse, n_swa_reuse=0 for hybrid);
         README-dev.md (server_prompt_checkpoint)
  key_items: --moe-cache-mib / --moe-cache-cpu-share (PR #29887, fix #33133), -cmoe/-ncmoe, -ot, -lm dio, --spec-type ngram-*/draft-dflash, --ctx-checkpoints, --cache-ram, --slot-save-path
  evidence: C
  rec: STUDY / one baseline (EXP-11)
- id: SRC-C03
  name: Palm-Infra (mollm)
  url: https://github.com/TencentYoutuResearch/Palm-Infra
  revision: commit not recorded (latest commits 2026-11-23)
  licence: Apache-2.0
  files: storage/ssd_expert_cache/{cache.cpp,cache.h,io.cpp,provider.cpp,internal.h}, storage/mapped_file.*, storage/byte_ranges.*
  platforms: macOS, Linux (no Windows)
  evidence: C
  rec: STUDY (eviction ideas into OPP-16)
- id: SRC-C04
  name: MoE-Infinity
  url: https://github.com/EfficientMoE/MoE-Infinity
  revision: commit not recorded (tag example v0.2.1)
  licence: Apache-2.0
  files: benchmarks/cache_simulator/{policies.py,belady_cache_simulator.py,fetch_engines.py,prefetchers.py,convert_sglang_traces.py};
         memory/{offloading_policy.py,expert_tracer.py,expert_predictor.py,expert_prefetcher.py}; spec_decode/_prefetch_route.py
  trace_format: ".pt dict records[].topk_ids_of_layer [num_layers, seq_len, topk], -1 = none"
  evidence: C
  rec: ADAPT simulator (OPP-16)
- id: SRC-C05
  name: llama-swap
  url: https://github.com/mostlygeek/llama-swap
  revision: release v279 (2026-12-04)
  licence: MIT
  files: internal/process/runtime_windows.go, internal/process/treecleanup_windows.go, docs/config.example.yaml
  evidence: C
  rec: ADAPT configuration model into broker (OPP-10)
- id: SRC-C06
  name: Hermes Agent
  url: https://github.com/NousResearch/hermes-agent
  revision: v0.23.6 (2026-12-02); installed v0.23.5+2511.g1bd4a91
  licence: MIT
  files: website/docs/user-guide/features/{fallback-providers,delegation,kanban,goals,memory-providers}.md; user-guide/{checkpoints-and-rollback,git-worktrees}.md
  evidence: C
  rec: ADOPT local pinning (OPP-18)
- id: SRC-C07
  name: Aider repo map
  url: https://github.com/Aider-AI/aider (aider/repomap.py)
  revision: commit not recorded (release v0.86.0)
  licence: Apache-2.0
  evidence: C
  rec: ADAPT (OPP-14)
- id: SRC-C08
  name: Agentless
  url: https://github.com/OpenAutoCoder/Agentless
  revision: v1.5 (2024-10-28)
  licence: MIT
  files: agentless/fl/localize.py, agentless/repair/repair.py, agentless/repair/rerank.py, agentless/test/*
  evidence: C
  rec: ADAPT shape (OPP-19)
- id: SRC-C09
  name: Microsoft MXC
  url: https://github.com/microsoft/mxc
  revision: as pinned by codex-rs/mxc-sandbox: rev c6620183… (full hash not recorded)
  licence: MIT
  notes: ProcessContainer minimum 26300.9550; telemetry events not blockable by policy; --audit disables enforcement
  evidence: C
  rec: STUDY → ADAPT (OPP-21)
- id: SRC-C10
  name: Codex Windows sandbox
  url: https://github.com/openai/codex (codex-rs/windows-sandbox-rs, codex-rs/mxc-sandbox)
  revision: commit not recorded
  licence: Apache-2.0
  related: OpenAI post "Building a safe, effective sandbox to enable Codex on Windows" (2026-05-13)
  evidence: C
  rec: fallback design (OPP-22)
- id: SRC-C11
  name: SpecFit
  url: https://github.com/Chlience/SpecFit
  licence: Apache-2.0
  evidence: C
  rec: STUDY (expert-cost-aware draft sizing)
- id: SRC-C12
  name: DFlash
  url: https://github.com/z-lab/dflash
  licence: MIT
  evidence: C
- id: SRC-C13
  name: Marconi
  url: https://github.com/ruipeterpan/marconi
  evidence: C
  rec: STUDY (hybrid-model prefix cache admission/eviction)
- id: SRC-C14
  name: moe-cache (llama.cpp patch set)
  url: https://github.com/IbrahimSiddiqui007/moe-cache
  revision: v0.3.9.2 (2026-12-04)
  licence: MIT
  rec: STUDY
- id: SRC-C15
  name: ripgrep / tree-sitter / zoekt
  urls: [https://github.com/BurntSushi/ripgrep, https://github.com/tree-sitter/tree-sitter, https://github.com/sourcegraph/zoekt]
  licences: [MIT or Unlicense, MIT, Apache-2.0]
  rec: [ADOPT, ADOPT via grep_ast, STUDY]
- id: SRC-C16
  name: Rejected code sources
  items: "FlexGen (archived, OPT only), PowerInfer (ReLU models), llama-moe-cache FATE (AGPL), Sandboxie-Plus (driver, GPL), RouteLLM server (cloud embeddings), SGLang/vLLM (not native Windows), elsa-lab MoE-CPU-GPU-Collaborative-Inference (MIT, study only), ProMoE (licence not stated), AdapMoE (licence not stated)"
```
