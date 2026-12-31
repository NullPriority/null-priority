from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import TYPE_CHECKING, Callable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if __package__:
    from scripts.tooling_io import read_json, sha256_file
else:
    _tooling_dir = str(Path(__file__).resolve().parent)
    if _tooling_dir not in sys.path:
        sys.path.insert(0, _tooling_dir)
    from tooling_io import read_json, sha256_file  # type: ignore[no-redef]

from scripts.generated_artifacts import (
    GeneratorSpec,
    all_outputs,
    check_command,
    load_manifest,
    reusable_owner_selection,
    topological_order,
    write_command,
)
from scripts.generated_finalization_receipt import (
    GeneratedFinalizationReceiptError,
    database_identity,
    verify_finalization_receipt,
    write_finalization_receipt,
)
from scripts.validate_python_runtime import require_supported_python

if TYPE_CHECKING:
    from scripts.generated_owner_cache import OwnerArtifactReceipt


class GeneratedFinalizationError(RuntimeError):
    """Raised when generated outputs cannot be finalized deterministically."""


CommandRunner = Callable[[str, Sequence[str]], int]
_COMPACT_OWNER = "compact-ci-card-dependencies"
POST_CHECKS = (
    ("architecture-policy", ("scripts/validate_architecture.py", "--check")),
    ("documentation-policy", ("scripts/validate_documentation.py", "--check")),
    ("diff-hygiene", ("git", "diff", "--check")),
    ("staged-diff-hygiene", ("git", "diff", "--cached", "--check")),
)


@dataclass(frozen=True, slots=True)
class StableWrite:
    passes: int
    changed_by_pass: tuple[tuple[str, ...], ...]
    executed_by_pass: tuple[tuple[str, ...], ...]
    compact_receipt: OwnerArtifactReceipt | None
    owner_results: tuple[Mapping[str, object], ...] = ()

    def summary(self) -> dict[str, object]:
        return {
            "passes": self.passes,
            "changed_by_pass": self.changed_by_pass,
            "executed_by_pass": self.executed_by_pass,
            "owner_results": self.owner_results,
        }


def _display(command: Sequence[str]) -> str:
    return " ".join(command)


def _run_command(generator_id: str, command: Sequence[str]) -> int:
    print(f"[{generator_id}] {_display(command)}", flush=True)
    return subprocess.run(command, cwd=ROOT).returncode


def output_snapshot(
    specs: Sequence[GeneratorSpec], *, root: Path = ROOT
) -> dict[str, str | None]:
    snapshot: dict[str, str | None] = {}
    for relative in all_outputs(specs):
        path = root / relative
        snapshot[relative] = (
            sha256_file(path)
            if path.is_file()
            else None
        )
    return snapshot


def _current_compact_write_receipt(root: Path) -> OwnerArtifactReceipt | None:
    from scripts.compact_ci_report import current_dependency_report_receipt
    from scripts.generated_owner_cache import GeneratedOwnerCacheError

    try:
        return current_dependency_report_receipt(root=root)
    except (GeneratedOwnerCacheError, OSError, ValueError, subprocess.CalledProcessError):
        return None


def _write_pass(
    specs: Sequence[GeneratorSpec],
    *,
    database: Path | None,
    include_manual: bool,
    selected_ids: frozenset[str] | None,
    runner: CommandRunner,
    root: Path,
    compact_receipt: OwnerArtifactReceipt | None,
    owner_runner: Callable | None = None,
    identity_database: Path | None = None,
    owner_results: list | None = None,
    shared_frontier: dict | None = None,
) -> tuple[tuple[str, ...], OwnerArtifactReceipt | None]:
    executed: list[str] = []
    checked_transition = False
    for spec in topological_order(specs):
        if selected_ids is not None and spec.id not in selected_ids:
            continue
        command = write_command(
            spec,
            database=database,
            include_manual=include_manual,
        )
        if command is None:
            print(
                f"[{spec.id}] write skipped ({spec.write_policy})",
                flush=True,
            )
            continue
        if database is not None and spec.write_with_database is not None and not checked_transition:
            preflight = (str(Path(sys.executable).resolve()), 'scripts/update_rules_scheduler.py', '--validate-policy')
            code = runner('pre-corpus-semantic-transition', preflight)
            if code:
                raise GeneratedFinalizationError(f'pre-corpus semantic-transition policy failed ({code})')
            checked_transition = True
        if (owner_runner is not None and spec.reuse_policy == "safe"
                and (spec.database_identity == "none" or identity_database is not None)):
            result = owner_runner(spec, identity_database, shared_frontier, validate_only=False,
                                  derived_only=database is None and identity_database is not None)
            if owner_results is not None:
                owner_results.append(result)
            executed.append(spec.id)
            if spec.id == _COMPACT_OWNER:
                compact_receipt = _current_compact_write_receipt(root)
            continue
        compact_writer = (
            spec.id == _COMPACT_OWNER
            and spec.reuse_policy == "safe"
            and tuple(command[1:]) == ("scripts/update_compact_ci_dependencies.py", "--write")
        )
        if (
            compact_writer
            and compact_receipt is not None
            and _current_compact_write_receipt(root) == compact_receipt
        ):
            print(f"[{spec.id}] reusing this finalization's verified write", flush=True)
            continue

        returncode = runner(spec.id, command)
        if returncode:
            raise GeneratedFinalizationError(
                f"generated writer failed: {spec.id} ({returncode})"
            )
        executed.append(spec.id)
        if compact_writer:
            compact_receipt = _current_compact_write_receipt(root)
    return tuple(executed), compact_receipt


def stabilization_ids(
    specs: Sequence[GeneratorSpec], changed_outputs: Sequence[str]
) -> frozenset[str]:
    owner = {
        output: spec.id
        for spec in specs
        for output in spec.outputs
    }
    selected = {
        owner[output]
        for output in changed_outputs
        if output in owner
    }
    changed = True
    while changed:
        changed = False
        for spec in specs:
            if spec.id in selected or not selected.intersection(spec.depends_on):
                continue
            selected.add(spec.id)
            changed = True
    return frozenset(selected)


def _require_current_cohort_probe_ids(
    specs: Sequence[GeneratorSpec], *, root: Path,
) -> None:
    owner = next(
        (spec for spec in specs if spec.id == "work-selection-cohort-measurements"),
        None,
    )
    if owner is None or owner.write_policy != "database" or owner.write is not None:
        return
    try:
        catalog = read_json(root / "platform/rules-subsystems.json")
        coverage = catalog["work_selection"]["coverage_family"]
        report = read_json(root / owner.outputs[0])
        probe_ids = {
            bundle["bundle_id"]: bundle.get("measurement_probe_id")
            for bundle in coverage["candidate_bundles"]
        }
        stale = sorted({
            row["bundle_id"]
            for row in report["measurements"]
            if isinstance(probe_ids.get(row["bundle_id"]), str)
            and isinstance(row["probe_id"], str)
            and row["probe_id"] != probe_ids[row["bundle_id"]]
        })
    except (IndexError, KeyError, OSError, TypeError, ValueError):
        # Leave other file and schema failures to the canonical owner checks.
        return
    if stale:
        raise GeneratedFinalizationError(
            f"Refresh cohort measurements for changed probe IDs in {', '.join(stale)}. "
            "Supply the pinned database with --db."
        )


def write_until_stable(
    specs: Sequence[GeneratorSpec],
    *,
    database: Path | None,
    include_manual: bool,
    max_passes: int,
    initial_selected_ids: frozenset[str] | None = None,
    root: Path = ROOT,
    runner: CommandRunner = _run_command,
    owner_runner: Callable | None = None,
) -> StableWrite:
    if max_passes < 1:
        raise ValueError("max_passes must be positive")
    if database is None:
        _require_current_cohort_probe_ids(specs, root=root)
    before = output_snapshot(specs, root=root)
    changed_by_pass: list[tuple[str, ...]] = []
    executed_by_pass: list[tuple[str, ...]] = []
    selected_ids = initial_selected_ids
    compact_receipt = None
    owner_results: list[Mapping[str, object]] = []
    shared_frontier: dict = {}
    for pass_number in range(1, max_passes + 1):
        # A topological first pass already places every database-backed corpus
        # output before its declared consumers. Rebuilding the full corpus on
        # a stabilization pass adds minutes without improving dependency
        # closure. Later passes therefore rerun only changed owners and their
        # descendants, using each database generator's safe derived-only
        # writer when it has one.
        pass_database = database if pass_number == 1 else None
        executed, compact_receipt = _write_pass(
            specs,
            database=pass_database,
            include_manual=include_manual,
            selected_ids=selected_ids,
            runner=runner,
            root=root,
            compact_receipt=compact_receipt,
            owner_runner=owner_runner,
            identity_database=database,
            owner_results=owner_results,
            shared_frontier=shared_frontier,
        )
        after = output_snapshot(specs, root=root)
        changed = tuple(
            relative
            for relative in all_outputs(specs)
            if before.get(relative) != after.get(relative)
        )
        executed_by_pass.append(executed)
        changed_by_pass.append(changed)
        print(
            json.dumps(
                {
                    "generated_pass": pass_number,
                    "changed_outputs": list(changed),
                },
                sort_keys=True,
            ),
            flush=True,
        )
        if not changed:
            return StableWrite(
                passes=pass_number,
                changed_by_pass=tuple(changed_by_pass),
                executed_by_pass=tuple(executed_by_pass),
                compact_receipt=compact_receipt,
                owner_results=tuple(owner_results),
            )
        before = after
        selected_ids = stabilization_ids(specs, changed)
    raise GeneratedFinalizationError(
        "generated outputs did not reach a fixed point within "
        f"{max_passes} passes"
    )


def check_all(
    specs: Sequence[GeneratorSpec],
    *,
    runner: CommandRunner = _run_command,
    root: Path = ROOT,
    compact_receipt: OwnerArtifactReceipt | None = None,
    tracked_only: bool = False,
) -> tuple[dict[str, object], ...]:
    failures: list[dict[str, object]] = []
    for spec in topological_order(specs):
        if tracked_only and spec.storage != "tracked":
            continue
        command = check_command(spec)
        if tracked_only and spec.id == "harvest-outcome-history":
            command = (*command, "--tracked-only")
        if (
            spec.id == _COMPACT_OWNER
            and spec.reuse_policy == "safe"
            and tuple(command[1:]) == ("scripts/update_compact_ci_dependencies.py", "--check")
            and compact_receipt is not None
            and _current_compact_write_receipt(root) == compact_receipt
        ):
            print(f"[{spec.id}] freshness verified against the exact dependency receipt", flush=True)
            continue
        returncode = runner(spec.id, command)
        if returncode:
            failures.append(
                {
                    "check": spec.id,
                    "command": list(command),
                    "returncode": returncode,
                }
            )
    for check_id, arguments in POST_CHECKS:
        if (
            tracked_only
            and check_id == "architecture-policy"
            and arguments == ("scripts/validate_architecture.py", "--check")
        ):
            arguments = ("scripts/validate_architecture.py", "--source-check")
        command = (
            (str(Path(sys.executable).resolve()), *arguments)
            if arguments[0] != "git"
            else arguments
        )
        returncode = runner(check_id, command)
        if returncode:
            failures.append(
                {
                    "check": check_id,
                    "command": list(command),
                    "returncode": returncode,
                }
            )
    return tuple(failures)


def check_assembled(
    specs: Sequence[GeneratorSpec],
    *,
    runner: CommandRunner = _run_command,
) -> tuple[dict[str, object], ...]:
    """Check only boundaries not already certified by reusable receipts."""

    failures: list[dict[str, object]] = []
    for spec in topological_order(specs):
        if spec.reuse_policy == "safe":
            continue
        command = check_command(spec)
        returncode = runner(spec.id, command)
        if returncode:
            failures.append(
                {
                    "check": spec.id,
                    "command": list(command),
                    "returncode": returncode,
                }
            )
    for check_id, arguments in POST_CHECKS:
        command = (
            (str(Path(sys.executable).resolve()), *arguments)
            if arguments[0] != "git"
            else arguments
        )
        returncode = runner(check_id, command)
        if returncode:
            failures.append(
                {
                    "check": check_id,
                    "command": list(command),
                    "returncode": returncode,
                }
            )
    return tuple(failures)


def changed_generated_outputs(
    specs: Sequence[GeneratorSpec], *, root: Path = ROOT
) -> tuple[str, ...]:
    outputs = all_outputs(specs)
    if not outputs:
        return ()
    changed: set[str] = set()
    commands = (
        ("git", "diff", "--name-only", "--", *outputs),
        ("git", "diff", "--cached", "--name-only", "--", *outputs),
        (
            "git",
            "ls-files",
            "--others",
            "--exclude-standard",
            "--",
            *outputs,
        ),
    )
    for command in commands:
        result = subprocess.run(
            command,
            cwd=root,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if result.returncode:
            raise GeneratedFinalizationError(
                "unable to inspect generated-output Git state: "
                + result.stderr.strip()
            )
        changed.update(
            line.strip()
            for line in result.stdout.splitlines()
            if line.strip()
        )
    return tuple(sorted(changed))


def _run_local_owner(
    spec: GeneratorSpec, database: Path | None, transfers: dict | None,
    *, validate_only: bool, cache_only: bool = False, derived_only: bool = False,
) -> dict[str, object]:
    from scripts import cloud_generated_artifacts as cloud

    stage = ROOT / "local/generated-owner-stage" / spec.id
    transfer = (transfers or {}).get("frontier") if spec.id == "card-unlock-frontier" else None
    receipt = cloud.run_owner(
        spec.id, str(stage), str(database) if database is not None else None,
        validate_only=validate_only,
        cache_only=cache_only,
        derived_only=derived_only,
        frontier_directory=(str(ROOT / "local/generated-owner-stage/shared-frontier")
                            if spec.id == "compiler-corpus-coverage" else None),
        frontier_transfer=transfer,
    )
    relative = cloud._RECEIPT_RELATIVE_ROOT / "owners" / f"{spec.id}.json"
    destination = ROOT / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(stage / relative, destination)
    if transfers is not None and "shared_frontier" in receipt:
        transfers["frontier"] = receipt["shared_frontier"]
    return {name: receipt.get(name) for name in
            ("owner", "execution", "cache_hit", "cache_reason", "duration_seconds",
             "input_fingerprint", "cache_path", "output_hashes", "artifact_receipt",
             "timing", "input_summary")}


def warm_cache(
    *, database: Path | None, owner_ids: Sequence[str] = (),
    max_seconds: float | None = None, max_owners: int | None = None,
) -> dict[str, object]:
    """Warm reusable owners without changing tracked outputs or claiming acceptance."""
    from scripts import generated_owner_timing as timings
    from scripts.cloud_generated_artifacts import CloudGeneratedArtifactError
    from scripts.generated_owner_cache import GeneratedOwnerCacheError

    if max_seconds is not None and max_seconds <= 0:
        raise ValueError("max_seconds must be positive")
    if max_owners is not None and max_owners < 1:
        raise ValueError("max_owners must be positive")
    started = time.monotonic()
    specs = load_manifest()
    requested, selected = reusable_owner_selection(specs, owner_ids)
    tracked = tuple(spec for spec in specs if spec.storage == "tracked")
    before = output_snapshot(tracked, root=ROOT)
    results: list[dict[str, object]] = []
    deferred: set[str] = set()
    transfers: dict = {}
    executed = 0
    transition_checked = False
    for spec in selected:
        reason = None
        if max_seconds is not None and time.monotonic() - started >= max_seconds:
            reason = "time_budget_reached_between_owners"
        elif deferred.intersection(spec.depends_on):
            reason = "upstream_owner_deferred"
        elif spec.id == "harvest-outcome-history" or (spec.reuse_policy != "safe" and spec.storage != "tracked"):
            reason = "manual_or_noncacheable_owner_requires_explicit_finalization"
        if reason is not None:
            deferred.add(spec.id)
            timings.deferred(ROOT, spec.id, reason)
            results.append({"owner": spec.id, "status": "deferred", "reason": reason})
            continue
        try:
            if database is not None and spec.write_with_database is not None and not transition_checked:
                code = _run_command("pre-corpus-semantic-transition",
                    (str(Path(sys.executable).resolve()), "scripts/update_rules_scheduler.py", "--validate-policy"))
                if code:
                    raise GeneratedFinalizationError("Pre-corpus semantic-transition policy failed")
                transition_checked = True
            result = _run_local_owner(spec, database, transfers,
                validate_only=spec.storage == "tracked",
                cache_only=max_owners is not None and executed >= max_owners)
            results.append({**result, "status": "validated" if spec.storage == "tracked" else "warmed"})
            if spec.storage != "tracked" and result["execution"] == "generated":
                executed += 1
        except (CloudGeneratedArtifactError, GeneratedOwnerCacheError, GeneratedFinalizationError, OSError, ValueError) as exc:
            deferred.add(spec.id)
            results.append({"owner": spec.id, "status": "deferred", "reason": str(exc)})
    if before != output_snapshot(tracked, root=ROOT):
        raise GeneratedFinalizationError("Tracked outputs changed during read-only cache warming")
    return {"ok": not deferred, "mode": "warm-cache", "acceptance": "not_performed",
            "requested_owners": sorted(requested), "owners": results,
            "deferred": sorted(deferred), "generated_owners": executed,
            "elapsed_seconds": round(time.monotonic() - started, 6)}


def _database(argument: str | None) -> Path | None:
    raw = argument or os.environ.get("MTG_CARD_DB")
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else ROOT / path


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Write or verify the complete discovered and registered "
            "generated-artifact set from one dependency-ordered manifest"
        )
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--warm-cache", action="store_true",
                      help="Warm reusable artifacts; validate tracked prerequisites without writing them. No acceptance receipt.")
    mode.add_argument("--check", action="store_true")
    mode.add_argument(
        "--assemble",
        action="store_true",
        help=(
            "Verify an already assembled dependency-ordered owner bundle and "
            "write its exact-head finalization receipt without rerunning owners"
        ),
    )
    mode.add_argument("--verify-receipt", action="store_true")
    parser.add_argument("--db")
    parser.add_argument("--owner", action="append", default=[], help="Warm this reusable owner and its prerequisites; repeatable.")
    parser.add_argument("--max-seconds", type=float, help="Warm-cache budget checked between owners, never interrupting a writer.")
    parser.add_argument("--max-owners", type=int, help="Maximum owners generated while warming; cache hits and read-only checks do not count.")
    parser.add_argument(
        "--compact-artifact", type=Path,
        help="With --check, verify an exact compact dependency artifact instead of rescanning.",
    )
    parser.add_argument(
        "--tracked-only",
        action="store_true",
        help="With --check, verify only tracked generated outputs and policy checks.",
    )
    parser.add_argument("--include-manual", action="store_true")
    parser.add_argument("--max-passes", type=int, default=3)
    parser.add_argument(
        "--resume-from",
        metavar="GENERATOR_ID",
        action="append",
        help=(
            "After a failed write, rerun the named generator and its "
            "descendants. Repeat to include independent owners. Every freshness "
            "and policy check still runs."
        ),
    )
    parser.add_argument(
        "--fail-on-change",
        action="store_true",
        help=(
            "After writing, fail when generated outputs differ from the Git "
            "index so a pre-push hook cannot silently omit them."
        ),
    )
    return parser


def _validate_cli_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.tracked_only and not args.check:
        parser.error("--tracked-only requires --check")
    if (args.owner or args.max_seconds is not None or args.max_owners is not None) and not args.warm_cache:
        parser.error("--owner/--max-seconds/--max-owners require --warm-cache")
    if args.warm_cache and (args.include_manual or args.fail_on_change or args.tracked_only):
        parser.error("Warm-cache does not perform manual writes, finalization or acceptance checks")
    if args.resume_from and not args.write:
        parser.error("--resume-from requires --write")
    if args.compact_artifact and not args.check:
        parser.error("--compact-artifact requires --check")


def _mode_name(args: argparse.Namespace) -> str:
    if args.write:
        return "write"
    if args.warm_cache:
        return "warm-cache"
    if args.assemble:
        return "assemble"
    if args.verify_receipt:
        return "receipt"
    return "check"


def _selected_resume_ids(
    specs: tuple[GeneratorSpec, ...],
    resume_from: list[str],
) -> tuple[frozenset[str], str | list[str]]:
    owners = list(dict.fromkeys(resume_from))
    by_id = {spec.id: spec for spec in specs}
    unknown = [name for name in owners if name not in by_id]
    if unknown:
        raise ValueError(f"Unknown generated-artifact owner: {', '.join(unknown)}")
    outputs = tuple(output for name in owners for output in by_id[name].outputs)
    return stabilization_ids(specs, outputs), (owners[0] if len(owners) == 1 else owners)


def _receipt_summary(receipt_path: Path, receipt: object) -> dict[str, str]:
    return {
        "path": str(receipt_path),
        "source_tree_fingerprint": receipt.source_tree_fingerprint,
        "generated_outputs_fingerprint": receipt.generated_outputs_fingerprint,
    }


def _validation_guard(specs):
    """Bind the receipt to the source and every output present before validation."""
    from scripts.cloud_generated_artifacts import _source_commit
    from scripts.source_tree_fingerprint import tracked_worktree_source_fingerprint

    source = _source_commit()
    tree = tracked_worktree_source_fingerprint(ROOT)
    outputs = output_snapshot(specs, root=ROOT)

    def unchanged(receipt):
        if (receipt.source_tree_fingerprint != tree or None in outputs.values()
                or output_snapshot(specs, root=ROOT) != outputs or _source_commit() != source):
            raise GeneratedFinalizationError("Source or generated outputs changed during final validation")

    return unchanged


def main() -> int:
    from scripts.cloud_generated_artifacts import CloudGeneratedArtifactError
    from scripts.generated_owner_cache import GeneratedOwnerCacheError

    require_supported_python()
    parser = _build_arg_parser()
    args = parser.parse_args()
    _validate_cli_args(parser, args)
    database = _database(args.db)
    result: dict[str, object] = {
        "ok": False,
        "mode": _mode_name(args),
        "manifest": "platform/generated-artifacts.json",
        "generator_count": None,
        "database": str(database) if database is not None else None,
    }
    try:
        specs = load_manifest()
        result["generator_count"] = len(specs)
        if args.warm_cache:
            result = warm_cache(database=database, owner_ids=args.owner,
                                max_seconds=args.max_seconds, max_owners=args.max_owners)
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0 if result["ok"] else 2
        if args.verify_receipt:
            receipt_path, receipt = verify_finalization_receipt(
                specs,
                database=database,
                root=ROOT,
            )
            result["database"] = receipt.database_path
            result["receipt"] = _receipt_summary(receipt_path, receipt)
            result["ok"] = True
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0
        initial_database_identity = (
            database_identity(database) if (args.write or args.assemble) else None
        )
        selected_ids: frozenset[str] | None = None
        if args.resume_from:
            selected_ids, resume_label = _selected_resume_ids(specs, args.resume_from)
            result["resume_from"] = resume_label
        compact_receipt = None
        if args.compact_artifact:
            from scripts.compact_ci_report import verified_dependency_artifact_receipt

            try:
                compact_receipt = verified_dependency_artifact_receipt(
                    artifact_dir=args.compact_artifact, root=ROOT,
                )
            except GeneratedOwnerCacheError as exc:
                raise GeneratedFinalizationError(str(exc)) from exc
        if args.write:
            write = write_until_stable(
                specs,
                database=database,
                include_manual=args.include_manual,
                max_passes=args.max_passes,
                initial_selected_ids=selected_ids,
                owner_runner=_run_local_owner,
            )
            result["write"] = write.summary()
            compact_receipt = write.compact_receipt
        if args.assemble or args.write:
            from scripts.cloud_generated_artifacts import _owner_receipt_inventory

            unchanged = _validation_guard(specs)
            try:
                if args.write and args.resume_from and not args.assemble:
                    from scripts.generated_receipt_refresh import HISTORY, refresh_history_receipts

                    if set(args.resume_from) == {HISTORY}:
                        started = time.monotonic()
                        refreshed = refresh_history_receipts(specs, root=ROOT, database=database)
                        result["history_envelopes"] = {
                            "owners": list(refreshed),
                            "elapsed_seconds": round(time.monotonic() - started, 6),
                        }
                inventory = _owner_receipt_inventory(specs, required=args.assemble, database=database)
            except (CloudGeneratedArtifactError, GeneratedOwnerCacheError) as exc:
                if args.assemble:
                    raise
                inventory = {}
                result["owner_receipt_fallback"] = str(exc)
            result["owner_receipts"] = inventory
            if inventory and set(inventory) == {spec.id for spec in specs if spec.reuse_policy == "safe"}:
                failures = check_assembled(specs)
            else:
                failures = check_all(specs, compact_receipt=compact_receipt,
                                     tracked_only=args.tracked_only)
        else:
            failures = check_all(
                specs,
                compact_receipt=compact_receipt,
                tracked_only=args.tracked_only,
            )
        if failures:
            result["failures"] = failures
            print(json.dumps(result, indent=2, sort_keys=True))
            return 1
        changed = changed_generated_outputs(specs) if args.fail_on_change else ()
        if changed:
            result["changed_generated_outputs"] = changed
            print(json.dumps(result, indent=2, sort_keys=True))
            print(
                "Generated outputs changed during finalization. Inspect and "
                "commit them, then retry the push.",
                file=sys.stderr,
            )
            return 1
        if args.write or args.assemble:
            receipt_path, receipt = write_finalization_receipt(
                specs,
                database=database,
                root=ROOT,
                expected_database_identity=initial_database_identity,
                before_publish=unchanged,
            )
            result["receipt"] = _receipt_summary(receipt_path, receipt)
    except (
        GeneratedFinalizationError,
        GeneratedFinalizationReceiptError,
        CloudGeneratedArtifactError,
        GeneratedOwnerCacheError,
        OSError,
        ValueError,
    ) as exc:
        result["error"] = str(exc)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 1
    result["ok"] = True
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
