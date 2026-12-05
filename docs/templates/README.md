# Reusable record templates

Copy the relevant template into a focused file. Assign stable IDs and link evidence. Existing accepted decisions can be superseded, not silently rewritten.

## ADR
~~~markdown
# ADR-###: Title
Date:
Status: Proposed / Trial / Accepted / Rejected / Deferred / Superseded
Related idea / prior decision:
Context and constraints:
Options (including no change):
Evidence and limitations:
Decision and rationale:
Consequences / risks:
Migration / rollback:
Acceptance and review trigger:
Supersedes / superseded by:
~~~
## Idea
~~~markdown
# IDEA-###: Title
Status:
Problem and hypothesis:
Expected impact / confidence:
Sources (reported vs reproduced):
Dependencies / resources / risk:
Smallest falsifiable experiment:
Baseline / metric / quality gate / abort:
Results / evidence:
Next action / decision:
~~~
## Experiment
~~~markdown
# EXP-YYYYMMDD-HHMMSS: Title
Status: Planned / Running / Passed / Failed / Interrupted
Hypothesis and decision threshold:
Model, revision, quant, integrity:
Engine/version, actual flags, hardware, available RAM:
Prompt hash, input/output budget, seed, context/KV:
Control / changed variable:
Startup / warmup / TTFT / prefill / decode / request / full wall:
Independent oracle, checks and limitations:
Physical I/O, RAM, GPU, CPU, thermal sampling:
Errors / recovery / cleanup:
Raw evidence path:
Interpretation / confounds / next step:
~~~
## Handoff
~~~markdown
# Session handoff YYYY-MM-DD HH:MM
Current phase / objective:
Changes (paths):
Verified results / exact receipts:
Failures / blockers:
Active processes, port, resource state:
Next smallest experiment:
Decision or scope changes:
Rollback / reproduction:
~~~
