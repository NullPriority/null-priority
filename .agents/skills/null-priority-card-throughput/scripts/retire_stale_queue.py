"""Preserve an obsolete, ignored scheduler export before rebuilding its inputs.

Run only after the rules verification identified stale generated data. This
does not change the tracked history, validate any result, or replace the
scheduler's write and check commands. Use a worktree with one report writer.
"""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


OUTPUTS = ("coverage/rules-dependency-queue.json", "docs/RULES_DEPENDENCY_QUEUE.md")


def require(test, message):
    if not test:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", nargs=2, metavar=("QUEUE_SHA256", "DOC_SHA256"),
                        help="Move both reports to a fresh ignored local folder, pinned in this order")
    args = parser.parse_args()
    root = Path.cwd().resolve()
    require(root == Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip()).resolve(),
            "Run in the selected worktree root.")
    contract = json.loads((root / "platform/generated-artifacts.json").read_bytes())
    owner, = [g for g in contract["generators"] if g["id"] == "rules-scheduler"]
    require(tuple(owner["outputs"]) == OUTPUTS and owner["storage"] == "artifact", "Scheduler contract changed.")
    files = [root / path for path in OUTPUTS]
    for path in files:
        require(path.is_file() and path.resolve() == path and not path.is_symlink(), "Expected local report files.")
        subprocess.run(["git", "check-ignore", "-q", "--", path.relative_to(root)], check=True)
    require(not subprocess.check_output(["git", "ls-files", "--", *OUTPUTS]), "A queue report is tracked.")
    hashes = [hashlib.sha256(path.read_bytes()).hexdigest() for path in files]
    print(json.dumps(dict(zip(OUTPUTS, hashes)), indent=2))
    if args.archive is None:
        return
    require(hashes == [value.lower() for value in args.archive], "The reviewed reports changed.")
    folder = root / "local" / "stale-queues" / hashes[0]
    require(folder.resolve() == folder and not folder.exists(), "Archive path already exists or is redirected.")
    subprocess.run(["git", "check-ignore", "-q", "--", (folder / files[0].name).relative_to(root)], check=True)
    folder.mkdir(parents=True, exist_ok=False)
    for path, digest in zip(files, hashes):
        destination = folder / path.name
        require(path.resolve() == path and destination.resolve().parent == folder and not destination.exists()
                and hashlib.sha256(path.read_bytes()).hexdigest() == digest, "Report or destination changed.")
        path.rename(destination)
        require(hashlib.sha256(destination.read_bytes()).hexdigest() == digest, "Archive mismatch.")
    print(folder)


if __name__ == "__main__":
    main()
