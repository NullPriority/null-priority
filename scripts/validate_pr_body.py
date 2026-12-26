from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if __package__:
    from scripts.tooling_io import read_json, run_git
else:
    _tooling_dir = str(Path(__file__).resolve().parent)
    if _tooling_dir not in sys.path:
        sys.path.insert(0, _tooling_dir)
    from tooling_io import read_json, run_git  # type: ignore[no-redef]

TEMPLATE = ROOT / ".github" / "pull_request_template.md"

# Accept headings from existing pull requests during the template transition.
_LEGACY_HEADINGS = {
    "Verification": "Evidence",
    "Documentation": "Documentation and decisions",
}

DURABLE_STATUS_SOURCES = (
    "platform/readiness-source.json",
    "platform/architecture-audit-source.json",
)

_HTML_COMMENT = re.compile(r"<!--[\s\S]*?-->")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
_TABLE_SEPARATOR = re.compile(r"^:?-{3,}:?$")
_PLACEHOLDER = re.compile(r"(?:n/?a|not applicable|none|tbd|todo|[-—]+)[.!]?", re.IGNORECASE)
_ACTIONS_RUN_URL = re.compile(
    r"https://github\.com/[^\s)]+/actions/runs/\d+", re.IGNORECASE
)
_EXACT_LOCAL_COMMAND = re.compile(
    r"`[^`\n]*(?:"
    r"(?:\.venv[\\/].*?python(?:\.exe)?)|"
    r"(?:python\s+(?:-m\s+)?(?:unittest|pytest))|"
    r"(?:scripts[\\/](?:test_shards|quick_gate|finalize_generated)\.py)|"
    r"(?:npm|npx|pwsh)\s+"
    r")[^`\n]*`",
    re.IGNORECASE,
)
_NUMERIC_TEST_RESULT = re.compile(
    r"\b\d[\d,]*\s+(?:tests?|test cases?|checks?)\s+passed\b", re.IGNORECASE
)
_BROAD_SUCCESS_CLAIM = re.compile(
    r"(?:"
    r"\b(?:all|full|complete|entire|broad|required|exact-head)\b"
    r"[^\n]{0,80}\b(?:tests?|suite|validation|checks?|ci|actions)\b"
    r"[^\n]{0,40}\b(?:passed|green|successful|succeeded)\b"
    r"|"
    r"\b(?:tests?|suite|validation|checks?|ci|actions)\b"
    r"[^\n]{0,80}\b(?:all|fully|completely)\b"
    r"[^\n]{0,30}\b(?:passed|green|successful|succeeded)\b"
    r")",
    re.IGNORECASE,
)
_CI_WORD = re.compile(r"\b(?:ci|actions|exact-head|required checks?)\b", re.IGNORECASE)
_VOLATILE_KEY = re.compile(
    r"(?:^|_)(?:"
    r"baseline_main_commit|certified_head_sha|exact_head_sha|feature_head_sha|"
    r"head_sha|merge_sha|pull_request|run_id|runtime_branch|workflow_run"
    r")(?:$|_)",
    re.IGNORECASE,
)
_VOLATILE_TEXT = (
    re.compile(r"\bPR\s*#?\d+\b", re.IGNORECASE),
    re.compile(r"https://github\.com/[^\s\"]+/actions/runs/\d+", re.IGNORECASE),
    re.compile(
        r"\b(?:actions|ci|exact-head|main-smoke|workflow)?\s*run\s*#?\d{5,}\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:merge\s+commit|exact\s+head|head\s+sha|commit\s+sha)\s+"
        r"[0-9a-f]{7,40}\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:assurance|automation|brand|browser|chore|ci|docs|feat|fix|rules|test)"
        r"/[a-z0-9._/-]+$",
        re.IGNORECASE,
    ),
)
_DURABLE_REPOSITORY_PATH = re.compile(
    r"^(?:\.github|docs|platform|quorune|schemas|scripts|server|tests|web)/"
    r"[A-Za-z0-9._/-]+\.[A-Za-z0-9]+$"
)


@dataclass(frozen=True, slots=True)
class PolicyFailure:
    code: str
    message: str


class PullRequestPolicyError(ValueError):
    """A pull-request event or repository comparison cannot be validated."""


def _sections(body: str) -> tuple[dict[str, str], tuple[str, ...]]:
    matches = list(_HEADING.finditer(body))
    values: dict[str, str] = {}
    duplicates: list[str] = []
    for index, match in enumerate(matches):
        title = match.group(2).strip()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        if title in values:
            duplicates.append(title)
            continue
        values[title] = body[match.end() : end]
    return values, tuple(duplicates)


def _field_values(
    section: str, *, duplicate_fields: set[str] | None = None
) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in _HTML_COMMENT.sub("", section).splitlines():
        match = re.match(r"^\s*-\s+([^:]+):\s*(.*?)\s*$", line)
        if match:
            label = match.group(1).strip()
            if duplicate_fields is not None and label in values:
                duplicate_fields.add(label)
            values[label] = match.group(2).strip()
    return values


def _has_substantive_content(section: str) -> bool:
    for line in section.splitlines():
        text = line.strip()
        if not text or text.startswith("- [ ]"):
            continue
        if text.startswith("|"):
            cells = [cell.strip() for cell in text.strip("|").split("|")]
            if cells == ["Class", "Result"] or all(_TABLE_SEPARATOR.fullmatch(cell) for cell in cells):
                continue
            text = " ".join(cells[1:])
        else:
            field = re.match(r"^-\s+[^:]+:\s*(.*?)\s*$", text)
            text = field.group(1) if field else re.sub(r"^(?:[-*+]|\d+[.)])\s+", "", text)
        if text and not _PLACEHOLDER.fullmatch(text):
            return True
    return False


def validate_body(body: str, template: str) -> tuple[PolicyFailure, ...]:
    visible = _HTML_COMMENT.sub("", body)
    if not visible.strip():
        return (PolicyFailure("empty-body", "pull-request description is empty"),)
    required, repeated = _sections(_HTML_COMMENT.sub("", template))
    if not required or repeated:
        return (PolicyFailure("invalid-template", "the template needs distinct required section headings"),)
    sections, duplicates = _sections(visible)
    failures = []
    for title in required:
        candidates = (title, _LEGACY_HEADINGS.get(title))
        present = [name for name in candidates if name is not None and name in sections]
        if not present:
            failures.append(PolicyFailure("missing-section", f"add a {title!r} section"))
        elif len(present) > 1 or present[0] in duplicates:
            failures.append(PolicyFailure("duplicate-section", f"combine the entries for {title!r}"))
        elif not _has_substantive_content(sections[present[0]]):
            failures.append(PolicyFailure("empty-section", f"fill in the {title!r} section"))

    broad_claims = tuple(_BROAD_SUCCESS_CLAIM.finditer(visible))
    if broad_claims:
        has_ci_evidence = bool(_ACTIONS_RUN_URL.search(visible))
        has_local_evidence = bool(
            _EXACT_LOCAL_COMMAND.search(visible) and _NUMERIC_TEST_RESULT.search(visible)
        )
        if any(_CI_WORD.search(claim.group(0)) for claim in broad_claims) and not has_ci_evidence:
            failures.append(
                PolicyFailure(
                    "unsupported-ci-claim",
                    "a broad CI success claim requires its authoritative GitHub Actions run URL",
                )
            )
        has_local_claim = any(
            not _CI_WORD.search(claim.group(0)) for claim in broad_claims
        )
        if has_local_claim and not has_local_evidence:
            failures.append(
                PolicyFailure(
                    "unsupported-local-claim",
                    "a broad local success claim requires an exact command and numeric result",
                )
            )

    return tuple(failures)


def validate_generated_evidence(
    body: str, evidence: Mapping[str, Any]
) -> tuple[PolicyFailure, ...]:
    sections, _duplicates = _sections(body)
    section = sections.get("Generated base/head evidence")
    if section is None:
        return ()
    from scripts.pr_evidence import (
        CAPABILITY_CLOSED_IDENTITY_FIELD,
        pr_evidence_markdown_fields,
    )

    duplicates: set[str] = set()
    actual = _field_values(section, duplicate_fields=duplicates)
    expected = pr_evidence_markdown_fields(evidence)
    failures = []
    if CAPABILITY_CLOSED_IDENTITY_FIELD not in actual:
        expected.pop(CAPABILITY_CLOSED_IDENTITY_FIELD, None)
    elif CAPABILITY_CLOSED_IDENTITY_FIELD not in expected:
        failures.append(PolicyFailure(
            "stale-pr-evidence",
            "capability-closed identity changes require complete matching pinned rosters",
        ))
    for label, value in expected.items():
        if label in duplicates or actual.get(label) != value:
            failures.append(
                PolicyFailure(
                    "stale-pr-evidence",
                    f"generated base/head field {label!r} does not match "
                    "scripts/pr_evidence.py for the exact PR base and head",
                )
            )
    return tuple(failures)


def _flatten(value: Any, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], Any]:
    if isinstance(value, Mapping):
        result: dict[tuple[str, ...], Any] = {}
        for key in sorted(value):
            result.update(_flatten(value[key], (*path, str(key))))
        return result
    if isinstance(value, list):
        result = {}
        for index, item in enumerate(value):
            result.update(_flatten(item, (*path, str(index))))
        return result
    return {path: value}


def _volatile_status_value(path: tuple[str, ...], value: Any) -> str | None:
    dotted = ".".join(path)
    if dotted == "repository.default_branch":
        return None
    if path and path[0] == "historical_observations":
        return None
    if path and _VOLATILE_KEY.search(path[-1]):
        return f"volatile field {dotted!r}"
    if isinstance(value, str):
        if _DURABLE_REPOSITORY_PATH.fullmatch(value):
            return None
        for pattern in _VOLATILE_TEXT:
            if pattern.search(value):
                return f"volatile provenance in {dotted!r}"
    return None


def validate_status_changes(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    *,
    source: str,
) -> tuple[PolicyFailure, ...]:
    prior = _flatten(before)
    failures: list[PolicyFailure] = []
    for path, value in _flatten(after).items():
        if prior.get(path, object()) == value:
            continue
        reason = _volatile_status_value(path, value)
        if reason:
            failures.append(
                PolicyFailure(
                    "volatile-status-provenance",
                    f"{source}: {reason}; keep PR/run/head/branch data in "
                    "GitHub or ephemeral receipts",
                )
            )
    return tuple(failures)


def _git_json(root: Path, revision: str, relative: str) -> Mapping[str, Any] | None:
    process = run_git(
        root,
        "show",
        f"{revision}:{relative}",
        check=False,
        return_result=True,
        text=True,
        encoding="utf-8",
    )
    if process.returncode != 0:
        if "does not exist" in process.stderr or "exists on disk" in process.stderr:
            return None
        raise PullRequestPolicyError(
            f"unable to read {relative} at {revision}: {process.stderr.strip()}"
        )
    try:
        value = json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        raise PullRequestPolicyError(
            f"{relative} at {revision} is not valid JSON: {exc}"
        ) from exc
    if not isinstance(value, Mapping):
        raise PullRequestPolicyError(f"{relative} at {revision} must contain an object")
    return value


def validate_durable_status_sources(
    root: Path, base_revision: str
) -> tuple[PolicyFailure, ...]:
    failures: list[PolicyFailure] = []
    for relative in DURABLE_STATUS_SOURCES:
        path = root / relative
        before = _git_json(root, base_revision, relative)
        if before is None or not path.is_file():
            continue
        try:
            after = read_json(path)
        except json.JSONDecodeError as exc:
            raise PullRequestPolicyError(f"{relative} is not valid JSON: {exc}") from exc
        if not isinstance(after, Mapping):
            raise PullRequestPolicyError(f"{relative} must contain an object")
        failures.extend(validate_status_changes(before, after, source=relative))
    return tuple(failures)


def _event(path: Path) -> Mapping[str, Any]:
    try:
        value = read_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        raise PullRequestPolicyError(f"unable to read pull-request event {path}: {exc}") from exc
    if not isinstance(value, Mapping):
        raise PullRequestPolicyError("pull-request event must contain an object")
    return value


def _event_body_base_and_head(
    event: Mapping[str, Any]
) -> tuple[str, str, str]:
    pull_request = event.get("pull_request")
    if not isinstance(pull_request, Mapping):
        raise PullRequestPolicyError("event has no pull_request object")
    body = pull_request.get("body")
    if body is None:
        body = ""
    if not isinstance(body, str):
        raise PullRequestPolicyError("pull_request.body must be text or null")
    base = pull_request.get("base")
    if not isinstance(base, Mapping) or not isinstance(base.get("sha"), str):
        raise PullRequestPolicyError("pull_request.base.sha is missing")
    head = pull_request.get("head")
    if not isinstance(head, Mapping) or not isinstance(head.get("sha"), str):
        raise PullRequestPolicyError("pull_request.head.sha is missing")
    return body, str(base["sha"]), str(head["sha"])


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate the current pull-request description and durable status provenance"
    )
    parser.add_argument("--event", default=os.environ.get("GITHUB_EVENT_PATH"))
    parser.add_argument("--base")
    parser.add_argument("--template", default=str(TEMPLATE))
    args = parser.parse_args()
    try:
        if not args.event:
            raise PullRequestPolicyError("--event or GITHUB_EVENT_PATH is required")
        body, event_base, event_head = _event_body_base_and_head(
            _event(Path(args.event))
        )
        template = Path(args.template).read_text(encoding="utf-8")
        failures = [*validate_body(body, template)]
        failures.extend(validate_durable_status_sources(ROOT, args.base or event_base))
    except (OSError, PullRequestPolicyError) as exc:
        print(f"::error title=PR description policy setup::{exc}")
        return 2
    if failures:
        for failure in failures:
            print(f"::error title=PR description policy ({failure.code})::{failure.message}")
        print(f"pull-request policy failed with {len(failures)} issue(s)")
        return 1
    print("pull-request description and durable status provenance are valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
