"""Review-only bridge to existing Athena workflow templates; never submits."""
import copy
import re

from taskpack import PackError, pack_digest, review_task_pack, matches, SHA
from hermeslab import workflows


def _require(ok, message):
    if not ok:
        raise PackError(message)


def build_reviewed_draft(pack, files, *, expected_pack_sha256, allowed_source_paths,
                         allowed_writable_paths, allowed_check_ids, private_reference,
                         check_registry, expected_registry_sha256, max_agent_turns):
    """Map an independently reviewed pack to a proposed tasks.create input.

    Registry is reviewer-owned exact check ID -> argument vector. No command is
    executed, no filesystem read, no approval gate is granted. Both lanes use
    feature because doc generates a deliverable, not an edit to source, and
    the existing reviewed verifier requires a code-changing workflow.
    """
    report = review_task_pack(pack, files,
        expected_pack_sha256=expected_pack_sha256,
        allowed_source_paths=allowed_source_paths,
        allowed_writable_paths=allowed_writable_paths,
        allowed_check_ids=allowed_check_ids, private_reference=private_reference)
    _require(isinstance(check_registry, dict)
             and set(check_registry) == set(pack["public_check_ids"]),
             "registry must contain exactly approved checks")
    _require(matches(SHA, expected_registry_sha256)
             and pack_digest(check_registry) == expected_registry_sha256,
             "reviewer registry pin mismatch")
    _require(type(max_agent_turns) is int and 1 <= max_agent_turns <= 14,
             "invalid proposed turn bound")
    acceptance = []
    for check_id in pack["public_check_ids"]:
        argv = check_registry[check_id]
        _require(isinstance(argv, list) and 1 <= len(argv) <= 16
                 and all(isinstance(s, str) and 0 < len(s) <= 256
                         and not any(c in s for c in ("\x00", "\n", "\r"))
                         for s in argv), "invalid reviewed command arguments")
        # This is a deliberately narrow Python-only fixture profile.
        # Even a valid vector can run arbitrary code: review remains mandatory.
        _require(argv[0] == "python", "only reviewed Python check vectors supported")
        acceptance.append({"kind": "command", "command": list(argv),
                           "description": check_id})
    objective = pack["objective"]
    steps = workflows.build("feature", objective, acceptance, True, self_check=False)
    agents = [s for s in steps if s["kind"] == "agent"]
    _require(len(agents) == 1, "workflow shape changed; re-review required")
    agent = agents[0]
    agent.update(max_attempts=pack["budget"]["attempts"],
                 allowed_files=sorted(pack["writable_paths"]), from_decompose=True)
    agent["instructions"] += (
        " Modify only these exact existing files: " + ", ".join(agent["allowed_files"])
        + ". Preserve every other source file and all tests. Return a patch for review.")
    criteria = ["Modify only approved paths: " + ", ".join(agent["allowed_files"]),
                "Preserve all other source and tests.",
                "Do not access the network or apply changes to source."]
    criteria += ["Exclusion: " + value for value in pack["exclusions"]]
    draft = {"objective": objective, "workflow": "feature", "mode": "supervised",
             "acceptance": acceptance, "criteria": criteria, "steps": steps,
             "permissions": {"workspace_only": True, "apply_to_source": False,
                             "network": False, "max_agent_turns": max_agent_turns,
                             "max_attempts": pack["budget"]["attempts"]}}
    # This object is for the trusted reviewer only, not an agent prompt.
    return {"status": "draft_review_required", "submission_authorized": False,
            "manifest_sha256": report["manifest_sha256"],
            "registry_sha256": expected_registry_sha256,
            "draft_sha256": pack_digest(draft), "draft": draft,
            "remaining": ["owner approval and Release A/T0 acceptance",
                          "trusted source export and copy verification",
                          "private verifier bytes pinned outside source",
                          "runtime step-scope audit and operator time enforcement"]}
