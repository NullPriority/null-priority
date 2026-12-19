from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.change_impact import (
    ImpactPlan,
    changed_files,
    changed_python_symbols,
    classify_changes,
    github_base,
    github_event_labels,
)
from scripts.test_shards import (
    GENERATED_VALIDATION_SHARD,
    functional_shards,
    load_manifest,
    suite_modules,
    validate_partition,
)


PUBLIC_JOB_CONCURRENCY_LIMIT = 20
PUBLIC_JOB_RECOVERY_HEADROOM = 1
EXPECTED_PR_JOB_IDS = frozenset(
    {
        "plan",
        "python",
        "package",
        "windows_compatibility",
        "windows_package",
        "windows_certification",
        "artifact_verification",
        "browser",
        "certification",
    }
)


def workflow_job_ids(
    path: Path = ROOT / ".github" / "workflows" / "ci.yml",
) -> frozenset[str]:
    in_jobs = False
    identifiers: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line == "jobs:":
            in_jobs = True
            continue
        if not in_jobs:
            continue
        match = re.fullmatch(r"  ([a-z][a-z0-9_]*):", line)
        if match:
            identifiers.add(match.group(1))
    if identifiers != EXPECTED_PR_JOB_IDS:
        raise ValueError(
            "PR CI job graph changed without concurrency-budget review: "
            f"expected={sorted(EXPECTED_PR_JOB_IDS)} "
            f"observed={sorted(identifiers)}"
        )
    return frozenset(identifiers)


def python_matrix() -> dict:
    manifest = load_manifest()
    return {
        "include": [
            {"shard": shard} for shard in functional_shards(manifest)
        ]
    }


def selected_test_plan(impact: ImpactPlan) -> dict[str, object]:
    """Partition only selected modules without changing primary ownership."""

    manifest = load_manifest()
    validate_partition(manifest)
    primary = manifest["primary_shards"]
    owner_by_module = {
        module: shard
        for shard, modules in primary.items()
        for module in modules
    }
    if impact.risk_class == "high_risk_source":
        selected = set(owner_by_module)
    else:
        selected = set(impact.test_modules)
        for suite in impact.test_suites:
            selected.update(suite_modules(manifest, suite))
        if impact.risk_class == "ordinary_source":
            selected.update(suite_modules(manifest, "merge-core"))
    unknown = sorted(selected.difference(owner_by_module))
    if unknown:
        raise ValueError(
            "Impact plan selected unassigned test modules: " + ", ".join(unknown)
        )
    functional = []
    for shard in manifest["execution_order"]:
        if shard == GENERATED_VALIDATION_SHARD:
            continue
        modules = [module for module in primary[shard] if module in selected]
        if modules:
            functional.append(
                {
                    "shard": shard,
                    "suite": (
                        shard
                        if impact.risk_class == "high_risk_source"
                        else f"impact-{shard}"
                    ),
                    "modules": " ".join(modules),
                    "backend": "pytest-xdist",
                }
            )
    generated_modules = tuple(
        module
        for module in primary[GENERATED_VALIDATION_SHARD]
        if module in selected
    )
    if generated_modules:
        functional.insert(
            0,
            {
                "shard": GENERATED_VALIDATION_SHARD,
                "suite": (
                    GENERATED_VALIDATION_SHARD
                    if impact.risk_class == "high_risk_source"
                    else f"impact-{GENERATED_VALIDATION_SHARD}"
                ),
                "modules": " ".join(generated_modules),
                "backend": "unittest",
            },
        )
    return {
        "python_matrix": {"include": functional},
        "generated_test_modules": generated_modules,
        "selected_test_modules": tuple(sorted(selected)),
    }


def recovery_impact_plan(
    impact: ImpactPlan,
    recovery: object,
) -> ImpactPlan:
    if not isinstance(recovery, dict):
        raise ValueError("recovery plan must be an object")
    required = {
        "schema_version",
        "main_run_id",
        "main_head_sha",
        "failed_jobs",
        "failed_test_ids",
        "test_modules",
        "browser_test_files",
        "browser_focus_patterns",
        "changed_files",
        "generated_owners",
        "generated_outputs",
    }
    if set(recovery) != required or recovery.get("schema_version") != 2:
        raise ValueError("recovery plan fields are incomplete or unknown")
    modules = recovery.get("test_modules")
    browser_files = recovery.get("browser_test_files")
    browser_patterns = recovery.get("browser_focus_patterns")
    changed = recovery.get("changed_files")
    if (
        not isinstance(modules, list)
        or any(not isinstance(module, str) or not module for module in modules)
        or len(modules) != len(set(modules))
        or not isinstance(browser_files, list)
        or any(not isinstance(path, str) or not path for path in browser_files)
        or len(browser_files) != len(set(browser_files))
        or not isinstance(browser_patterns, list)
        or any(
            not isinstance(pattern, str) or not pattern
            for pattern in browser_patterns
        )
        or len(browser_patterns) != len(set(browser_patterns))
        or (not modules and not browser_patterns)
        or not isinstance(changed, list)
        or any(not isinstance(path, str) or not path for path in changed)
        or tuple(sorted(changed)) != impact.changed_files
    ):
        raise ValueError("recovery plan does not match the exact changed files")
    return replace(
        impact,
        test_modules=tuple(sorted(modules)),
        test_suites=(),
        browser_full=False,
        browser_focuses=(),
        browser_focus_patterns=tuple(sorted(browser_patterns)),
        windows_full=False,
        matched_rule_ids=tuple(
            sorted(set(impact.matched_rule_ids) | {"verified-main-red-recovery"})
        ),
        browser_full_reasons=(),
        windows_full_reasons=(),
        risk_class="recovery_source",
        risk_reasons=(
            f"verified-main-red-recovery:{recovery['main_run_id']}",
        ),
        package_full=False,
        package_full_reasons=(),
    )


def ci_concurrency_budget(
    *,
    browser_full: bool,
    python_job_count: int | None = None,
    browser_required: bool = True,
    windows_required: bool = True,
    package_required: bool = True,
    windows_package_required: bool = True,
) -> dict[str, int]:
    workflow_job_ids()
    manifest = load_manifest()
    browser_jobs = (
        len(browser_matrix(browser_full)["include"])
        if browser_required
        else 0
    )
    # Artifact verification (generated-artifacts.yml) starts immediately after
    # Plan with a peak of 2 concurrent jobs; package jobs run independently.
    generation_peak = 2
    fixed_jobs = generation_peak + int(package_required) + int(windows_package_required)
    available_shard_jobs = (
        PUBLIC_JOB_CONCURRENCY_LIMIT
        - PUBLIC_JOB_RECOVERY_HEADROOM
        - fixed_jobs
        - browser_jobs
    )
    if python_job_count is None:
        python_job_count = len(manifest["execution_order"])
    windows_jobs = 1 if windows_required else 0
    python_jobs = min(python_job_count, available_shard_jobs - windows_jobs)
    if python_jobs <= 0 and python_job_count:
        raise ValueError("PR CI leaves no runner capacity for Python shards")
    peak = (
        python_jobs
        + windows_jobs
        + browser_jobs
        + fixed_jobs
    )
    headroom = PUBLIC_JOB_CONCURRENCY_LIMIT - peak
    if headroom < PUBLIC_JOB_RECOVERY_HEADROOM:
        raise ValueError(
            "PR CI exceeds its concurrency budget: "
            f"peak={peak} limit={PUBLIC_JOB_CONCURRENCY_LIMIT} "
            f"headroom={headroom} required={PUBLIC_JOB_RECOVERY_HEADROOM}"
        )
    return {
        "public_job_limit": PUBLIC_JOB_CONCURRENCY_LIMIT,
        "target_headroom": PUBLIC_JOB_RECOVERY_HEADROOM,
        "python_max_parallel": python_jobs,
        "windows_max_parallel": windows_jobs,
        "browser_max_parallel": browser_jobs,
        "fixed_parallel_jobs": fixed_jobs,
        "peak_jobs": peak,
        "headroom": headroom,
    }


def browser_matrix(browser_full: bool) -> dict:
    groups = (
        (
            {
                "group": "lifecycle",
                "grep": "@browser-lifecycle",
                "server_port": 18081,
                "web_port": 15171,
            },
            {
                "group": "rules",
                "grep": "@browser-rules",
                "server_port": 18082,
                "web_port": 15172,
            },
            {
                "group": "soak",
                "grep": "@browser-soak",
                "server_port": 18083,
                "web_port": 15173,
            },
        )
        if browser_full
        else (
            {
                "group": "smoke",
                "grep": "@smoke",
                "server_port": 18081,
                "web_port": 15171,
            },
        )
    )
    return {"include": list(groups)}


def _planned_concurrency_budget(plan: dict) -> dict[str, int]:
    risk = plan["risk_class"]
    broad = risk not in {"governance_only", "recovery_source"}
    return ci_concurrency_budget(
        browser_full=bool(plan["browser_full"]),
        python_job_count=len(plan["python_matrix"]["include"]),
        browser_required=broad or (risk == "recovery_source" and bool(plan["browser_focus_patterns"])),
        windows_required=broad,
        package_required=broad,
        windows_package_required=bool(plan["package_full"]),
    )


def _write_github_output(path: Path, plan: dict) -> None:
    python_jobs = len(plan["python_matrix"]["include"])
    recovery = plan["risk_class"] == "recovery_source"
    budget = _planned_concurrency_budget(plan)
    browser_required = bool(budget["browser_max_parallel"])
    broad_source_required = bool(budget["windows_max_parallel"])
    values = {
        "risk_class": str(plan["risk_class"]),
        "certification_profile": (
            "complete"
            if plan["risk_class"] == "high_risk_source"
            else (
                "governance"
                if plan["risk_class"] == "governance_only"
                else (
                    "recovery"
                    if plan["risk_class"] == "recovery_source"
                    else "affected"
                )
            )
        ),
        "browser_full": str(plan["browser_full"]).lower(),
        "browser_required": str(browser_required).lower(),
        "browser_focus_grep": "|".join(plan["browser_focus_patterns"]),
        "windows_required": str(broad_source_required).lower(),
        "package_full": str(plan["package_full"]).lower(),
        "package_required": str(broad_source_required).lower(),
        "python_required": str(bool(python_jobs)).lower(),
        "required_jobs": json.dumps(
            (
                [
                    "browser",
                    "generated",
                    "package",
                    "plan",
                    "python",
                    "windows_certification",
                ]
                if broad_source_required
                else [
                    *(["browser"] if browser_required else []),
                    "generated",
                    "plan",
                    *(["python"] if python_jobs else []),
                ]
                if recovery
                else ["generated", "plan"]
            ),
            separators=(",", ":"),
        ),
        "changed_files": json.dumps(plan["changed_files"], separators=(",", ":")),
        "browser_matrix": json.dumps(
            browser_matrix(bool(plan["browser_full"])), separators=(",", ":")
        ),
        "python_matrix": json.dumps(
            plan["python_matrix"], separators=(",", ":")
        ),
        "generated_test_modules": " ".join(plan["generated_test_modules"]),
        "python_max_parallel": str(budget["python_max_parallel"]),
        "ci_peak_jobs": str(budget["peak_jobs"]),
        "ci_job_headroom": str(budget["headroom"]),
    }
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        for key, value in values.items():
            stream.write(f"{key}={value}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Classify exact PR CI impact")
    parser.add_argument("--base")
    parser.add_argument("--event")
    parser.add_argument("--github-output")
    parser.add_argument(
        "--force-high-risk",
        choices=("true", "false"),
        default="false",
    )
    parser.add_argument(
        "--additive-selection-paths-json",
        default="[]",
    )
    parser.add_argument("--recovery-plan-json", default="null")
    args = parser.parse_args()
    base = args.base or github_base(args.event)
    paths = changed_files(base, include_worktree=False)
    additive_selection_paths = json.loads(args.additive_selection_paths_json)
    if not isinstance(additive_selection_paths, list) or any(
        not isinstance(path, str) for path in additive_selection_paths
    ):
        raise ValueError("additive-selection-paths-json must be a string list")
    plan_value = classify_changes(
        paths,
        changed_symbols=changed_python_symbols(
            base,
            include_worktree=False,
        ),
        labels=github_event_labels(args.event),
        removed_paths=changed_files(
            base,
            include_worktree=False,
            diff_filter="DR",
        ),
        force_high_risk=args.force_high_risk == "true",
        additive_selection_paths=additive_selection_paths,
    )
    recovery_plan = json.loads(args.recovery_plan_json)
    if recovery_plan is not None:
        plan_value = recovery_impact_plan(plan_value, recovery_plan)
    plan = plan_value.to_dict()
    plan["windows_nightly_reasons"] = plan.pop("windows_full_reasons")
    plan.pop("windows_full")
    plan.update(selected_test_plan(plan_value))
    plan["ci_concurrency_budget"] = _planned_concurrency_budget(plan)
    output = args.github_output or os.environ.get("GITHUB_OUTPUT")
    if output:
        _write_github_output(Path(output), plan)
    print(json.dumps({"base": base, **plan}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
