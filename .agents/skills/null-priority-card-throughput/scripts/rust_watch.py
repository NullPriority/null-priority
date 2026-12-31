"""Read a single clean integration interval. No daemon, cursor writes or Git fetches."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _sha(value):
    _require(isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value),
             "expected full lowercase commit SHA")
    return value


def _count(value, minimum=1):
    _require(type(value) is int and minimum <= value <= 2**63 - 1,
             f"expected integer >= {minimum}")
    return value


def _label(value):
    _require(isinstance(value, str) and value.strip(), "missing evidence label")
    return value


def _score(row):
    cases = _count(row["cases"])
    calls = _count(row["calls"])
    cards = _count(row["distinct_cards"], 0)
    _require(cards <= calls, "more cards than observed calls")
    _count(row["samples"])
    _label(row["receipt"])
    if calls < 2:
        return "skip-single-use"
    trial = row.get("trial")
    if trial is None:
        return "profile-only"
    _require(isinstance(trial, dict), "invalid trial")
    _sha(trial["candidate"])
    _label(trial["receipt"])
    deltas = {}
    for phase in ("warm", "cold", "build"):
        pair = trial[phase]
        _require(isinstance(pair, list) and len(pair) == 2, "expected before/after pair")
        deltas[phase] = _count(pair[0], 0) - _count(pair[1], 0)
    _require(_count(trial["warm_cases"]) + _count(trial["cold_cases"]) == cases,
             "trial workload does not match profile case count")
    _count(trial["builds"])
    row["saved_ns"] = sum(deltas.values())
    row["regressions"] = [phase for phase, delta in deltas.items() if delta < 0]
    if row["saved_ns"] <= 0:
        return "skip-no-net-saving"
    return "review"


def inspect_wave(repo, last_inspected, latest, profile=None):
    """Return an advisory report. Reject stale input, non-ancestry or a moving HEAD."""
    root = Path(repo).resolve(strict=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1",
               GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")

    def git(*args):
        result = subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", *args],
            cwd=root, env=env, capture_output=True, check=True)
        return result.stdout.decode("utf-8", "surrogateescape")

    def check():
        _require(not git("status", "--porcelain=v1", "-z", "--untracked-files=all",
                         "--ignore-submodules=none"), "dirty checkout")
        _require(git("rev-parse", "HEAD").strip() == latest, "latest differs from HEAD")

    _sha(last_inspected)
    _sha(latest)
    _require(not git("rev-parse", "--show-prefix").strip(), "select the worktree root")
    check()
    _require(git("cat-file", "-t", last_inspected).strip() == "commit", "invalid cursor")
    git("merge-base", "--is-ancestor", last_inspected, latest)
    tree = git("rev-parse", latest + "^{tree}").strip()
    paths = git("diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                "--name-only", "-z", last_inspected, latest, "--").split("\0")[:-1]
    ranked, unranked = [], []
    remaining = set(paths)
    if profile is not None:
        _require(isinstance(profile, dict) and profile.get("source") == latest
                 and profile.get("tree") == tree, "profile source or tree mismatch")
        _label(profile["workload"])
        _require(isinstance(profile["rows"], list), "expected profile rows")
        for item in profile["rows"]:
            _require(isinstance(item, dict), "invalid profile row")
            path = _label(item["path"])
            _require(path in remaining, "duplicate or unchanged profile path")
            _require(git("cat-file", "-t", latest + ":" + path).strip() == "blob",
                     "expected current file")
            remaining.remove(path)
            row = {k: item[k] for k in ("path", "cases", "calls", "samples",
                                         "distinct_cards", "receipt")}
            row["trial"] = item.get("trial")
            row["reason"] = _score(row)
            (ranked if row["reason"] == "review" else unranked).append(row)
    unranked.extend({"path": p, "reason": "no-profile"} for p in sorted(remaining))
    ranked.sort(key=lambda row: (-row["saved_ns"], row["path"]))
    check()
    return dict(last_inspected=last_inspected, latest=latest, tree=tree,
                workload=profile["workload"] if profile else None,
                changed_paths=paths, ranked=ranked, unranked=unranked,
                decision="review" if ranked else "skip-rust", next_last_inspected=latest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("repo", "last-inspected", "latest"):
        parser.add_argument("--" + flag, required=True)
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()
    try:
        profile = None
        if args.profile:
            profile = json.loads(args.profile.read_text(encoding="utf-8-sig"))
            _require(isinstance(profile, dict), "expected JSON object")
        print(json.dumps(inspect_wave(args.repo, args.last_inspected, args.latest, profile),
                         allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        print(f"inspection refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
