from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.nightly_ci import nightly_python_matrix


MAIN_BROAD_PLATFORMS = ("ubuntu",)
MAIN_BROAD_PYTHON_MAX_PARALLEL = 12
MAIN_BROAD_WORKFLOW_PATH = ROOT / ".github" / "workflows" / "main-broad.yml"
PUBLIC_JOB_CONCURRENCY_LIMIT = 20
PUBLIC_JOB_RECOVERY_HEADROOM = 2


def _expanded_fixed_parallel_jobs(workflow_path: Path = MAIN_BROAD_WORKFLOW_PATH) -> dict[str, int]:
    """Derive non-Python parallel job weights directly from main-broad.yml."""
    text = workflow_path.read_text(encoding="utf-8")
    if "\njobs:\n" not in text:
        raise ValueError(f"{workflow_path} has no jobs section")
    source = text.split("\njobs:\n", 1)[1]
    headers = tuple(re.finditer(r"^  ([a-z][a-z0-9_-]*):\n", source, re.MULTILINE))
    counts: dict[str, int] = {}
    for index, header in enumerate(headers):
        name = header.group(1)
        if name in {"plan", "python", "certification", "halt_auto_merge"}:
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
        if not include_items:
            raise ValueError(f"Unable to expand matrix size for main-broad job: {name}")
        counts[name] = min(len(include_items), int(parallel_match.group(1))) if parallel_match else len(include_items)
    return counts


MAIN_BROAD_FIXED_PARALLEL_JOBS = sum(_expanded_fixed_parallel_jobs().values())


def main_broad_concurrency_budget(
    *,
    workflow_path: Path = MAIN_BROAD_WORKFLOW_PATH,
    python_max_parallel: int = MAIN_BROAD_PYTHON_MAX_PARALLEL,
) -> dict[str, object]:
    fixed_weights = _expanded_fixed_parallel_jobs(workflow_path)
    fixed_jobs = sum(fixed_weights.values())
    peak = python_max_parallel + fixed_jobs
    headroom = PUBLIC_JOB_CONCURRENCY_LIMIT - peak
    if headroom < PUBLIC_JOB_RECOVERY_HEADROOM:
        raise ValueError(
            "Main broad regression exceeds the public runner budget: "
            f"peak={peak} limit={PUBLIC_JOB_CONCURRENCY_LIMIT} "
            f"headroom={headroom} required={PUBLIC_JOB_RECOVERY_HEADROOM} "
            f"fixed={fixed_weights}"
        )
    return {
        "python_max_parallel": python_max_parallel,
        "fixed_parallel_jobs": fixed_jobs,
        "fixed_job_weights": fixed_weights,
        "peak_jobs": peak,
        "headroom": headroom,
    }


def main_broad_python_matrix() -> dict:
    return {
        "include": [
            row
            for row in nightly_python_matrix()["include"]
            if row["platform"] in MAIN_BROAD_PLATFORMS
        ]
    }


def main() -> int:
    plan = {
        "python_matrix": main_broad_python_matrix(),
        **main_broad_concurrency_budget(),
    }
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(
                "python_matrix="
                + json.dumps(plan["python_matrix"], separators=(",", ":"))
                + "\n"
            )
            stream.write(
                f"python_max_parallel={plan['python_max_parallel']}\n"
            )
    print(json.dumps(plan, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
