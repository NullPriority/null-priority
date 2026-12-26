from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import quote
import zipfile


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.generated_artifacts import (
    GeneratorSpec,
    all_outputs,
    artifact_outputs,
    check_command,
    load_input_groups,
    load_manifest,
    tracked_outputs,
    write_command,
)
from scripts.generated_finalization_receipt import write_finalization_receipt
from scripts.generated_receipt_refresh import OWNER_SCHEMA_VERSION, check_validation, owner_envelope
from scripts import generated_owner_timing as timings
from scripts.generated_owner_cache import (
    GeneratedOwnerCacheError,
    OwnerArtifactReceipt,
    _manifest_at_ref,
    affected_owner_plan,
    build_owner_receipt,
    compiler_identity_status,
    database_builder_input_fingerprint,
    owner_cache_directory,
    owner_input_identity,
    owner_cache_lease,
    repository_owner_cache_root,
    legacy_owner_cache_root,
    revalidate_owner_receipt,
    verify_owner_artifact,
    pinned_database_identity,
    restore_owner_artifact,
    store_owner_artifact,
)
from scripts.source_tree_fingerprint import (
    _fingerprint as _source_entries_fingerprint,
    canonical_tracked_blob_oids,
    is_generated_report,
    tracked_ref_source_fingerprint,
    tracked_worktree_source_fingerprint,
)
from scripts.tooling_io import (
    read_json as _read_json,
    run_git as _tooling_run_git,
    sha256_file as _sha256,
    write_json as _tooling_write_json,
)
from scripts.validate_python_runtime import require_supported_python


SCHEMA_VERSION = 2
_LOCAL_ROOT = (ROOT / "local").resolve()
_DEFAULT_CACHE_ROOT = _LOCAL_ROOT / "generated-owner-cache"


class CloudGeneratedArtifactError(RuntimeError):
    """A cloud-generated owner or bundle is malformed or unsafe."""


def _git_blob_oid(path: Path, repository_path: str) -> str:
    """Hash a file through the repository's attributes and clean filters."""

    result = _tooling_run_git(
        ROOT,
        "hash-object",
        f"--path={repository_path}",
        str(path),
        check=False,
        return_result=True,
        text=True,
        encoding="utf-8",
    )
    value = result.stdout.strip()
    if result.returncode or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise CloudGeneratedArtifactError(
            f"Could not compute Git-normalized content for {repository_path}"
        )
    return value


def _safe_stage_directory(raw: str | Path) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    resolved = path.resolve()
    try:
        resolved.relative_to(_LOCAL_ROOT)
    except ValueError as exc:
        raise CloudGeneratedArtifactError(
            "Cloud artifact staging directories must stay below local/"
        ) from exc
    if resolved == _LOCAL_ROOT:
        raise CloudGeneratedArtifactError(
            "Cloud artifact staging cannot replace the whole local directory"
        )
    return resolved


def _reset_stage_directory(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


@timings.measured("owner_command")
def _run(
    label: str, command: Sequence[str], *, environment: Mapping[str, str] | None = None,
) -> None:
    print(f"[{label}] {' '.join(command)}", flush=True)
    result = subprocess.run(command, cwd=ROOT, env=(dict(environment) if environment is not None else None))
    if result.returncode:
        raise CloudGeneratedArtifactError(
            f"{label} failed with exit code {result.returncode}"
        )


def _spec(specs: Sequence[GeneratorSpec], owner: str) -> GeneratorSpec:
    result = next((spec for spec in specs if spec.id == owner), None)
    if result is None:
        raise CloudGeneratedArtifactError(f"Unknown generated owner: {owner}")
    return result


def _copy_outputs(outputs: Iterable[str], stage: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for relative in outputs:
        source = ROOT / relative
        if not source.is_file():
            raise CloudGeneratedArtifactError(
                f"Generated output is missing: {relative}"
            )
        destination = stage / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        timings.byte_count("staged", destination)
        result[relative] = _sha256(destination)
    return result


def _source_commit() -> str:
    expected = os.environ.get("CLOUD_GENERATED_SOURCE_SHA") or os.environ.get(
        "GITHUB_SHA"
    )
    observed = _tooling_run_git(
        ROOT, "rev-parse", "HEAD", text=True, encoding="utf-8", strip=True
    )
    if expected and expected != observed:
        raise CloudGeneratedArtifactError(
            "GitHub source SHA does not match the checked-out commit"
        )
    return observed


def _snapshot_metadata() -> dict[str, Any]:
    rules = _read_json(ROOT / "rules" / "manifest.json")
    cards = rules.get("card_data_snapshot") or {}
    return {
        "rules_effective_date": rules.get("effective_date"),
        "rules_source_sha256": rules.get("source_sha256"),
        "oracle_source_sha256": (cards.get("oracle_bulk") or {}).get("sha256"),
        "rulings_source_sha256": (cards.get("rulings_bulk") or {}).get("sha256"),
    }



def _cache_root(raw: str | None) -> Path:
    if raw is None:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            return _DEFAULT_CACHE_ROOT
        return repository_owner_cache_root(root=ROOT)
    return _safe_stage_directory(raw)


@timings.measured("identity")
def _owner_identity(
    selected: GeneratorSpec,
    specs: Sequence[GeneratorSpec],
    database: str | None,
):
    database_path = Path(database).resolve() if database else None
    return owner_input_identity(
        selected,
        specs=specs,
        input_groups=load_input_groups(),
        root=ROOT,
        database=database_path,
    )


def owner_key(
    owner: str,
    database: str | None,
    cache_root: str | None,
) -> dict[str, Any]:
    specs = load_manifest()
    selected = _spec(specs, owner)
    if selected.reuse_policy != "safe":
        raise CloudGeneratedArtifactError(
            f"Generated owner {owner} is explicitly noncacheable"
        )
    identity = _owner_identity(selected, specs, database)
    path = owner_cache_directory(_cache_root(cache_root), identity)
    result = {
        "owner": owner,
        "owner_fingerprint": identity.fingerprint,
        "cache_path": str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path).replace("\\", "/"),
        "database_fingerprint": identity.database_fingerprint,
    }
    _write_github_outputs(result)
    return result


def _write_github_outputs(values: Mapping[str, object]) -> None:
    destination = os.environ.get("GITHUB_OUTPUT")
    if not destination:
        return
    with Path(destination).open("a", encoding="utf-8") as handle:
        for key, value in values.items():
            if value is not None and isinstance(value, (str, int, bool)):
                handle.write(f"{key}={str(value).lower() if isinstance(value, bool) else value}\n")


def _install_shared_frontier(owner: str, outputs: Sequence[str]) -> bool:
    # This is a same-workflow transfer, never a general-purpose cache.
    # The producer emits only after validating against its own coverage reports.
    if owner != "card-unlock-frontier" or os.environ.get("GITHUB_ACTIONS") != "true":
        return False
    expected = os.environ.get("QUORUNE_FRONTIER_EXPECTED", "")
    if not expected:
        return False
    received = os.environ.get("QUORUNE_FRONTIER_RECEIVED", "")
    if not re.fullmatch(r"[a-f0-9]{64}", expected) or expected != received:
        raise CloudGeneratedArtifactError("Shared frontier digest mismatch")
    source = ROOT / "local/shared-frontier"
    required = {Path(path).name for path in outputs}
    if not source.is_dir() or {f.name for f in source.iterdir()} != required:
        raise CloudGeneratedArtifactError("Incomplete shared frontier output set")
    for path in outputs:
        candidate = source / Path(path).name
        if candidate.is_symlink() or not candidate.is_file():
            raise CloudGeneratedArtifactError("Invalid shared frontier file")
    for path in outputs:
        shutil.copyfile(source / Path(path).name, ROOT / path)
    return True


_RECEIPT_RELATIVE_ROOT = Path("local") / "cloud-receipts"
_SINGLE_PASS_WRITE_AND_VERIFY = frozenset(
    {"compact-ci-card-dependencies", "architecture-audit"}
)
_FAST_METADATA_VERIFY = frozenset(
    {"compact-ci-card-dependencies", "architecture-audit"}
)


def _fast_check_command(spec: GeneratorSpec) -> tuple[str, ...]:
    base = check_command(spec)
    if spec.id in _FAST_METADATA_VERIFY:
        return tuple(
            "--verify-metadata" if item == "--check" else item for item in base
        )
    return base


def _check_reused_owner(spec: GeneratorSpec) -> None:
    _run(f"check:{spec.id}", _fast_check_command(spec))


def _write_and_verify_command(
    spec: GeneratorSpec, command: tuple[str, ...]
) -> tuple[str, ...]:
    if spec.id in _SINGLE_PASS_WRITE_AND_VERIFY:
        return tuple(
            "--write-and-verify" if item == "--write" else item for item in command
        )
    return command


def _install_local_frontier(
    transfer: Mapping[str, Any], selected: GeneratorSpec, identity,
    specs: Sequence[GeneratorSpec], database: str | None,
) -> None:
    producer = _spec(specs, "compiler-corpus-coverage")
    producer_identity = _owner_identity(producer, specs, database)
    if (selected.id != "card-unlock-frontier"
            or transfer.get("producer") != build_owner_receipt(producer, producer_identity, root=ROOT).to_dict()
            or transfer.get("frontier_input_fingerprint") != identity.fingerprint):
        raise CloudGeneratedArtifactError("Local frontier transfer belongs to different corpus inputs")
    directory = _safe_stage_directory(str(transfer.get("directory", "")))
    expected = transfer.get("outputs")
    names = {Path(path).name for path in selected.outputs}
    if (not isinstance(expected, dict) or set(expected) != names
            or not directory.is_dir() or {path.name for path in directory.iterdir()} != names):
        raise CloudGeneratedArtifactError("Incomplete local frontier transfer")
    for name, digest in expected.items():
        path = directory / name
        if path.is_symlink() or not path.is_file() or _sha256(path) != digest:
            raise CloudGeneratedArtifactError("Local frontier transfer bytes changed")
    resolved_root = ROOT.resolve()
    for relative in selected.outputs:
        if (ROOT / relative).resolve() != resolved_root / relative:
            raise CloudGeneratedArtifactError(f"Local frontier destination is redirected: {relative}")
    for relative in selected.outputs:
        destination = ROOT / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(directory / Path(relative).name, destination)
        if _sha256(destination) != expected[Path(relative).name]:
            raise CloudGeneratedArtifactError("Local frontier transfer changed while copying")


def _validate_cacheable_owner(
    owner: str,
    selected: GeneratorSpec,
    identity: Any,
    artifact_dir: Path,
    unchanged_inputs: Any,
) -> OwnerArtifactReceipt:
    before = {path: _sha256(ROOT / path) for path in selected.outputs}
    _run(f"check:{owner}", check_command(selected))
    if before != {path: _sha256(ROOT / path) for path in selected.outputs}:
        raise CloudGeneratedArtifactError(
            f"Read-only check changed tracked outputs: {owner}"
        )
    unchanged_inputs()
    artifact_receipt = build_owner_receipt(selected, identity, root=ROOT)
    if artifact_dir.exists():
        cached = verify_owner_artifact(
            selected, identity, artifact_dir=artifact_dir, root=ROOT
        )
        if {path: blob for path, _raw, blob in cached.outputs} != {
            path: blob for path, _raw, blob in artifact_receipt.outputs
        }:
            raise CloudGeneratedArtifactError(
                f"Validated tracked outputs contradict their immutable cache: {owner}"
            )
        return artifact_receipt
    return store_owner_artifact(
        selected,
        identity,
        artifact_dir=artifact_dir,
        root=ROOT,
        before_publish=unchanged_inputs,
    )


def _affected_owner_inheritance(
    owner: str,
    selected: GeneratorSpec,
    affected_owners_json: str | None,
    force_reason: str | None,
) -> bool:
    inherited = False
    if affected_owners_json is not None:
        try:
            affected = json.loads(affected_owners_json)
        except json.JSONDecodeError as exc:
            raise CloudGeneratedArtifactError(
                "Affected-owner plan is not valid JSON"
            ) from exc
        if not isinstance(affected, list) or not all(
            isinstance(item, str) for item in affected
        ):
            raise CloudGeneratedArtifactError(
                "Affected-owner plan must be a JSON string list"
            )
        inherited = owner not in affected and (
            selected.storage == "tracked"
            or all((ROOT / relative).is_file() for relative in selected.outputs)
        )
    if force_reason is not None:
        inherited = False
    return inherited


def _materialize_cacheable_owner(
    owner: str,
    selected: GeneratorSpec,
    specs: Sequence[GeneratorSpec],
    database: str | None,
    identity: Any,
    command: Sequence[str],
    *,
    affected_owners_json: str | None,
    force_reason: str | None,
    frontier_directory: str | None,
    frontier_transfer: Mapping[str, Any] | None,
) -> tuple[bool, str, Path | None]:
    inherited = _affected_owner_inheritance(
        owner, selected, affected_owners_json, force_reason
    )
    transfer = None
    cache_reason = "noncacheable"
    if not inherited:
        if frontier_transfer is not None and force_reason is None:
            _install_local_frontier(frontier_transfer, selected, identity, specs, database)
            _run(f"check:{owner}", check_command(selected))
            cache_reason = "validated_shared_census"
        elif force_reason is not None or not _install_shared_frontier(owner, selected.outputs):
            verify_cmd = _write_and_verify_command(selected, command)
            if frontier_directory is not None and owner == "compiler-corpus-coverage":
                exported = _safe_stage_directory(frontier_directory)
                _reset_stage_directory(exported)
                _run(owner, verify_cmd, environment={**os.environ,
                    "QUORUNE_SHARED_FRONTIER_PATH": str(exported)})
                transfer = exported
            else:
                _run(owner, verify_cmd)
            cache_reason = "explicit_recompute" if force_reason is not None else "missing_compatible_artifact"
            if verify_cmd == command:
                _run(f"check:{owner}", check_command(selected))
        else:
            _run(f"check:{owner}", check_command(selected))
            cache_reason = "validated_ci_shared_census"
    else:
        try:
            _run(f"check:{owner}", _fast_check_command(selected) if selected.storage == "tracked" else check_command(selected))
        except CloudGeneratedArtifactError:
            print(
                f"[{owner}] inherited outputs are stale; generating "
                "the content-keyed owner",
                flush=True,
            )
            inherited = False
            verify_cmd = _write_and_verify_command(selected, command)
            _run(owner, verify_cmd)
            if verify_cmd == command:
                _run(f"check:{owner}", check_command(selected))
    return inherited, cache_reason, transfer


@timings.measured("envelope_stage")
def _stage_owner_receipt(
    owner: str,
    selected: GeneratorSpec,
    specs: Sequence[GeneratorSpec],
    database: str | None,
    stage_dir: str,
    *,
    started: float,
    source_commit: str,
    identity: Any,
    artifact_dir: Path | None,
    artifact_receipt: OwnerArtifactReceipt | None,
    cache_hit: bool,
    inherited: bool,
    cache_reason: str,
    force_reason: str | None,
    validate_only: bool,
    transfer: Path | None,
) -> dict[str, Any]:
    stage = _safe_stage_directory(stage_dir)
    _reset_stage_directory(stage)
    hashes = _copy_outputs(selected.outputs, stage)
    if artifact_receipt is not None and hashes != {
        path: digest for path, digest, _blob in artifact_receipt.outputs
    }:
        raise CloudGeneratedArtifactError(f"Owner outputs changed before staging: {owner}")
    with timings.phase("source_fingerprint"):
        tree = tracked_worktree_source_fingerprint(ROOT)
    receipt = owner_envelope(
        selected, source=source_commit, tree=tree,
        snapshot=_snapshot_metadata(), identity=identity, artifact_dir=artifact_dir,
        receipt=artifact_receipt, hashes=hashes,
        builder=(database_builder_input_fingerprint(root=ROOT)
                 if selected.database_identity == "pinned-card-database" else None),
        hit=cache_hit,
        reason="verified_unaffected_outputs" if inherited and not validate_only else cache_reason,
        execution=("forced" if force_reason is not None else "cache" if cache_hit
                   else "inherited" if inherited else "generated"),
        force_reason=force_reason, duration=time.monotonic() - started,
    )
    _tooling_write_json(stage / _RECEIPT_RELATIVE_ROOT / "owners" / f"{owner}.json", receipt)
    if transfer is not None:
        frontier = _spec(specs, "card-unlock-frontier")
        frontier_identity = _owner_identity(frontier, specs, database)
        names = {Path(path).name for path in frontier.outputs}
        if {path.name for path in transfer.iterdir()} != names:
            raise CloudGeneratedArtifactError("Census did not produce the complete companion frontier")
        receipt["shared_frontier"] = {
            "directory": str(transfer), "producer": artifact_receipt.to_dict(),
            "frontier_input_fingerprint": frontier_identity.fingerprint,
            "outputs": {name: _sha256(transfer / name) for name in sorted(names)},
        }
    return receipt


def _run_owner_unlocked(
    owner: str,
    stage_dir: str,
    database: str | None,
    cache_root: str | None = None,
    affected_owners_json: str | None = None,
    force_reason: str | None = None,
    *,
    frontier_directory: str | None = None,
    frontier_transfer: Mapping[str, Any] | None = None,
    validate_only: bool = False,
    cache_only: bool = False,
    derived_only: bool = False,
    expected_identity=None,
) -> dict[str, Any]:
    started = time.monotonic()
    specs = load_manifest()
    selected = _spec(specs, owner)
    database = database if selected.database_identity == "pinned-card-database" else None
    source_commit = _source_commit()
    timings.source_commit(source_commit)
    database_path = Path(database).resolve() if database else None
    command = write_command(
        selected,
        database=None if derived_only else database_path,
        include_manual=False,
    )
    if command is None and not validate_only:
        raise CloudGeneratedArtifactError(
            f"Generated owner {owner} has no cloud-safe write command"
        )
    if force_reason is not None and selected.reuse_policy != "safe":
        raise CloudGeneratedArtifactError(
            f"Generated owner {owner} is noncacheable and cannot be force-recomputed"
        )
    cache_hit = False
    inherited = False
    artifact_receipt = None
    artifact_dir = None
    identity = None
    transfer = None
    cache_reason = "noncacheable"
    if selected.reuse_policy == "safe":
        identity = _owner_identity(selected, specs, database)
        if expected_identity is not None and identity != expected_identity:
            raise CloudGeneratedArtifactError(f"Owner inputs changed while acquiring its cache lease: {owner}")
        @timings.measured("recheck")
        def unchanged_inputs() -> None:
            if (_source_commit() != source_commit
                    or _owner_identity(selected, specs, database) != identity):
                raise CloudGeneratedArtifactError(f"Generated owner inputs changed during execution: {owner}")
        artifact_dir = owner_cache_directory(_cache_root(cache_root), identity)
        legacy = owner_cache_directory(legacy_owner_cache_root(root=ROOT), identity)
        if (cache_only and not validate_only and not artifact_dir.exists()
                and not (cache_root is None and legacy.exists())):
            raise CloudGeneratedArtifactError("owner_budget_reached_cache_miss")
        if force_reason is not None and not force_reason.strip():
            raise CloudGeneratedArtifactError(
                "Forced owner recomputation requires a nonempty reason"
            )
        if validate_only:
            artifact_receipt = _validate_cacheable_owner(
                owner, selected, identity, artifact_dir, unchanged_inputs
            )
            inherited = True
            cache_reason = "tracked_outputs_validated_without_writing"
        elif artifact_dir.exists() and force_reason is None:
            with timings.phase("restore"):
                artifact_receipt = restore_owner_artifact(
                    selected, identity, artifact_dir=artifact_dir, root=ROOT,
                )
            for relative in selected.outputs:
                timings.byte_count("restored", ROOT / relative)
            cache_hit = True
            cache_reason = "matching_input_fingerprint"
        else:
            if cache_root is None and legacy != artifact_dir and legacy.exists() and force_reason is None:
                restore_owner_artifact(selected, identity, artifact_dir=legacy, root=ROOT)
                _check_reused_owner(selected)
                unchanged_inputs()
                store_owner_artifact(selected, identity, artifact_dir=artifact_dir,
                    root=ROOT, before_publish=unchanged_inputs)
                return _run_owner_unlocked(owner, stage_dir, database, cache_root,
                    affected_owners_json, force_reason,
                    frontier_directory=frontier_directory, frontier_transfer=frontier_transfer,
                    validate_only=validate_only, cache_only=cache_only,
                    derived_only=derived_only, expected_identity=identity)
            inherited, cache_reason, transfer = _materialize_cacheable_owner(
                owner,
                selected,
                specs,
                database,
                identity,
                command,
                affected_owners_json=affected_owners_json,
                force_reason=force_reason,
                frontier_directory=frontier_directory,
                frontier_transfer=frontier_transfer,
            )
            unchanged_inputs()
            with timings.phase("publish_cache"):
                artifact_receipt = store_owner_artifact(
                    selected, identity, artifact_dir=artifact_dir, root=ROOT,
                    before_publish=unchanged_inputs,
                )
    else:
        before = {path: _sha256(ROOT / path) for path in selected.outputs} if validate_only else None
        if not validate_only:
            _run(owner, command)
        _run(f"check:{owner}", check_command(selected))
        if before is not None and before != {path: _sha256(ROOT / path) for path in selected.outputs}:
            raise CloudGeneratedArtifactError(f"Read-only check changed tracked outputs: {owner}")

    if cache_hit:
        _check_reused_owner(selected)
    if identity is not None:
        unchanged_inputs()
    elif _source_commit() != source_commit:
        raise CloudGeneratedArtifactError(f"Source commit changed during owner execution: {owner}")

    return _stage_owner_receipt(
        owner, selected, specs, database, stage_dir,
        started=started, source_commit=source_commit, identity=identity,
        artifact_dir=artifact_dir, artifact_receipt=artifact_receipt,
        cache_hit=cache_hit, inherited=inherited, cache_reason=cache_reason,
        force_reason=force_reason, validate_only=validate_only, transfer=transfer,
    )


@timings.trace_owner(lambda: ROOT)
def run_owner(
    owner: str, stage_dir: str, database: str | None, cache_root: str | None = None,
    affected_owners_json: str | None = None, force_reason: str | None = None,
    *, frontier_directory: str | None = None,
    frontier_transfer: Mapping[str, Any] | None = None,
    validate_only: bool = False,
    cache_only: bool = False,
    derived_only: bool = False,
) -> dict[str, Any]:
    """Use the same validated immutable owner store in local and CI runs."""
    specs = load_manifest()
    selected = _spec(specs, owner)
    database = database if selected.database_identity == "pinned-card-database" else None
    arguments = (owner, stage_dir, database, cache_root, affected_owners_json, force_reason)
    if validate_only and force_reason is not None:
        raise CloudGeneratedArtifactError("Read-only owner validation cannot force regeneration")
    if cache_only and force_reason is not None:
        raise CloudGeneratedArtifactError("Cache-only owner execution cannot force regeneration")
    if cache_only and not validate_only and selected.reuse_policy != "safe":
        raise CloudGeneratedArtifactError("Cache-only execution requires a reusable owner")
    options = {"frontier_directory": frontier_directory, "frontier_transfer": frontier_transfer,
               "validate_only": validate_only, "cache_only": cache_only,
               "derived_only": derived_only}
    if selected.reuse_policy != "safe":
        return _run_owner_unlocked(*arguments, **options)
    identity = _owner_identity(selected, specs, database)
    options["expected_identity"] = identity
    artifact_dir = owner_cache_directory(_cache_root(cache_root), identity)
    if artifact_dir.exists() and force_reason is None:
        return _run_owner_unlocked(*arguments, **options)
    with timings.measured_lease(owner_cache_lease(artifact_dir)):
        return _run_owner_unlocked(*arguments, **options)


def plan(base_ref: str) -> dict[str, Any]:
    result = affected_owner_plan(base_ref=base_ref, root=ROOT)
    compact = {
        "affected_owners": json.dumps(result["owners"], separators=(",", ":")),
        "database_required": result["database_required"],
        "earliest_owner": result["earliest_owner"] or "",
    }
    _write_github_outputs(compact)
    return result


def database_key() -> dict[str, Any]:
    result = {
        "database_fingerprint": database_builder_input_fingerprint(root=ROOT),
    }
    _write_github_outputs(result)
    return result


def validate_database(database: str) -> dict[str, Any]:
    fingerprint = pinned_database_identity(Path(database), root=ROOT)
    result = {"database_fingerprint": fingerprint}
    _write_github_outputs(result)
    return result


def verify_compiler_identity(base_ref: str) -> dict[str, Any]:
    result = compiler_identity_status(base_ref=base_ref, root=ROOT)
    if not result["ok"]:
        raise CloudGeneratedArtifactError(
            "Semantic compiler inputs changed without a compiler or schema identity bump"
        )
    return result


def _owner_receipt_inventory(
    specs: Sequence[GeneratorSpec],
    *,
    required: bool,
    database: Path | None = None,
) -> dict[str, str]:
    inventory: dict[str, str] = {}
    receipt_root = ROOT / _RECEIPT_RELATIVE_ROOT / "owners"
    source_commit = _source_commit()
    for spec in specs:
        if spec.reuse_policy != "safe":
            continue
        path = receipt_root / f"{spec.id}.json"
        if not path.is_file():
            if required:
                raise CloudGeneratedArtifactError(
                    f"Assembled bundle is missing owner receipt: {spec.id}"
                )
            continue
        try:
            envelope = _read_json(path)
        except (OSError, json.JSONDecodeError) as exc:
            raise CloudGeneratedArtifactError(
                f"Assembled bundle owner receipt is malformed: {spec.id}"
            ) from exc
        if (
            not isinstance(envelope, Mapping)
            or envelope.get("schema_version") != OWNER_SCHEMA_VERSION
            or envelope.get("kind") != "generated_owner"
            or envelope.get("owner") != spec.id
            or envelope.get("source_commit") != source_commit
        ):
            raise CloudGeneratedArtifactError(
                f"Assembled bundle owner receipt is stale: {spec.id}"
            )
        check_validation(envelope, folder=receipt_root)
        raw_artifact = envelope.get("artifact_receipt")
        if not isinstance(raw_artifact, Mapping):
            raise CloudGeneratedArtifactError(
                f"Assembled bundle has no reusable artifact receipt: {spec.id}"
            )
        artifact = OwnerArtifactReceipt.from_dict(raw_artifact)
        revalidate_owner_receipt(
            spec, artifact, specs=specs, input_groups=load_input_groups(), root=ROOT,
            database=database if spec.database_identity == "pinned-card-database" else None,
            attested_database_builder_fingerprint=envelope.get("database_builder_input_fingerprint"),
        )
        if artifact.owner != spec.id or {
            relative for relative, _raw, _blob in artifact.outputs
        } != set(spec.outputs):
            raise CloudGeneratedArtifactError(
                f"Assembled bundle owner receipt has the wrong outputs: {spec.id}"
            )
        for relative, raw_hash, blob_oid in artifact.outputs:
            output = ROOT / relative
            if (
                not output.is_file()
                or _sha256(output) != raw_hash
                or _git_blob_oid(output, relative) != blob_oid
            ):
                raise CloudGeneratedArtifactError(
                    f"Assembled bundle output contradicts its owner receipt: {relative}"
                )
        inventory[spec.id] = artifact.input_fingerprint
    return inventory


def stage_bundle(
    stage_dir: str,
    *,
    require_owner_receipts: bool = False,
) -> dict[str, Any]:
    # Reject invalid destinations before the full inventory. Resolve again just before reset.
    _safe_stage_directory(stage_dir)
    specs = load_manifest()
    owner_fingerprints = _owner_receipt_inventory(
        specs,
        required=require_owner_receipts,
    )
    stage = _safe_stage_directory(stage_dir)
    _reset_stage_directory(stage)
    hashes = _copy_outputs(all_outputs(specs), stage)
    tracked_list = sorted(tracked_outputs(specs))
    artifact_list = sorted(artifact_outputs(specs))
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "kind": "generated_bundle",
        "source_commit": _source_commit(),
        "source_tree_fingerprint": tracked_worktree_source_fingerprint(ROOT),
        "generator_count": len(specs),
        "output_count": len(hashes),
        "tracked_outputs": tracked_list,
        "artifact_outputs": artifact_list,
        "owner_input_fingerprints": owner_fingerprints,
        "outputs": hashes,
        **_snapshot_metadata(),
    }
    _tooling_write_json(stage / _RECEIPT_RELATIVE_ROOT / "bundle.json", receipt)
    return receipt


def select_generated_bundle_artifact(
    value: Any,
    *,
    expected_commit: str,
) -> Mapping[str, Any] | None:
    """Select the newest live generated-reports bundle bound to one exact commit."""
    if not isinstance(value, Mapping) or not isinstance(value.get("artifacts"), list):
        raise CloudGeneratedArtifactError("GitHub artifact response is malformed")
    expected_name = f"generated-reports-{expected_commit}"
    candidates = [
        row
        for row in value["artifacts"]
        if isinstance(row, Mapping)
        and row.get("name") == expected_name
        and row.get("expired") is False
        and isinstance(row.get("archive_download_url"), str)
        and isinstance(row.get("id"), int)
        and isinstance(row.get("workflow_run"), Mapping)
        and row["workflow_run"].get("head_sha") == expected_commit
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda row: row["id"])


def _extract_bundle_archive(raw: bytes, destination: Path) -> None:
    """Safely extract a downloaded generated-reports ZIP below destination."""
    resolved = destination.resolve()
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for info in archive.infolist():
                member = info.filename
                if (
                    not member
                    or "\\" in member
                    or member.startswith("/")
                    or PureWindowsPath(member).drive
                    or ".." in Path(member).parts
                ):
                    raise CloudGeneratedArtifactError(
                        f"Unsafe path in generated-reports archive: {member!r}"
                    )
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise CloudGeneratedArtifactError(
                        f"Symlink not allowed in generated-reports archive: {member!r}"
                    )
                target = (resolved / member).resolve()
                try:
                    target.relative_to(resolved)
                except ValueError as exc:
                    raise CloudGeneratedArtifactError(
                        f"Path escapes bundle directory: {member!r}"
                    ) from exc
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info, "r") as source, target.open("wb") as out:
                        shutil.copyfileobj(source, out)
    except zipfile.BadZipFile as exc:
        raise CloudGeneratedArtifactError(
            "Downloaded generated-reports archive is corrupt"
        ) from exc


def _download_bundle_archive(
    *,
    repository: str,
    expected_commit: str,
    token: str | None = None,
    wait_seconds: int = 0,
    poll_interval_seconds: int = 15,
) -> tuple[Mapping[str, Any], bytes]:
    if not re.fullmatch(r"[0-9a-f]{40}", expected_commit):
        raise CloudGeneratedArtifactError(
            f"Expected commit must be a 40-character lowercase SHA: {expected_commit!r}"
        )
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise CloudGeneratedArtifactError(
            f"Repository must be owner/name: {repository!r}"
        )
    auth_token = (
        token
        or os.environ.get("GH_TOKEN")
        or os.environ.get("GITHUB_TOKEN")
        or ""
    ).strip()
    if not auth_token:
        raise CloudGeneratedArtifactError(
            "Downloading generated-reports bundle requires GH_TOKEN or GITHUB_TOKEN"
        )
    from scripts.certification_receipt import _github_json, _github_request

    expected_name = f"generated-reports-{expected_commit}"
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    query_url = (
        f"{api}/repos/{repository}/actions/artifacts"
        f"?name={quote(expected_name, safe='')}&per_page=100"
    )
    deadline = time.monotonic() + max(0, wait_seconds)
    selected: Mapping[str, Any] | None = None
    while True:
        payload = _github_json(query_url, auth_token)
        selected = select_generated_bundle_artifact(
            payload, expected_commit=expected_commit
        )
        if selected is not None or time.monotonic() >= deadline:
            break
        time.sleep(max(1, poll_interval_seconds))
    if selected is None:
        raise CloudGeneratedArtifactError(
            f"No live generated-reports bundle found for exact commit {expected_commit}"
        )
    return selected, _github_request(str(selected["archive_download_url"]), auth_token)


def download_bundle(
    *,
    repository: str,
    expected_commit: str,
    bundle_dir: str,
    token: str | None = None,
    write_receipt: bool = True,
    wait_seconds: int = 0,
    poll_interval_seconds: int = 15,
    database: Path | None = None,
) -> dict[str, Any]:
    """Download, verify, and install the exact-commit generated-reports bundle."""
    bundle = _safe_stage_directory(bundle_dir)
    selected, raw = _download_bundle_archive(
        repository=repository,
        expected_commit=expected_commit,
        token=token,
        wait_seconds=wait_seconds,
        poll_interval_seconds=poll_interval_seconds,
    )
    _reset_stage_directory(bundle)
    _extract_bundle_archive(raw, bundle)
    result = install_bundle(
        str(bundle),
        expected_commit,
        write_receipt=write_receipt,
        database=database,
    )
    result["artifact_id"] = selected["id"]
    result["artifact_name"] = f"generated-reports-{expected_commit}"
    return result


def _read_bundle_receipt(
    bundle: Path,
    expected_outputs: set[str],
    expected_commit: str | None,
) -> dict[str, Any]:
    receipt_path = bundle / _RECEIPT_RELATIVE_ROOT / "bundle.json"
    if not receipt_path.is_file():
        receipt_path = bundle / "_cloud" / "bundle.json"
    try:
        receipt = _read_json(receipt_path)
    except (OSError, json.JSONDecodeError) as exc:
        raise CloudGeneratedArtifactError(
            "Downloaded cloud bundle has no valid receipt"
        ) from exc
    if (
        not isinstance(receipt, dict)
        or receipt.get("schema_version") != SCHEMA_VERSION
        or receipt.get("kind") != "generated_bundle"
        or not isinstance(receipt.get("outputs"), dict)
        or set(receipt["outputs"]) != expected_outputs
    ):
        raise CloudGeneratedArtifactError(
            "Downloaded cloud bundle does not match the generated manifest"
        )
    if expected_commit and receipt.get("source_commit") != expected_commit:
        raise CloudGeneratedArtifactError(
            "Downloaded cloud bundle belongs to a different source commit"
        )
    return receipt


def read_bundle_reports(
    *,
    root: Path,
    expected_commit: str,
    expected_sha256: Mapping[str, str],
    archive: Path | None = None,
    repository: str | None = None,
) -> dict[str, bytes]:
    """Read report bytes bound to an exact commit and trusted report digests."""
    if not re.fullmatch(r"[0-9a-f]{40}", expected_commit):
        raise CloudGeneratedArtifactError("Expected an exact generated-report commit")
    if archive is not None:
        try:
            raw = archive.read_bytes()
        except OSError as exc:
            raise CloudGeneratedArtifactError("Generated-report archive is unavailable") from exc
    elif repository:
        from scripts.certification_receipt import CertificationReceiptError

        try:
            selected, raw = _download_bundle_archive(
                repository=repository, expected_commit=expected_commit,
            )
        except CertificationReceiptError as exc:
            raise CloudGeneratedArtifactError("Generated-report archive could not be downloaded") from exc
        if selected.get("digest") != f"sha256:{hashlib.sha256(raw).hexdigest()}":
            raise CloudGeneratedArtifactError("Generated-report archive digest does not match GitHub")
    else:
        raise CloudGeneratedArtifactError("An exact generated-report archive is required")

    try:
        specs, _groups = _manifest_at_ref(root, expected_commit)
        source_fingerprint = tracked_ref_source_fingerprint(root, expected_commit)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        raise CloudGeneratedArtifactError("Generated-report source commit cannot be verified") from exc
    expected_outputs = set(all_outputs(specs))
    if set(expected_sha256) - expected_outputs:
        raise CloudGeneratedArtifactError("Requested reports are outside the committed generated manifest")
    with TemporaryDirectory() as raw_directory:
        bundle = Path(raw_directory)
        _extract_bundle_archive(raw, bundle)
        receipt = _read_bundle_receipt(bundle, expected_outputs, expected_commit)
        if (
            receipt.get("source_tree_fingerprint") != source_fingerprint
            or receipt.get("artifact_outputs") != sorted(artifact_outputs(specs))
            or receipt.get("tracked_outputs") != sorted(tracked_outputs(specs))
        ):
            raise CloudGeneratedArtifactError("Generated-report bundle does not match the committed source")
        reports: dict[str, bytes] = {}
        for relative, expected_digest in expected_sha256.items():
            try:
                report = (bundle / relative).read_bytes()
            except OSError as exc:
                raise CloudGeneratedArtifactError(f"Generated report is missing: {relative}") from exc
            observed_digest = hashlib.sha256(report).hexdigest()
            if observed_digest != receipt["outputs"][relative]:
                raise CloudGeneratedArtifactError(f"Generated report is corrupt: {relative}")
            if observed_digest != expected_digest:
                raise CloudGeneratedArtifactError(
                    f"Generated report contradicts its committed identity: {relative}"
                )
            reports[relative] = report
        return reports


def _promote_bundle_owners(
    specs: Sequence[GeneratorSpec], receipt: Mapping[str, Any], database: Path | None,
    output_blobs: Mapping[str, str],
) -> list[dict[str, Any]]:
    """Promote only exact keys independently rebound to installed inputs."""
    keys = receipt.get("owner_input_fingerprints")
    keys = keys if isinstance(keys, Mapping) else {}
    results: list[dict[str, Any]] = []
    for spec in specs:
        if spec.reuse_policy != "safe":
            continue
        reason = None
        if not isinstance(keys.get(spec.id), str):
            reason = "bundle_has_no_owner_input_fingerprint"
        elif spec.database_identity == "pinned-card-database" and database is None:
            reason = "pinned_database_required_for_owner_promotion"
        if reason is not None:
            results.append({"owner": spec.id, "status": "deferred", "reason": reason})
            continue
        selected_database = str(database) if spec.database_identity == "pinned-card-database" else None
        try:
            identity = _owner_identity(spec, specs, selected_database)
            if identity.fingerprint != keys[spec.id]:
                results.append({"owner": spec.id, "status": "deferred",
                                "reason": "current_inputs_do_not_match_bundle_owner_key"})
                continue
            artifact_dir = owner_cache_directory(_cache_root(None), identity)
            current = build_owner_receipt(spec, identity, root=ROOT)
            expected_blobs = {path: output_blobs[path] for path in spec.outputs}

            def unchanged_inputs() -> None:
                if (_source_commit() != receipt["source_commit"]
                        or _owner_identity(spec, specs, selected_database) != identity):
                    raise CloudGeneratedArtifactError(f"Inputs changed during bundle cache promotion: {spec.id}")
                observed = build_owner_receipt(spec, identity, root=ROOT)
                if {path: blob for path, _raw, blob in observed.outputs} != expected_blobs:
                    raise CloudGeneratedArtifactError(f"Outputs changed during bundle cache promotion: {spec.id}")

            unchanged_inputs()
            with owner_cache_lease(artifact_dir):
                if artifact_dir.exists():
                    cached = verify_owner_artifact(spec, identity, artifact_dir=artifact_dir, root=ROOT)
                    if {path: blob for path, _raw, blob in cached.outputs} != {
                        path: blob for path, _raw, blob in current.outputs
                    }:
                        raise GeneratedOwnerCacheError(f"Bundle contradicts immutable owner cache: {spec.id}")
                    unchanged_inputs()
                else:
                    store_owner_artifact(spec, identity, artifact_dir=artifact_dir, root=ROOT,
                                         before_publish=unchanged_inputs)
            results.append({"owner": spec.id, "status": "promoted",
                            "input_fingerprint": identity.fingerprint, "cache_path": str(artifact_dir)})
        except (GeneratedOwnerCacheError, OSError, ValueError) as exc:
            raise CloudGeneratedArtifactError(f"Bundle cache promotion failed for {spec.id}: {exc}") from exc
    return results


def _projected_bundle_source_fingerprint(bundle: Path, output_blobs: Mapping[str, str]) -> str:
    """Substitute only declared, prevalidated generated outputs before copying."""
    raw = _tooling_run_git(ROOT, "ls-files", "-z")
    paths = sorted(path.decode("utf-8") for path in raw.split(b"\0") if path)
    included = [path for path in paths if not is_generated_report(
        path, bundle / path if path in output_blobs else ROOT / path,
    )]
    if not any(path in output_blobs for path in included):
        return tracked_worktree_source_fingerprint(ROOT)
    existing = [path for path in included if path not in output_blobs]
    blobs = dict(zip(existing, canonical_tracked_blob_oids(ROOT, existing), strict=True))
    return _source_entries_fingerprint([
        (path, output_blobs[path] if path in output_blobs else blobs[path])
        for path in included
    ])


def install_bundle(
    bundle_dir: str,
    expected_commit: str | None,
    *,
    write_receipt: bool = True,
    database: Path | None = None,
) -> dict[str, Any]:
    bundle = Path(bundle_dir).resolve()
    specs = load_manifest()
    expected_outputs = set(all_outputs(specs))
    receipt = _read_bundle_receipt(bundle, expected_outputs, expected_commit)
    outputs = receipt["outputs"]
    current_commit = _source_commit()
    if receipt.get("source_commit") != current_commit:
        raise CloudGeneratedArtifactError(
            "Downloaded cloud bundle does not match the current HEAD"
        )

    # Validate the complete payload and all destinations before changing any
    # output. A late corrupt member must not partially install the bundle.
    output_blobs: dict[str, str] = {}
    for relative in sorted(expected_outputs):
        source = bundle / relative
        if (source.resolve() != bundle / relative
                or not source.is_file() or _sha256(source) != outputs[relative]):
            raise CloudGeneratedArtifactError(
                f"Downloaded cloud output is missing or corrupt: {relative}"
            )
        destination = ROOT / relative
        if destination.resolve() != ROOT.resolve() / relative:
            raise CloudGeneratedArtifactError(f"Downloaded cloud output destination is redirected: {relative}")
        output_blobs[relative] = _git_blob_oid(source, relative)

    if (_source_commit() != current_commit
            or _projected_bundle_source_fingerprint(bundle, output_blobs) != receipt.get("source_tree_fingerprint")):
        raise CloudGeneratedArtifactError("Downloaded cloud bundle does not match the local source tree")

    changed: list[str] = []
    for relative in sorted(expected_outputs):
        source = bundle / relative
        destination = ROOT / relative
        if not destination.is_file() or _git_blob_oid(
            destination, relative
        ) != output_blobs[relative]:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
            changed.append(relative)
    source_fingerprint = tracked_worktree_source_fingerprint(ROOT)
    if source_fingerprint != receipt.get("source_tree_fingerprint"):
        raise CloudGeneratedArtifactError(
            "Downloaded cloud bundle does not match the local source tree"
        )
    if any(_git_blob_oid(ROOT / path, path) != blob for path, blob in output_blobs.items()):
        raise CloudGeneratedArtifactError("Downloaded cloud output changed during installation")
    receipt_path = None
    promotions: list[dict[str, Any]] = []
    if write_receipt:
        promotions = _promote_bundle_owners(specs, receipt, database, output_blobs)
        if (_source_commit() != current_commit
                or tracked_worktree_source_fingerprint(ROOT) != source_fingerprint
                or any(_git_blob_oid(ROOT / path, path) != blob for path, blob in output_blobs.items())):
            raise CloudGeneratedArtifactError("Local source or outputs changed during bundle cache promotion")
        receipt_path, _ = write_finalization_receipt(
            specs,
            database=None,
            root=ROOT,
        )
    return {
        "ok": True,
        "source_commit": receipt["source_commit"],
        "installed_outputs": len(expected_outputs),
        "changed_outputs": changed,
        "finalization_receipt": str(receipt_path) if receipt_path else None,
        "cache_promotions": promotions,
    }


def main() -> int:
    require_supported_python()
    parser = argparse.ArgumentParser(
        description="Run, stage, or install governed cloud-generated artifacts"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    owner = subparsers.add_parser("run-owner")
    owner.add_argument("--owner", required=True)
    owner.add_argument("--stage-dir", required=True)
    owner.add_argument("--db")
    owner.add_argument("--cache-root")
    owner.add_argument("--affected-owners-json")
    owner.add_argument("--force-reason")

    key = subparsers.add_parser("owner-key")
    key.add_argument("--owner", required=True)
    key.add_argument("--db")
    key.add_argument("--cache-root")

    plan_parser = subparsers.add_parser("plan")
    plan_parser.add_argument("--base-ref", required=True)

    subparsers.add_parser("database-key")

    validate_database_parser = subparsers.add_parser("validate-database")
    validate_database_parser.add_argument("--db", required=True)

    compiler_identity = subparsers.add_parser("verify-compiler-identity")
    compiler_identity.add_argument("--base-ref", required=True)

    bundle = subparsers.add_parser("stage-bundle")
    bundle.add_argument("--stage-dir", required=True)
    bundle.add_argument("--require-owner-receipts", action="store_true")

    install = subparsers.add_parser("install-bundle")
    install.add_argument("--bundle-dir", required=True)
    install.add_argument("--expected-commit", required=True)
    install.add_argument("--db", type=Path, help="Validate the pinned database to promote matching database-backed owner keys.")

    download = subparsers.add_parser("download-bundle")
    download.add_argument("--repository", required=True)
    download.add_argument("--expected-commit", required=True)
    download.add_argument("--bundle-dir", required=True)
    download.add_argument("--no-receipt", action="store_true")
    download.add_argument("--db", type=Path, help="Validate the pinned database to promote matching database-backed owner keys.")
    download.add_argument("--wait-seconds", type=int, default=0)

    args = parser.parse_args()
    try:
        if args.command == "run-owner":
            result = run_owner(
                args.owner,
                args.stage_dir,
                args.db,
                args.cache_root,
                args.affected_owners_json,
                args.force_reason,
            )
        elif args.command == "owner-key":
            result = owner_key(args.owner, args.db, args.cache_root)
        elif args.command == "plan":
            result = plan(args.base_ref)
        elif args.command == "database-key":
            result = database_key()
        elif args.command == "validate-database":
            result = validate_database(args.db)
        elif args.command == "verify-compiler-identity":
            result = verify_compiler_identity(args.base_ref)
        elif args.command == "stage-bundle":
            result = stage_bundle(
                args.stage_dir,
                require_owner_receipts=args.require_owner_receipts,
            )
        elif args.command == "download-bundle":
            result = download_bundle(
                repository=args.repository,
                expected_commit=args.expected_commit,
                bundle_dir=args.bundle_dir,
                write_receipt=not args.no_receipt,
                wait_seconds=args.wait_seconds,
                database=args.db,
            )
        else:
            result = install_bundle(args.bundle_dir, args.expected_commit, database=args.db)
    except (
        CloudGeneratedArtifactError,
        GeneratedOwnerCacheError,
        OSError,
        ValueError,
    ) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
