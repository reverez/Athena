# Community benchmark on NVIDIA GeForce RTX 5070 Laptop GPU

Measured on 2026-12-03 with `tools/strata_bench.py` (suite 1, 1 runs per test, medians with ranges). Speeds are the engine's own timings; first-token times are measured by the client over HTTP. Speed only: no correctness check was run.

## Hardware and software

- GPU and VRAM: NVIDIA GeForce RTX 5070 Laptop GPU, 8 GiB VRAM
- CPU: Intel(R) Core(TM) Ultra 9 285H (16 cores, 16 threads); installed RAM: 31.4 GiB; storage: NVMe MTFDKBA1T0QGN-1BN1AABGA SSD/NVMe
- OS: Windows 11 (10.0.26300); GPU driver: 621.01; CUDA (driver supports up to): 13.5
- Strata: project ?, commit not a git checkout; engine 0.1.72
- GPU detail (after the run, near idle): power_limit_w=[N/A], power_draw_w=41.13, pcie=gen5 x8, pstate=P0, temp_c=62.72
- Background workloads: not recorded (GPU power limit/draw read above)

## Model and configuration

- Model and quantization: qwen3.8-flash-next-iq3_xxs
- Context: 4096 tokens; parallel slots: 1
- Settings: the install's own configuration, unchanged; thinking off for the suite; temperature 0

## Method

Run by `python tools/strata_bench.py --runs 1` against the HTTP API of a Strata server (already running); model loading is not timed. One warm-up chat and a 1K prompt are discarded first. Every prompt starts with a unique tag, so the conversation cache cannot help the fresh-prompt tests.

- short chat: the three questions of `tools/ab_engine.py`, up to 100 new tokens, 1 runs
- 4K / 16K prompts: generated word lists sized by a calibration request, 24 new tokens, 1 fresh prompts each
- agent session: system prompt and four tools, then 5 turns that each add about 1500 words of a project file and continue from the model's own earlier answers (the way agent clients resend a conversation), 64 new tokens per turn, 1 sessions; the cache numbers come from the answer's usage (`cached_tokens`) and timings (`prompt_n`)
- concurrency (when run): N requests sent at the same moment, total tokens over the wall time of the burst, latency over all requests

## Results

| Configuration | Actual prompt tokens | Reused tokens | Generated tokens | Runs | Prompt tok/s median and range | Decode tok/s median and range | TTFT seconds median and range |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| short chat | 46 (43-51) | 0 | 100 (100-100) | 3 | not measured | 7.3 (6.9-8.1) | 9.28 (7.35-9.89) |

Ranges are the lowest and highest of the runs; `Runs` counts requests that returned a token.

### Skipped and failed

- skipped 4K: the context is 4096 tokens
- skipped 16K: the context is 4096 tokens
- skipped agent: context 4096 is below ~10K

Per-request data: `results.json`. Engine log lines from the start: `engine-log-excerpt.txt` (when this run started the server).

## Correctness and limitations

Not measured: this is a speed suite. The conversation uses the model's own replies, so token counts differ a little between runs. Machine details come from the server, `nvidia-smi`/`rocm-smi` and the OS; background load is not recorded. Total time of the suite: 112 s.
