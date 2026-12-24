from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import statistics
import sys
from typing import Iterable, Mapping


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
    BALANCED_FUNCTIONAL_SHARD_PREFIX,
    GENERATED_VALIDATION_SHARD,
    TestShardError,
    _predicted_worker_loads,
    functional_shards,
    load_manifest,
    load_observed_module_timings,
    rebalance_primary_shards,
    suite_modules,
    validate_partition,
)


PUBLIC_JOB_CONCURRENCY_LIMIT = 20
PUBLIC_JOB_RECOVERY_HEADROOM = 1
GENERATION_PEAK_JOBS = 2
# Browser groups that hold runners for ~70-90 min alongside Python shards.
# Transient jobs (package ~3m, windows_package ~6m, browser smoke/soak ~3m)
# must not permanently reserve python_max_parallel slots for a 2+ hour matrix.
LONG_RUNNING_BROWSER_GROUPS = frozenset({"lifecycle", "rules"})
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


def recommended_python_shard_count(
    *,
    browser_full: bool,
    browser_required: bool = True,
    windows_required: bool = True,
    generation_peak: int = GENERATION_PEAK_JOBS,
    public_limit: int = PUBLIC_JOB_CONCURRENCY_LIMIT,
    recovery_headroom: int = PUBLIC_JOB_RECOVERY_HEADROOM,
) -> int:
    """Return the wave-1 Python shard count from sustained concurrent capacity.

    Excludes short-lived jobs (package ~3m, windows_package ~6m, browser
    smoke/soak ~3m) so balanced shards do not spill into a second ~90-135m wave
    with idle runners.
    """
    sustained_browser_jobs = (
        sum(
            1
            for row in browser_matrix(browser_full)["include"]
            if row["group"] in LONG_RUNNING_BROWSER_GROUPS
        )
        if browser_required
        else 0
    )
    sustained_windows_jobs = 1 if windows_required else 0
    available = (
        public_limit
        - recovery_headroom
        - generation_peak
        - sustained_windows_jobs
        - sustained_browser_jobs
    )
    if available <= 0:
        raise ValueError("PR CI leaves no sustained runner capacity for Python shards")
    return available


def load_dynamic_module_timings(
    timings_dir: Path | None,
) -> tuple[dict[str, float], str]:
    """Load observed Ubuntu pytest-xdist loadfile timings with safe fallback."""
    if timings_dir is None or not timings_dir.is_dir():
        return {}, "absent"
    try:
        timings = load_observed_module_timings(timings_dir)
    except TestShardError as exc:
        return {}, f"fallback:{exc}"
    return timings, f"observed:{timings_dir.name}"


def _impute_module_timings(
    modules: Iterable[str],
    observed_timings: Mapping[str, float],
) -> tuple[dict[str, float], list[str]]:
    if not observed_timings:
        raise ValueError("observed_timings must be non-empty when imputing")
    fallback_seconds = float(statistics.median(observed_timings.values()))
    resolved: dict[str, float] = {}
    imputed: list[str] = []
    for module in sorted(set(modules)):
        if module in observed_timings:
            resolved[module] = float(observed_timings[module])
        else:
            resolved[module] = fallback_seconds
            imputed.append(module)
    return resolved, imputed


def _pack_dynamic_shards(
    modules: Iterable[str],
    timings: Mapping[str, float],
    target_shard_count: int,
) -> tuple[list[tuple[str, tuple[str, ...], tuple[float, ...]]], dict[str, float]]:
    ordered_modules = tuple(sorted(set(modules)))
    if not ordered_modules:
        return [], {}
    k = max(1, min(int(target_shard_count), len(ordered_modules)))
    shard_names = tuple(
        f"{BALANCED_FUNCTIONAL_SHARD_PREFIX}{index:02d}"
        for index in range(1, k + 1)
    )
    buckets: dict[str, list[str]] = {name: [] for name in shard_names}
    for module in sorted(
        ordered_modules, key=lambda item: (-timings[item], item)
    ):
        selected = min(
            shard_names,
            key=lambda name: (
                max(_predicted_worker_loads((*buckets[name], module), timings)),
                sum(timings[item] for item in buckets[name]),
                len(buckets[name]),
                name,
            ),
        )
        buckets[selected].append(module)
    predicted = {
        name: _predicted_worker_loads(buckets[name], timings)
        for name in shard_names
        if buckets[name]
    }
    packed = [
        (name, tuple(sorted(buckets[name])), predicted[name])
        for name in sorted(
            predicted,
            key=lambda name: (
                -max(predicted[name]),
                -sum(predicted[name]),
                name,
            ),
        )
    ]
    makespans = {name: max(loads) for name, _mods, loads in packed}
    return packed, makespans


def _static_python_matrix_rows(
    manifest: Mapping,
    selected: set[str],
    *,
    high_risk: bool,
) -> list[dict[str, object]]:
    primary = manifest["primary_shards"]
    rows: list[dict[str, object]] = []
    for shard in manifest["execution_order"]:
        if shard == GENERATED_VALIDATION_SHARD:
            continue
        modules = [module for module in primary[shard] if module in selected]
        if modules:
            rows.append(
                {
                    "shard": shard,
                    "suite": shard if high_risk else f"impact-{shard}",
                    "modules": " ".join(modules),
                    "backend": "pytest-xdist",
                }
            )
    return rows


def build_dynamic_python_matrix(
    manifest: Mapping,
    selected: set[str],
    *,
    high_risk: bool,
    observed_timings: Mapping[str, float] | None = None,
    timing_source: str = "absent",
    target_shard_count: int | None = None,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Build a dynamic LPT-balanced Python matrix reusing test_shards helpers.

    Falls back deterministically to the manifest's primary shard order when
    observed timings are absent.
    """
    primary = manifest["primary_shards"]
    original_functional = tuple(
        name
        for name in manifest["execution_order"]
        if name != GENERATED_VALIDATION_SHARD
    )
    all_functional = {
        module for name in original_functional for module in primary[name]
    }
    selected_functional = sorted(selected & all_functional)
    if not observed_timings or not selected_functional:
        rows = _static_python_matrix_rows(manifest, selected, high_risk=high_risk)
        return rows, {
            "mode": "static-fallback",
            "source": timing_source,
            "shard_count": len(rows),
            "module_count": len(selected_functional),
            "observed_modules": 0,
            "imputed_modules": len(selected_functional),
        }

    desired_shards = (
        len(original_functional)
        if target_shard_count is None
        else max(1, min(int(target_shard_count), len(selected_functional)))
    )
    resolved_timings, imputed = _impute_module_timings(
        selected_functional, observed_timings
    )
    is_full_selection = set(selected_functional) == all_functional

    used_rebalance = False
    packed: list[tuple[str, tuple[str, ...], tuple[float, ...]]]
    makespans: dict[str, float]
    if is_full_selection and desired_shards == len(original_functional):
        try:
            estimates = {
                module: resolved_timings[module] for module in imputed
            }
            known_timings = {
                module: resolved_timings[module]
                for module in selected_functional
                if module in observed_timings
            }
            balanced, _summary = rebalance_primary_shards(
                manifest,
                known_timings,
                estimated_timings=estimates,
            )
            used_rebalance = True
            packed = []
            makespans = {}
            for name in balanced["execution_order"]:
                if name == GENERATED_VALIDATION_SHARD:
                    continue
                mods = tuple(balanced["primary_shards"][name])
                loads = _predicted_worker_loads(mods, resolved_timings)
                packed.append((name, mods, loads))
                makespans[name] = max(loads)
        except TestShardError:
            packed, makespans = _pack_dynamic_shards(
                selected_functional, resolved_timings, desired_shards
            )
    else:
        packed, makespans = _pack_dynamic_shards(
            selected_functional, resolved_timings, desired_shards
        )

    rows = [
        {
            "shard": name,
            "suite": name if high_risk else f"impact-{name}",
            "modules": " ".join(mods),
            "backend": "pytest-xdist",
        }
        for name, mods, _loads in packed
    ]
    ms_values = list(makespans.values())
    max_ms = max(ms_values)
    min_ms = min(ms_values)
    summary: dict[str, object] = {
        "mode": (
            "dynamic-rebalance"
            if used_rebalance
            else "dynamic-lpt"
        ),
        "source": timing_source,
        "shard_count": len(rows),
        "module_count": len(selected_functional),
        "observed_modules": len(selected_functional) - len(imputed),
        "imputed_modules": len(imputed),
        "predicted_max_seconds": round(max_ms, 3),
        "predicted_min_seconds": round(min_ms, 3),
        "predicted_median_seconds": round(statistics.median(ms_values), 3),
        "skew_ratio": round(max_ms / min_ms, 3) if min_ms > 0 else 0.0,
    }
    return rows, summary


def selected_test_plan(
    impact: ImpactPlan,
    *,
    observed_timings: Mapping[str, float] | None = None,
    timing_source: str = "absent",
    target_shard_count: int | None = None,
) -> dict[str, object]:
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
    functional, dynamic_sharding = build_dynamic_python_matrix(
        manifest,
        selected,
        high_risk=impact.risk_class == "high_risk_source",
        observed_timings=observed_timings,
        timing_source=timing_source,
        target_shard_count=target_shard_count,
    )
    generated_modules = tuple(
        module
        for module in primary[GENERATED_VALIDATION_SHARD]
        if module in selected
    )
    # generated-validation reads artifact-delivered coverage/ and platform/
    # outputs, so PR CI runs it inside artifact_verification's bundle job
    # after assembly rather than in the parallel functional python matrix.
    return {
        "python_matrix": {"include": functional},
        "dynamic_sharding": dynamic_sharding,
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
    browser_rows = (
        browser_matrix(browser_full)["include"]
        if browser_required
        else []
    )
    browser_jobs = len(browser_rows)
    sustained_browser_jobs = sum(
        1 for row in browser_rows if row["group"] in LONG_RUNNING_BROWSER_GROUPS
    )
    # Artifact verification (generated-artifacts.yml) starts immediately after
    # Plan with a peak of 2 concurrent jobs. Transient jobs (package ~2.6m,
    # windows_package ~5.9m, browser smoke/soak ~3.4m) finish quickly and must
    # not permanently cap python_max_parallel for a 2+ hour matrix job.
    generation_peak = GENERATION_PEAK_JOBS
    windows_jobs = 1 if windows_required else 0
    transient_jobs = (
        int(package_required)
        + int(windows_package_required)
        + (browser_jobs - sustained_browser_jobs)
    )
    sustained_non_python_jobs = (
        generation_peak + windows_jobs + sustained_browser_jobs
    )
    available_shard_jobs = (
        PUBLIC_JOB_CONCURRENCY_LIMIT
        - PUBLIC_JOB_RECOVERY_HEADROOM
        - sustained_non_python_jobs
    )
    if python_job_count is None:
        python_job_count = len(functional_shards(manifest))
    python_jobs = min(python_job_count, available_shard_jobs)
    if python_jobs <= 0 and python_job_count:
        raise ValueError("PR CI leaves no runner capacity for Python shards")
    peak = python_jobs + sustained_non_python_jobs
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
        "sustained_browser_jobs": sustained_browser_jobs,
        "sustained_non_python_jobs": sustained_non_python_jobs,
        "transient_jobs": transient_jobs,
        "fixed_parallel_jobs": generation_peak + int(package_required) + int(windows_package_required),
        "recommended_python_shards": available_shard_jobs,
        "scheduled_python_shards": python_job_count,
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
        "python_shard_count": str(python_jobs),
        "python_sharding_mode": str(
            plan.get("dynamic_sharding", {}).get("mode", "static-fallback")
        ),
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
    parser.add_argument(
        "--timings-dir",
        help="Optional directory of successful Ubuntu pytest-xdist shard JSON results for dynamic sharding",
    )
    parser.add_argument(
        "--python-shards",
        default="auto",
        help="Target dynamic functional shard count ('auto' picks sustained wave-1 runner capacity)",
    )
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
    timings_dir = Path(args.timings_dir) if args.timings_dir else None
    observed_timings, timing_source = load_dynamic_module_timings(timings_dir)
    risk = plan["risk_class"]
    broad = risk not in {"governance_only", "recovery_source"}
    if args.python_shards == "auto":
        target_shard_count = recommended_python_shard_count(
            browser_full=bool(plan["browser_full"]),
            browser_required=broad
            or (risk == "recovery_source" and bool(plan["browser_focus_patterns"])),
            windows_required=broad,
        )
    else:
        target_shard_count = int(args.python_shards)
        if target_shard_count <= 0:
            raise ValueError("--python-shards must be a positive integer or 'auto'")
    plan.update(
        selected_test_plan(
            plan_value,
            observed_timings=observed_timings or None,
            timing_source=timing_source,
            target_shard_count=target_shard_count,
        )
    )
    plan["ci_concurrency_budget"] = _planned_concurrency_budget(plan)
    output = args.github_output or os.environ.get("GITHUB_OUTPUT")
    if output:
        _write_github_output(Path(output), plan)
    print(json.dumps({"base": base, **plan}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
