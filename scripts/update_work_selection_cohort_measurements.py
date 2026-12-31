from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib import error as url_error
from urllib import request as url_request


if __package__:
    from .tooling_io import read_json, run_git
else:
    import sys as _sys
    _scripts_dir = str(Path(__file__).resolve().parent)
    if _scripts_dir not in _sys.path:
        _sys.path.insert(0, _scripts_dir)
    from tooling_io import read_json, run_git

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quorune.carddb import CardDatabase
from quorune.frontier_storage import unpack_frontier_document
from quorune.util import stable_json
from quorune.work_selection_bundles import (
    bundle_measurement_fingerprint,
    prerequisite_exception_is_eligible,
    prerequisite_fanout_identity,
)
from quorune.work_selection_common import transition_measurement_matches_policy
from quorune.work_selection_common import stable_hash, observed_harvest_card_gain
from quorune.work_selection_history_metrics import CATALOG_SNAPSHOT_CHANGE
from quorune.work_selection_evidence import (
    ADMISSION_RECOVERY_IDS,
    validate_harvest_history,
    validate_work_selection_cohort_measurements,
)
from scripts.work_selection_cohort_measurements import (
    build_work_selection_cohort_measurements,
)
from scripts.cohort_compilation import cohort_compilation_snapshot
from scripts.validate_python_runtime import require_supported_python


OUTPUT = ROOT / "coverage" / "work-selection-cohort-measurements.json"
FRONTIER = ROOT / "coverage" / "card-unlock-frontier.json.gz"
POLICY = ROOT / "platform" / "rules-subsystems.json"
HARVEST_HISTORY = ROOT / "coverage" / "harvest-outcome-history.json"


def _inputs() -> tuple[dict, dict, list[dict], dict[str, str]]:
    frontier = unpack_frontier_document(json.loads(gzip.decompress(FRONTIER.read_bytes())))
    catalog = read_json(POLICY)
    coverage = catalog["work_selection"]["coverage_family"]
    bundles = list(coverage["candidate_bundles"])
    fingerprints = {
        str(bundle["bundle_id"]): bundle_measurement_fingerprint(frontier, bundle)
        for bundle in bundles
        if bundle.get("measurement_probe_id") is not None
    }
    return frontier, coverage, bundles, fingerprints


@cohort_compilation_snapshot()
def _build(database: Path, *, base_bundle: Path | None = None) -> dict:
    frontier, coverage, bundles, fingerprints = _inputs()
    with CardDatabase(database) as cards:
        records = {
            card.oracle_id: card
            for card in cards.iter_cards(commander_legal_only=True)
        }
        transition_measurements = _transition_measurements(
            records=records, coverage=coverage, bundles=bundles, database=cards, base_bundle=base_bundle,
        )
        value = build_work_selection_cohort_measurements(
            frontier=frontier, bundle_policies=bundles, cards_by_oracle_id=records,
            coverage=coverage, cohort_fingerprints=fingerprints,
            transition_measurements=transition_measurements, database=cards,
        )
    validate_work_selection_cohort_measurements(
        value,
        frontier=frontier,
        bundle_policies=bundles,
        cohort_fingerprints=fingerprints,
        coverage=coverage,
    )
    _validate_transition_binding(value)
    return value


def _decode_frontier(raw: bytes, *, label: str) -> dict:
    try:
        value = unpack_frontier_document(json.loads(gzip.decompress(raw)))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} card frontier is malformed") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} card frontier must be an object")
    return value


def _remote_git_blob(object_id: str) -> bytes | None:
    """Read one immutable receipt blob when shallow Git lacks the object."""

    repository = str(os.environ.get("GITHUB_REPOSITORY") or "")
    if (
        not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
        or not re.fullmatch(r"[0-9a-f]{40}", object_id)
    ):
        return None
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "quorune-generated-owner",
    }
    token = str(
        os.environ.get("GH_TOKEN")
        or os.environ.get("GITHUB_TOKEN")
        or ""
    )
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with url_request.urlopen(
            url_request.Request(
                f"https://api.github.com/repos/{repository}/git/blobs/{object_id}",
                headers=headers,
            ),
            timeout=30,
        ) as response:
            payload = json.loads(response.read())
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        url_error.URLError,
    ):
        return None
    if (
        not isinstance(payload, dict)
        or payload.get("encoding") != "base64"
        or type(payload.get("content")) is not str
    ):
        return None
    try:
        raw = base64.b64decode(payload["content"], validate=False)
    except (TypeError, ValueError):
        return None
    identity = hashlib.sha1(
        f"blob {len(raw)}\0".encode("ascii") + raw
    ).hexdigest()
    return raw if identity == object_id else None


def _durable_main_frontier(*, expected_fingerprint: str) -> dict:
    """Recover the current durable-main frontier in shallow CI clones."""

    for reference in ("origin/main", "main"):
        completed = run_git(
            ROOT,
            "show",
            f"{reference}:coverage/card-unlock-frontier.json.gz",
            check=False,
            return_result=True,
        )
        if completed.returncode:
            continue
        value = _decode_frontier(
            completed.stdout,
            label="Durable-main transition base",
        )
        if value.get("fingerprint") == expected_fingerprint:
            return value
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    try:
        event = (
            read_json(Path(event_path))
            if event_path
            else {}
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        event = {}
    pull_request = event.get("pull_request")
    base = pull_request.get("base") if isinstance(pull_request, dict) else None
    base_sha = base.get("sha") if isinstance(base, dict) else None
    if isinstance(base_sha, str) and re.fullmatch(r"[0-9a-f]{40}", base_sha):
        fetched = run_git(
            ROOT,
            "fetch",
            "--no-tags",
            "--depth=1",
            "origin",
            base_sha,
            check=False,
            return_result=True,
        )
        if fetched.returncode == 0:
            completed = run_git(
                ROOT,
                "show",
                f"{base_sha}:coverage/card-unlock-frontier.json.gz",
                check=False,
                return_result=True,
            )
            if completed.returncode == 0:
                value = _decode_frontier(
                    completed.stdout,
                    label="Pull-request durable-main transition base",
                )
                if value.get("fingerprint") == expected_fingerprint:
                    return value
    raise ValueError(
        "Cannot recover the transition's immutable durable-main frontier"
    )


def _legacy_upgrade_is_checkpoint_bound(entry: dict) -> bool:
    from scripts.harvest_outcome_history import (
        _content_transition_is_landed, _receipt, _semantic_receipts_match,
        _validate_content_entry,
    )
    _validate_content_entry(entry)
    return (not _content_transition_is_landed(ROOT, str(entry['transition_id']))
        and _semantic_receipts_match(entry['head_receipt'], _receipt(ROOT, 'HEAD'), repository=ROOT))


def _measurement_frontier_before_non_harvest_updates(
    history: dict, *, outcome_base_oid: str, expected_fingerprint: str,
) -> dict | None:
    """Recover a prediction's exact base across conservative main updates."""
    from scripts.harvest_outcome_history import _validate_non_harvest_content_entry

    path = 'coverage/card-unlock-frontier.json.gz'
    object_id = outcome_base_oid
    visited = set()
    while object_id not in visited:
        visited.add(object_id)
        predecessors = {}
        for entry in history.get('non_harvest_transitions', ()):
            if not isinstance(entry, dict) or entry.get('receipt_identity_kind') != 'semantic_content':
                continue
            head = entry.get('head_receipt', {}).get('blobs', {}).get(path, {})
            if head.get('git_blob_oid') != object_id:
                continue
            validated = _validate_non_harvest_content_entry(entry)
            if ADMISSION_RECOVERY_IDS in validated or CATALOG_SNAPSHOT_CHANGE in validated:
                return None
            base = validated['base_receipt']['blobs'][path]
            if base['git_blob_oid'] != object_id:
                predecessors[base['git_blob_oid']] = base
        if not predecessors:
            return None
        if len(predecessors) != 1:
            raise ValueError('Measurement frontier has ambiguous non-harvest predecessors')
        object_id, blob = next(iter(predecessors.items()))
        if object_id in visited:
            raise ValueError('Measurement frontier non-harvest history is cyclic')
        completed = run_git(
            ROOT, 'cat-file', 'blob', object_id,
            check=False, return_result=True,
        )
        raw = completed.stdout if completed.returncode == 0 else _remote_git_blob(object_id)
        if raw is None:
            return None
        if hashlib.sha256(raw).hexdigest() != blob.get('raw_sha256'):
            raise ValueError('Historical measurement frontier blob hash is inconsistent')
        value = _decode_frontier(raw, label='Historical measurement base')
        if value.get('fingerprint') == expected_fingerprint:
            return value
    return None


def _untracked_checkpoint_frontier(base_bundle: Path | None, *, recorded_blob: dict | None = None) -> dict:
    """Measure from verified durable main, never the freshly built head frontier."""
    from scripts.harvest_outcome_history import durable_report_blobs

    base = os.environ.get("HARVEST_HISTORY_BASE_SHA", "")
    if not re.fullmatch(r"[0-9a-f]{40}", base) or base == "0" * 40:
        raise ValueError("Cannot read the source-checkpoint card frontier without an exact history base")
    # Shallow PR jobs have only the proposed commit. Fetch just the verified
    # event base so the manifest, source fingerprint and ledger can be checked.
    present = run_git(ROOT, "cat-file", "-e", f"{base}^{{commit}}", check=False, return_result=True)
    if present.returncode:
        if base_bundle is not None or not os.environ.get("GITHUB_REPOSITORY"):
            raise ValueError("The exact cohort base commit is missing from the local repository")
        fetched = run_git(ROOT, "fetch", "--no-tags", "--depth=1", "origin", base,
                          check=False, return_result=True)
        if fetched.returncode:
            raise ValueError("Unable to fetch the exact cohort base commit")
    reports = durable_report_blobs(ROOT, base, base_bundle=base_bundle)
    oid, raw = reports["coverage/card-unlock-frontier.json.gz"]
    if recorded_blob is not None and (
        oid != recorded_blob.get("git_blob_oid") or hashlib.sha256(raw).hexdigest() != recorded_blob.get("raw_sha256")
    ):
        raise ValueError("Verified durable frontier does not match the recorded base blob")
    return _decode_frontier(raw, label="Durable-main checkpoint")


def _source_checkpoint_frontier(transition_id: str, *, base_bundle: Path | None = None) -> dict:
    try:
        history = read_json(HARVEST_HISTORY)
    except (OSError, UnicodeError, json.JSONDecodeError):
        history = {}
    entries = history.get("entries", ()) if isinstance(history, dict) else ()
    landed = next(
        (
            entry
            for entry in entries
            if isinstance(entry, dict)
            and entry.get("transition_id") == transition_id
        ),
        None,
    )
    inherited_unmerged = False
    if landed is not None and not isinstance(landed.get('measurement_frontier_fingerprint'), str):
        # An unpublished legacy prediction may be upgraded to the generated
        # measurement contract only while its exact committed head is current.
        catalog = read_json(POLICY)
        declaration = catalog.get('work_selection', {}).get('semantic_transition_declaration')
        if (isinstance(declaration, dict)
                and declaration.get('transition_id') == transition_id
                and declaration.get('bundle_id') == landed.get('bundle_id')
                and declaration.get('candidate_ids') == landed.get('candidate_ids')
                and declaration.get('measurement_id') == 'measurement:' + str(landed.get('bundle_id') or '').split(':', 1)[-1]
                and landed.get('receipt_identity_kind') == 'semantic_content'
                and not _prior_frontier_is_current_main(landed)
                and _legacy_upgrade_is_checkpoint_bound(landed)):
            head = landed.get('head_receipt', {}).get('blobs', {}).get('coverage/card-unlock-frontier.json.gz', {})
            checkpoint = run_git(ROOT, 'rev-parse', 'HEAD:coverage/card-unlock-frontier.json.gz',
                check=False, return_result=True)
            inherited_unmerged = (checkpoint.returncode == 0
                and checkpoint.stdout.decode('ascii').strip() == head.get('git_blob_oid'))
    if landed is None:
        catalog = read_json(POLICY)
        declaration = catalog.get("work_selection", {}).get("semantic_transition_declaration")
        if isinstance(declaration, dict) and declaration.get("transition_id") == transition_id:
            prior = next((row for row in reversed(tuple(entries))
                          if isinstance(row, dict) and row.get("bundle_id") == declaration.get("bundle_id")
                          and row.get("receipt_identity_kind") == "semantic_content"), None)
            if prior is not None and not _prior_frontier_is_current_main(prior):
                head = prior.get("head_receipt", {}).get("blobs", {}).get("coverage/card-unlock-frontier.json.gz", {})
                checkpoint = run_git(ROOT, "rev-parse", "HEAD:coverage/card-unlock-frontier.json.gz",
                    check=False, return_result=True)
                if checkpoint.returncode == 0 and checkpoint.stdout.decode("ascii").strip() == head.get("git_blob_oid"):
                    landed = prior
                    inherited_unmerged = True
    if landed is not None:
        base = landed.get("base_receipt")
        blobs = base.get("blobs") if isinstance(base, dict) else None
        blob = (
            blobs.get("coverage/card-unlock-frontier.json.gz")
            if isinstance(blobs, dict)
            else None
        )
        object_id = blob.get("git_blob_oid") if isinstance(blob, dict) else None
        expected = landed.get("measurement_frontier_fingerprint")
        if inherited_unmerged and not isinstance(expected, str) and isinstance(object_id, str):
            raw = run_git(ROOT, "cat-file", "blob", object_id, check=False, return_result=True)
            if raw.returncode:
                recovered = _remote_git_blob(object_id)
                if recovered is None:
                    raise ValueError("Unmerged transition base frontier is unavailable")
            else:
                recovered = raw.stdout
            expected = str(_decode_frontier(
                recovered, label="Unmerged batch base",
            ).get("fingerprint") or "")
        if not isinstance(object_id, str) or not isinstance(expected, str):
            raise ValueError(
                "Landed transition lacks its immutable base-frontier identity"
            )
        completed = run_git(
            ROOT,
            "cat-file",
            "blob",
            object_id,
            check=False,
            return_result=True,
        )
        if completed.returncode:
            raw = _remote_git_blob(object_id)
            if raw is None:
                recovered = _measurement_frontier_before_non_harvest_updates(
                    history, outcome_base_oid=object_id, expected_fingerprint=expected,
                )
                if recovered is not None:
                    return recovered
                # An artifact-only frontier does not become a Git object when
                # the proposal is recorded. Reuse the authenticated base only
                # for that exact blob and original measurement fingerprint.
                if base_bundle is not None or (os.environ.get("HARVEST_HISTORY_BASE_SHA") and (
                    os.environ.get("HARVEST_HISTORY_BASE_BUNDLE") or os.environ.get("GITHUB_REPOSITORY")
                )):
                    value = _untracked_checkpoint_frontier(base_bundle, recorded_blob=blob)
                    if value.get("fingerprint") != expected:
                        raise ValueError("Landed transition base-frontier identity is inconsistent")
                    return value
                return _durable_main_frontier(
                    expected_fingerprint=expected,
                )
        else:
            raw = completed.stdout
        value = _decode_frontier(
            raw,
            label="Landed transition base",
        )
        if value.get("fingerprint") != expected:
            recovered = _measurement_frontier_before_non_harvest_updates(
                history, outcome_base_oid=object_id, expected_fingerprint=expected,
            )
            if recovered is not None:
                return recovered
            raise ValueError(
                "Landed transition base-frontier identity is inconsistent"
            )
        return value
    completed = run_git(
        ROOT,
        "show",
        "HEAD:coverage/card-unlock-frontier.json.gz",
        check=False,
        return_result=True,
    )
    if not completed.returncode:
        return _decode_frontier(completed.stdout, label="Source-checkpoint")
    tracked = run_git(ROOT, "ls-tree", "HEAD", "--", "coverage/card-unlock-frontier.json.gz",
                      check=False, return_result=True)
    if tracked.returncode or tracked.stdout:
        raise ValueError("Cannot read the source-checkpoint card frontier for transition measurement")
    return _untracked_checkpoint_frontier(base_bundle)


def _prior_frontier_is_current_main(prior: dict) -> bool:
    """A landed batch head is the next batch's base, never its old base."""
    expected = prior.get("head_receipt", {}).get("blobs", {}).get("coverage/card-unlock-frontier.json.gz", {}).get("git_blob_oid")
    if not isinstance(expected, str):
        return False
    references = []
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path:
        try:
            event = read_json(Path(event_path))
            base_sha = event.get("pull_request", {}).get("base", {}).get("sha")
            if isinstance(base_sha, str) and re.fullmatch(r"[0-9a-f]{40}", base_sha):
                references.append(base_sha)
        except (OSError, UnicodeError, json.JSONDecodeError, AttributeError):
            pass
    references.extend(("origin/main", "main"))
    for reference in references:
        completed = run_git(ROOT, "rev-parse", f"{reference}:coverage/card-unlock-frontier.json.gz",
                            check=False, return_result=True)
        if completed.returncode and re.fullmatch(r"[0-9a-f]{40}", reference):
            fetched = run_git(ROOT, "fetch", "--no-tags", "--depth=1", "origin", reference,
                              check=False, return_result=True)
            if fetched.returncode == 0:
                completed = run_git(ROOT, "rev-parse", f"{reference}:coverage/card-unlock-frontier.json.gz",
                                    check=False, return_result=True)
        if completed.returncode == 0 and completed.stdout.decode("ascii").strip() == expected:
            return True
    return False


def _preserved_transition_measurement(
    *, transition_id: str, measurement_id: str
) -> dict | None:
    try:
        value = read_json(OUTPUT)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    for row in value.get("transition_measurements", []):
        measurement = row.get("measurement") if isinstance(row, dict) else None
        if (
            isinstance(measurement, dict)
            and row.get("transition_id") == transition_id
            and measurement.get("measurement_id") == measurement_id
        ):
            return dict(row)
    return None


def _preserved_transition_is_current(
    preserved: dict | None,
    *,
    frontier_fingerprint: str,
    oracle_source_sha256: str,
    cohort_fingerprint: str,
    probe_id: str | None = None,
    completed_receipt_fingerprints: frozenset[str] = frozenset(),
) -> bool:
    if preserved is None:
        return False
    measurement = preserved.get("measurement")
    if (
        not isinstance(measurement, dict)
        or preserved.get("oracle_source_sha256") != oracle_source_sha256
        or (
            probe_id is not None
            and measurement.get("probe_id") != probe_id
        )
    ):
        return False
    return bool(
        measurement.get("cohort_fingerprint") == cohort_fingerprint
        and (
            preserved.get("frontier_fingerprint")
            == frontier_fingerprint
            or preserved.get("receipt_fingerprint")
            in completed_receipt_fingerprints
        )
    )


def _completed_transition_measurement_is_current(
    preserved: dict | None,
    *,
    oracle_source_sha256: str,
    cohort_fingerprint: str,
    probe_id: str,
    completed_receipt_fingerprints: frozenset[str],
) -> bool:
    """Reuse one landed corrected receipt without requiring Git history."""

    if preserved is None:
        return False
    measurement = preserved.get("measurement")
    return bool(
        isinstance(measurement, dict)
        and preserved.get("oracle_source_sha256") == oracle_source_sha256
        and measurement.get("cohort_fingerprint") == cohort_fingerprint
        and measurement.get("probe_id") == probe_id
        and preserved.get("receipt_fingerprint")
        in completed_receipt_fingerprints
    )


def _completed_transition_measurement_receipts(
    transition_id: str,
) -> frozenset[str]:
    try:
        value = read_json(HARVEST_HISTORY)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return frozenset()
    return frozenset(
        str(entry.get("measurement_receipt_fingerprint") or "")
        for entry in value.get("entries", ())
        if isinstance(entry, dict)
        and entry.get("transition_id") == transition_id
        and str(entry.get("measurement_receipt_fingerprint") or "")
    )


def _transition_measurement_is_eligible(
    measured: dict,
    *,
    coverage: dict,
    bundle: dict,
) -> bool:
    if not transition_measurement_matches_policy(
        measured,
        bundle=bundle,
        coverage=coverage,
    ):
        return False
    if measured.get("decision") == "bounded_executable":
        return True
    measurement_id, downstream_gain = prerequisite_fanout_identity(measured)
    return bool(
        prerequisite_exception_is_eligible(
            coverage["approved_prerequisite_exceptions"],
            candidate_id=str(bundle["bundle_id"]),
            measurement_id=measurement_id,
            downstream_gain=downstream_gain,
            complete_gain=int(measured.get("complete_card_gain") or 0),
            minimum_complete_gain=int(
                coverage["minimum_prerequisite_complete_card_gain"]
            ),
            minimum_downstream_gain=int(
                coverage["minimum_prerequisite_downstream_card_gain"]
            ),
            consecutive_exceptions=int(
                coverage["consecutive_subthreshold_harvests"]
            ),
            maximum_consecutive_exceptions=int(
                coverage["maximum_consecutive_prerequisite_exceptions"]
            ),
        )
    )


def _transition_coverage(coverage: dict, *, transition_id: str) -> dict:
    history = validate_harvest_history(
        read_json(HARVEST_HISTORY),
        minimum_gain=int(coverage["minimum_complete_card_gain"]),
    )
    consecutive = 0
    for row in reversed(history["harvest_outcome_history"]):
        if row.get("transition_id") == transition_id:
            continue
        if observed_harvest_card_gain(row) >= int(
            coverage["minimum_complete_card_gain"]
        ):
            break
        consecutive += 1
    return {
        **coverage,
        "consecutive_subthreshold_harvests": consecutive,
    }


def _transition_measurements(
    *, records: dict, coverage: dict, bundles: list[dict], database=None, base_bundle: Path | None = None
) -> list[dict]:
    catalog = read_json(POLICY)
    declaration = catalog["work_selection"].get(
        "semantic_transition_declaration"
    )
    if not isinstance(declaration, dict):
        return []
    transition_id = str(declaration.get("transition_id") or "")
    measurement_id = declaration.get("measurement_id")
    if not transition_id or not isinstance(measurement_id, str):
        return []
    coverage = _transition_coverage(
        coverage,
        transition_id=transition_id,
    )
    bundle_id = str(declaration.get("bundle_id") or "")
    bundle = next(
        (row for row in bundles if row.get("bundle_id") == bundle_id), None
    )
    if bundle is None or measurement_id != "measurement:" + bundle_id.split(
        ":", 1
    )[-1]:
        raise ValueError(
            "Semantic transition measurement does not identify its candidate bundle"
        )
    preserved = _preserved_transition_measurement(
        transition_id=transition_id,
        measurement_id=measurement_id,
    )
    completed_receipts = _completed_transition_measurement_receipts(
        transition_id
    )
    probe_id = str(bundle.get("measurement_probe_id") or "")
    frontier = _source_checkpoint_frontier(transition_id, base_bundle=base_bundle)
    fingerprints = {
        bundle_id: bundle_measurement_fingerprint(frontier, bundle)
    }
    snapshot = frontier.get("card_data_snapshot")
    oracle_source_sha256 = (
        str(snapshot.get("oracle_source_sha256") or "")
        if isinstance(snapshot, dict)
        else ""
    )
    if _completed_transition_measurement_is_current(
        preserved,
        oracle_source_sha256=oracle_source_sha256,
        cohort_fingerprint=fingerprints[bundle_id],
        probe_id=probe_id,
        completed_receipt_fingerprints=completed_receipts,
    ):
        return [preserved]
    if _preserved_transition_is_current(
        preserved,
        frontier_fingerprint=str(frontier.get("fingerprint") or ""),
        oracle_source_sha256=oracle_source_sha256,
        cohort_fingerprint=fingerprints[bundle_id],
        probe_id=probe_id,
        completed_receipt_fingerprints=completed_receipts,
    ):
        return [preserved]
    measured = build_work_selection_cohort_measurements(
        frontier=frontier,
        bundle_policies=[bundle],
        cards_by_oracle_id=records,
        coverage=coverage,
        cohort_fingerprints=fingerprints,
        database=database,
    )["measurements"][0]
    if not _transition_measurement_is_eligible(
        measured,
        coverage=coverage,
        bundle=bundle,
    ):
        raise ValueError(
            "Semantic transition requires a generated positive complete-card "
            "cohort lower bound"
        )
    receipt = {
        "transition_id": transition_id,
        "frontier_fingerprint": str(frontier.get("fingerprint") or ""),
        "oracle_source_sha256": oracle_source_sha256,
        "measurement": measured,
    }
    receipt["receipt_fingerprint"] = stable_hash(receipt)
    return [receipt]


def _validate_transition_binding(value: dict) -> None:
    catalog = read_json(POLICY)
    declaration = catalog["work_selection"].get(
        "semantic_transition_declaration"
    )
    measurement_id = (
        declaration.get("measurement_id")
        if isinstance(declaration, dict)
        else None
    )
    receipts = value.get("transition_measurements", [])
    if measurement_id is None:
        if receipts:
            raise ValueError(
                "Cohort artifact retains a transition measurement without a declaration"
            )
        return
    matching = [
        row
        for row in receipts
        if row.get("transition_id") == declaration.get("transition_id")
        and row.get("measurement", {}).get("measurement_id") == measurement_id
        and row.get("measurement", {}).get("bundle_id")
        == declaration.get("bundle_id")
    ]
    if len(matching) != 1 or len(receipts) != 1:
        raise ValueError(
            "Cohort artifact lacks the declared transition measurement"
        )


def main() -> int:
    require_supported_python()
    parser = argparse.ArgumentParser(
        description="Generate current bounded work-selection cohort measurements"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--signed-delivery-correction", action="store_true",
                      help="Verify and report the signed counts from the recorded delivery cohort.")
    parser.add_argument("--db", type=Path)
    parser.add_argument("--base-bundle", type=Path,
                        help="Exact generated reports ZIP for HARVEST_HISTORY_BASE_SHA on artifact-only branches")
    args = parser.parse_args()
    if args.base_bundle is not None and not (args.write or args.signed_delivery_correction):
        parser.error("--base-bundle requires --write or --signed-delivery-correction")
    if args.signed_delivery_correction and args.db is not None:
        parser.error("--signed-delivery-correction uses the verified rebound cohort artifact")
    if args.write:
        if args.db is None:
            parser.error("--write requires --db")
        OUTPUT.write_text(
            stable_json(_build(args.db, base_bundle=args.base_bundle)) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return 0
    if not OUTPUT.is_file():
        raise ValueError("Work-selection cohort measurement artifact is missing")
    value = read_json(OUTPUT)
    frontier, _coverage, bundles, fingerprints = _inputs()
    validate_work_selection_cohort_measurements(
        value,
        frontier=frontier,
        bundle_policies=bundles,
        cohort_fingerprints=fingerprints,
        coverage=_coverage,
    )
    _validate_transition_binding(value)
    if args.signed_delivery_correction:
        from scripts.batched_support_measurement import signed_census_delivery_measurement, verify_signed_delivery_correction

        receipt, = value["transition_measurements"]
        transition_id = receipt["transition_id"]
        catalog = read_json(POLICY)
        corrections = [
            row for row in catalog["work_selection"].get("forecast_corrections", ())
            if row.get("transition_id") == transition_id
        ]
        if len(corrections) != 1:
            raise ValueError("Signed delivery requires one declared correction for its transition")
        baseline = _source_checkpoint_frontier(transition_id, base_bundle=args.base_bundle)
        measured = signed_census_delivery_measurement(
            frontier=baseline, current=frontier, cohort_artifact=value, transition_receipt=receipt,
        )
        verify_signed_delivery_correction(corrections[0], measured)
        print(stable_json(measured))
        return 0
    if args.db is not None and value != _build(args.db):
        raise ValueError(
            "Work-selection cohort measurements do not match the pinned database"
        )
    print(stable_json({"ok": True, "fingerprint": value["fingerprint"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
