# Licensing

## Athena

No licence has been chosen. Until the owner decides, all rights are reserved; do not add a `LICENSE`
file or licence headers without the owner's authorisation. Choose one before making the repository
public or accepting outside contributions.

## Third-party components (not redistributed)

The repository contains only metadata about these components (versions, revisions, hashes, release
descriptions). Their code, binaries and weights stay local and are fetched from the original source.
Confirm each licence at its source before any redistribution or public release.

| Component | Use | Source | Licence |
|---|---|---|---|
| Strata | primary engine (Qwen, SSD-streamed MoE) | github.com/Niko1221/Strata | to confirm; the engine is a signed binary component |
| InferSSD | specialist engine (Gemma) | github.com/wici-ai/inferssd | to confirm |
| Hermes Agent | executive agent | installed natively; see [Hermes integration](integrations/hermes.md) | to confirm |
| Qwen3.8-Flash-Next GSQ-RCO GGUF | primary model weights | huggingface.co/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF | per model card (base model and quantisation terms) |
| Gemma 4 E4B it QAT Q4_0 GGUF | specialist model weights | huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf | Gemma terms of use per model card |
| psutil | Python dependency | pypi.org/project/psutil | BSD-3-Clause |

## Rules

- Never commit model weights, runtime binaries or vendored third-party code; reference them by
  repository, revision and hash ([reproducibility](reproducibility.md)).
- Git LFS is not a route for weights.
- Proposed integrations (Spec Kit, Pi, Aider, Autoresearch, AIDE, OpenEvolve and others) must have
  their licences checked before any code is copied in; prefer depending on them as external tools.
- Benchmark tasks under `benchmarks/multifile/` are original work written for this project.
