"""Build two synthetic releases to demonstrate tag mismatches and a clean audit."""

import json
import os
from pathlib import Path
import subprocess
import sys


def git(directory, *arguments, data=None):
    """Run Git to construct or independently inspect the demo fixtures."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="")
    return subprocess.run(
        ("git", "-C", directory, "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid",
         *arguments),
        input=data, capture_output=True, text=True, check=True, timeout=10, env=environment,
    ).stdout.strip()


def make_repository(directory, bare=True):
    """Create a repository containing two distinct synthetic commits."""
    directory.mkdir()
    flags = ["--bare"] if bare else []
    git(directory, "init", "--quiet", "--template=", "--initial-branch=main", *flags)
    tree = git(directory, "mktree", data="")
    first = git(directory, "commit-tree", tree, "-m", f"{directory.name} 1.4")
    second = git(directory, "commit-tree", tree, "-p", first, "-m", f"{directory.name} 2.0")
    git(directory, "update-ref", "refs/heads/main", second)
    return first, second


def setup(directory):
    """Seed one release with match, mismatch, and missing results and another with all matches."""
    directory.mkdir()
    old_entries, new_entries = [], []
    for name in ("catalog", "checkout", "receipts"):
        path = directory / name
        first, second = make_repository(path, bare=name != "checkout")
        if name == "catalog":
            git(path, "tag", "-a", "v1.4.0", first, "-m", "Catalog 1.4")
        elif name == "checkout":
            git(path, "tag", "v1.4.0", second)
        else:
            git(path, "update-ref", "refs/heads/v1.4.0", first)
        git(path, "tag", "v2.0.0", second)
        old_entries.append({"name": name, "path": name, "commit": first})
        new_entries.append({"name": name, "path": name, "commit": second})

    for filename, tag, entries in (
        ("release-1.json", "v1.4.0", old_entries), ("release-2.json", "v2.0.0", new_entries)
    ):
        (directory / filename).write_text(
            json.dumps({"tag": tag, "repositories": entries}, indent=2) + "\n"
        )
    return old_entries, new_entries


def snapshot(directory, entries):
    """Capture all visible refs for comparison before and after the audit."""
    return {entry["name"]: git(directory / entry["path"], "show-ref") for entry in entries}


def run(installed, manifest):
    """Audit the release using the installed command."""
    return subprocess.run((installed, manifest), capture_output=True, text=True, timeout=30)


def main():
    """Check exact output, both exit codes, and preservation of every ref."""
    installed = Path(sys.argv[1]).resolve()
    directory = Path("tag-demo")
    old, new = setup(directory)
    before = snapshot(directory, old)
    issues = run(installed, directory / "release-1.json")
    assert (issues.returncode, issues.stderr, issues.stdout.splitlines()) == (1, "", [
        f"catalog  match  {old[0]['commit']}",
        f"checkout  mismatch  expected {old[1]['commit']}, found {new[1]['commit']}",
        f"receipts  missing  expected {old[2]['commit']}",
    ]), issues
    clean = run(installed, directory / "release-2.json")
    assert (clean.returncode, clean.stderr, clean.stdout.splitlines()) == (
        0, "", [f"{entry['name']}  match  {entry['commit']}" for entry in new]
    ), clean
    assert snapshot(directory, old) == before

    for result in (issues, clean):
        print(result.stdout, end="")
        print(f"Exit status: {result.returncode}\n")


if __name__ == "__main__":
    main()
