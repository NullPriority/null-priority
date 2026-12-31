from __future__ import annotations

from dataclasses import replace
import gzip
import hashlib
import json
import logging
from pathlib import Path
import tempfile
from typing import Mapping
import zlib

from quorune.carddb import CardDatabase
from quorune.deck import DeckLoader
from quorune.util import stable_json
from scripts.canonical_gzip import canonical_gzip
from scripts.compact_ci_dependencies import (
    DynamicSite,
    Provenance,
    Requirement,
    DependencySourceScope,
    discover_module_requirements,
    index_fixture_ownership,
    load_dependency_manifest,
)
from scripts.generated_artifacts import GeneratorSpec, load_input_groups, load_manifest
from scripts.generated_owner_cache import (
    GeneratedOwnerCacheError,
    OwnerArtifactReceipt,
    OwnerInputIdentity,
    build_owner_receipt,
    owner_cache_directory,
    owner_cache_lease,
    owner_input_identity,
    legacy_owner_cache_root,
    read_owner_receipt,
    repository_owner_cache_root,
    store_owner_artifact,
)
from scripts.source_tree_fingerprint import (
    SOURCE_TREE_FINGERPRINT_ALGORITHM,
    tracked_worktree_source_fingerprint,
)
from scripts.test_shards import load_manifest as load_test_shards


REPORT_SCHEMA_VERSION = 1
PACKED_REPORT_SCHEMA_VERSION = 2
COMPACT_CI_REPORT_PATH = Path("coverage/compact-ci-card-dependencies.json.gz")
COMPACT_CI_REPORT_MARKDOWN_PATH = Path("coverage/compact-ci-card-dependencies.md")


def _policy_text_fingerprint(path: Path) -> str:
    """Bind policy content without depending on checkout line endings."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _declared_requirements(
    module: str,
    site: DynamicSite,
    declaration: Mapping[str, object],
) -> tuple[Requirement, ...]:
    provenance = Provenance(module, site.source, site.symbol, site.line)
    values_by_kind = {
        "card_name": declaration["card_names"],
        "oracle_id": declaration["oracle_ids"],
        "deck_file": declaration["deck_files"],
        "fixture_file": declaration["fixture_files"],
    }
    return tuple(
        Requirement(kind, str(value), "declared", provenance)
        for kind, values in values_by_kind.items()
        for value in values
    )


def _shard_modules(shards: Mapping[str, object]) -> dict[str, tuple[str, ...]]:
    return {
        str(name): tuple(str(module) for module in modules)
        for group in ("primary_shards", "overlay_suites")
        for name, modules in shards[group].items()
    }


def _collect_module_requirements(
    compact_modules: tuple[str, ...],
    *,
    root: Path,
    manifest: Mapping[str, object],
    discovery=None,
) -> tuple[tuple[Requirement, ...], list[DynamicSite], list[str], list[str]]:
    declarations = {
        (str(row["source"]), str(row["symbol"])): row
        for row in manifest["dynamic_requirements"]
    }
    declared_sites = frozenset(declarations)
    used_declarations: set[tuple[str, str]] = set()
    requirements_by_module: dict[str, set[Requirement]] = {}
    unresolved: list[DynamicSite] = []
    discovery_errors: list[str] = []
    sources = DependencySourceScope()
    for module in compact_modules:
        if discovery is None:
            discovered, dynamic_sites, errors = discover_module_requirements(
                module, root=root, sources=sources, declared_sites=declared_sites
            )
        else:
            discovered, dynamic_sites, errors = discovery.discover(module, declared_sites)
        discovery_errors.extend(errors)
        module_requirements = set(discovered)
        for site in dynamic_sites:
            identity = (site.source, site.symbol)
            declaration = declarations.get(identity)
            if declaration is None:
                unresolved.append(site)
                continue
            used_declarations.add(identity)
            module_requirements.update(
                _declared_requirements(module, site, declaration)
            )
        requirements_by_module[module] = module_requirements
    stale_declarations = sorted(
        f"{source}::{symbol}"
        for source, symbol in set(declarations).difference(used_declarations)
    )
    all_requirements = tuple(
        sorted(
            {
                requirement
                for values in requirements_by_module.values()
                for requirement in values
            }
        )
    )
    return all_requirements, unresolved, discovery_errors, stale_declarations


def _resolve_requirements(
    all_requirements: tuple[Requirement, ...],
    *,
    root: Path,
    paths: tuple[Path, ...],
    fixture_set: set[str],
    owners_by_oracle: Mapping[str, list[str]],
) -> tuple[
    dict[tuple[str, str], dict[str, object]],
    list[dict[str, object]],
    list[dict[str, object]],
    list[dict[str, object]],
]:
    from scripts.build_test_database import build_fixture_database

    missing_cards: list[dict[str, object]] = []
    missing_decks: list[dict[str, object]] = []
    missing_fixtures: list[dict[str, object]] = []
    resolutions: dict[tuple[str, str], dict[str, object]] = {}
    attempted: set[tuple[str, str]] = set()
    with tempfile.TemporaryDirectory() as temporary:
        database_path = Path(temporary) / "compact-ci.sqlite3"
        build_fixture_database(list(paths), database_path)
        with CardDatabase(database_path) as database:
            loader = DeckLoader(database)
            for requirement in all_requirements:
                identity = (requirement.kind, requirement.value)
                if identity in attempted:
                    continue
                attempted.add(identity)
                if requirement.kind in ("card_name", "oracle_id"):
                    try:
                        card = (
                            database.lookup(requirement.value, fuzzy=False)
                            if requirement.kind == "card_name"
                            else database.by_oracle_id(requirement.value)
                        )
                    except KeyError as exc:
                        missing_cards.append(
                            {
                                "kind": requirement.kind,
                                "value": requirement.value,
                                "error": str(exc),
                            }
                        )
                    else:
                        resolutions[identity] = {
                            "canonical_name": card.name,
                            "oracle_id": card.oracle_id,
                            "fixture_owners": owners_by_oracle.get(card.oracle_id, []),
                        }
                elif requirement.kind == "deck_file":
                    deck_path = root / requirement.value
                    if not deck_path.is_file():
                        missing_decks.append(
                            {
                                "deck_file": requirement.value,
                                "error": "deck file does not exist",
                            }
                        )
                        continue
                    try:
                        deck = loader.load(deck_path)
                    except (KeyError, ValueError) as exc:
                        missing_decks.append(
                            {
                                "deck_file": requirement.value,
                                "error": str(exc),
                            }
                        )
                    else:
                        resolutions[identity] = {
                            "deck_file": requirement.value,
                            "entries": len(deck.entries),
                        }
                elif requirement.kind == "local_fixture_file":
                    if not (root / requirement.value).is_file():
                        missing_fixtures.append(
                            {
                                "fixture_file": requirement.value,
                                "error": "required local builder fixture is missing",
                            }
                        )
                    else:
                        resolutions[identity] = {"fixture_file": requirement.value}
                elif requirement.kind == "fixture_file":
                    if requirement.value not in fixture_set:
                        missing_fixtures.append(
                            {
                                "fixture_file": requirement.value,
                                "error": (
                                    "required fixture is omitted from the "
                                    "canonical manifest"
                                ),
                            }
                        )
                    else:
                        resolutions[identity] = {"fixture_file": requirement.value}
    return resolutions, missing_cards, missing_decks, missing_fixtures


def _build_shard_closure(
    all_requirements: tuple[Requirement, ...],
    resolutions: Mapping[tuple[str, str], dict[str, object]],
    unresolved: list[DynamicSite],
    shard_modules: Mapping[str, tuple[str, ...]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    requirement_rows = []
    for requirement in all_requirements:
        row = requirement.to_dict()
        row["resolution"] = resolutions.get((requirement.kind, requirement.value))
        requirement_rows.append(row)
    problem_modules = {site.module for site in unresolved} | {
        str(row["provenance"]["module"])
        for row in requirement_rows
        if row["resolution"] is None
    }
    closure_by_shard = [
        {
            "shard": shard,
            "modules": len(modules),
            "closed": not bool(set(modules).intersection(problem_modules)),
            "problem_modules": sorted(set(modules).intersection(problem_modules)),
        }
        for shard, modules in sorted(shard_modules.items())
    ]
    return requirement_rows, closure_by_shard


def build_dependency_report(
    *,
    root: Path,
    manifest_path: Path | None = None,
    shard_path: Path | None = None,
    source_fingerprint: str | None = None,
    discovery=None,
) -> dict[str, object]:
    root = root.resolve()
    if discovery is not None and discovery.root != root:
        raise ValueError("Discovery scope belongs to a different root")
    manifest_path = manifest_path or root / "tests/fixtures/compact-ci-fixtures.json"
    shard_path = shard_path or root / "platform/test-shards.json"
    manifest = load_dependency_manifest(manifest_path, root=root)
    paths = tuple(root / relative for relative in manifest["fixtures"])
    fixture_index = index_fixture_ownership(paths, root=root)
    shards = load_test_shards(shard_path)
    shard_modules = _shard_modules(shards)
    compact_modules = tuple(
        sorted({module for modules in shard_modules.values() for module in modules})
    )
    excluded = {
        str(row["module"]): str(row["reason"])
        for row in manifest["full_database_only"]
    }
    assigned_exclusions = sorted(set(compact_modules).intersection(excluded))
    all_requirements, unresolved, discovery_errors, stale_declarations = (
        _collect_module_requirements(compact_modules, root=root, manifest=manifest, discovery=discovery)
    )
    if not fixture_index["conflicts"]:
        resolutions, missing_cards, missing_decks, missing_fixtures = (
            _resolve_requirements(
                all_requirements,
                root=root,
                paths=paths,
                fixture_set=set(manifest["fixtures"]),
                owners_by_oracle=fixture_index["owners_by_oracle"],
            )
        )
    else:
        resolutions = {}
        missing_cards = []
        missing_decks = []
        missing_fixtures = []

    requirement_rows, closure_by_shard = _build_shard_closure(
        all_requirements, resolutions, unresolved, shard_modules
    )
    closed = not any(
        (
            fixture_index["conflicts"],
            unresolved,
            discovery_errors,
            stale_declarations,
            missing_cards,
            missing_decks,
            missing_fixtures,
            assigned_exclusions,
            any(not row["closed"] for row in closure_by_shard),
        )
    )
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "source_tree_fingerprint_algorithm": SOURCE_TREE_FINGERPRINT_ALGORITHM,
        "source_tree_fingerprint": (
            source_fingerprint or tracked_worktree_source_fingerprint(root)
        ),
        "compact_fixture_manifest": manifest_path.relative_to(root).as_posix(),
        "compact_fixture_manifest_fingerprint": _policy_text_fingerprint(manifest_path),
        "test_shard_manifest": shard_path.relative_to(root).as_posix(),
        "test_shard_fingerprint": _policy_text_fingerprint(shard_path),
        "fixture_count": len(paths),
        "card_count": fixture_index["card_count"],
        "ruling_count": fixture_index["ruling_count"],
        "modules_inspected": len(compact_modules),
        "requirements_discovered": sum(
            requirement.discovery == "static" for requirement in all_requirements
        ),
        "requirements_explicitly_declared": sum(
            requirement.discovery == "declared" for requirement in all_requirements
        ),
        "requirement_provenance": requirement_rows,
        "fixture_ownership": fixture_index["cards"],
        "dynamic_unresolved_requirements": [
            site.to_dict() for site in sorted(unresolved)
        ],
        "missing_cards": sorted(
            missing_cards, key=lambda row: (str(row["kind"]), str(row["value"]))
        ),
        "missing_deck_entries": sorted(
            missing_decks, key=lambda row: str(row["deck_file"])
        ),
        "missing_fixture_requirements": sorted(
            missing_fixtures, key=lambda row: str(row["fixture_file"])
        ),
        "conflicting_fixture_identities": fixture_index["conflicts"],
        "discovery_errors": sorted(set(discovery_errors)),
        "stale_dynamic_declarations": stale_declarations,
        "modules_excluded_as_full_database_only": [
            {"module": module, "reason": reason}
            for module, reason in sorted(excluded.items())
        ],
        "full_database_only_modules_assigned_to_compact_shards": assigned_exclusions,
        "closure_by_shard": closure_by_shard,
        "closed": closed,
    }


def dependency_report_json(report: Mapping[str, object]) -> str:
    """Store shared resolutions once while retaining every requirement row."""
    resolutions: list[Mapping[str, object]] = []
    resolution_indexes: dict[str, int] = {}
    requirements = []
    for row in report["requirement_provenance"]:
        resolution = row["resolution"]
        reference = None
        if resolution is not None:
            key = stable_json(resolution)
            if key not in resolution_indexes:
                resolution_indexes[key] = len(resolutions)
                resolutions.append(resolution)
            reference = resolution_indexes[key]
        requirements.append({**row, "resolution": reference})

    packed = {
        **report,
        "schema_version": PACKED_REPORT_SCHEMA_VERSION,
        "requirement_provenance": requirements,
        "requirement_resolutions": resolutions,
    }
    return stable_json(packed) + "\n"


def dependency_report_bytes(report: Mapping[str, object]) -> bytes:
    """Store the complete packed report as a gzip stream with a fixed header."""
    return canonical_gzip(dependency_report_json(report).encode("utf-8"))


def load_dependency_report(path: Path) -> dict[str, object]:
    """Expand a current compressed report or a historical JSON report."""
    payload = path.read_bytes()
    if path.suffix == ".gz":
        try:
            payload = gzip.decompress(payload)
        except (OSError, EOFError, zlib.error) as exc:
            raise ValueError("Invalid gzip compact dependency report") from exc
    report = json.loads(payload)
    version = report.get("schema_version") if isinstance(report, dict) else None
    if type(version) is not int or version not in {REPORT_SCHEMA_VERSION, PACKED_REPORT_SCHEMA_VERSION}:
        raise ValueError("Unsupported compact dependency report schema")
    if version == REPORT_SCHEMA_VERSION:
        return report

    resolutions = report.pop("requirement_resolutions", None)
    requirements = report.get("requirement_provenance")
    if (not isinstance(resolutions, list) or any(not isinstance(row, dict) for row in resolutions)
            or not isinstance(requirements, list)):
        raise ValueError("Malformed compact dependency report tables")

    expanded = []
    for row in requirements:
        if not isinstance(row, dict) or "resolution" not in row:
            raise ValueError("Malformed compact dependency requirement")
        reference = row["resolution"]
        if reference is not None and (type(reference) is not int or not 0 <= reference < len(resolutions)):
            raise ValueError("Invalid compact dependency resolution reference")
        expanded.append({**row, "resolution": None if reference is None else resolutions[reference]})
    return {**report, "schema_version": REPORT_SCHEMA_VERSION, "requirement_provenance": expanded}


def _dependency_artifact_owner(root: Path) -> tuple[GeneratorSpec, OwnerInputIdentity]:
    manifest = root / "platform/generated-artifacts.json"
    specs = load_manifest(manifest, root=root)
    owner = next(spec for spec in specs if spec.id == "compact-ci-card-dependencies")
    identity = owner_input_identity(
        owner, specs=specs, input_groups=load_input_groups(manifest),
        root=root, database=None,
    )
    return owner, identity


def _dependency_report_receipt(root: Path) -> OwnerArtifactReceipt:
    owner, identity = _dependency_artifact_owner(root)
    return build_owner_receipt(owner, identity, root=root)


def current_dependency_report_receipt(*, root: Path) -> OwnerArtifactReceipt:
    """Bind the current closed report to its source, upstream owners and outputs."""
    report = load_dependency_report(root / COMPACT_CI_REPORT_PATH)
    _require_current_dependency_report(report, root=root)
    return _dependency_report_receipt(root)


def _require_canonical_dependency_report(
    report: Mapping[str, object], *, root: Path,
) -> None:
    _require_current_dependency_report(report, root=root)
    json_output = root / COMPACT_CI_REPORT_PATH
    if (
        json_output.read_bytes() != dependency_report_bytes(report)
        or (root / COMPACT_CI_REPORT_MARKDOWN_PATH).read_text(encoding="utf-8") != report_markdown(report)
    ):
        raise GeneratedOwnerCacheError("Compact dependency report is open or stale")


def store_dependency_artifact(
    report: Mapping[str, object], *, artifact_dir: Path, root: Path,
) -> None:
    """Publish the full audit using the existing generated-owner receipt."""
    _require_canonical_dependency_report(report, root=root)
    owner, identity = _dependency_artifact_owner(root)
    with owner_cache_lease(artifact_dir):
        store_owner_artifact(owner, identity, artifact_dir=artifact_dir, root=root)


def remember_bundled_dependency_artifact(*, root: Path, input_fingerprint: str) -> None:
    """Store the compact report from an already verified cloud bundle."""
    try:
        cache_root = repository_owner_cache_root(root=root)
        owner, identity = _dependency_artifact_owner(root)
        if identity.fingerprint != input_fingerprint:
            return
        artifact_dir = owner_cache_directory(cache_root, identity)
        report = load_dependency_report(root / COMPACT_CI_REPORT_PATH)
        _require_canonical_dependency_report(report, root=root)
        with owner_cache_lease(artifact_dir):
            store_owner_artifact(owner, identity, artifact_dir=artifact_dir, root=root)
    except (OSError, ValueError, GeneratedOwnerCacheError) as exc:
        # The downloaded bundle remains verified even if optional cache storage fails.
        logging.getLogger(__name__).warning("Compact cache was not stored: %s", exc)
        return


def reuse_local_dependency_artifact(*, root: Path) -> dict[str, object] | None:
    try:
        cache_roots = (repository_owner_cache_root(root=root), legacy_owner_cache_root(root=root))
        if not any((cache / "compact-ci-card-dependencies").is_dir() for cache in cache_roots):
            return None
        report = load_dependency_report(root / COMPACT_CI_REPORT_PATH)
        _require_current_dependency_report(report, root=root)
        owner, identity = _dependency_artifact_owner(root)
        current = build_owner_receipt(owner, identity, root=root)
        for cache in cache_roots:
            artifact_dir = owner_cache_directory(cache, identity)
            if artifact_dir.exists() or artifact_dir.is_symlink():
                return _verify_dependency_artifact(artifact_dir=artifact_dir, root=root, current=current)
    except (OSError, ValueError, GeneratedOwnerCacheError) as exc:
        logging.getLogger(__name__).warning("Compact cache cannot be reused; complete audit required: %s", exc)
        return None
    return None


def verify_dependency_artifact(
    *, artifact_dir: Path, root: Path,
) -> dict[str, object]:
    """Verify a trusted producer's compact audit against the current checkout."""
    return _verify_dependency_artifact(
        artifact_dir=artifact_dir, root=root, current=_dependency_report_receipt(root),
    )


def verified_dependency_artifact_receipt(
    *, artifact_dir: Path, root: Path,
) -> OwnerArtifactReceipt:
    """Return the exact receipt that the consumer just verified."""
    current = _dependency_report_receipt(root)
    _verify_dependency_artifact(artifact_dir=artifact_dir, root=root, current=current)
    return current


def _verify_dependency_artifact(
    *, artifact_dir: Path, root: Path, current: OwnerArtifactReceipt,
) -> dict[str, object]:
    receipt = read_owner_receipt(artifact_dir / "_owner_receipt.json")
    current_outputs = tuple((path, oid) for path, _, oid in current.outputs)
    artifact_outputs = tuple((path, oid) for path, _, oid in receipt.outputs)
    if (
        replace(receipt, outputs=current.outputs) != current
        or artifact_outputs != current_outputs
    ):
        raise GeneratedOwnerCacheError("Compact dependency artifact is stale for this checkout")

    for relative, raw_hash, _ in receipt.outputs:
        archive_bytes = (artifact_dir / relative).read_bytes()
        checkout_bytes = (root / relative).read_bytes()
        if (
            hashlib.sha256(archive_bytes).hexdigest() != raw_hash
            or archive_bytes.replace(b"\r\n", b"\n") != checkout_bytes.replace(b"\r\n", b"\n")
        ):
            raise GeneratedOwnerCacheError(f"Compact dependency artifact output is corrupt: {relative}")

    report = load_dependency_report(root / COMPACT_CI_REPORT_PATH)
    _require_current_dependency_report(report, root=root)
    return report


def _require_current_dependency_report(report: object, *, root: Path) -> None:
    if (
        not isinstance(report, Mapping)
        or type(report.get("schema_version")) is not int
        or report["schema_version"] != REPORT_SCHEMA_VERSION
        or report.get("closed") is not True
        or report.get("source_tree_fingerprint_algorithm") != SOURCE_TREE_FINGERPRINT_ALGORITHM
        or report.get("source_tree_fingerprint") != tracked_worktree_source_fingerprint(root)
    ):
        raise GeneratedOwnerCacheError(
            "Compact dependency artifact does not cover the current source tree"
        )


def report_markdown(report: Mapping[str, object]) -> str:
    state = "closed" if report["closed"] else "open"
    lines = [
        "---",
        'title: "Compact CI card dependencies"',
        'status: "generated"',
        (
            'authoritative_source: "tests/fixtures/compact-ci-fixtures.json and '
            'platform/test-shards.json"'
        ),
        f'verified: "{report_fingerprint(report)}"',
        'audience: "maintainers and contributors"',
        'maintenance: "generated"',
        "---",
        "",
        "# Compact CI card dependencies",
        "",
        "This report measures whether every test module assigned to a compact-card",
        "database shard has a statically discovered or explicitly declared card and",
        "deck dependency that resolves through the canonical fixture manifest.",
        "",
        f"Overall closure: **{state}**.",
        "",
        "| Measure | Value |",
        "| --- | ---: |",
        f"| Fixture files | {report['fixture_count']} |",
        f"| Cards | {report['card_count']} |",
        f"| Rulings | {report['ruling_count']} |",
        f"| Modules inspected | {report['modules_inspected']} |",
        f"| Static requirements | {report['requirements_discovered']} |",
        f"| Declared dynamic requirements | {report['requirements_explicitly_declared']} |",
        f"| Unresolved dynamic sites | {len(report['dynamic_unresolved_requirements'])} |",
        f"| Missing cards | {len(report['missing_cards'])} |",
        f"| Missing deck dependencies | {len(report['missing_deck_entries'])} |",
        f"| Fixture identity conflicts | {len(report['conflicting_fixture_identities'])} |",
        "",
        "## Shard closure",
        "",
        "| Shard | Modules | Status |",
        "| --- | ---: | --- |",
    ]
    for row in report["closure_by_shard"]:
        lines.append(
            f"| {row['shard']} | {row['modules']} | "
            f"{'closed' if row['closed'] else 'open'} |"
        )
    lines.extend(
        [
            "",
            "The JSON companion contains canonical identities, fixture owners, source",
            "provenance, unresolved dynamics, and exact missing dependencies.",
            "",
        ]
    )
    return "\n".join(lines)


def report_fingerprint(report: Mapping[str, object]) -> str:
    return hashlib.sha256(
        json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


__all__ = [
    "build_dependency_report",
    "report_fingerprint",
    "report_markdown",
]
