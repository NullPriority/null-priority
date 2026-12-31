"""Inspect a SHA-pinned worker diff or apply it to exclusively claimed, prechecked files."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def git(*args: str, data: bytes | None = None) -> bytes:
    return subprocess.check_output(["git", *args], input=data)


def check(test: bool, detail: str) -> None:
    if not test:
        raise SystemExit(detail)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patch", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("--head", required=True, help="Reviewed full local commit ID")
    parser.add_argument("--owner", help="Claim owner at the consolidation worktree")
    parser.add_argument("--manifest", type=Path, help="For dependent patches, a reviewed file manifest with old_oid and sha256")
    parser.add_argument("--manifest-sha256", help="Exact digest of the dependent patch manifest")
    parser.add_argument("--apply", action="store_true", help="Write unstaged files after checking all existing claims")
    args = parser.parse_args()
    root = Path.cwd()
    check(Path(git("rev-parse", "--show-toplevel").decode().strip()) == root, "Use the checkout root.")
    check(re.fullmatch(r"[0-9a-f]{40}", args.head) and git("rev-parse", "HEAD").decode().strip() == args.head,
          "Wrong reviewed base.")
    patch = args.patch.read_bytes()
    digest = hashlib.sha256(patch).hexdigest()
    check(digest == args.sha256.lower(), "Patch digest changed.")
    items = git("apply", "--numstat", "-z", "-", data=patch).decode("utf8").rstrip("\0").split("\0")
    paths = []
    for item in items:
        row = item.split("\t", 2)
        check(len(row) == 3 and all(n.isdecimal() for n in row[:2]), "Only ordinary text changes supported.")
        path = row[-1]
        check(bool(re.fullmatch(r"[a-zA-Z0-9_./-]+", path)) and ".." not in path.split("/") and
              not path.startswith("/") and ".git" not in path.lower().split("/") and
              (root / path).resolve().is_relative_to(root.resolve()), "Unexpected patch path.")
        paths.append(path)
    check(len({p.casefold() for p in paths}) == len(paths), "Duplicate or ambiguous files.")
    expected = {}
    if args.manifest or args.manifest_sha256:
        check(args.manifest and args.manifest_sha256, "Pass both manifest arguments.")
        body = args.manifest.read_bytes()
        check(hashlib.sha256(body).hexdigest() == args.manifest_sha256, "Manifest digest changed.")
        manifest = json.loads(body)
        expected = manifest["files"]
        check(manifest["patch_sha256"] == digest and sorted(expected) == sorted(paths), "Manifest scope mismatch.")
        check(not git("diff", "--cached", "--name-only", "--", *paths), "An affected file is staged.")
        for path in paths:
            target = root / path
            check(target.is_file() and not target.is_symlink(), "Only existing regular files can be amended.")
            check(git("hash-object", "--", path).decode().strip() == expected[path]["old_oid"],
                  f"Preimage changed for {path}.")
            check(re.fullmatch("[0-9a-f]{64}", expected[path]["sha256"]), "Missing expected output digest.")
    else:
        check(not git("status", "--porcelain", "-uall", "--", *paths), "An affected file has local edits.")
    git("apply", "--check", "--whitespace=error-all", "-", data=patch)
    if args.apply:
        check(args.owner and (root / ".git").is_file(), "Use a linked worktree with an explicit coordinator claim owner.")
        shared = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip())
        tool = shared / "shared-development" / "coordinate.py"
        claims = json.loads(subprocess.check_output([sys.executable, str(tool), "status"]))
        check(all(claims.get(path) == args.owner for path in paths), "Acquire all listed claims before applying.")
        subprocess.run([sys.executable, str(tool), "git-transaction", "consolidation-coordinator",
                        str(root), "--", "git", "apply", "--whitespace=error-all", "-"], input=patch, check=True)
        git("diff", "--check", "--", *paths)
        for path, stamp in expected.items():
            check(hashlib.sha256((root / path).read_bytes()).hexdigest() == stamp["sha256"],
                  f"Postimage mismatch for {path}. Inspect the worktree before continuing.")
    print(json.dumps({"patch": digest, "base": args.head, "applied": args.apply, "paths": paths}))


if __name__ == "__main__":
    main()
