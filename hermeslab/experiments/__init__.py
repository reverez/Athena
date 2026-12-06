"""Experiment engine: versioned experiment spec, hash-pinned evaluator and reproducible ledger (WP-05, #23).

Offline-first, sequential Autoresearch-style loop (docs/strategy/workflows.md section 2). Nothing here starts an
engine or runs inference; a proposer is any object with a ``propose`` method (deterministic stubs in tests, a
broker-backed model later). See docs/experiment-engine.md.
"""
ENGINE_VERSION = "1.1.0"
