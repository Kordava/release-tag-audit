# Release Tag Audit

A release engineer can check that a shared release tag identifies the expected
commit in each local Git repository. The demo uses synthetic repositories. For
`v1.4.0`, the audit finds a matching tag in `catalog`, a tag on a different
commit in `checkout`, and a missing tag in `receipts`. For `v2.0.0`, all
three tags match. [Run and verify the demo](#run-and-verify-the-demo).

## Run and verify the demo

Use CPython 3.12.x, Git 2.43 or newer, and a POSIX shell with `mktemp`. The
demo and tests were verified on Linux with CPython 3.12.3 and Git 2.43.0.
From the repository root, install the command as a Python zipapp and run the
demo outside the source tree.

```sh
project_dir=$PWD
demo_dir=$(mktemp -d)
mkdir "$demo_dir/bin"
python3.12 -B -m zipapp src \
  -p '/usr/bin/env python3.12' -o "$demo_dir/bin/release-tag-audit"

(
  set -e
  cd "$demo_dir"
  python3.12 -B "$project_dir/examples/demo.py" ./bin/release-tag-audit
)
```

The first audit prints `match`, `mismatch`, and `missing`, then exits with
`1`. The second prints three matches and exits with `0`. The demo checks the
expected and observed commit IDs and compares every Git ref before and after
both audits. It leaves the generated repositories and manifests in
`$demo_dir/tag-demo`. Run the full suite from the repository root.

```sh
python3.12 -B -m unittest discover -s tests -v
```

## Input and exit status

Run `release-tag-audit MANIFEST.json` with a `tag` field and a
`repositories` list. Give each entry a unique `name`, a `path` to a
local worktree root or bare Git directory, and the expected lowercase full
`commit` ID. Relative paths start at the manifest directory. The expected
ID width follows the repository's SHA-1 or SHA-256 object format.

- `0` means all tags match.
- `1` means at least one tag is missing or points to a different commit.
- `2` means the manifest is invalid or at least one repository could not be
  audited, for example when the tag targets a tree. The audit reports results
  for the other repositories.

## Why the audit reads the exact tag and peels it

A branch can share a tag's name. An annotated tag also has its own object ID,
which differs from the commit ID expected by the release engineer.
The [auditor](src/__main__.py) captures the object ID under the exact
`refs/tags/` name and resolves that object to a commit. These are local,
read-only Git queries. Each result describes the tag observed in one
repository during the run. The [CLI tests](tests/test_cli.py) cover annotated
tags, a same-named branch, and a tag whose target is a tree.
