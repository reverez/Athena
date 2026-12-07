"""Review a requirements-to-Spec Kit handoff using existing parser/mapper.

Read-only, no inference, command execution, approval, or runtime state writes.
"""
import hashlib
import json
import re

from . import mapping, speckit

DOCS = ("spec.md", "plan.md", "tasks.md")
MAX_BYTES = 131072
MAX_TASKS = 128
SHA = re.compile(r"[0-9a-f]{64}")
SOURCE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def _text(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("expected bounded nonempty document bytes")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("document must be UTF-8") from exc


def _pin(value):
    if type(value) is not str or not SHA.fullmatch(value):
        raise ValueError("invalid requirements digest")


def _strings(values, label):
    if (type(values) is not list or not values
            or any(type(v) is not str or not v.strip() for v in values)
            or len(set(values)) != len(values)):
        raise ValueError(f"{label}: expected unique nonempty strings")
    return set(values)


def _feature(documents):
    # Parse the same in-memory bytes that will be hashed; avoid a second
    # filesystem read and reuse the production parser rather than a new dialect.
    texts = {name: _text(documents[name]) for name in DOCS}
    title, reqs, scenarios, stories = speckit.parse_spec(texts["spec.md"])
    summary, context, commands = speckit.parse_plan(texts["plan.md"])
    unresolved, placeholders = [], []
    for name, text in texts.items():
        body = speckit._strip_comments(text)
        unresolved.extend(f"{name}: {m}" for m in speckit.UNRESOLVED_RE.findall(body))
        placeholders.extend(f"{name}: {m}" for m in speckit.PLACEHOLDER_RE.findall(body))
    return speckit.Feature(
        title=title, summary=summary, requirements=reqs, scenarios=scenarios,
        stories=stories, tasks=speckit.parse_tasks(texts["tasks.md"]),
        acceptance=commands, technical_context=context, unresolved=unresolved,
        placeholders=placeholders, sizes={k: len(v) for k, v in texts.items()})


def prepare_review(*, requirements_bytes, documents, registration, coverage):
    """Build a review-only draft from an externally registered requirements set.

    The trusted reviewer supplies source IDs and exact permitted commands. An
    ID link is not proof of semantic coverage; no approval is generated here.
    """
    _text(requirements_bytes)
    if type(documents) is not dict or set(documents) != set(DOCS):
        raise ValueError("exactly spec.md, plan.md and tasks.md required")
    if type(registration) is not dict or set(registration) != {
            "requirements_sha256", "source_ids", "approved_commands",
            "spec_prefix", "max_agent_turns"}:
        raise ValueError("invalid review registration")
    _pin(registration["requirements_sha256"])
    if _sha(requirements_bytes) != registration["requirements_sha256"]:
        raise ValueError("original requirements changed")
    sources = _strings(registration["source_ids"], "source IDs")
    if any(not SOURCE_ID.fullmatch(x) for x in sources):
        raise ValueError("invalid source requirement ID")
    _strings(registration["approved_commands"], "approved commands")
    turns = registration["max_agent_turns"]
    if type(turns) is not int or not 1 <= turns <= 32:
        raise ValueError("max agent turns outside proposed review bounds")
    prefix = registration["spec_prefix"]
    if (type(prefix) is not str or len(prefix) > 200
            or (prefix and not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", prefix))):
        raise ValueError("invalid spec prefix")
    if prefix and any(
            part.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                             *(f"LPT{i}" for i in range(1, 10))}
            for part in prefix.split("/")):
        raise ValueError("reserved spec prefix")
    feature = _feature(documents)
    if not feature.title or feature.title == "Untitled feature" or not feature.summary.strip():
        raise ValueError("missing feature title or plan summary")
    if feature.unresolved or feature.placeholders:
        raise ValueError("unresolved or incomplete feature documents")
    requirements = [rid for rid, _ in feature.requirements]
    spec_ids = _strings(requirements, "spec requirements")
    if any(not text.strip() for _, text in feature.requirements):
        raise ValueError("empty specification requirement")
    if not 1 <= len(feature.tasks) <= MAX_TASKS:
        raise ValueError("task count outside review bounds")
    task_ids = _strings([t.id for t in feature.tasks], "task IDs")
    if any(t.done or not t.description.strip() for t in feature.tasks):
        raise ValueError("new build draft cannot contain completed or empty tasks")
    if feature.acceptance != registration["approved_commands"]:
        raise ValueError("acceptance commands differ from registered order/content")
    if type(coverage) is not dict or set(coverage) != sources:
        raise ValueError("coverage must include every registered source ID exactly")
    linked_specs = set()
    normalized = {}
    for key in sorted(sources):
        row = coverage[key]
        if type(row) is not dict or set(row) != {"spec_ids", "task_ids"}:
            raise ValueError("invalid coverage row")
        specs = _strings(row["spec_ids"], "coverage spec IDs")
        tasks = _strings(row["task_ids"], "coverage task IDs")
        if not specs <= spec_ids or not tasks <= task_ids:
            raise ValueError("coverage links to unknown requirement or task")
        linked_specs |= specs
        normalized[key] = {"spec_ids": sorted(specs), "task_ids": sorted(tasks)}
    if linked_specs != spec_ids:
        raise ValueError("unmapped specification requirement")
    # The established mapper checks dependencies and the runtime draft contract.
    draft = mapping.to_draft(feature, mode="supervised", include_done=False,
                             self_check=False, allow_unresolved=False,
                             max_agent_turns=turns, spec_prefix=prefix)
    packet = {
        "schema": "athena.factory-spec-review/1",
        "requirements_sha256": registration["requirements_sha256"],
        "document_sha256": {name: _sha(documents[name]) for name in DOCS},
        "registration_sha256": _sha(_canonical(registration)),
        "coverage": normalized,
        "draft": draft,
        "draft_sha256": _sha(_canonical(draft)),
        "status": "review_required",
        "approved": False,
        "limitations": "Structural traceability only; human semantic review, source custody, command safety and existing decomposition approval remain required.",
    }
    return {**packet, "packet_sha256": _sha(_canonical(packet))}
