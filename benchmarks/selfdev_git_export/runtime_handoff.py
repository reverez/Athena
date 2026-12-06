"""Review-only source staging/copy compatibility with the existing task store.

Trusted, quiescent directories and independently retained source/draft identities
are prerequisites. No task creation, publication, approval or runtime execution.
"""
from pathlib import Path
import re

from hermeslab import tasks
from export import approved_paths, require, COMMIT
from materialize import inventory, check_object

SHA = re.compile(r"[0-9a-f]{64}")


def expected_tree(manifest):
    require(isinstance(manifest, dict), "invalid expected manifest")
    names = approved_paths(list(manifest))
    require(all(isinstance(v, str) and SHA.fullmatch(v) for v in manifest.values()),
            "invalid expected source digest")
    # Use the native runtime copy exclusions; reject case aliases conservatively
    # even if the current Python walk compares directory names case-sensitively.
    skipped = {name.casefold() for name in tasks.SKIP_DIRS}
    directories = set()
    for name in names:
        parts = name.split("/")
        require(not any(p.casefold() in skipped or p.casefold().startswith(".hermeslab")
                        for p in parts[:-1]),
                "source path would be excluded by native task copy policy")
        for i in range(1, len(parts)):
            directories.add("/".join(parts[:i]))
    return sorted(directories)


def checked_root(value):
    root = Path(value)
    require(root.is_absolute() and ".." not in root.parts, "absolute trusted root required")
    for part in (root, *root.parents):
        check_object(part, True)
    return root


def verify_tree(root, manifest, directories):
    observed, dirs = inventory(root)
    require(observed == manifest and dirs == directories,
            "source/copy/baseline inventory mismatch")
    return observed


def review_staging(staged, *, expected_root, expected_commit,
                   expected_manifest, expected_receipt_sha256):
    """Before any task copy, check current stage against externally retained pins."""
    directories = expected_tree(expected_manifest)
    root = checked_root(expected_root)
    require(isinstance(expected_commit, str) and COMMIT.fullmatch(expected_commit)
            and isinstance(expected_receipt_sha256, str) and SHA.fullmatch(expected_receipt_sha256),
            "invalid external source pins")
    require(isinstance(staged, dict)
            and staged.get("status") == "staged_review_required"
            and staged.get("submission_authorized") is False
            and staged.get("source_root") == str(root)
            and staged.get("base_sha") == expected_commit
            and staged.get("source_receipt_sha256") == expected_receipt_sha256
            and staged.get("source_sha256") == expected_manifest
            and type(staged.get("file_count")) is int
            and staged["file_count"] == len(expected_manifest),
            "staging record differs from external pins")
    verify_tree(root, expected_manifest, directories)
    return {"status": "copy_review_required", "submission_authorized": False,
            "source_root": str(root), "base_sha": expected_commit,
            "source_receipt_sha256": expected_receipt_sha256,
            "source_sha256": dict(expected_manifest)}


def review_prepared_copy(staged, *, expected_root, expected_commit, expected_manifest,
                         expected_receipt_sha256, workspace_root, baseline_root):
    """After a trusted copy/snapshot, check full contents before any publication.

    Does not call the runtime copier or create a task. Actual private staging,
    locking, draft and evaluator checks, publication and admission remain external.
    """
    report = review_staging(staged, expected_root=expected_root, expected_commit=expected_commit,
                            expected_manifest=expected_manifest,
                            expected_receipt_sha256=expected_receipt_sha256)
    roots = [checked_root(p) for p in (expected_root, workspace_root, baseline_root)]
    # Windows path equality is case-insensitive. Resolve existing objects after
    # checking ancestors; callers must still provide trusted disjoint locations.
    roots = [p.resolve(strict=True) for p in roots]
    for i, left in enumerate(roots):
        for right in roots[i+1:]:
            require(left != right and left not in right.parents and right not in left.parents,
                    "source, workspace and baseline roots overlap")
    directories = expected_tree(expected_manifest)
    for root in roots:
        verify_tree(root, expected_manifest, directories)
    return {**report, "status": "prepared_copy_review_required",
            "publication_authorized": False,
            "workspace_root": str(roots[1]), "baseline_root": str(roots[2]),
            "unresolved": ["trusted quiescent staging and custody",
                           "full reviewed draft and independent verifier binding",
                           "private atomic task publication and owner authorization"]}
