# Open-source integrations

Status: research register (2026-12-05). Nothing here is installed or adopted unless a line says so. See [strategy](../strategy/README.md) for direction.

| Document | Content |
|---|---|
| [Hermes capability audit](hermes.md) | What the installed Hermes already provides; integration boundary; single-engine hazards |
| [Ecosystem atlas and feasibility matrix](ecosystem-atlas.md) | Every candidate project with sources, evidence, Windows/local-model feasibility, overlap and disposition |
| [Capability and open-source reuse atlas](capability-atlas/README.md) | Expanded utilization inventory, assessed implementations, literature and gated adoption plan (2026-12-06; no model training) |

Split a project into its own file only when its assessment outgrows a table row (Hermes already has its own).

## Evidence levels
| Level | Meaning | Example |
|---|---|---|
| A | Locally reproduced and verified | Hermes-Lab receipts |
| B | Primary source: official repo, model card, paper, installed source | README, HF card, arXiv abstract |
| C | Independent experimental evidence | Third-party benchmark with method |
| D | Community observation / anecdote | Forum hardware report |
| E | Architectural hypothesis / untested proposal | Predicted residency |

Publisher benchmark numbers are **B for "the publisher reported X"**, never A for "X holds here". Do not promote D/E silently. Record the URL and the date read.

## Assessment method (per candidate)
1. **Identification:** name, repo, docs, licence, version/commit, activity, evidence date.
2. **Coverage:** capabilities; what Hermes already has; what Hermes-Lab has; the remaining gap; duplication.
3. **Compatibility:** native Windows; runtime (Python/Node); container requirement; GPU; OpenAI-compatible base URL; tool-call format; headless/programmatic interface.
4. **Integration architecture:** role, input/output contract, state owner, inference owner (must be the broker), permissions, failure handling, supervision.
5. **Resources:** install size, dependencies, RAM, storage activity, inference overhead, model-switch impact.
6. **Security and licence:** licence compatibility, privileges, network, credentials, untrusted-code execution, update and supply-chain risk.
7. **Evidence:** published, independent, community, local, unverified.
8. **Disposition:** adopt directly · adapt · reuse components · study as reference · defer · reject, with the trade-off.

**Adoption gate.** A candidate moves from "study" to "trial" only with: a named gap, a single owner for its state, broker-only inference, a sandbox plan for any code it executes, a pinned version, and a smallest feasibility test in the [backlog](../strategy/backlog.md).
