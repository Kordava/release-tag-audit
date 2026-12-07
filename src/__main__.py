"""Compare one release tag against expected commits in local Git repositories."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


OID_LENGTH = {"sha1": 40, "sha256": 64}


def git(directory, *arguments):
    """Run a bounded Git query using only local objects and the selected checkout."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(GIT_ALLOW_PROTOCOL="", GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(
        ("git", "-C", str(directory), *arguments),
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
        timeout=10,
        env=environment,
    )


def git_output(result):
    """Return a successful Git answer or propagate the diagnostic."""
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Git query failed")
    return result.stdout.rstrip("\n")


def load_manifest(path):
    """Validate the requested release and repositories before running the audit."""
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.keys() != {"tag", "repositories"}:
        raise ValueError("manifest requires tag and repositories")
    tag = manifest["tag"]
    if not isinstance(tag, str) or not tag or not tag.isprintable():
        raise ValueError("tag must be a nonempty printable name")
    ref = f"refs/tags/{tag}"
    git_output(git(path.parent, "check-ref-format", ref))

    entries = manifest["repositories"]
    if not isinstance(entries, list) or not entries:
        raise ValueError("repositories must be a nonempty list")
    names = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.keys() != {"name", "path", "commit"}:
            raise ValueError("each repository requires name, path and commit")
        name, directory, commit = (entry[key] for key in ("name", "path", "commit"))
        if not isinstance(name, str) or not name.strip() or not name.isprintable() or name in names:
            raise ValueError("repository names must be distinct and printable")
        if not isinstance(directory, str) or not directory.strip() or "\0" in directory:
            raise ValueError(f"{name}: path must be a nonempty local path")
        if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
            raise ValueError(f"{name}: expected a full lowercase commit ID")
        names.add(name)
    return ref, entries


def audit_repository(directory, ref, expected):
    """Classify the exact tag by its peeled commit ID."""
    directory = directory.resolve(strict=True)
    metadata = git_output(git(
        directory, "rev-parse", "--show-object-format", "--is-bare-repository", "--absolute-git-dir"
    ))
    object_format, bare, git_dir = metadata.split("\n", 2)
    if bare == "true":
        root = Path(git_dir)
    else:
        root = Path(git_output(git(directory, "rev-parse", "--show-toplevel")))
    if root.resolve() != directory:
        raise ValueError("path must identify the repository root")
    if len(expected) != OID_LENGTH.get(object_format):
        raise ValueError(f"expected commit ID does not match {object_format}")

    observed = git(directory, "show-ref", "--verify", "--hash", ref)
    if observed.returncode:
        presence = git(directory, "show-ref", "--verify", "--quiet", ref)
        if presence.returncode == 1 and not presence.stderr:
            return "missing", f"expected {expected}"
    oid = git_output(observed)
    actual = git_output(git(directory, "rev-parse", "--verify", "--end-of-options", oid + "^{commit}"))
    if actual == expected:
        return "match", actual
    return "mismatch", f"expected {expected}, found {actual}"


def main():
    """Print one result per repository and distinguish discrepancies from audit errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="JSON manifest for the release")
    args = parser.parse_args()
    try:
        ref, entries = load_manifest(args.manifest)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"release-tag-audit: {error}", file=sys.stderr)
        return 2

    exit_status = 0
    for entry in entries:
        try:
            status, detail = audit_repository(
                args.manifest.parent / entry["path"], ref, entry["commit"]
            )
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            status, detail = "error", str(error).replace("\n", " ")
        print(f"{entry['name']}  {status}  {detail}")
        if status != "match":
            exit_status = max(exit_status, 2 if status == "error" else 1)
    return exit_status


if __name__ == "__main__":
    sys.exit(main())
