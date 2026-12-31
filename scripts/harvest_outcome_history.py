from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Iterator, Mapping, Sequence

from quorune.util import stable_json_sha256 as _hash
from quorune.work_selection_common import (
    transition_measurement_matches_policy,
    WorkSelectionError,
)
from quorune.work_selection_evidence import (
    ADMISSION_RECOVERY_AFTER,
    ADMISSION_RECOVERY_BEFORE,
    ADMISSION_RECOVERY_IDS,
    admission_recovery_metrics_are_exact,
    non_harvest_entry_metrics_are_valid,
    non_harvest_metrics_are_conservative,
    valid_admission_recovery_ids,
    validate_harvest_forecast_correction,
)
from quorune.work_selection_history_metrics import (
    CATALOG_SNAPSHOT_CHANGE,
    catalog_snapshot_change_matches,
    incomparable_catalog_metrics,
    valid_catalog_snapshot_change,
)
from scripts.tooling_io import (
    read_json as _tooling_read_json,
    run_git as _tooling_run_git,
)


HARVEST_HISTORY_SCHEMA_VERSION = 3
HARVEST_HISTORY_ALGORITHM_VERSION = "semantic-content-fixed-point-v10"
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_PROGRAM_PATH = "coverage/card-program-coverage-commander.json"
_ORACLE_PATH = "coverage/oracle-coverage-commander.json"
_FRONTIER_PATH = "coverage/card-unlock-frontier.json.gz"
_INTERACTIONS_PATH = "coverage/reusable-piece-interactions.json.gz"
_ARCHITECTURE_PATH = "coverage/architecture-audit.json"
_COHORT_MEASUREMENTS_PATH = (
    "coverage/work-selection-cohort-measurements.json"
)
_RULES_SUBSYSTEMS_PATH = "platform/rules-subsystems.json"
_HISTORY_PATH = "coverage/harvest-outcome-history.json"
_SEMANTIC_REPORT_PATHS = (_PROGRAM_PATH, _ORACLE_PATH, _FRONTIER_PATH)
_CARD_DATA_SNAPSHOT_FIELDS = (
    "schema_version",
    "card_count",
    "ruling_count",
    "oracle_source_sha256",
    "rulings_source_sha256",
    "scryfall_oracle_updated_at",
    "scryfall_rulings_updated_at",
)
_SEMANTIC_REPORT_PROJECTION_VERSION = 1
_MAX_SEMANTIC_PROJECTIONS = 1024
_SEMANTIC_PROJECTIONS: ContextVar[dict[tuple[str, str, str, int], str] | None] = (
    ContextVar("harvest_semantic_projections", default=None)
)


class HarvestOutcomeHistoryError(ValueError):
    pass


@contextmanager
def _historical_semantic_projection_scope() -> Iterator[None]:
    """Keep only successful immutable blob projections during one public call."""
    token = _SEMANTIC_PROJECTIONS.set({})
    try:
        yield
    finally:
        _SEMANTIC_PROJECTIONS.reset(token)


def _semantic_report_sha256(
    path: str, raw: bytes, value: Mapping[str, Any]
) -> str:
    del raw
    canonical = dict(value)
    if path in {_PROGRAM_PATH, _ORACLE_PATH}:
        canonical.pop("capability_evidence_fingerprint", None)
        assurance = canonical.get("target_effect_corpus_assurance")
        if isinstance(assurance, Mapping):
            canonical_assurance = dict(assurance)
            canonical_assurance.pop("capability_evidence_fingerprint", None)
            canonical_assurance.pop("fingerprint", None)
            canonical["target_effect_corpus_assurance"] = canonical_assurance
    if path == _FRONTIER_PATH:
        canonical.pop("fingerprint", None)
        snapshot = value.get("card_data_snapshot")
        if not isinstance(snapshot, Mapping):
            raise HarvestOutcomeHistoryError(
                "Card-unlock frontier lacks a content-bound card snapshot"
            )
        canonical["card_data_snapshot"] = {
            key: snapshot[key]
            for key in _CARD_DATA_SNAPSHOT_FIELDS
            if snapshot.get(key) is not None
        }
    return _hash(
        {
            "schema_version": _SEMANTIC_REPORT_PROJECTION_VERSION,
            "report": path,
            "semantic_content": canonical,
        }
    )


def _git(
    root: Path,
    *args: str,
    check: bool = True,
    input_bytes: bytes | None = None,
) -> bytes:
    return _tooling_run_git(
        root,
        *args,
        check=check,
        input_bytes=input_bytes,
        error_factory=lambda _detail: HarvestOutcomeHistoryError(
            "Unable to read immutable harvest provenance from Git"
        ),
    )


def _canonical_commit(root: Path, value: Any, label: str) -> str:
    commit = str(value or "")
    if not _COMMIT.fullmatch(commit):
        raise HarvestOutcomeHistoryError(f"{label} must be a full Git commit")
    resolved = _git(root, "rev-parse", f"{commit}^{{commit}}").decode().strip()
    if resolved != commit:
        raise HarvestOutcomeHistoryError(f"{label} is not canonical")
    return commit


def _durable_main_tip(root: Path) -> str:
    """Resolve the landed main line used by immutable harvest provenance."""

    for reference in (
        "refs/remotes/origin/main",
        "refs/heads/main",
        "refs/remotes/origin/HEAD",
    ):
        completed = _tooling_run_git(
            root,
            "rev-parse",
            "--verify",
            f"{reference}^{{commit}}",
            check=False,
            return_result=True,
        )
        if completed.returncode == 0:
            resolved = completed.stdout.decode().strip()
            if _COMMIT.fullmatch(resolved):
                return resolved
    raise HarvestOutcomeHistoryError(
        "Unable to resolve the durable main line for harvest provenance"
    )


def _require_landed_harvest_head(root: Path, head_commit: str) -> None:
    """Reject feature-only receipt commits that a squash merge can discard."""

    durable_tip = _durable_main_tip(root)
    landed = _tooling_run_git(
        root,
        "merge-base",
        "--is-ancestor",
        head_commit,
        durable_tip,
        check=False,
        return_result=True,
    )
    if landed.returncode != 0:
        raise HarvestOutcomeHistoryError(
            f"Harvest head {head_commit} must be landed on durable main "
            f"{durable_tip}; keep the semantic transition declaration pending "
            "until squash merge"
        )


def _blobs(
    root: Path,
    commit: str,
    paths: Sequence[str],
) -> dict[str, tuple[str, bytes]]:
    requests = tuple(f"{commit}:{path}" for path in paths)
    raw = _git(
        root,
        "cat-file",
        "--batch",
        input_bytes=("\n".join(requests) + "\n").encode("utf-8"),
    )
    cursor = 0
    result: dict[str, tuple[str, bytes]] = {}
    for path in paths:
        header_end = raw.find(b"\n", cursor)
        if header_end < 0:
            raise HarvestOutcomeHistoryError("Git returned an incomplete blob batch")
        header = raw[cursor:header_end].decode("ascii", errors="strict").split()
        if len(header) != 3 or header[1] != "blob" or not _COMMIT.fullmatch(
            header[0]
        ):
            raise HarvestOutcomeHistoryError(
                f"Git returned an invalid harvest blob for {path}"
            )
        size = int(header[2])
        content_start = header_end + 1
        content_end = content_start + size
        if raw[content_end : content_end + 1] != b"\n":
            raise HarvestOutcomeHistoryError("Git returned an incomplete blob body")
        result[path] = (header[0], raw[content_start:content_end])
        cursor = content_end + 1
    if cursor != len(raw):
        raise HarvestOutcomeHistoryError("Git returned unexpected harvest blob data")
    return result


def _json_object(raw: bytes, label: str, *, compressed: bool = False) -> dict:
    from quorune.frontier_storage import unpack_frontier_document

    try:
        payload = gzip.decompress(raw) if compressed else raw
        value = unpack_frontier_document(json.loads(payload)) if compressed else json.loads(payload)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise HarvestOutcomeHistoryError(f"Invalid {label}") from exc
    if not isinstance(value, dict):
        raise HarvestOutcomeHistoryError(f"{label} must be an object")
    return value


def _nonnegative_int(value: Any, label: str) -> int:
    if type(value) is not int or value < 0:
        raise HarvestOutcomeHistoryError(f"{label} must be a nonnegative integer")
    return value


def _status_counts(value: Any, label: str) -> dict[str, int]:
    if not isinstance(value, Mapping):
        raise HarvestOutcomeHistoryError(f"{label} must be an object")
    result: dict[str, int] = {}
    for key, count in value.items():
        result[str(key)] = _nonnegative_int(count, f"{label}.{key}")
    return result


def _architecture_metrics(value: Mapping[str, Any]) -> dict[str, int]:
    architecture = value.get("architecture")
    if not isinstance(architecture, Mapping):
        raise HarvestOutcomeHistoryError("Architecture receipt is malformed")
    try:
        metrics = {
            "commander_engine_logical_lines": architecture["engine"][
                "logical_lines"
            ],
            "direct_game_state_writes": architecture[
                "direct_game_state_write_heuristic"
            ]["count"],
            "unowned_direct_game_state_writes": architecture[
                "direct_game_state_write_ownership"
            ]["unowned_writes"],
            "prohibited_runtime_oracle_text_accesses": architecture[
                "runtime_oracle_text_access"
            ]["prohibited_runtime_interpretation_count"],
            "prohibited_identity_dispatch_count": architecture[
                "card_identity_flow"
            ]["counts"]["prohibited_identity_dispatch_count"],
            "oracle_id_literals": architecture["oracle_id_literals"]["count"],
            "production_logical_lines": architecture["production"][
                "logical_lines"
            ],
        }
    except (KeyError, TypeError) as exc:
        raise HarvestOutcomeHistoryError(
            "Architecture receipt lacks required metrics"
        ) from exc
    return {
        key: _nonnegative_int(count, f"architecture.{key}")
        for key, count in metrics.items()
    }


def _frontier_card_inventory(
    cards: Any, *, commit: str
) -> tuple[
    int,
    dict[str, tuple[str, str, str]],
    dict[tuple[str, str, str], tuple[str, str | None, str, bool]],
]:
    if not isinstance(cards, list):
        raise HarvestOutcomeHistoryError(
            f"Frontier receipt lacks complete cards at commit {commit}"
        )
    exact_abilities = 0
    card_states: dict[str, tuple[str, str, str]] = {}
    ability_carriers: dict[
        tuple[str, str, str], tuple[str, str | None, str, bool]
    ] = {}
    for card in cards:
        if not isinstance(card, Mapping):
            raise HarvestOutcomeHistoryError("Frontier card rows must be objects")
        oracle_id = str(card.get("oracle_id") or "")
        value = card.get("exact_ability_count")
        if not oracle_id or oracle_id in card_states:
            raise HarvestOutcomeHistoryError(
                "Frontier card identities must be unique and nonempty"
            )
        exact_abilities += _nonnegative_int(
            value, "frontier.exact_ability_count"
        )
        card_states[oracle_id] = (
            str(card.get("oracle_ir_status") or ""),
            str(card.get("card_program_status") or ""),
            str(card.get("card_program_trust_basis") or ""),
        )
        raw_abilities = card.get("abilities")
        if not isinstance(raw_abilities, list):
            raise HarvestOutcomeHistoryError(
                "Frontier card abilities must be an array"
            )
        for ability in raw_abilities:
            if not isinstance(ability, Mapping):
                raise HarvestOutcomeHistoryError(
                    "Frontier ability rows must be objects"
                )
            key = (
                oracle_id,
                str(ability.get("face_id") or ""),
                str(ability.get("ability_id") or ""),
            )
            if not all(key) or key in ability_carriers:
                raise HarvestOutcomeHistoryError(
                    "Frontier ability identities must be unique and complete"
                )
            ability_carriers[key] = (
                str(ability.get("status") or ""),
                (
                    str(ability["template_id"])
                    if ability.get("template_id") is not None
                    else None
                ),
                str(ability.get("kind") or ""),
                bool(ability.get("lowerable")),
            )
    return exact_abilities, card_states, ability_carriers


def _receipt_from_reports(
    *,
    commit: str,
    reports: Mapping[str, tuple[str, bytes, dict[str, Any]]],
    shared_blob_receipts: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    program = reports[_PROGRAM_PATH][2]
    oracle = reports[_ORACLE_PATH][2]
    frontier = reports[_FRONTIER_PATH][2]
    interactions = reports[_INTERACTIONS_PATH][2]
    architecture = reports[_ARCHITECTURE_PATH][2]
    program_snapshot = program.get("card_data_snapshot")
    oracle_snapshot = oracle.get("card_data_snapshot")
    frontier_snapshot = frontier.get("card_data_snapshot")
    identity_fields = {
        "schema_version",
        "card_count",
        "oracle_source_sha256",
        "rulings_source_sha256",
        "scryfall_oracle_updated_at",
        "scryfall_rulings_updated_at",
    }
    program_identity = {
        field: program_snapshot.get(field) for field in identity_fields
    } if isinstance(program_snapshot, Mapping) else None
    oracle_identity = {
        field: oracle_snapshot.get(field) for field in identity_fields
    } if isinstance(oracle_snapshot, Mapping) else None
    frontier_identity = {
        field: frontier_snapshot.get(field) for field in identity_fields
    } if isinstance(frontier_snapshot, Mapping) else None
    if (
        not isinstance(program_snapshot, Mapping)
        or not isinstance(oracle_snapshot, Mapping)
        or not isinstance(frontier_snapshot, Mapping)
        or program_identity != oracle_identity
        or program_identity != frontier_identity
        or int(program.get("cards_considered") or -1)
        != int(frontier.get("cards_considered") or -2)
        or program.get("compiler_version") is None
        or not frontier.get("fingerprint")
    ):
        raise HarvestOutcomeHistoryError(
            f"Corpus receipts disagree at commit {commit}"
        )
    exact_abilities, card_states, ability_carriers = _frontier_card_inventory(
        frontier.get("cards"), commit=commit
    )
    program_statuses = _status_counts(
        program.get("status_counts"), "program.status_counts"
    )
    trust_basis = _status_counts(
        program.get("trust_basis_counts"), "program.trust_basis_counts"
    )
    oracle_statuses = _status_counts(
        oracle.get("status_counts"), "oracle.status_counts"
    )
    failures = program.get("failures")
    if not isinstance(failures, list):
        raise HarvestOutcomeHistoryError("Program failures must be an array")
    hard_failures = frontier.get("hard_construction_failures")
    if not isinstance(hard_failures, list):
        raise HarvestOutcomeHistoryError(
            "Frontier hard construction failures must be an array"
        )
    failed_programs = program_statuses.get("failed", len(failures))
    interaction_summary = _status_counts(
        interactions.get("summary"), "interactions.summary"
    )
    return {
        "commit": commit,
        "blobs": {
            path: dict(shared_blob_receipts[path])
            if shared_blob_receipts is not None and path in shared_blob_receipts
            else {
                "git_blob_oid": oid,
                "raw_sha256": hashlib.sha256(raw).hexdigest(),
                "semantic_sha256": _semantic_report_sha256(
                    path, raw, value
                ),
            }
            for path, (oid, raw, value) in sorted(reports.items())
        },
        "frontier_fingerprint": str(frontier["fingerprint"]),
        "compiler_version": str(program["compiler_version"]),
        "card_program_schema_version": int(
            program["card_program_schema_version"]
        ),
        "card_data_snapshot": {
            field: program_snapshot.get(field) for field in sorted(identity_fields)
        },
        "cards_considered": int(program["cards_considered"]),
        "oracle_status_counts": oracle_statuses,
        "card_program_status_counts": program_statuses,
        "card_program_trust_basis_counts": trust_basis,
        "trusted_programs": program_statuses.get("trusted", 0),
        "capability_closed_programs": trust_basis.get("capability_closed", 0),
        "failed_programs": _nonnegative_int(
            failed_programs, "program.failed_programs"
        ),
        "hard_construction_failures": len(hard_failures),
        "oracle_exact_ability_nodes": exact_abilities,
        "card_program_ability_records": _nonnegative_int(
            program.get("ability_programs"), "program.ability_programs"
        ),
        "oracle_material_residuals": _nonnegative_int(
            oracle.get("material_residuals"), "oracle.material_residuals"
        ),
        "card_program_material_residuals": _nonnegative_int(
            program.get("material_residuals"),
            "program.material_residuals",
        ),
        "interaction_assurance": interaction_summary,
        "architecture": _architecture_metrics(architecture),
        "_card_states": card_states,
        "_ability_carriers": ability_carriers,
    }


def _report_specs() -> tuple[tuple[str, bool], ...]:
    return (
        (_PROGRAM_PATH, False),
        (_ORACLE_PATH, False),
        (_FRONTIER_PATH, True),
        (_INTERACTIONS_PATH, True),
        (_ARCHITECTURE_PATH, False),
    )


def _decode_reports(
    blobs: Mapping[str, tuple[str, bytes]],
    *,
    already_decoded: Mapping[str, dict[str, Any]] | None = None,
) -> dict[str, tuple[str, bytes, dict[str, Any]]]:
    reports = {}
    for path, compressed in _report_specs():
        oid, raw = blobs[path]
        value = (
            already_decoded[path]
            if already_decoded is not None and path in already_decoded
            else _json_object(raw, path, compressed=compressed)
        )
        reports[path] = (oid, raw, value)
    return reports


def _receipt(root: Path, commit: str) -> dict[str, Any]:
    paths = tuple(path for path, _compressed in _report_specs())
    return _receipt_from_reports(commit=commit, reports=_decode_reports(_blobs(root, commit, paths)))


def durable_report_blobs(
    root: Path, commit: str, *, base_bundle: Path | None,
) -> dict[str, tuple[str, bytes]]:
    """Read exact Git bytes, or authenticate the complete artifact against the committed ledger."""
    paths = tuple(path for path, _compressed in _report_specs())
    tracked = _git(root, "ls-tree", "-r", "-z", "--name-only", commit, "--", *paths)
    tracked_paths = set(tracked.decode("utf-8").split("\0")) - {""}
    if tracked_paths == set(paths):
        return _blobs(root, commit, paths)

    repository = None
    if base_bundle is None and os.environ.get("HARVEST_HISTORY_BASE_SHA") == commit:
        # A local owner run and the automatic finalizer use the same reader
        # as --base-bundle. The file is evidence only after full verification.
        local_archive = os.environ.get("HARVEST_HISTORY_BASE_BUNDLE")
        if local_archive:
            base_bundle = Path(local_archive)
        else:
            repository = os.environ.get("GITHUB_REPOSITORY")
    if base_bundle is None and not repository:
        raise HarvestOutcomeHistoryError(
            f"Durable-main reports for {commit} require the exact generated bundle"
        )

    from scripts.cloud_generated_artifacts import CloudGeneratedArtifactError, read_bundle_reports

    ledger_raw = _git(root, "show", f"{commit}:{_HISTORY_PATH}")
    ledger = _json_object(ledger_raw, _HISTORY_PATH)
    unsigned = dict(ledger)
    fingerprint = unsigned.pop("fingerprint", None)
    entries = ledger.get("entries")
    non_harvest = ledger.get("non_harvest_transitions")
    if (
        ledger.get("schema_version") != HARVEST_HISTORY_SCHEMA_VERSION
        or ledger.get("algorithm_version") != HARVEST_HISTORY_ALGORITHM_VERSION
        or ledger.get("semantic_outcome_status") != "current"
        or "pending_transition" not in ledger
        or ledger["pending_transition"] is not None
        or fingerprint != _hash(unsigned)
        or not isinstance(entries, list)
        or not entries
        or not isinstance(non_harvest, list)
    ):
        raise HarvestOutcomeHistoryError("Durable-main harvest ledger is malformed or pending")
    try:
        latest = _latest_semantic_receipt(
            [_validate_content_entry(entries[-1])],
            [_validate_non_harvest_content_entry(row) for row in non_harvest],
        )
        expected_blobs = latest["blobs"]
        if tracked_paths:
            tracked_blobs = _blobs(root, commit, sorted(tracked_paths))
            for path, (oid, raw) in tracked_blobs.items():
                expected = expected_blobs[path]
                if (
                    oid != expected["git_blob_oid"]
                    or hashlib.sha256(raw).hexdigest() != expected["raw_sha256"]
                ):
                    raise HarvestOutcomeHistoryError(
                        f"Tracked durable-main report contradicts the committed identity: {path}"
                    )
        expected_hashes = {path: expected_blobs[path]["raw_sha256"] for path in paths}
        expected_hashes[_HISTORY_PATH] = hashlib.sha256(ledger_raw).hexdigest()
        reports = read_bundle_reports(
            root=root,
            expected_commit=commit,
            expected_sha256=expected_hashes,
            archive=base_bundle,
            repository=repository,
        )
        blobs = {}
        for path in paths:
            raw = reports[path]
            oid = _git(root, "hash-object", "--stdin", input_bytes=raw).decode("ascii").strip()
            if oid != expected_blobs[path]["git_blob_oid"]:
                raise HarvestOutcomeHistoryError(
                    f"Generated bundle contradicts the durable-main report identity: {path}"
                )
            blobs[path] = (oid, raw)
    except (KeyError, TypeError, IndexError) as exc:
        raise HarvestOutcomeHistoryError("Durable-main report identities are incomplete") from exc
    except CloudGeneratedArtifactError as exc:
        raise HarvestOutcomeHistoryError(f"Unable to read durable-main generated reports: {exc}") from exc
    return blobs


def _durable_report_receipt(
    root: Path, commit: str, *, base_bundle: Path | None,
) -> dict[str, Any]:
    blobs = durable_report_blobs(root, commit, base_bundle=base_bundle)
    return _receipt_from_reports(commit=commit, reports=_decode_reports(blobs))


def _receipt_pair(
    root: Path, base_commit: str, head_commit: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    paths = tuple(path for path, _compressed in _report_specs())
    base_blobs = _blobs(root, base_commit, paths)
    head_blobs = _blobs(root, head_commit, paths)
    identical = {path for path in paths if base_blobs[path] == head_blobs[path]}
    base_reports = _decode_reports(base_blobs)
    base = _receipt_from_reports(commit=base_commit, reports=base_reports)
    shared_reports = {path: base_reports[path][2] for path in identical}
    shared_receipts = {path: base["blobs"][path] for path in identical}
    del base_reports
    head = _receipt_from_reports(
        commit=head_commit,
        reports=_decode_reports(head_blobs, already_decoded=shared_reports),
        shared_blob_receipts=shared_receipts,
    )
    return base, head


def _worktree_receipt(root: Path) -> dict[str, Any]:
    reports: dict[str, tuple[str, bytes, dict[str, Any]]] = {}
    for path, compressed in _report_specs():
        try:
            raw = (root / path).read_bytes()
        except OSError as exc:
            raise HarvestOutcomeHistoryError(
                f"Current harvest receipt is unavailable: {path}"
            ) from exc
        oid = _git(root, "hash-object", "--stdin", input_bytes=raw).decode().strip()
        if not _COMMIT.fullmatch(oid):
            raise HarvestOutcomeHistoryError(
                f"Current harvest blob identity is invalid: {path}"
            )
        reports[path] = (
            oid,
            raw,
            _json_object(raw, path, compressed=compressed),
        )
    receipt = _receipt_from_reports(commit="", reports=reports)
    receipt.pop("commit", None)
    return receipt


def _provenance_rows(value: Any) -> list[Mapping[str, Any]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise HarvestOutcomeHistoryError("Harvest provenance must be an array")
    rows = list(value)
    if any(not isinstance(row, Mapping) for row in rows):
        raise HarvestOutcomeHistoryError("Harvest provenance rows must be objects")
    return rows


def _public_receipt(receipt: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in receipt.items()
        if not str(key).startswith("_")
    }


def _count_delta(
    base: Mapping[str, int],
    head: Mapping[str, int],
) -> dict[str, int]:
    return {
        key: head.get(key, 0) - base.get(key, 0)
        for key in sorted(set(base) | set(head))
    }


def _transition_metrics(
    base: Mapping[str, Any],
    head: Mapping[str, Any],
) -> dict[str, Any]:
    base_states = base["_card_states"]
    head_states = head["_card_states"]
    if not isinstance(base_states, Mapping) or not isinstance(head_states, Mapping):
        raise HarvestOutcomeHistoryError("Frontier card states are unavailable")
    transition_counts: dict[str, int] = {}
    promoted = 0
    regressed = 0
    for oracle_id in sorted(set(base_states) | set(head_states)):
        before = base_states.get(oracle_id)
        after = head_states.get(oracle_id)
        if before == after:
            continue
        label = f"{before!r}->{after!r}"
        transition_counts[label] = transition_counts.get(label, 0) + 1
        before_executable = before is not None and before[1] == "trusted"
        after_executable = after is not None and after[1] == "trusted"
        if after_executable and not before_executable:
            promoted += 1
        elif before_executable and not after_executable:
            regressed += 1

    base_carriers = base["_ability_carriers"]
    head_carriers = head["_ability_carriers"]
    if not isinstance(base_carriers, Mapping) or not isinstance(
        head_carriers, Mapping
    ):
        raise HarvestOutcomeHistoryError("Frontier ability carriers are unavailable")
    added_carriers = set(head_carriers) - set(base_carriers)
    removed_carriers = set(base_carriers) - set(head_carriers)
    reclassified_carriers = {
        key
        for key in set(base_carriers) & set(head_carriers)
        if base_carriers[key] != head_carriers[key]
    }

    oracle_status_delta = _count_delta(
        base["oracle_status_counts"], head["oracle_status_counts"]
    )
    program_status_delta = _count_delta(
        base["card_program_status_counts"],
        head["card_program_status_counts"],
    )
    exact_card_gain = oracle_status_delta.get("exact", 0)
    trusted_card_gain = (
        head["trusted_programs"] - base["trusted_programs"]
    )
    capability_closed_gain = (
        head["capability_closed_programs"]
        - base["capability_closed_programs"]
    )
    oracle_ability_delta = (
        head["oracle_exact_ability_nodes"]
        - base["oracle_exact_ability_nodes"]
    )
    program_ability_delta = (
        head["card_program_ability_records"]
        - base["card_program_ability_records"]
    )
    oracle_residual_reduction = (
        base["oracle_material_residuals"]
        - head["oracle_material_residuals"]
    )
    program_residual_reduction = (
        base["card_program_material_residuals"]
        - head["card_program_material_residuals"]
    )
    return {
        "actual_complete_card_gain": trusted_card_gain,
        "actual_exact_card_gain": exact_card_gain,
        "actual_trusted_card_gain": trusted_card_gain,
        "actual_capability_closed_card_gain": capability_closed_gain,
        "actual_exact_ability_gain": oracle_ability_delta,
        "actual_material_residual_reduction": program_residual_reduction,
        "actual_material_oracle_residual_reduction": (
            oracle_residual_reduction
        ),
        "actual_material_card_program_residual_reduction": (
            program_residual_reduction
        ),
        "oracle_status_delta": oracle_status_delta,
        "card_program_status_delta": program_status_delta,
        "failed_card_delta": head["failed_programs"] - base["failed_programs"],
        "hard_construction_failure_delta": (
            head["hard_construction_failures"]
            - base["hard_construction_failures"]
        ),
        "oracle_exact_ability_node_delta": oracle_ability_delta,
        "card_program_ability_record_delta": program_ability_delta,
        "executable_trust_transitions": {
            "promoted": promoted,
            "regressed": regressed,
            "by_transition": transition_counts,
        },
        "executable_trust_transition_delta": promoted - regressed,
        "frontier_ability_carrier_delta": {
            "additions": len(added_carriers),
            "removals": len(removed_carriers),
            "reclassifications": len(reclassified_carriers),
        },
        "card_program_structural_carrier_reconciliation": {
            "availability": "aggregate_only",
            "additions": None,
            "removals": None,
            "reclassifications": None,
            "net_ability_record_delta": program_ability_delta,
            "oracle_exact_ability_node_delta": oracle_ability_delta,
            "unresolved_structural_balance": (
                program_ability_delta - oracle_ability_delta
            ),
            "reason": (
                "Historical aggregate receipts retain the net CardProgram "
                "ability-record inventory but not individual structural "
                "carrier records. Addition, removal, and reclassification "
                "counts therefore remain explicitly unknown."
            ),
        },
        "interaction_assurance_delta": _count_delta(
            base["interaction_assurance"], head["interaction_assurance"]
        ),
        "architecture_delta": _count_delta(
            base["architecture"], head["architecture"]
        ),
    }


def _receipt_support_counts(receipt: Mapping[str, Any]) -> dict[str, int]:
    return {
        "oracle_exact_cards": receipt["oracle_status_counts"].get("exact", 0),
        "trusted_card_programs": receipt["trusted_programs"],
        "capability_closed_card_programs": receipt["capability_closed_programs"],
        "oracle_material_residuals": receipt["oracle_material_residuals"],
        "card_program_material_residuals": receipt["card_program_material_residuals"],
        "card_program_ability_records": receipt["card_program_ability_records"],
        "hard_construction_failures": receipt["hard_construction_failures"],
    }


def _worktree_semantic_state(
    root: Path, *, receipt: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if receipt is None:
        receipt = _worktree_receipt(root)
    return {
        "compiler_version": receipt["compiler_version"],
        "card_program_schema_version": receipt["card_program_schema_version"],
        "semantic_receipt_sha256": {
            path: receipt["blobs"][path]["semantic_sha256"]
            for path in _SEMANTIC_REPORT_PATHS
        },
        "support_counts": _receipt_support_counts(receipt),
    }


def validated_semantic_transition_declaration(
    declaration: Any,
) -> dict[str, Any]:
    common_fields = {
        "transition_id",
        "compiler_version",
        "bundle_id",
        "candidate_ids",
        "family_ids",
        "capability_ids",
        "non_harvest_reason",
    }
    fields = set(declaration) if isinstance(declaration, Mapping) else set()
    legacy_prediction = fields == common_fields | {
        "expected_complete_card_gain"
    }
    generated_prediction = fields == common_fields | {"measurement_id"}
    recovery = fields == common_fields | {
        "expected_complete_card_gain", ADMISSION_RECOVERY_IDS,
    }
    catalog_change = fields == common_fields | {
        "expected_complete_card_gain", CATALOG_SNAPSHOT_CHANGE,
    }
    if not isinstance(declaration, Mapping) or not (
        legacy_prediction or generated_prediction or recovery or catalog_change
    ):
        raise HarvestOutcomeHistoryError(
            "Changed semantic support requires one transition declaration"
        )
    transition_id = str(declaration.get("transition_id") or "")
    compiler_version = str(declaration.get("compiler_version") or "")
    bundle_id = declaration.get("bundle_id")
    raw_candidate_ids = declaration.get("candidate_ids")
    raw_family_ids = declaration.get("family_ids")
    raw_capability_ids = declaration.get("capability_ids")
    if not all(
        isinstance(value, list)
        for value in (
            raw_candidate_ids,
            raw_family_ids,
            raw_capability_ids,
        )
    ):
        raise HarvestOutcomeHistoryError(
            "Semantic transition identity fields must be arrays"
        )
    candidate_ids = [str(value) for value in raw_candidate_ids]
    family_ids = [str(value) for value in raw_family_ids]
    capability_ids = [
        str(value) for value in raw_capability_ids
    ]
    expected_gain = declaration.get("expected_complete_card_gain")
    measurement_id = declaration.get("measurement_id")
    non_harvest_reason = declaration.get("non_harvest_reason")
    harvest = (
        isinstance(bundle_id, str)
        and bundle_id.startswith("bundle:")
        and candidate_ids
        and all(candidate_ids)
        and candidate_ids == sorted(set(candidate_ids))
        and family_ids
        and all(family_ids)
        and family_ids == sorted(set(family_ids))
        and capability_ids
        and all(capability_ids)
        and capability_ids == sorted(set(capability_ids))
        and non_harvest_reason is None
        and (
            (
                legacy_prediction
                and (
                    expected_gain is None
                    or (type(expected_gain) is int and expected_gain >= 0)
                )
            )
            or (
                generated_prediction
                and isinstance(measurement_id, str)
                and measurement_id
                == "measurement:" + str(bundle_id).split(":", 1)[-1]
            )
        )
    )
    non_harvest = (
        (
            legacy_prediction
            or recovery and valid_admission_recovery_ids(declaration[ADMISSION_RECOVERY_IDS])
            or catalog_change and valid_catalog_snapshot_change(declaration[CATALOG_SNAPSHOT_CHANGE])
        )
        and bundle_id is None
        and not candidate_ids
        and not family_ids
        and not capability_ids
        and expected_gain is None
        and isinstance(non_harvest_reason, str)
        and len(non_harvest_reason.strip()) >= 20
    )
    if (
        not transition_id
        or not compiler_version.startswith("oracle-ir-v")
        or not (harvest or non_harvest)
    ):
        raise HarvestOutcomeHistoryError(
            "Semantic transition declarations must identify one harvest or "
            "give a precise non-harvest reason"
        )
    return {
        **dict(declaration),
        "candidate_ids": candidate_ids,
        "family_ids": family_ids,
        "capability_ids": capability_ids,
        "outcome_kind": "harvest" if harvest else "non_harvest",
    }


def _pending_transition(
    declaration: Any,
    *,
    current: Mapping[str, Any],
) -> dict[str, Any]:
    validated = validated_semantic_transition_declaration(declaration)
    return {
        **validated,
        "compiler_version": current["compiler_version"],
        "card_program_schema_version": current[
            "card_program_schema_version"
        ],
        "semantic_receipt_sha256": current["semantic_receipt_sha256"],
        "support_counts": current["support_counts"],
        "grants_gameplay_trust": False,
        "resolution": (
            "Generate the complete semantic receipts so the scheduler can "
            "materialize this content-bound outcome in the same feature fixed "
            "point before the selector admits another semantic harvest."
        ),
    }


def _semantic_outcome_state(
    latest_receipt: Mapping[str, Any],
    current: Mapping[str, Any],
    transition_declaration: Any,
) -> tuple[str, dict[str, Any] | None]:
    blobs = latest_receipt.get("blobs")
    current_hashes = current.get("semantic_receipt_sha256")
    if not isinstance(blobs, Mapping) or not isinstance(
        current_hashes, Mapping
    ):
        raise HarvestOutcomeHistoryError(
            "Semantic transition receipts are incomplete"
        )
    latest_hashes: dict[str, str] = {}
    for path in _SEMANTIC_REPORT_PATHS:
        identity = blobs.get(path)
        if not isinstance(identity, Mapping) or not str(
            identity.get("raw_sha256") or ""
        ):
            raise HarvestOutcomeHistoryError(
                "Latest semantic outcome lacks a receipt identity"
            )
        latest_hashes[path] = str(
            identity.get("semantic_sha256") or identity["raw_sha256"]
        )
    semantic_current = latest_hashes == dict(current_hashes)
    if semantic_current:
        if transition_declaration is not None:
            raise HarvestOutcomeHistoryError(
                "Semantic transition declaration is stale after outcome materialization"
            )
        return "current", None
    return (
        "pending",
        _pending_transition(
            transition_declaration,
            current=current,
        ),
    )


_MEASURED_CONTENT_ENTRY_FIELDS = {
    "measurement_id",
    "measurement_probe_id",
    "measurement_receipt_fingerprint",
    "measurement_frontier_fingerprint",
}
def _validated_forecast_correction(value: Any) -> dict[str, Any]:
    try:
        return validate_harvest_forecast_correction(value)
    except WorkSelectionError as exc:
        raise HarvestOutcomeHistoryError(
            "Harvest forecast correction is incomplete or unbounded"
        ) from exc


def _validated_forecast_corrections(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise HarvestOutcomeHistoryError(
            "Harvest forecast corrections must be an array"
        )
    corrections = [_validated_forecast_correction(row) for row in value]
    transition_ids = [row["transition_id"] for row in corrections]
    if transition_ids != sorted(set(transition_ids)):
        raise HarvestOutcomeHistoryError(
            "Harvest forecast corrections must have unique sorted transition IDs"
        )
    return corrections


def _apply_forecast_corrections(
    entries: list[dict[str, Any]], corrections: Any
) -> None:
    validated = _validated_forecast_corrections(corrections)
    by_transition = {row["transition_id"]: row for row in validated}
    content_entries = {
        str(row.get("transition_id") or ""): row
        for row in entries
        if row.get("receipt_identity_kind") == "semantic_content"
    }
    for transition_id, entry in content_entries.items():
        tracked = entry.get("forecast_correction")
        source = by_transition.get(transition_id)
        if tracked is not None and (
            source is None
            or _validated_forecast_correction(tracked) != source
        ):
            raise HarvestOutcomeHistoryError(
                "Tracked harvest forecast correction cannot disappear or mutate"
            )
    for correction in validated:
        transition_id = correction["transition_id"]
        entry = content_entries.get(transition_id)
        if entry is None:
            raise HarvestOutcomeHistoryError(
                "Harvest forecast correction must identify a content-bound outcome"
            )
        try:
            validate_harvest_forecast_correction(correction, outcome=entry)
        except WorkSelectionError as exc:
            raise HarvestOutcomeHistoryError(
                "Harvest forecast correction contradicts its realized outcome"
            ) from exc
        if entry.get("forecast_correction") is None:
            entry["forecast_correction"] = correction
            entry.pop("entry_fingerprint", None)
            entry["entry_fingerprint"] = _hash(entry)


def _receipt_content_fingerprint(receipt: Mapping[str, Any]) -> str:
    blobs = receipt.get("blobs")
    if not isinstance(blobs, Mapping):
        raise HarvestOutcomeHistoryError("Harvest content receipt lacks blobs")
    try:
        identities = {
            path: str(
                blobs[path].get("semantic_sha256")
                or blobs[path]["raw_sha256"]
            )
            for path, _compressed in _report_specs()
        }
    except (KeyError, TypeError) as exc:
        raise HarvestOutcomeHistoryError(
            "Harvest content receipt is incomplete"
        ) from exc
    if any(not value for value in identities.values()):
        raise HarvestOutcomeHistoryError(
            "Harvest content receipt identities are empty"
        )
    return _hash(
        {
            "schema_version": 1,
            "semantic_receipt_sha256": identities,
        }
    )


def _content_public_receipt(receipt: Mapping[str, Any]) -> dict[str, Any]:
    public = _public_receipt(receipt)
    public.pop("commit", None)
    public["content_fingerprint"] = _receipt_content_fingerprint(receipt)
    return public


def _transition_measurement_is_policy_valid(
    repository: Path,
    declaration: Mapping[str, Any],
    measurement: Mapping[str, Any],
) -> bool:
    try:
        catalog = _tooling_read_json(repository / _RULES_SUBSYSTEMS_PATH)
        coverage = catalog["work_selection"]["coverage_family"]
        bundle = next(
            row
            for row in coverage["candidate_bundles"]
            if row.get("bundle_id") == declaration.get("bundle_id")
        )
        return transition_measurement_matches_policy(
            measurement,
            bundle=bundle,
            coverage=coverage,
        )
    except (KeyError, OSError, UnicodeError, json.JSONDecodeError, StopIteration):
        return False


def _transition_measurement_receipt(
    repository: Path,
    declaration: Mapping[str, Any],
) -> dict[str, Any] | None:
    measurement_id = declaration.get("measurement_id")
    if measurement_id is None:
        return None
    path = repository / _COHORT_MEASUREMENTS_PATH
    try:
        artifact = _tooling_read_json(path)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise HarvestOutcomeHistoryError(
            "Generated transition cohort measurement is unavailable"
        ) from exc
    unsigned_artifact = dict(artifact)
    artifact_fingerprint = unsigned_artifact.pop("fingerprint", None)
    rows = artifact.get("transition_measurements")
    if artifact_fingerprint != _hash(unsigned_artifact) or not isinstance(
        rows, list
    ):
        raise HarvestOutcomeHistoryError(
            "Generated transition cohort artifact is malformed"
        )
    matches = []
    for raw in rows:
        if not isinstance(raw, Mapping):
            continue
        measurement = raw.get("measurement")
        if (
            raw.get("transition_id") == declaration.get("transition_id")
            and isinstance(measurement, Mapping)
            and measurement.get("measurement_id") == measurement_id
        ):
            matches.append(dict(raw))
    if len(matches) != 1:
        raise HarvestOutcomeHistoryError(
            "Generated transition cohort measurement is not unique"
        )
    receipt = matches[0]
    unsigned_receipt = dict(receipt)
    receipt_fingerprint = unsigned_receipt.pop("receipt_fingerprint", None)
    measurement = receipt.get("measurement")
    metric_fields = (
        "affected_commander_cards",
        "complete_card_gain",
        "one_additional_blocker_cards",
        "two_additional_blocker_cards",
        "exact_ability_gain",
        "material_residual_reduction",
    )
    if (
        receipt_fingerprint != _hash(unsigned_receipt)
        or not str(receipt.get("frontier_fingerprint") or "")
        or not str(receipt.get("oracle_source_sha256") or "")
        or not isinstance(measurement, Mapping)
        or measurement.get("bundle_id") != declaration.get("bundle_id")
        or measurement.get("grants_gameplay_trust") is not False
        or not str(measurement.get("probe_id") or "")
        or not str(measurement.get("cohort_fingerprint") or "")
        or any(
            type(measurement.get(field)) is not int
            or measurement[field] < 0
            for field in metric_fields
        )
        or not _transition_measurement_is_policy_valid(
            repository,
            declaration,
            measurement,
        )
    ):
        raise HarvestOutcomeHistoryError(
            "Generated transition cohort measurement is invalid"
        )
    return receipt


def _semantic_blob_sha256(
    path: str,
    identity: Mapping[str, Any],
    *,
    repository: Path | None,
) -> str:
    semantic = str(identity.get("semantic_sha256") or "")
    reproject = path in {_PROGRAM_PATH, _ORACLE_PATH} and repository is not None
    if semantic and not reproject:
        return semantic
    raw_sha256 = str(identity.get("raw_sha256") or "")
    if repository is None:
        return raw_sha256
    oid = str(identity.get("git_blob_oid") or "")
    if not _COMMIT.fullmatch(oid):
        raise HarvestOutcomeHistoryError(
            "Historical semantic receipt lacks a canonical Git blob identity"
        )
    projections = _SEMANTIC_PROJECTIONS.get()
    key = None
    if projections is not None:
        try:
            key = (str(Path(repository).resolve()), oid, path, _SEMANTIC_REPORT_PROJECTION_VERSION)
        except (OSError, RuntimeError):
            # Cache identity must not change the existing Git error/fallback path.
            projections = None
    if projections is not None and key is not None and key in projections:
        return projections[key]
    try:
        raw = _git(repository, "cat-file", "blob", oid)
    except HarvestOutcomeHistoryError:
        if semantic:
            return semantic
        raise
    value = _json_object(
        raw,
        path,
        compressed=path in {_FRONTIER_PATH, _INTERACTIONS_PATH},
    )
    projected = _semantic_report_sha256(path, raw, value)
    # Missing-blob fallbacks and failed decoding/projection never enter this
    # cache. Retain only the digest, not the potentially large parsed report.
    if projections is not None and key is not None and len(projections) < _MAX_SEMANTIC_PROJECTIONS:
        projections[key] = projected
    return projected


def _semantic_receipts_match(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    *,
    repository: Path | None = None,
) -> bool:
    try:
        return all(
            _semantic_blob_sha256(
                path,
                left["blobs"][path],
                repository=repository,
            )
            == _semantic_blob_sha256(
                path,
                right["blobs"][path],
                repository=repository,
            )
            for path in _SEMANTIC_REPORT_PATHS
        )
    except (KeyError, TypeError):
        return False


def _content_entry(
    declaration: Mapping[str, Any],
    *,
    base: Mapping[str, Any],
    head: Mapping[str, Any],
    measurement_receipt: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if (
        base["card_data_snapshot"] != head["card_data_snapshot"]
        or base["cards_considered"] != head["cards_considered"]
    ):
        raise HarvestOutcomeHistoryError(
            "Harvest corpus receipts must use one pinned card snapshot"
        )
    expected_gain = declaration.get("expected_complete_card_gain")
    measurement_fields: dict[str, Any] = {}
    if "measurement_id" in declaration:
        if measurement_receipt is None:
            raise HarvestOutcomeHistoryError(
                "Content-bound harvest lacks its generated cohort measurement"
            )
        measurement = measurement_receipt["measurement"]
        expected_gain = measurement["complete_card_gain"]
        measurement_fields = {
            "measurement_id": declaration["measurement_id"],
            "measurement_probe_id": measurement["probe_id"],
            "measurement_receipt_fingerprint": measurement_receipt[
                "receipt_fingerprint"
            ],
            "measurement_frontier_fingerprint": measurement_receipt[
                "frontier_fingerprint"
            ],
        }
    entry = {
        "transition_id": str(declaration["transition_id"]),
        "bundle_id": str(declaration["bundle_id"]),
        "candidate_ids": list(declaration["candidate_ids"]),
        "family_ids": list(declaration["family_ids"]),
        "capability_ids": list(declaration["capability_ids"]),
        "expected_complete_card_gain": expected_gain,
        "expected_complete_card_gain_basis": (
            "generated_transition_cohort"
            if measurement_fields
            else "authoritative_source"
            if expected_gain is not None
            else "not_captured"
        ),
        "receipt_identity_kind": "semantic_content",
        "base_receipt": _content_public_receipt(base),
        "head_receipt": _content_public_receipt(head),
        **measurement_fields,
        **_transition_metrics(base, head),
    }
    entry["entry_fingerprint"] = _hash(entry)
    return entry


def verify_admission_recovery(
    oracle_ids: list[str],
    *,
    base: Mapping[str, Any],
    head: Mapping[str, Any],
    metrics: Mapping[str, Any],
) -> list[str]:
    """Bind a declared recovery to the full base and head card receipts."""
    before = base.get("_card_states")
    after = head.get("_card_states")
    base_carriers = base.get("_ability_carriers")
    if (
        base["card_data_snapshot"] != head["card_data_snapshot"]
        or base["card_program_schema_version"] != head["card_program_schema_version"]
        or not isinstance(before, Mapping)
        or not isinstance(after, Mapping)
        or before.keys() != after.keys()
        or len(before) != base["cards_considered"]
        or len(after) != head["cards_considered"]
        or not isinstance(base_carriers, Mapping)
        or base_carriers != head.get("_ability_carriers")
        or not admission_recovery_metrics_are_exact(metrics, oracle_ids)
    ):
        raise HarvestOutcomeHistoryError(
            "Admission recovery requires one pinned roster and unchanged ability and failure counts"
        )
    changed = {oracle_id for oracle_id in before if before[oracle_id] != after[oracle_id]}
    if changed != set(oracle_ids) or any(
        before[oracle_id] != ADMISSION_RECOVERY_BEFORE
        or after[oracle_id] != ADMISSION_RECOVERY_AFTER
        for oracle_id in changed
    ):
        raise HarvestOutcomeHistoryError(
            "Admission recovery must match exactly the declared existing exact programs"
        )
    return list(oracle_ids)


def _non_harvest_content_entry(
    declaration: Mapping[str, Any],
    *,
    base: Mapping[str, Any],
    head: Mapping[str, Any],
) -> dict[str, Any]:
    if (
        declaration.get("outcome_kind") != "non_harvest"
        or declaration.get("compiler_version") != head.get("compiler_version")
    ):
        raise HarvestOutcomeHistoryError(
            "Non-harvest semantic transition identity is inconsistent"
        )
    scope: dict[str, Any] = {}
    if CATALOG_SNAPSHOT_CHANGE in declaration:
        change = declaration[CATALOG_SNAPSHOT_CHANGE]
        if not catalog_snapshot_change_matches(change, base, head):
            raise HarvestOutcomeHistoryError(
                "Catalog transition must match both pinned source identities"
            )
        scope[CATALOG_SNAPSHOT_CHANGE] = change
        metrics = incomparable_catalog_metrics()
    else:
        if (
            base["card_data_snapshot"] != head["card_data_snapshot"]
            or base["cards_considered"] != head["cards_considered"]
        ):
            raise HarvestOutcomeHistoryError(
                "Non-harvest semantic transition identity is inconsistent"
            )
        metrics = _transition_metrics(base, head)
        if ADMISSION_RECOVERY_IDS in declaration:
            scope[ADMISSION_RECOVERY_IDS] = verify_admission_recovery(
                declaration[ADMISSION_RECOVERY_IDS], base=base, head=head, metrics=metrics,
            )
        elif not non_harvest_metrics_are_conservative(metrics):
            raise HarvestOutcomeHistoryError(
                "A non-harvest transition cannot increase card support or failures"
            )
    entry = {
        "transition_id": str(declaration["transition_id"]),
        "compiler_version": str(declaration["compiler_version"]),
        "bundle_id": None,
        "candidate_ids": [],
        "family_ids": [],
        "capability_ids": [],
        "expected_complete_card_gain": None,
        "non_harvest_reason": str(declaration["non_harvest_reason"]),
        "outcome_kind": "non_harvest",
        "receipt_identity_kind": "semantic_content",
        "base_receipt": _content_public_receipt(base),
        "head_receipt": _content_public_receipt(head),
        **scope,
        **metrics,
    }
    entry["entry_fingerprint"] = _hash(entry)
    return entry


def _validate_non_harvest_content_entry(entry: Any) -> dict[str, Any]:
    if not isinstance(entry, Mapping):
        raise HarvestOutcomeHistoryError(
            "Content-bound non-harvest transition must be an object"
        )
    candidate = dict(entry)
    fingerprint = candidate.pop("entry_fingerprint", None)
    base = candidate.get("base_receipt")
    head = candidate.get("head_receipt")
    if (
        fingerprint != _hash(candidate)
        or candidate.get("receipt_identity_kind") != "semantic_content"
        or candidate.get("outcome_kind") != "non_harvest"
        or not str(candidate.get("transition_id") or "")
        or candidate.get("compiler_version")
        != (head.get("compiler_version") if isinstance(head, Mapping) else None)
        or candidate.get("bundle_id") is not None
        or candidate.get("candidate_ids") != []
        or candidate.get("family_ids") != []
        or candidate.get("capability_ids") != []
        or candidate.get("expected_complete_card_gain") is not None
        or not isinstance(candidate.get("non_harvest_reason"), str)
        or len(candidate["non_harvest_reason"].strip()) < 20
        or not isinstance(base, Mapping)
        or not isinstance(head, Mapping)
        or "commit" in base
        or "commit" in head
        or base.get("content_fingerprint")
        != _receipt_content_fingerprint(base)
        or head.get("content_fingerprint")
        != _receipt_content_fingerprint(head)
        or base.get("content_fingerprint") == head.get("content_fingerprint")
        or not non_harvest_entry_metrics_are_valid(candidate)
    ):
        raise HarvestOutcomeHistoryError(
            "Content-bound non-harvest transition is malformed"
        )
    return dict(entry)


def _validate_content_entry(
    entry: Any,
) -> dict[str, Any]:
    if not isinstance(entry, Mapping):
        raise HarvestOutcomeHistoryError(
            "Content-bound harvest outcome must be an object"
        )
    candidate = dict(entry)
    fingerprint = candidate.pop("entry_fingerprint", None)
    base = candidate.get("base_receipt")
    head = candidate.get("head_receipt")
    measured_fields = set(candidate).intersection(
        _MEASURED_CONTENT_ENTRY_FIELDS
    )
    if (
        set(entry) != set(candidate) | {"entry_fingerprint"}
        or fingerprint != _hash(candidate)
        or candidate.get("receipt_identity_kind") != "semantic_content"
        or not str(candidate.get("transition_id") or "")
        or not isinstance(base, Mapping)
        or not isinstance(head, Mapping)
        or "commit" in base
        or "commit" in head
        or base.get("content_fingerprint")
        != _receipt_content_fingerprint(base)
        or head.get("content_fingerprint")
        != _receipt_content_fingerprint(head)
        or measured_fields not in (set(), _MEASURED_CONTENT_ENTRY_FIELDS)
        or (
            measured_fields
            and (
                candidate.get("expected_complete_card_gain_basis")
                != "generated_transition_cohort"
                or not str(candidate.get("measurement_id") or "")
                or not str(candidate.get("measurement_probe_id") or "")
                or not str(
                    candidate.get("measurement_receipt_fingerprint") or ""
                )
                or not str(
                    candidate.get("measurement_frontier_fingerprint") or ""
                )
            )
        )
    ):
        raise HarvestOutcomeHistoryError(
            "Content-bound harvest outcome is malformed"
        )
    correction = candidate.get("forecast_correction")
    if correction is not None:
        validated_correction = _validated_forecast_correction(correction)
        if validated_correction["transition_id"] != candidate["transition_id"]:
            raise HarvestOutcomeHistoryError(
                "Harvest forecast correction transition is inconsistent"
            )
    return dict(entry)


def _read_tracked_history(repository: Path) -> Mapping[str, Any]:
    try:
        value = _tooling_read_json(repository / _HISTORY_PATH)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    if not isinstance(value, dict):
        raise HarvestOutcomeHistoryError("Tracked harvest outcome history must be an object")
    return value


def _tracked_content_entries(
    repository: Path,
    *,
    legacy_entries: Sequence[Mapping[str, Any]],
    history: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    value = _read_tracked_history(repository) if history is None else history
    if value.get("schema_version") != HARVEST_HISTORY_SCHEMA_VERSION:
        return []
    rows = value.get("entries")
    if not isinstance(rows, list) or len(rows) < len(legacy_entries):
        raise HarvestOutcomeHistoryError(
            "Tracked content-bound harvest history is truncated"
        )
    content_rows = rows[len(legacy_entries) :]
    result: list[dict[str, Any]] = []
    for row in content_rows:
        validated = _validate_content_entry(row)
        result.append(validated)
    return result


def _superseded_non_harvest_ids(
    rows: Sequence[Mapping[str, Any]], *, latest: Mapping[str, Any],
    durable: Mapping[str, Any], checkpoint: Mapping[str, Any],
    landed_ids: set[str], repository: Path | None = None,
) -> set[str]:
    """Authenticate an unpublished proposal chain against Git and durable main."""
    if _semantic_receipts_match(latest, durable, repository=repository):
        return set()
    if not _semantic_receipts_match(latest, checkpoint, repository=repository):
        raise HarvestOutcomeHistoryError("Unpublished non-harvest head does not match its source checkpoint")
    cursor = latest
    superseded: set[str] = set()
    for raw in reversed(rows):
        row = _validate_non_harvest_content_entry(raw)
        if not _semantic_receipts_match(row["head_receipt"], cursor, repository=repository):
            continue
        if row["transition_id"] in landed_ids:
            break
        superseded.add(row["transition_id"])
        cursor = row["base_receipt"]
        if _semantic_receipts_match(cursor, durable, repository=repository):
            return superseded
    raise HarvestOutcomeHistoryError("Non-harvest transition base does not match durable main")


def _non_harvest_transition_base(
    repository: Path, *, latest: Mapping[str, Any], durable: Mapping[str, Any],
    rows: list[dict[str, Any]], checkpoint_bundle: Path | None = None,
) -> Mapping[str, Any]:
    if _semantic_receipts_match(latest, durable, repository=repository):
        return durable
    tip = _durable_main_tip(repository)
    history = _json_object(_git(repository, "show", f"{tip}:coverage/harvest-outcome-history.json"),
                           "coverage/harvest-outcome-history.json")
    unsigned = dict(history)
    fingerprint = unsigned.pop("fingerprint", None)
    if history.get("schema_version") != HARVEST_HISTORY_SCHEMA_VERSION or fingerprint != _hash(unsigned):
        raise HarvestOutcomeHistoryError("Durable non-harvest history is malformed")
    landed = history.get("non_harvest_transitions")
    if not isinstance(landed, list):
        raise HarvestOutcomeHistoryError("Durable non-harvest history is malformed")
    landed_ids = {_validate_non_harvest_content_entry(row)["transition_id"] for row in landed}
    head = _git(repository, "rev-parse", "HEAD").decode().strip()
    paths = tuple(path for path, _compressed in _report_specs())
    tracked = _git(repository, "ls-tree", "-r", "-z", "--name-only", head, "--", *paths)
    tracked_paths = set(tracked.decode("utf-8").split("\0")) - {""}
    if tracked_paths == set(paths):
        checkpoint = _receipt(repository, head)
    elif checkpoint_bundle is not None:
        checkpoint = _durable_report_receipt(
            repository, head, base_bundle=checkpoint_bundle,
        )
    else:
        raise HarvestOutcomeHistoryError(
            f"Non-harvest checkpoint reports for {head} are untracked "
            "(storage: artifact); supply an exact-HEAD bundle to supersede "
            "unpublished non-harvest proposals"
        )
    superseded = _superseded_non_harvest_ids(rows, latest=latest, durable=durable,
        checkpoint=checkpoint, landed_ids=landed_ids, repository=repository)
    rows[:] = [row for row in rows if row["transition_id"] not in superseded]
    return durable


def _latest_semantic_receipt(
    entries: Sequence[Mapping[str, Any]],
    non_harvest_transitions: Sequence[Mapping[str, Any]],
    *,
    repository: Path | None = None,
) -> Mapping[str, Any]:
    latest = entries[-1]["head_receipt"]
    for transition in non_harvest_transitions:
        if _semantic_receipts_match(
            transition["base_receipt"],
            latest,
            repository=repository,
        ):
            latest = transition["head_receipt"]
    return latest


def _require_unused_transition_id(
    transition_id: str, records: Sequence[Mapping[str, Any]],
) -> None:
    if any(row.get("transition_id") == transition_id for row in records):
        raise HarvestOutcomeHistoryError("Semantic transition identity has already been materialized")


@_historical_semantic_projection_scope()
def validate_semantic_transition_source_identity(
    declaration: Mapping[str, Any],
    materialized_history: Mapping[str, Any],
    *,
    repository: Path | None = None,
) -> None:
    """Reject a relabelled recorded identity without requiring a new census."""

    validated = validated_semantic_transition_declaration(declaration)
    entries = materialized_history.get("entries", ())
    non_harvest = materialized_history.get("non_harvest_transitions", ())
    if not entries:
        return
    candidates = entries if validated["outcome_kind"] == "harvest" else non_harvest
    if candidates:
        recorded = candidates[-1]
        version = recorded.get("compiler_version") or recorded.get("head_receipt", {}).get("compiler_version")
        if recorded["transition_id"] == validated["transition_id"] and version == validated["compiler_version"]:
            if (validated["outcome_kind"] == "non_harvest"
                    and recorded["non_harvest_reason"] != validated["non_harvest_reason"]):
                raise HarvestOutcomeHistoryError(
                    "Recorded non-harvest rationale is immutable; retain it "
                    "or declare a new compiler transition"
                )
            if recorded.get(ADMISSION_RECOVERY_IDS) != validated.get(ADMISSION_RECOVERY_IDS):
                raise HarvestOutcomeHistoryError("Recorded admission recovery scope is immutable")
            if recorded.get(CATALOG_SNAPSHOT_CHANGE) != validated.get(CATALOG_SNAPSHOT_CHANGE):
                raise HarvestOutcomeHistoryError("Recorded catalog transition scope is immutable")
            return
    last_harvest = entries[-1]
    transition_id = validated["transition_id"]
    amending_unlanded_harvest = (
        repository is not None
        and last_harvest.get("receipt_identity_kind") == "semantic_content"
        and last_harvest.get("transition_id") == transition_id
        and (
            _declaration_revises_unlanded_content_entry(validated, last_harvest)
            or _declares_unlanded_reclassification(validated, last_harvest)
        )
        and not _content_transition_is_landed(repository, transition_id)
    )
    earlier_entries = entries[:-1] if amending_unlanded_harvest else entries
    _require_unused_transition_id(transition_id, (*earlier_entries, *non_harvest))
    if amending_unlanded_harvest:
        return
    latest = _latest_semantic_receipt(entries, non_harvest, repository=repository)
    if latest["compiler_version"] != validated["compiler_version"]:
        # A new source identity is legitimate before its corpus is generated.
        return
    raise HarvestOutcomeHistoryError(
        "Compiler identity is already recorded; retain its stable semantic "
        "transition ID when amending the same transition"
    )


def _pending_non_harvest_declaration(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, Mapping) or value.get("outcome_kind") != "non_harvest":
        return None
    fields = {
        "transition_id",
        "compiler_version",
        "bundle_id",
        "candidate_ids",
        "family_ids",
        "capability_ids",
        "expected_complete_card_gain",
        "non_harvest_reason",
    }
    fields.update(value.keys() & {ADMISSION_RECOVERY_IDS, CATALOG_SNAPSHOT_CHANGE})
    try:
        return validated_semantic_transition_declaration(
            {field: value.get(field) for field in fields}
        )
    except HarvestOutcomeHistoryError:
        return None


def _pending_matches_receipt(
    pending: Mapping[str, Any],
    receipt: Mapping[str, Any],
) -> bool:
    hashes = pending.get("semantic_receipt_sha256")
    counts = pending.get("support_counts")
    if not isinstance(hashes, Mapping) or not isinstance(counts, Mapping):
        return False
    expected_hashes = {
        path: receipt["blobs"][path].get("semantic_sha256")
        or receipt["blobs"][path]["raw_sha256"]
        for path in _SEMANTIC_REPORT_PATHS
    }
    expected_counts = _receipt_support_counts(receipt)
    return bool(
        pending.get("compiler_version") == receipt.get("compiler_version")
        and dict(hashes) == expected_hashes
        and dict(counts) == expected_counts
    )


def _tracked_non_harvest_transitions(
    repository: Path,
    *,
    entries: Sequence[Mapping[str, Any]],
    history: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    value = _read_tracked_history(repository) if history is None else history
    rows = value.get("non_harvest_transitions", [])
    if not isinstance(rows, list):
        raise HarvestOutcomeHistoryError(
            "Tracked non-harvest transition history is malformed"
        )
    result = [_validate_non_harvest_content_entry(row) for row in rows]
    transition_ids = [row["transition_id"] for row in result]
    if len(transition_ids) != len(set(transition_ids)):
        raise HarvestOutcomeHistoryError(
            "Tracked non-harvest transition identities must be unique"
        )
    pending = _pending_non_harvest_declaration(value.get("pending_transition"))
    if pending is None or pending["transition_id"] in set(transition_ids):
        return result
    durable = _receipt(repository, _durable_main_tip(repository))
    if not _pending_matches_receipt(value["pending_transition"], durable):
        return result
    base = _latest_semantic_receipt(
        entries,
        result,
        repository=repository,
    )
    durable_commit = _durable_main_tip(repository)
    parent = _git(repository, "rev-parse", f"{durable_commit}^").decode().strip()
    full_base = _receipt(repository, parent)
    if (
        _receipt_content_fingerprint(full_base)
        != base.get("content_fingerprint")
    ):
        raise HarvestOutcomeHistoryError(
            "Pending non-harvest transition base receipt is unavailable"
        )
    result.append(
        _non_harvest_content_entry(
            pending,
            base=full_base,
            head=durable,
        )
    )
    return result


def _declaration_matches_content_entry(
    declaration: Mapping[str, Any], entry: Mapping[str, Any]
) -> bool:
    return (
        declaration.get("compiler_version")
        == entry.get("head_receipt", {}).get("compiler_version")
        and all(
        declaration.get(field) == entry.get(field)
        for field in (
            "transition_id",
            "bundle_id",
            "candidate_ids",
            "family_ids",
            "capability_ids",
        )
        )
        and (
            declaration.get("measurement_id")
            == entry.get("measurement_id")
            if "measurement_id" in declaration
            else declaration.get("expected_complete_card_gain")
            == entry.get("expected_complete_card_gain")
        )
    )


def _declaration_revises_unlanded_content_entry(
    declaration: Mapping[str, Any], entry: Mapping[str, Any]
) -> bool:
    """Match the immutable identity of one still-unlanded correction."""

    return (
        declaration.get("outcome_kind") == "harvest"
        and all(
            declaration.get(field) == entry.get(field)
            for field in (
                "bundle_id",
                "candidate_ids",
            )
        )
    )


def _declaration_upgrades_legacy_measurement(
    declaration: Mapping[str, Any], entry: Mapping[str, Any]
) -> bool:
    """Allow a measured forecast for the identical unmerged legacy identity."""
    bundle = entry.get("bundle_id")
    return bool(
        declaration.get("outcome_kind") == "harvest"
        and isinstance(bundle, str)
        and bundle.startswith("bundle:")
        and "measurement_id" not in entry
        and entry.get("expected_complete_card_gain_basis") == "authoritative_source"
        and declaration.get("measurement_id") == "measurement:" + bundle.split(":", 1)[1]
        and _declaration_matches_content_entry({**declaration, "measurement_id": None}, entry)
    )


def _replace_unlanded_content_entry(
    entry: Mapping[str, Any],
    *,
    declaration: Mapping[str, Any],
    base: Mapping[str, Any],
    head: Mapping[str, Any],
    repository: Path | None = None,
    measurement_receipt: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Replace one corrected, still-unlanded semantic transition."""

    validated = _validate_content_entry(entry)
    if (
        validated.get("receipt_identity_kind") != "semantic_content"
        or not _declaration_revises_unlanded_content_entry(
            declaration,
            validated,
        )
    ):
        return None
    if declaration.get('compiler_version') != head.get('compiler_version'):
        raise HarvestOutcomeHistoryError(
            'Corrected harvest compiler version does not match its head receipt'
        )
    if not _semantic_receipts_match(
        validated["base_receipt"],
        base,
        repository=repository,
    ):
        raise HarvestOutcomeHistoryError(
            "Corrected harvest transition no longer starts from durable main"
        )
    return _content_entry(
        declaration,
        base=base,
        head=head,
        measurement_receipt=measurement_receipt,
    )


def _declares_unlanded_reclassification(
    declaration: Mapping[str, Any], entry: Mapping[str, Any],
) -> bool:
    return (
        declaration.get("outcome_kind") == "non_harvest"
        and declaration.get("transition_id") == entry.get("transition_id")
        and (
            declaration.get("compiler_version") == entry.get("head_receipt", {}).get("compiler_version")
            or CATALOG_SNAPSHOT_CHANGE in declaration
        )
    )


def _reclassify_unlanded_content_entry(
    entry: Mapping[str, Any],
    *,
    declaration: Mapping[str, Any],
    base: Mapping[str, Any],
    head: Mapping[str, Any],
    repository: Path | None = None,
) -> dict[str, Any] | None:
    """Replace one unpublished harvest receipt with a conservative correction."""

    validated = _validate_content_entry(entry)
    if (
        validated.get("receipt_identity_kind") != "semantic_content"
        or not _declares_unlanded_reclassification(declaration, validated)
    ):
        return None
    if not _semantic_receipts_match(
        validated["base_receipt"],
        base,
        repository=repository,
    ):
        raise HarvestOutcomeHistoryError(
            "Corrected non-harvest transition no longer starts from durable main"
        )
    return _non_harvest_content_entry(
        declaration,
        base=base,
        head=head,
    )


def _refresh_content_entry(
    entry: Mapping[str, Any],
    *,
    declaration: Mapping[str, Any],
    head: Mapping[str, Any],
    repository: Path | None = None,
    measurement_receipt: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    validated = _validate_content_entry(entry)
    if not _declaration_matches_content_entry(declaration, validated):
        raise HarvestOutcomeHistoryError(
            "Only the matching content-bound transition can be refreshed"
        )
    if not _semantic_receipts_match(
        validated["head_receipt"],
        head,
        repository=repository,
    ):
        raise HarvestOutcomeHistoryError(
            "A semantic content change requires a new harvest outcome"
        )
    base = validated["base_receipt"]
    refreshed = {
        **validated,
        "head_receipt": _content_public_receipt(head),
        "interaction_assurance_delta": _count_delta(
            base["interaction_assurance"], head["interaction_assurance"]
        ),
        "architecture_delta": _count_delta(
            base["architecture"], head["architecture"]
        ),
    }
    if "measurement_id" in declaration and measurement_receipt is not None:
        measurement = measurement_receipt["measurement"]
        refreshed.update(
            {
                "expected_complete_card_gain": measurement[
                    "complete_card_gain"
                ],
                "measurement_id": declaration["measurement_id"],
                "measurement_probe_id": measurement["probe_id"],
                "measurement_receipt_fingerprint": measurement_receipt[
                    "receipt_fingerprint"
                ],
                "measurement_frontier_fingerprint": measurement_receipt[
                    "frontier_fingerprint"
                ],
            }
        )
    refreshed.pop("entry_fingerprint", None)
    refreshed["entry_fingerprint"] = _hash(refreshed)
    return refreshed


def _content_transition_is_landed(
    repository: Path, transition_id: str
) -> bool:
    durable_tip = _durable_main_tip(repository)
    completed = _tooling_run_git(
        repository,
        "show",
        f"{durable_tip}:coverage/harvest-outcome-history.json",
        check=False,
        return_result=True,
    )
    if completed.returncode != 0:
        return False
    try:
        value = json.loads(completed.stdout)
    except (UnicodeError, json.JSONDecodeError):
        return False
    entries = value.get("entries") if isinstance(value, Mapping) else None
    return isinstance(entries, list) and any(
        isinstance(row, Mapping)
        and row.get("receipt_identity_kind") == "semantic_content"
        and row.get("transition_id") == transition_id
        for row in entries
    )


def _tracked_legacy_entries(
    repository: Path,
    provenance_rows: Sequence[Mapping[str, Any]],
    *,
    history: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    value = _read_tracked_history(repository) if history is None else history
    if value.get("schema_version") != HARVEST_HISTORY_SCHEMA_VERSION:
        return []
    unsigned = dict(value)
    fingerprint = unsigned.pop("fingerprint", None)
    if fingerprint != _hash(unsigned):
        raise HarvestOutcomeHistoryError(
            "Tracked harvest outcome history fingerprint is stale"
        )
    entries = value.get("entries")
    if not isinstance(entries, list) or len(entries) < len(provenance_rows):
        raise HarvestOutcomeHistoryError(
            "Tracked legacy harvest outcome history is truncated"
        )
    result: list[dict[str, Any]] = []
    for source, entry in zip(
        provenance_rows,
        entries[: len(provenance_rows)],
        strict=True,
    ):
        if (
            not isinstance(entry, Mapping)
            or entry.get("receipt_identity_kind") is not None
            or entry.get("bundle_id") != source.get("bundle_id")
            or entry.get("candidate_ids") != source.get("candidate_ids")
            or entry.get("expected_complete_card_gain")
            != source.get("expected_complete_card_gain")
        ):
            raise HarvestOutcomeHistoryError(
                "Tracked legacy harvest outcome contradicts its provenance"
            )
        result.append(dict(entry))
    return result


def _build_legacy_entries(
    repository: Path,
    provenance_rows: Sequence[Mapping[str, Any]],
    cached_legacy_entries: Sequence[dict[str, Any]],
    receipt_fn: Any,
) -> list[dict[str, Any]]:
    expected = {
        "bundle_id",
        "candidate_ids",
        "expected_complete_card_gain",
        "base_commit",
        "head_commit",
    }
    seen_bundles: set[str] = set()
    entries: list[dict[str, Any]] = []
    for index, row in enumerate(provenance_rows):
        if set(row) != expected:
            raise HarvestOutcomeHistoryError(
                f"Harvest provenance row {index} has an invalid shape"
            )
        bundle_id = str(row.get("bundle_id") or "")
        candidate_ids = [str(value) for value in row.get("candidate_ids", [])]
        expected_gain = row.get("expected_complete_card_gain")
        if (
            not bundle_id.startswith("bundle:")
            or bundle_id in seen_bundles
            or not candidate_ids
            or candidate_ids != sorted(set(candidate_ids))
            or (
                expected_gain is not None
                and (type(expected_gain) is not int or expected_gain < 0)
            )
        ):
            raise HarvestOutcomeHistoryError(
                "Harvest provenance identity and prediction fields are invalid"
            )
        seen_bundles.add(bundle_id)
        if cached_legacy_entries:
            for field in ("base_commit", "head_commit"):
                if _COMMIT.fullmatch(str(row.get(field) or "")) is None:
                    raise HarvestOutcomeHistoryError(
                        f"{field} must be a full Git commit"
                    )
            entries.append(cached_legacy_entries[index])
            continue
        base_commit = _canonical_commit(
            repository, row.get("base_commit"), "base_commit"
        )
        head_commit = _canonical_commit(
            repository, row.get("head_commit"), "head_commit"
        )
        _require_landed_harvest_head(repository, head_commit)
        ancestor = _tooling_run_git(
            repository,
            "merge-base",
            "--is-ancestor",
            base_commit,
            head_commit,
            check=False,
            return_result=True,
        )
        if ancestor.returncode != 0 or base_commit == head_commit:
            raise HarvestOutcomeHistoryError(
                "Harvest base must be a strict ancestor of its head"
            )
        base = receipt_fn(base_commit)
        head = receipt_fn(head_commit)
        if (
            base["card_data_snapshot"] != head["card_data_snapshot"]
            or base["cards_considered"] != head["cards_considered"]
        ):
            raise HarvestOutcomeHistoryError(
                "Harvest corpus receipts must use one pinned card snapshot"
            )
        entries.append(
            {
                "bundle_id": bundle_id,
                "candidate_ids": candidate_ids,
                "expected_complete_card_gain": expected_gain,
                "expected_complete_card_gain_basis": (
                    "authoritative_source"
                    if expected_gain is not None
                    else "not_captured"
                ),
                "base_receipt": _public_receipt(base),
                "head_receipt": _public_receipt(head),
                **_transition_metrics(base, head),
            }
        )
    return entries


def _require_declaration_compiler_version(
    validated_declaration: Mapping[str, Any],
    current_receipt: Mapping[str, Any],
) -> None:
    if validated_declaration["compiler_version"] != current_receipt[
        "compiler_version"
    ]:
        raise HarvestOutcomeHistoryError(
            "Semantic transition compiler version does not match its receipt"
        )


def _maybe_reclassify_unlanded(
    repository: Path,
    entries: list[dict[str, Any]],
    non_harvest_transitions: list[dict[str, Any]],
    validated_declaration: Mapping[str, Any] | None,
    latest: dict[str, Any],
    current_receipt: dict[str, Any],
    durable_receipt: Any,
) -> dict[str, Any]:
    if (
        validated_declaration is None
        or validated_declaration["outcome_kind"] != "non_harvest"
        or not entries
        or entries[-1].get("receipt_identity_kind") != "semantic_content"
        or not _declares_unlanded_reclassification(
            validated_declaration, entries[-1]
        )
        or _content_transition_is_landed(
            repository,
            validated_declaration["transition_id"],
        )
        or _semantic_receipts_match(
            latest, current_receipt, repository=repository,
        )
    ):
        return latest
    _require_declaration_compiler_version(validated_declaration, current_receipt)
    reclassified = _reclassify_unlanded_content_entry(
        entries[-1],
        declaration=validated_declaration,
        base=durable_receipt(),
        head=current_receipt,
        repository=repository,
    )
    entries.pop()
    non_harvest_transitions.append(reclassified)
    return reclassified["head_receipt"]


def _maybe_replace_unlanded(
    repository: Path,
    entries: list[dict[str, Any]],
    validated_declaration: Mapping[str, Any] | None,
    latest: dict[str, Any],
    current_receipt: dict[str, Any],
    durable_receipt: Any,
) -> tuple[bool, dict[str, Any]]:
    if (
        validated_declaration is None
        or validated_declaration["outcome_kind"] != "harvest"
        or not entries
        or entries[-1].get("receipt_identity_kind") != "semantic_content"
        or not _declaration_revises_unlanded_content_entry(
            validated_declaration,
            entries[-1],
        )
        or _content_transition_is_landed(
            repository,
            str(entries[-1]["transition_id"]),
        )
        or (
            _semantic_receipts_match(
                latest, current_receipt, repository=repository
            )
            and not _declaration_upgrades_legacy_measurement(
                validated_declaration, entries[-1]
            )
        )
    ):
        return False, latest
    _require_declaration_compiler_version(validated_declaration, current_receipt)
    replacement = _replace_unlanded_content_entry(
        entries[-1],
        declaration=validated_declaration,
        base=durable_receipt(),
        head=current_receipt,
        repository=repository,
        measurement_receipt=_transition_measurement_receipt(
            repository,
            validated_declaration,
        ),
    )
    entries[-1] = replacement
    return True, entries[-1]["head_receipt"]


def _reconcile_matching_receipt(
    repository: Path,
    entries: list[dict[str, Any]],
    non_harvest_transitions: list[dict[str, Any]],
    validated_declaration: Mapping[str, Any] | None,
    latest: dict[str, Any],
    current_receipt: dict[str, Any],
) -> dict[str, Any]:
    if validated_declaration is None:
        return latest
    matching_content_entry = (
        entries[-1].get("receipt_identity_kind") == "semantic_content"
        and _declaration_matches_content_entry(
            validated_declaration, entries[-1]
        )
    )
    matching_non_harvest = bool(
        validated_declaration["outcome_kind"] == "non_harvest"
        and non_harvest_transitions
        and validated_declaration["transition_id"]
        == non_harvest_transitions[-1]["transition_id"]
        and validated_declaration["compiler_version"]
        == non_harvest_transitions[-1]["compiler_version"]
        and validated_declaration.get(ADMISSION_RECOVERY_IDS)
        == non_harvest_transitions[-1].get(ADMISSION_RECOVERY_IDS)
        and validated_declaration.get(CATALOG_SNAPSHOT_CHANGE)
        == non_harvest_transitions[-1].get(CATALOG_SNAPSHOT_CHANGE)
    )
    if (
        matching_content_entry
        and _receipt_content_fingerprint(latest)
        != _receipt_content_fingerprint(current_receipt)
        and not _content_transition_is_landed(
            repository,
            validated_declaration["transition_id"],
        )
    ):
        entries[-1] = _refresh_content_entry(
            entries[-1],
            declaration=validated_declaration,
            head=current_receipt,
            repository=repository,
            measurement_receipt=_transition_measurement_receipt(
                repository,
                validated_declaration,
            ),
        )
        return entries[-1]["head_receipt"]
    if (
        not matching_content_entry
        and not matching_non_harvest
        and validated_declaration["compiler_version"]
        == current_receipt["compiler_version"]
    ):
        raise HarvestOutcomeHistoryError(
            "Semantic transition declaration is stale before a content change"
        )
    return latest


def _reconcile_semantic_transition(
    repository: Path,
    entries: list[dict[str, Any]],
    non_harvest_transitions: list[dict[str, Any]],
    transition_declaration: Any,
    latest: dict[str, Any],
    current_receipt: dict[str, Any],
    durable_receipt: Any,
) -> tuple[str, Any]:
    validated_declaration = (
        validated_semantic_transition_declaration(transition_declaration)
        if transition_declaration is not None
        else None
    )
    latest = _maybe_reclassify_unlanded(
        repository,
        entries,
        non_harvest_transitions,
        validated_declaration,
        latest,
        current_receipt,
        durable_receipt,
    )
    replaced, latest = _maybe_replace_unlanded(
        repository,
        entries,
        validated_declaration,
        latest,
        current_receipt,
        durable_receipt,
    )
    if replaced:
        return "current", None
    if _semantic_receipts_match(latest, current_receipt, repository=repository):
        _reconcile_matching_receipt(
            repository,
            entries,
            non_harvest_transitions,
            validated_declaration,
            latest,
            current_receipt,
        )
        return "current", None
    if (
        validated_declaration is not None
        and validated_declaration["outcome_kind"] == "harvest"
    ):
        _require_declaration_compiler_version(
            validated_declaration, current_receipt
        )
        base = durable_receipt()
        if not _semantic_receipts_match(latest, base, repository=repository):
            raise HarvestOutcomeHistoryError(
                "Harvest transition base does not match durable main"
            )
        _require_unused_transition_id(
            validated_declaration["transition_id"],
            (*entries, *non_harvest_transitions),
        )
        entries.append(
            _content_entry(
                validated_declaration,
                base=base,
                head=current_receipt,
                measurement_receipt=_transition_measurement_receipt(
                    repository,
                    validated_declaration,
                ),
            )
        )
        return "current", None
    if (
        validated_declaration is not None
        and validated_declaration["outcome_kind"] == "non_harvest"
    ):
        _require_declaration_compiler_version(
            validated_declaration, current_receipt
        )
        # Authenticate and remove only the superseded, unlanded proposal
        # before checking uniqueness. The same PR retains its transition ID.
        base = _non_harvest_transition_base(
            repository,
            latest=latest,
            durable=durable_receipt(),
            rows=non_harvest_transitions,
        )
        _require_unused_transition_id(
            validated_declaration["transition_id"],
            (*entries, *non_harvest_transitions),
        )
        non_harvest_transitions.append(
            _non_harvest_content_entry(
                validated_declaration,
                base=base,
                head=current_receipt,
            )
        )
        return "current", None
    current = _worktree_semantic_state(repository, receipt=current_receipt)
    return _semantic_outcome_state(latest, current, transition_declaration)


@_historical_semantic_projection_scope()
def build_harvest_outcome_history(
    root: str | Path,
    provenance: Any,
    transition_declaration: Any = None,
    forecast_corrections: Any = None,
    *,
    base_bundle: Path | None = None,
) -> dict[str, Any]:
    repository = Path(root).resolve()
    receipt_cache: dict[str, dict[str, Any]] = {}

    def receipt(commit: str) -> dict[str, Any]:
        value = receipt_cache.get(commit)
        if value is None:
            value = _receipt(repository, commit)
            receipt_cache[commit] = value
        return value

    def durable_receipt() -> dict[str, Any]:
        commit = _durable_main_tip(repository)
        if commit not in receipt_cache:
            receipt_cache[commit] = _durable_report_receipt(
                repository, commit, base_bundle=base_bundle,
            )
        return receipt_cache[commit]

    provenance_rows = _provenance_rows(provenance)
    tracked_history = _read_tracked_history(repository)
    cached_legacy_entries = _tracked_legacy_entries(
        repository, provenance_rows, history=tracked_history,
    )
    entries = _build_legacy_entries(
        repository, provenance_rows, cached_legacy_entries, receipt,
    )
    if not entries:
        raise HarvestOutcomeHistoryError(
            "Harvest history requires at least one immutable outcome"
        )
    entries.extend(
        _tracked_content_entries(
            repository,
            legacy_entries=entries,
            history=tracked_history,
        )
    )
    if len({str(row["bundle_id"]) for row in entries}) != len(entries):
        raise HarvestOutcomeHistoryError(
            "Harvest outcome bundle identities must remain unique"
        )
    non_harvest_transitions = _tracked_non_harvest_transitions(
        repository,
        entries=entries,
        history=tracked_history,
    )
    current_receipt = _worktree_receipt(repository)
    latest = _latest_semantic_receipt(
        entries,
        non_harvest_transitions,
        repository=repository,
    )
    semantic_outcome_status, pending = _reconcile_semantic_transition(
        repository,
        entries,
        non_harvest_transitions,
        transition_declaration,
        latest,
        current_receipt,
        durable_receipt,
    )

    _apply_forecast_corrections(entries, forecast_corrections)

    payload: dict[str, Any] = {
        "schema_version": HARVEST_HISTORY_SCHEMA_VERSION,
        "algorithm_version": HARVEST_HISTORY_ALGORITHM_VERSION,
        "legacy_provenance_fingerprint": _hash(provenance_rows),
        "entries": entries,
        "non_harvest_transitions": non_harvest_transitions,
        "outcome_basis": (
            "Actual outcomes are derived from immutable semantic content "
            "receipts for the "
            "pinned Commander Oracle and CardProgram coverage, complete card "
            "frontier, reusable-piece interaction matrix, and architecture audit."
        ),
        "structural_carrier_limitation": (
            "Historical coverage receipts retain net CardProgram ability-record "
            "counts but not individual structural carrier inventories. Exact "
            "addition, removal, and reclassification counts remain null and are "
            "reconciled through the aggregate balance."
        ),
        "semantic_outcome_status": semantic_outcome_status,
        "pending_transition": pending,
    }
    payload["fingerprint"] = _hash(payload)
    return payload


__all__ = [
    "build_harvest_outcome_history",
    "HARVEST_HISTORY_ALGORITHM_VERSION",
    "HARVEST_HISTORY_SCHEMA_VERSION",
    "HarvestOutcomeHistoryError",
]
