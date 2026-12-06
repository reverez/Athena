# Ecosystem atlas and integration feasibility matrix

Sources were read on **2026-12-05** unless marked otherwise. Facts are evidence level **B** (primary source) unless marked. "n/s" means not stated in the pages read: unknown, not absent. Dispositions are **provisional** recommendations, not accepted decisions.

## 1. High-priority feasibility matrix (Deliverable D)

| Project | Licence · version | Native Windows | Local OpenAI-compatible models | Container? | Overlap with Hermes / Hermes-Lab | Proposed disposition |
|---|---|---|---|---|---|---|
| **Hermes Agent** (installed) | MIT · installed build ([audit](hermes.md)) | Yes (in use, A) | Yes, `--provider custom` (A) | No | — | **Core executive.** Constrain concurrency/aux; adopt goals/Kanban/worktrees only via ADR-016 trials |
| **Spec Kit** github/spec-kit | MIT · v1.4.8 (4 Dec 2026), ~weekly releases | Yes, stated in README; PowerShell helper scripts (PS 5.1 deprecation announced v1.4.7) | Agent-agnostic. Integration keys include `hermes`, `pi`, `opencode`, `codex`, `claude`, `generic`, `none` | No | Fills the S1–S4 spec/plan/tasks gap. Hermes Kanban `specify` is a lightweight one-shot | **Adopt templates/method (trial)**: `specify init --integration hermes` in a scratch project; use presets/project-local overrides, never hand-edited generated commands |
| **Pi** earendil-works/pi | MIT · v1.8.0 (3 Dec 2026) | Yes: `install.ps1`; bash tool uses Git Bash | llama.cpp provider and `models.json` named in release notes; full provider docs not read | No (optional containerization extensions) | Overlaps Hermes coding loop. Modes: interactive, print/JSON, RPC, TS SDK | **Defer.** "Pi does not include a built-in permission system". Tool calls are unsandboxed. Trial only inside the Hermes-Lab job-object sandbox and only if Hermes' coding loop shows a measured gap |
| **Aider** Aider-AI/aider | Apache-2.0 · version n/s (13k+ commits) | Windows setup via `setx` documented; otherwise n/s | Yes: `OPENAI_API_BASE` + `--model openai/<name>` | No | Architect/editor split, repo map, auto-commit. Python API "not officially supported" | **Study now, trial later** as an editing worker (CLI `--message`, `--yes`, `--no-auto-commits`, `--editor-model`) if the editing failure rate is the bottleneck |
| **Autoresearch** karpathy/autoresearch | MIT · March 2026 | Not supported upstream (single NVIDIA GPU, tested H100). Community fork `jsegov/autoresearch-win-rtx` (unverified, D) | Agent-agnostic (instructions in `program.md`) | No | Loop method fits Experiment/Optimize modes. The hermeslab runner already does bounded correction | **Adapt the method** into a Hermes-Lab experiment contract ([workflows](../strategy/workflows.md)); do not run the training code |
| **AIDE** WecoAI/aideml | MIT · no release visible | n/s (bash examples) | Yes: `OPENAI_BASE_URL` (Ollama example), "any local LLM that speaks the OpenAI API" | Optional Docker image; runs code in a subprocess with API keys removed | Tree search over solutions (drafts, then children by patches; `agent.steps` 20, `num_drafts` 5) | **Study; possible worker later** for ML-style tabular tasks. Its default feedback/eval models are cloud (gpt-4.1-mini/gpt-4o) and must be re-pointed |
| **OpenEvolve** algorithmicsuperintelligence/openevolve | Apache-2.0 · ~950 commits | Implied (README notes spawn-based multiprocessing on Windows needs `__main__` guard) | Yes: `llm.models[].api_base`, any OpenAI-compatible | Optional image | MAP-Elites + islands; `evaluate(program_path)` contract; EVOLVE-BLOCK markers; cascade evaluation; `--checkpoint` resume | **Trial candidate in Phase V** with workers forced to 1 and the evaluator in the sandbox. Its evaluator contract is a good template now |
| **Qwen3.6-35B-A3B** | Apache-2.0 · Apr 2026; 35B/3B active, 256 experts (8+1), 40 layers, 262K native context | **Supported by installed engines (level B, local source read 2026-12-05):** Strata 0.2.24 has a dedicated Qwen3.6 engine path (`src/qwen35/q36_engine.cu`, loader checks mirrored in `control/strata_control/q36_types.py`, catalog sizes `ud-q4_k_xl`, `ud-iq4_xs-v31`, MTP drafting greedy-only); the installed `strata.exe` contains q36 strings. InferSSD's catalog lists `Qwen3.6-35B-A3B-UD-Q4_K_XL.gguf` (`qwen35moe`, dense ≈2.68 GB). Not run locally (no weights) | unsloth GGUF: UD-IQ3_XXS 13.2 GB, UD-IQ4_XS 17.7 GB, UD-Q4_K_XL 22.4 GB | — | Intermediate-tier candidate (IDEA-016) | **Highest model lead.** **Correction (same day):** the engines pin *different* files and there is no IQ4_XS option. Strata's Qwen3.6 path (`setup.py` `QWEN36_FILES`) accepts only `unsloth/Qwen3.6-35B-A3B-MTP-GGUF` UD-Q4_K_XL (22,853,663,008 B, sha256 `55983c5a…fe9f1`), UD-Q6_K_XL or Q8_0. In hybrid mode it keeps a RAM copy of every expert that does not fit in VRAM (publisher advice `ram_gb: 32` for UD-Q4_K_XL; measured 18.75 GiB of experts pinned), which is likely inadmissible here. InferSSD pins `unsloth/Qwen3.6-35B-A3B-GGUF` @ `a483e9e6…` UD-Q4_K_XL (non-MTP; dense ≈2.68 GB, experts ≈19.7 GB streamed with typed cache budgets). The "UD-IQ4_XS-v31" in Strata belongs to the Flash-Next family. Download needs user authorisation of the specific file |
| **gpt-oss-20b** | Apache-2.0 · Aug 2025 | Engine-dependent; Harmony format required | Ollama/LM Studio/llama.cpp derivatives | — | Intermediate/coding candidate | **Second lead.** Read-only check 2026-12-06 ([report](../model-ecosystem/gpt-oss-20b-compatibility.md)). InferSSD 261203.454's bundled llama.cpp implements gpt-oss: MXFP4 on CPU and CUDA, sinks, the Harmony parser, `reasoning_content` (B). `inferssd serve` refuses MoE architectures without a profile, and gpt-oss has none (B, not run). Strata: `unsupported_architecture` (B). A trial needs a native-graph launch ADR, Phase 0 and approval |
| **AI-Scientist-v3 / Agentic Scientist** SakanaAI | Apache-2.0 (LICENSE file not opened) · paper Oct 2026 | n/s; Docker is default and recommended | Drives `claude`, `codex`, `cursor`, `opencode`, `gemini`, `pi` via Headless CLI. Local models n/s | **Docker by default.** Agents run with `--allow yolo` | Research-lab reference | **Study as reference.** Conflicts with no-yolo/approval policy and container default. Reuse the phase structure and rubric/human-check practices |

## 2. Wider atlas (Deliverable B)

### Coding agents and software engineering
| Project | Key facts (B unless marked) | Disposition |
|---|---|---|
| OpenCode anomalyco/opencode | MIT; built-in `build` (full) and `plan` (read-only, asks before bash) agents, `@general` subagent; Windows desktop app beta, CLI Windows n/s; Hermes has an optional `opencode` skill (windows listed) | Alternative worker. Do not install alongside Pi/Aider without a comparison purpose |
| OpenHands | Hermes optional skill is linux/macos only; full deployment is container-centric (from the handoff and prior research; not re-read today) | Architectural reference (lifecycle, runtime abstraction, evaluation). CAID baseline harness |
| Agentless (arXiv 2407.01489) | Localize → repair candidates → validate → rank, without an agent loop (prior research) | Reference for the Engineer workflow. Already aligned with ADR-005 |
| mini-swe-agent | MIT; ~100-line agent class, bash-only, no tool-calling API, linear history, `subprocess.run`; environments local/docker/bubblewrap…; LiteLLM; ">74%" SWE-bench Verified (model n/s) | Counterweight reference. Simple loops can be enough. Worth a cheap local trial against Hermes on one held-out task |
| CAID arXiv 2603.21489 (Geng & Neubig, CMU; v2 8 Jul 2026) | Central manager, dependency-aware plan, isolated git worktrees, branch commits, manager merges with test verification; OpenHands SDK 1.11.0 baseline. Gains: PaperBench Sonnet 4.5 +6.1, MiniMax 2.5 **+25.6**, GLM 4.7 +7.4; Commit0-Lite +6.0 / **+14.7** / +3.6. Headline numbers are the MiniMax gains. Code link ambiguous | Reference. Hermes worktree-isolated delegation already gives the mechanism. Gains are largest for weaker models, which is relevant for local models but not proven here |
| SWE-Edit microsoft/SWE-Edit | MIT; viewer + editor subagents and an RL-trained adaptive editor; SWE-bench Verified 69.9 → 72.0, cost −17.9 %, edit success 93.4 → 96.9 % (baseline model n/s); no base-URL setting documented | Reference. The context-saving viewer/editor split is cheap to imitate with Hermes delegation |
| SWE-agent, Magentic-One | See [research](../research.md) | Reference |

### Experimentation and optimization
| Project | Key facts | Disposition |
|---|---|---|
| AlphaEvolve google-deepmind/alphaevolve | Apache-2.0 / CC-BY 4.0; contains `/src` minimal implementation (Docker evaluation, Gemini key), plus verified maths results. Not the internal system | Reference. OpenEvolve is the usable path |
| Optuna | Mature, MIT, pure Python, Windows-compatible (prior knowledge; recheck before install) | **Adopt when needed** for numeric parameter search inside experiments. No LLM in the loop |
| MLflow | Heavy tracking server | **Defer.** Extend Hermes-Lab receipts and a TSV/JSON ledger first |
| Hermes `darwinian-evolver` skill | Imbue evolution loop; linux/macos only | Reference |

### Research
| Project | Key facts | Disposition |
|---|---|---|
| Agentic Scientist (pub.sakana.ai, Oct 2026) | Six phases (task drafting, investigation, ablations, final eval, post-hoc analysis, paper) + optional review/revision; parallel workers with shared memory; humans define question, baseline and rubric. Publisher claims: ALIFE 2026 oral (Error Diffusion, after human verification); 14 model×harness combos, 70 campaigns; AI-reviewer correlation r = 0.44 ("rather than ground-truth evidence"); model choice mattered more than harness | Reference for the research lab |
| Google Co-Scientist | Generate–critique–rank–evolve roles with tournament ranking (prior research, not re-read) | Reference: run roles as sequential logical contexts on one engine |
| Hermes `arxiv`, `grounded-citations`, `llm-wiki` skills | Installed or optional | **Reuse first** for literature and citation handling |

### Orchestration frameworks
| Project | Disposition |
|---|---|
| LangGraph | **Reject for now.** It would duplicate the hermeslab task state machine and Hermes Kanban. Revisit only if durable graph checkpoints become a demonstrated gap |
| Pydantic AI | **Defer.** Typed contracts are useful, but the runner already validates JSON. Possibly use `pydantic` models alone (a library, not the agent framework) |

### Testing and blueprints
Playwright (functional web testing), uv/pytest/Ruff, FastAPI/Pydantic/SQLite, Vite/React, PySide6/Tauri, the Obsidian sample plugin, NumPy/SciPy/SimPy, Jupyter/Pandas/Matplotlib, MkDocs/Pandoc. These are candidates for the [blueprint library](../strategy/workflows.md#blueprints). None installed.

## 3. Open verification items
- Pi `providers.md`/`models.md` (OpenAI-compatible base URL details), tool list and Windows doc.
- Spec Kit `generic` and `hermes` integration pages; clarify/analyze command names in v1.4.x.
- OpenCode docs (provider config, `serve`/`run`, permissions) and native CLI on Windows.
- gpt-oss (MXFP4, Harmony): checked 2026-12-06, see the [compatibility report](../model-ecosystem/gpt-oss-20b-compatibility.md). Still open: whether the engine flags its experts as routed (an offline GGUF read after download) and the launch-path ADR.
- LFM3: no `lfm3` string in either runtime (`lfm2` exists in InferSSD's llama.dll). Treat LFM3-1.7B as unsupported until shown otherwise.
- CAID code repository location.
