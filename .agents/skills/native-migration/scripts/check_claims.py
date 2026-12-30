"""Verify every candidate path has an exact claim in the worktree controller."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys


def git(repo: Path, *arguments: str) -> bytes:
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(repo), *arguments])


def check(repo: Path, owner_prefix: str) -> dict:
    git_common = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())
    controller = git_common / "shared-development" / "coordinate.py"
    claims = json.loads(subprocess.check_output([sys.executable, "-B", str(controller), "status"], cwd=repo))
    tracked = git(repo, "diff", "--name-only", "--no-renames", "-z", "HEAD", "--")
    untracked = git(repo, "ls-files", "--others", "--exclude-standard", "-z")
    paths = sorted({path.decode("utf-8") for path in (tracked + untracked).split(b"\0") if path})
    assignments = {path: claims.get(path) for path in paths}
    gaps = {path: owner for path, owner in assignments.items() if owner is None or not owner.startswith(owner_prefix)}
    return {
        "ok": not gaps,
        "head": git(repo, "rev-parse", "HEAD").decode().strip(),
        "changed_paths": len(paths),
        "counts_by_owner": dict(Counter(owner for owner in assignments.values() if owner)),
        "assignments": assignments,
        "ownership_gaps": gaps,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--owner-prefix", default="native-")
    args = parser.parse_args()
    result = check(args.repo.resolve(strict=True), args.owner_prefix)
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(0 if result["ok"] else 1)
