from __future__ import annotations

from dataclasses import dataclass
from html import escape
from http.client import HTTPException, HTTPSConnection
import json
import os
from pathlib import Path
import re
from typing import Iterable, Mapping


KNOWN_DEPENDENCIES = frozenset(
    {
        "browser",
        "generated",
        "package",
        "plan",
        "python",
        "windows_certification",
    }
)
_JOB_NAMES = {
    "browser": "PR / Browser / ",
    "generated": "PR / Generated and architecture",
    "package": "PR / Package",
    "plan": "PR / Plan",
    "python": "PR / Python / ",
    "windows_certification": "PR / Windows / ",
}
_WINDOWS_ROLLUP = "PR / Windows Certification"
_WINDOWS_VERIFICATION_STEP = "Certify Windows mode, partition, results, and package"
_UNSUCCESSFUL = frozenset({"failure", "cancelled", "timed_out", "action_required", "startup_failure", "stale", "neutral"})
_PAGE_SIZE = 100
_MAX_JOBS = 300
_MAX_RESPONSE_BYTES = 1024 * 1024


@dataclass(frozen=True)
class RunAttempt:
    repository: str
    run_id: int
    attempt: int
    head_sha: str

    @property
    def run_url(self) -> str:
        return f"https://github.com/{self.repository}/actions/runs/{self.run_id}/attempts/{self.attempt}"

    @property
    def jobs_path(self) -> str:
        return f"/repos/{self.repository}/actions/runs/{self.run_id}/attempts/{self.attempt}/jobs"


def required_dependencies(raw: str) -> tuple[str, ...]:
    value = json.loads(raw)
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(item, str) for item in value)
        or len(value) != len(set(value))
        or not set(value).issubset(KNOWN_DEPENDENCIES)
        or "plan" not in value
    ):
        raise ValueError("required jobs must be a nonempty known list containing plan")
    return tuple(sorted(value))


def failed_dependencies(
    value: dict, required: Iterable[str] | None = None
) -> tuple[str, ...]:
    selected = tuple(value) if required is None else tuple(required)
    return tuple(
        sorted(
            name
            for name in selected
            for details in (value.get(name),)
            if not isinstance(details, dict) or details.get("result") != "success"
        )
    )


def validate_dependency_results(
    needs: Mapping,
    expected: Iterable[str],
    *,
    error_type: type[Exception] = ValueError,
    graph_error: str,
    failed_prefix: str,
    include_graph_diff: bool = False,
) -> None:
    expected_set = frozenset(expected)
    observed = set(needs)
    if observed != expected_set:
        if include_graph_diff:
            message = f"{graph_error}: " + json.dumps(
                {
                    "missing": sorted(expected_set - observed),
                    "unknown": sorted(observed - expected_set),
                },
                sort_keys=True,
            )
        else:
            message = graph_error
        raise error_type(message)
    failed = sorted(
        name
        for name in expected_set
        if not isinstance(needs.get(name), Mapping)
        or needs[name].get("result") != "success"
    )
    if failed:
        raise error_type(f"{failed_prefix}: {failed}")


def validate_expected_dependency_results(
    needs: Mapping,
    expected: Mapping[str, str],
    *,
    error_type: type[Exception] = ValueError,
) -> None:
    failures = {}
    for name, result in expected.items():
        details = needs.get(name)
        actual = details.get("result") if isinstance(details, Mapping) else None
        if actual != result:
            failures[name] = {"expected": result, "actual": actual}
    unexpected = sorted(set(needs) - set(expected))
    if failures or unexpected:
        raise error_type(
            json.dumps(
                {"dependency_failures": failures, "unexpected": unexpected},
                sort_keys=True,
            )
        )


def _run_attempt() -> RunAttempt | None:
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    sha = os.environ.get("CI_CERTIFICATION_HEAD_SHA", "")
    if not (
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repository)
        and re.fullmatch(r"[1-9][0-9]{0,19}", run_id)
        and re.fullmatch(r"[1-9][0-9]{0,8}", attempt)
        and re.fullmatch(r"[0-9a-f]{40}", sha)
    ):
        return None
    return RunAttempt(repository, int(run_id), int(attempt), sha)


def _attempt_jobs(run: RunAttempt, token: str) -> list[dict]:
    jobs: list[dict] = []
    total = None
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "NullPriority-Certification",
    }
    connection = HTTPSConnection("api.github.com", timeout=4)
    try:
        for page in range(1, _MAX_JOBS // _PAGE_SIZE + 1):
            connection.request("GET", f"{run.jobs_path}?per_page={_PAGE_SIZE}&page={page}", headers=headers)
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError("workflow job details are unavailable")
            body = response.read(_MAX_RESPONSE_BYTES + 1)
            if len(body) > _MAX_RESPONSE_BYTES:
                raise ValueError("workflow job detail response is oversized")
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ValueError("workflow job details are malformed")
            reported_total, latest = payload.get("total_count"), payload.get("jobs")
            if (
                type(reported_total) is not int
                or not 0 <= reported_total <= _MAX_JOBS
                or total not in (None, reported_total)
                or not isinstance(latest, list)
                or len(latest) > _PAGE_SIZE
                or any(not isinstance(job, dict) for job in latest)
            ):
                raise ValueError("workflow job details are malformed")
            total = reported_total
            jobs.extend(latest)
            if len(jobs) == total:
                return jobs
            if not latest or len(jobs) > total:
                break
    finally:
        connection.close()
    raise ValueError("workflow job details are incomplete")


def _table_text(value: str) -> str:
    return (
        escape(" ".join(value.split())[:180], quote=False)
        .replace("|", "&#124;")
        .replace("[", "&#91;")
        .replace("]", "&#93;")
        .replace(chr(96), "&#96;")
        .replace(chr(92), "&#92;")
    )


def _first_failed_step(job: dict) -> str:
    steps = job.get("steps")
    if not isinstance(steps, list):
        return "No failed step reported"
    for step in steps:
        if not isinstance(step, dict) or not isinstance(step.get("name"), str):
            continue
        conclusion = step.get("conclusion")
        if isinstance(conclusion, str) and conclusion in _UNSUCCESSFUL:
            return _table_text(step["name"])
        if job.get("conclusion") == "cancelled" and step.get("status") == "in_progress":
            return _table_text(step["name"]) + " (interrupted)"
    return "No failed step reported"


def _failed_jobs(run: RunAttempt, failed: tuple[str, ...], jobs: Iterable[dict]) -> list[tuple[str, dict]]:
    selected = []
    seen: set[int] = set()
    for job in jobs:
        name, job_id = job.get("name"), job.get("id")
        conclusion = job.get("conclusion")
        if (
            not isinstance(name, str)
            or type(job_id) is not int
            or job_id <= 0
            or job_id in seen
            or job.get("run_id") != run.run_id
            or job.get("run_attempt", run.attempt) != run.attempt
            or job.get("head_sha") != run.head_sha
            or job.get("status") != "completed"
            or not isinstance(conclusion, str)
            or conclusion not in _UNSUCCESSFUL
        ):
            continue
        for gate in failed:
            prefix = _JOB_NAMES[gate]
            belongs = (
                name.startswith(prefix)
                if prefix.endswith(" / ")
                else (name == prefix or (gate == "generated" and name.startswith(prefix + " / ")))
            )
            if belongs or (gate == "windows_certification" and name == _WINDOWS_ROLLUP):
                selected.append((gate, job))
                seen.add(job_id)
                break
    return sorted(selected, key=lambda row: (row[0], row[1]["name"], row[1]["id"]))


def _summary(
    value: dict,
    failed: tuple[str, ...],
    run: RunAttempt | None,
    jobs: list[dict] | None,
    configuration_issue: str | None,
) -> tuple[str, int]:
    lines = ["## PR certification blocked", ""]
    if configuration_issue:
        lines.extend((configuration_issue, ""))
    if failed:
        lines.extend(("### Required checks with unsuccessful results", ""))
        for gate in failed:
            details = value.get(gate)
            result = details.get("result") if isinstance(details, dict) else None
            label = _table_text(result) if isinstance(result, str) and result.strip() else "missing"
            lines.append(f"- {gate} · {label}")
        lines.append("")
    if run:
        lines.extend((f"[Open workflow run attempt {run.attempt}]({run.run_url})", ""))
    if not run or jobs is None:
        lines.extend(("Individual job details were unavailable.", ""))
        return "\n".join(lines), 0

    rows = _failed_jobs(run, failed, jobs)
    has_windows_leaf = any(gate == "windows_certification" and job["name"] != _WINDOWS_ROLLUP for gate, job in rows)
    concrete = [
        (gate, job)
        for gate, job in rows
        if not (
            has_windows_leaf
            and job["name"] == _WINDOWS_ROLLUP
            and job["conclusion"] == "failure"
            and _first_failed_step(job) == _WINDOWS_VERIFICATION_STEP
        )
    ]
    if concrete:
        lines.extend(("### Upstream jobs to inspect", "", "| Job | First failed step | Result |", "| --- | --- | --- |"))
        for _, job in concrete:
            label = _table_text(job["name"])
            link = f"https://github.com/{run.repository}/actions/runs/{run.run_id}/job/{job['id']}"
            lines.append(f"| [{label}]({link}) | {_first_failed_step(job)} | {job['conclusion']} |")
        lines.append("")
    if len(concrete) < len(rows):
        lines.extend(("Windows Certification also reported an unsuccessful roll-up for the Windows jobs above.", ""))
    missing = sorted(set(failed) - {gate for gate, _ in rows})
    if missing:
        lines.extend(("Individual job details were unavailable for " + ", ".join(missing) + ".", ""))
    return "\n".join(lines), len(concrete)


def _report_blockage(
    value: dict, failed: tuple[str, ...], configuration_issue: str | None = None,
) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    run = _run_attempt()
    token = os.environ.get("CI_CERTIFICATION_REPORT_TOKEN")
    jobs = None
    if failed and run and token:
        try:
            jobs = _attempt_jobs(run, token)
        except (OSError, ValueError, HTTPException):
            pass
    summary, count = _summary(value, failed, run, jobs, configuration_issue)
    try:
        with Path(path).open("a", encoding="utf-8") as stream:
            stream.write(summary + "\n")
    except OSError:
        print("::warning title=PR certification summary::The report is included in this step log.")
        print(summary)
    detail = (
        f"The report lists {count} unsuccessful upstream jobs."
        if count else "The report lists the required check results."
    )
    print(f"::error title=PR certification blocked::{detail}")


def _configuration_failure(value: dict, issue: str) -> int:
    print(issue)
    plan = failed_dependencies(value, ("plan",)) if value else ()
    _report_blockage(value, plan, issue)
    return 1


def main() -> int:
    raw = os.environ.get("CI_NEEDS_JSON")
    if not raw:
        return _configuration_failure({}, "CI_NEEDS_JSON is required.")
    try:
        value = json.loads(raw)
    except ValueError:
        return _configuration_failure({}, "CI_NEEDS_JSON must contain valid JSON.")
    if not isinstance(value, dict):
        return _configuration_failure({}, "CI_NEEDS_JSON must contain an object.")

    required_raw = os.environ.get("CI_REQUIRED_JOBS_JSON")
    if not required_raw:
        return _configuration_failure(value, "The plan did not supply CI_REQUIRED_JOBS_JSON.")
    try:
        required = required_dependencies(required_raw)
    except ValueError:
        return _configuration_failure(value, "The plan supplied an invalid required check list.")

    failed = failed_dependencies(value, required)
    print(json.dumps({"failed_dependencies": failed}, sort_keys=True))
    if failed:
        _report_blockage(value, failed)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
