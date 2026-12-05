# Reproducibility and what stays local

The repository carries Athena's source, documentation, benchmark definitions and small structured
receipts. Model weights, runtime binaries, live state and raw run material stay on the machine that
produced them. This page says what is where and how to rebuild a working lab from a clean clone.

## Tracked vs local

| Category | In Git | Local only (see `.gitignore`) |
|---|---|---|
| Source | `hermeslab/`, `scripts/`, `hermeslab.ps1`, `hermeslab.cmd` | `__pycache__/` |
| Benchmarks | `benchmarks/` (tasks, fixtures, hidden tests, references, mutants, registered results) | — |
| Model metadata | `config/model-*.json`, `config/model-registry.json`, `config/qwen-verification.json`, shard headers | `models/` (GGUF weights, expert packs, DFlash2 drafter, conversation spill) |
| Runtime metadata | `config/strata-release.json`, `config/inferssd-release.json`, `config/inferssd-version.json` | `runtimes/` (engines, CUDA binaries, embedded Python) |
| Hardware | `config/hardware.json` (one recorded snapshot) | live sensor data |
| Experiment evidence | structured JSON receipts under `experiments/` (results, arms, disk stages, reviews, independent scores, routing summaries, audits, throughput) | prompts, raw model responses, candidate code, logs, telemetry `.jsonl`, workspace and fixture copies, isolated `hermes-home/` agent homes, raw RAM/process audits |
| Agent homes and state | — | `config/hermes-home/`, `config/runtime-state/`, `config/strata-state/`, `state/` (sessions, tasks, lease) |
| Logs and backups | — | `logs/`, `backups/` |

Raw receipts are immutable evidence and remain on the originating machine. The tracked JSON is
copied verbatim (not rewritten); some receipts contain absolute Windows paths of the original lab
root. Documentation links to local-only artifacts (for example raw `.log` files) do not resolve in a
fresh clone; `scripts/Check-DocLinks.py` lists them.

## Rebuilding the lab

1. **Runtimes** (native Windows):
   - Strata v0.2.24 — release metadata in [`config/strata-release.json`](../config/strata-release.json);
     engine `0.1.72-windows-x86_64-cuda-cuda13`; install under `runtimes/strata-0.2.24/`.
   - InferSSD 261203.454 (revision `9920c37749a793a56d826ca51c0f982f0aa4600e`) — metadata in
     [`config/inferssd-release.json`](../config/inferssd-release.json); install under
     `runtimes/inferssd-261203.454/`. The archive hash is recorded in [`manifest.json`](../manifest.json).
2. **Models** (download only with the owner's authorisation; never duplicate):

   | Model | Repository @ revision | Files (sha256) |
   |---|---|---|
   | Qwen3.8-Flash-Next IQ3_XXS (primary, full experts) | `ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF` @ `ed59f92082b1e93c0e96d60a8b11aab089b52f09` | `IQ3_XXS/...-00001-of-00002.gguf` `219ea929…6d15` (47,039,860,096 B); `IQ3_XXS/...-00002-of-00002.gguf` `316b46f3…e113` (28,800,138,432 B) |
   | Gemma 4 E4B it QAT Q4_0 (specialist) | `google/gemma-4-E4B-it-qat-q4_0-gguf` @ `4b4a2c1d584be7264f87aac328a1bc739ce81b6c` | `gemma-4-E4B_q4_0-it.gguf` `676c3507…baee` (5,154,941,280 B) |

   Full hashes: [`config/model-Qwen3.8-Flash-Next-GSQ-RCO-GGUF.json`](../config/model-Qwen3.8-Flash-Next-GSQ-RCO-GGUF.json),
   [`config/qwen-verification.json`](../config/qwen-verification.json) and
   [`config/model-gemma-4-E4B-it-qat-q4_0-gguf.json`](../config/model-gemma-4-E4B-it-qat-q4_0-gguf.json).
   Place them at the paths in [`config/model-registry.json`](../config/model-registry.json). The Qwen expert
   pack (`models/packs/iq3_xxs/experts.bin`, 42,912,972,800 B) is derived by Strata on first launch.
   The DFlash2 drafter pack is prepared locally; see [operations](operations.md).
3. **Hermes Agent** is installed natively per user (see [operations](operations.md) and
   [Hermes integration](integrations/hermes.md)); the lab uses isolated homes, never the normal profile.
4. **Check**: `.\hermeslab.ps1 status`, then `.\hermeslab.ps1 selftest` (offline) before any live run.

## Reproducing a recorded result

Each important measurement in [evidence](evidence.md) and [`manifest.json`](../manifest.json) names its
receipt. A receipt records the model, quantisation, context, KV type, engine flags (arm), RAM budget,
timings, token counts, verification outcome and supervisor summary. To reproduce:

1. Use the same model revision and hashes, runtime version and engine flags as the receipt's `arm`.
2. Re-run through the supervised launcher (for example
   `python -B scripts/Invoke-StrataThroughput.py dflash2 --context 65536 --kv q4_0 --ram-budget-gib auto --suite hermes-multifile --task shift-roster --max-runtime-s 2700`),
   never by starting engines by hand.
3. Score with the independent verifiers (`hidden_test.py`, `Score-Reviewed*.py`, `Audit-HermesRun.py`).
4. Record the new run as a new receipt; do not overwrite earlier evidence.

Hardware matters: decode speed is bound by SSD reads of missed experts, and RAM admission depends on
free memory. Results were obtained on the reference machine in the [README](../README.md#requirements-and-policy);
expect different numbers elsewhere.

## Known limitations of this strategy

- Prompts and raw model outputs are not published, so a third party can re-run but not re-score the
  original candidates; the owner keeps them locally.
- Single runs dominate the record; treat point results as indicative.
- Hermes Agent version and DFlash2 pack provenance are recorded in the manifest and journal rather than
  as pinned downloads.
