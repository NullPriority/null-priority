from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.test_shards import load_manifest, primary_matrix


PUBLIC_JOB_CONCURRENCY_LIMIT = 20
NIGHTLY_PYTHON_MAX_PARALLEL = 9
NIGHTLY_RECOVERY_HEADROOM = 2
NIGHTLY_WORKFLOW_PATH = ROOT / ".github" / "workflows" / "nightly.yml"


def _expanded_non_python_parallel_jobs(workflow_path: Path = NIGHTLY_WORKFLOW_PATH) -> dict[str, int]:
    """Derive parallel non-Python job weights directly from nightly.yml.

    Prevents hardcoded drift when new nightly jobs or matrix members are added.
    """
    text = workflow_path.read_text(encoding="utf-8")
    if "\njobs:\n" not in text:
        raise ValueError(f"{workflow_path} has no jobs section")
    source = text.split("\njobs:\n", 1)[1]
    headers = tuple(re.finditer(r"^  ([a-z][a-z0-9_-]*):\n", source, re.MULTILINE))
    counts: dict[str, int] = {}
    for index, header in enumerate(headers):
        name = header.group(1)
        if name in {"plan", "python", "certification"}:
            continue
        body = source[
            header.end() : headers[index + 1].start()
            if index + 1 < len(headers)
            else len(source)
        ]
        if "      matrix:" not in body:
            counts[name] = 1
            continue
        parallel_match = re.search(r"^      max-parallel:\s*([1-9]\d*)\s*$", body, re.MULTILINE)
        include_items = re.findall(r"^          - [a-zA-Z0-9_-]+:", body, re.MULTILINE)
        list_items = re.findall(r"^          - [a-zA-Z0-9_.-]+\s*$", body, re.MULTILINE)
        expanded = len(include_items) or len(list_items)
        if expanded <= 0:
            raise ValueError(f"Unable to expand matrix size for nightly job: {name}")
        counts[name] = min(expanded, int(parallel_match.group(1))) if parallel_match else expanded
    return counts


NIGHTLY_OTHER_JOB_WEIGHTS = _expanded_non_python_parallel_jobs()
NIGHTLY_OTHER_PARALLEL_JOBS = sum(NIGHTLY_OTHER_JOB_WEIGHTS.values())


def nightly_python_matrix() -> dict:
    rows = []
    for row in primary_matrix(load_manifest())["include"]:
        suite = row["shard"]
        rows.extend(
            (
                {
                    "platform": "ubuntu",
                    "runs_on": "ubuntu-latest",
                    "shard": suite,
                },
                {
                    "platform": "windows",
                    "runs_on": "windows-latest",
                    "shard": suite,
                },
            )
        )
    return {"include": rows}


def nightly_concurrency_budget(
    *,
    workflow_path: Path = NIGHTLY_WORKFLOW_PATH,
    python_max_parallel: int = NIGHTLY_PYTHON_MAX_PARALLEL,
) -> dict[str, object]:
    other_weights = _expanded_non_python_parallel_jobs(workflow_path)
    other_jobs = sum(other_weights.values())
    peak = python_max_parallel + other_jobs
    headroom = PUBLIC_JOB_CONCURRENCY_LIMIT - peak
    if headroom < NIGHTLY_RECOVERY_HEADROOM:
        raise ValueError(
            "Nightly CI exceeds its concurrency budget: "
            f"peak={peak} limit={PUBLIC_JOB_CONCURRENCY_LIMIT} "
            f"headroom={headroom} required={NIGHTLY_RECOVERY_HEADROOM} "
            f"other_jobs={other_weights}"
        )
    return {
        "public_job_limit": PUBLIC_JOB_CONCURRENCY_LIMIT,
        "python_max_parallel": python_max_parallel,
        "other_parallel_jobs": other_jobs,
        "other_job_weights": other_weights,
        "peak_jobs": peak,
        "headroom": headroom,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build fail-closed nightly CI plan")
    parser.add_argument("--github-output")
    args = parser.parse_args()
    matrix = nightly_python_matrix()
    budget = nightly_concurrency_budget()
    output = args.github_output or os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(
                "python_matrix="
                + json.dumps(matrix, separators=(",", ":"))
                + "\n"
            )
            stream.write(
                f"python_max_parallel={budget['python_max_parallel']}\n"
            )
    print(json.dumps({"matrix": matrix, "budget": budget}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
