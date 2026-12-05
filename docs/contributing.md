# Development and documentation workflow

Claude, Codex and ChatGPT/MCP may work across usage windows. Inspect latest manifest, journal, live processes and changed files before editing. Do not overwrite another developer's work, run overlapping large engines or change normal Hermes profiles. Keep handoffs compact; read focused documentation and exact receipts instead of loading the entire history.

## Sources of truth
Raw runs are immutable evidence. Derived reports may be regenerated with recorded methods. Manifest is recorded machine-readable state; journal is chronological; docs are curated design, usage and planned direction. New evidence may supersede earlier fields. Preserve historical failures and add corrections. Do not copy credentials, private prompts or unrelated files. Existing .gitignore is not a comprehensive guarantee; inspect before any publication.

## Change process
1. Select idea/roadmap item; define acceptance and abort conditions.
2. Inspect baseline and code, run relevant regressions.
3. Make small reversible changes, isolate experimental settings.
4. Run controlled experiment; preserve exact flags, raw response, timing, resource and verification records.
5. Report pass/fail/uncertainty, update manifest and append journal if implementation changed.
6. Update relevant documentation and ADR/idea state; do not rewrite history.
7. Confirm owned process cleanup or explicit session lease; leave reproducible next steps.

## Maintenance
Use relative links and focused Markdown. Architecture in architecture.md, operations in operations.md, evaluation in evaluation.md, research in research.md, priorities in roadmap.md. Add subdocuments when sections grow. Add ADR/idea records as necessary. Avoid giant duplicated handoffs. Documentation-only changes do not establish new runtime capabilities.

Definition of done: implementation present, relevant tests pass, failures retained, bounded resource use, independent quality gate, no safety bypass, verified cleanup/lease, accurate documentation and reproducibility. Ask user before destructive/unrelated changes, major new downloads or changing explicit constraints.
