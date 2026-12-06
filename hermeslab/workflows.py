"""Reusable workflow templates: each yields steps with acceptance criteria and permission boundaries."""

WORKFLOWS = {
    "repo-analysis": "Analyse a repository: structure, components, tests, risks, recommendations (report only)",
    "bug-investigation": "Reproduce and locate the root cause of a bug; write findings, no fix required",
    "feature": "Implement a feature in a copy of the source, verify, deliver a patch",
    "multi-file": "Coordinated change across several files, verified by the acceptance commands",
    "tdd-fix": "Make failing tests pass without editing the tests; deliver a patch",
    "doc": "Generate a technical document from the source and the objective",
    "research": "Synthesise an answer from local files only, citing file paths",
    "plan": "Decompose the objective into a structured, dependency-ordered plan (no execution)",
    "project": "Multi-stage project: decompose, execute each stage with the agent, verify, deliver",
}

CODE_CHANGING = {"feature", "multi-file", "tdd-fix", "project"}


def _s(id_, title, kind, depends_on=(), **kw):
    return {"id": id_, "title": title, "kind": kind, "depends_on": list(depends_on), "status": "pending",
            "attempts": 0, "max_attempts": kw.pop("max_attempts", 2), "model": None, "route_reason": None,
            "started": None, "finished": None, "result": None, **kw}


def with_independent_check(steps):
    """Gate delivery with a reviewed verifier after the workflow's regular checks."""
    index, deliver = next((i, step) for i, step in enumerate(steps) if step["kind"] == "deliver")
    verification = _s("independent-verify", "Run reviewed requirement checks", "verify",
                      deliver["depends_on"], independent_check=True, max_attempts=1)
    return [*steps[:index], verification, {**deliver, "depends_on": [verification["id"]]}, *steps[index + 1:]]


SELF_CHECK = (
    "Independent requirements check. An earlier step changed the code and the acceptance commands pass, but visible "
    "tests usually cover only part of the written requirements. (1) Read the objective, the acceptance criteria and "
    "every requirement document in the project (for example TASK.md, README, docs named in .hermeslab/context.md). "
    "(2) In ONE command write two files: .hermeslab/requirements.md, listing every individual testable rule as a "
    "numbered line that quotes the spec (include boundaries, error cases, exact messages and formats, ordering, "
    "and anything the visible tests do not cover); and .hermeslab/spec_check.py, a standard-library script with one "
    "independent check per requirement that imports the project code from the current directory, never writes "
    "files, prints 'REQ n PASS' or 'REQ n FAIL: reason' for each, then 'N/M requirements passed', and exits 1 if "
    "any fail. A check that raises must count as that requirement failing, not stop the script. "
    "(3) Run it. (4) For each failure, re-read the quoted requirement: if the code is wrong, fix the code; if the "
    "check misreads the spec, fix the check. Change project code only to fix a failing requirement; leave code "
    "whose checks pass as it is. Never edit project tests or requirement documents, and never weaken "
    "a check just to make it pass.(5) Re-run spec_check.py and the acceptance commands until both pass. Reply with "
    "the number of requirements, which failures were code bugs (fixed) and which were check mistakes (corrected).")


def build(workflow, objective, acceptance, has_source, self_check=False):
    if workflow not in WORKFLOWS:
        raise SystemExit(f"unknown workflow {workflow!r}; choose from: {', '.join(WORKFLOWS)}")
    if workflow in CODE_CHANGING and not has_source and workflow != "project":
        raise SystemExit(f"workflow {workflow} needs --source (a folder to copy into the task workspace)")
    if workflow == "tdd-fix" and not acceptance:
        raise SystemExit("tdd-fix needs --accept with the test command")
    research = workflow == "research"
    steps = [_s("inspect", "Collect context" + (" and retrieve relevant passages" if research else ""), "inspect",
                retrieve=research)]
    last = "inspect"
    if workflow == "repo-analysis":
        steps.append(_s("report", "Write the repository analysis", "generate", ["inspect"], output="analysis.md",
                        instructions="Write a repository analysis: purpose, structure and main components, entry "
                                     "points, how to build and test, notable risks or defects, and prioritised "
                                     "recommendations. Cite file paths. Do not invent files that are not listed."))
        last = "report"
    elif workflow == "doc":
        steps.append(_s("document", "Write the document", "generate", ["inspect"], output="document.md", bounded=True,
                        instructions="Write the requested technical document in Markdown. Use only facts present in "
                                     "the provided context; mark anything uncertain."))
        last = "document"
    elif workflow == "research":
        steps.append(_s("synthesis", "Synthesise from local sources", "generate", ["inspect"], output="synthesis.md",
                        bounded=True,
                        instructions="Answer the objective using only the retrieved passages. Cite every claim with "
                                     "the file path it came from. State clearly what the sources do not answer."))
        last = "synthesis"
    elif workflow == "plan":
        steps.append(_s("plan", "Decompose into a plan", "decompose", ["inspect"], execute=False, output="plan.md"))
        last = "plan"
    elif workflow == "bug-investigation":
        if acceptance:
            steps.append(_s("reproduce", "Run the reproduction command", "verify", ["inspect"], informational=True))
            last = "reproduce"
        steps.append(_s("investigate", "Investigate the root cause", "agent", [last], output="investigation.md",
                        instructions="Reproduce the problem, locate the root cause and explain it. Write your findings "
                                     "(symptom, reproduction, root cause with file and line, suggested fix, risk) to "
                                     ".hermeslab/investigation.md. Do not change project source files."))
        last = "investigate"
    elif workflow == "project":
        steps.append(_s("decompose", "Decompose into stages", "decompose", ["inspect"], execute=True))
        last = "decompose"
    else:  # feature, multi-file, tdd-fix
        if workflow == "tdd-fix":
            steps.append(_s("baseline", "Record the failing tests", "verify", ["inspect"], informational=True))
            last = "baseline"
        guidance = {
            "feature": "Implement the objective with the smallest coherent change.",
            "multi-file": "Make one coordinated change across every file that needs it; keep interfaces consistent.",
            "tdd-fix": "Make the failing tests pass by fixing the code. Never edit, delete or skip tests.",
        }[workflow]
        steps.append(_s("implement", "Implement the change", "agent", [last], instructions=guidance))
        last = "implement"
    if acceptance and workflow not in ("bug-investigation",):
        steps.append(_s("verify", "Run the acceptance commands", "verify", [last], fixes="implement"
                        if workflow in ("feature", "multi-file", "tdd-fix") else None))
        last = "verify"
    if self_check and workflow in ("feature", "multi-file", "tdd-fix"):
        # One attempt only (bounded cost). Its changes are kept only if acceptance and its own checks all pass;
        # otherwise the workspace returns to the verified pre-check state and the failures become warnings.
        steps.append(_s("selfcheck", "Check every written requirement", "agent", [last], self_check=True,
                        max_attempts=1, outputs=["requirements.md", "spec_check.py"], instructions=SELF_CHECK))
        steps.append(_s("recheck", "Re-run acceptance and requirement checks", "verify", ["selfcheck"],
                        fixes="selfcheck", spec_check=True))
        last = "recheck"
    steps.append(_s("deliver", "Package deliverables and patch", "deliver", [last]))
    return steps
