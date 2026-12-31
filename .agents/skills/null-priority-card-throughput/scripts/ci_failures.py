"""Read one exact GitHub Actions run. Keep failure names, never private traces or raw packets."""

import argparse
import json
from pathlib import Path
import re
import subprocess

REPO = "NullPriority/null-priority"
ESCAPES = re.compile(r"\x1b\[[0-9;]*[mK]")
TIME = re.compile(r"^\d{4}-\d\d-\d\dT\S+Z ")
PYTEST = re.compile(r"^(?:FAILED|SUBFAILED\(.+?\)|ERROR) (tests/[\w./]+\.py(?:::[\w.-]+)*)")
BROWSER = re.compile(r"^\s*\d+\) \[([\w-]+)] . (tests/[\w./-]+\.spec\.ts:\d+:\d+)")
HISTORY = re.compile(r"^([\w.]+(?:Error|Exception)):")


def summarize(lines):
    """Do not return capability values, provider messages or assertion payloads."""
    failures, titles, exceptions = set(), set(), set()
    for line in lines:
        text = TIME.sub("", ESCAPES.sub("", line.rstrip()))
        if match := PYTEST.match(text):
            failures.add(match[1])
        elif match := BROWSER.match(text):
            titles.add(f"{match[1]} {match[2]}")
        elif match := HISTORY.match(text):
            exceptions.add(match[1])
    return {"test_selectors": sorted(failures), "browser_locations": sorted(titles),
            "error_types": sorted(exceptions)}


def inspect(run: int, expected: str) -> dict:
    result = json.loads(subprocess.check_output([
        "gh", "run", "view", str(run), "--repo", REPO,
        "--json", "headSha,status,conclusion,jobs,url",
    ]))
    if result["headSha"] != expected:
        raise SystemExit("This run belongs to a different commit.")
    jobs = result.pop("jobs")
    result["passed"] = sum(job.get("conclusion") == "success" for job in jobs)
    result["pending"] = [job["name"] for job in jobs if job["status"] != "completed"]
    failed = result["failed"] = []
    for job in jobs:
        if job["status"] != "completed" or job.get("conclusion") in ("success", "skipped", "neutral"):
            continue
        job_id = int(job["databaseId"])
        row = {"id": job_id, "name": job["name"], "conclusion": job["conclusion"]}
        failed.append(row)
        log = subprocess.run(["gh", "api", f"repos/{REPO}/actions/jobs/{job_id}/logs"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if log.returncode:
            row["log_unavailable"] = True
            continue
        row.update(summarize(log.stdout.decode("utf-8-sig", errors="replace").splitlines()))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=int)
    parser.add_argument("expected_head", help="Full reviewed commit, not a branch name")
    parser.add_argument("--output", type=Path, help="New JSON path outside the checkout")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.expected_head):
        parser.error("Pass the full lowercase commit ID.")
    report = json.dumps(inspect(args.run, args.expected_head), indent=2)
    if args.output:
        if args.output.resolve().is_relative_to(Path(__file__).resolve().parents[4]):
            parser.error("Choose an external evidence path.")
        with args.output.open("x", encoding="utf-8") as out:
            print(report, file=out)
    print(report)
