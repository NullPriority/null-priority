from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.generated_artifacts import (
    GeneratorSpec, generator_manifest_fingerprint, load_manifest, reusable_owner_selection,
)
from scripts.generated_cache_identity import pinned_database_identity
from scripts.generated_owner_cache import (
    GeneratedOwnerCacheError,
    OwnerArtifactReceipt,
    OwnerCacheBusy,
    OwnerInputIdentity,
    build_owner_receipt,
    owner_cache_directory,
    owner_cache_lease,
    repository_owner_cache_root,
    verify_owner_artifact,
)
if __package__:
    from .tooling_io import (
        read_json as _tooling_read_json,
        run_git as _tooling_run_git,
        write_json as _tooling_write_json,
    )
else:
    from scripts.tooling_io import (
        read_json as _tooling_read_json,
        run_git as _tooling_run_git,
        write_json as _tooling_write_json,
    )
from scripts.validate_python_runtime import require_supported_python


_STATE_SCHEMA = 1
_GIT_OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")
_PENDING_OPERATIONS = (
    "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-apply",
    "rebase-merge", "sequencer", "index.lock",
)


class RefreshDeferred(RuntimeError):
    """The controller must leave this checkout alone until a later attempt."""


def _git(root: Path, *arguments: str) -> str:
    return _tooling_run_git(
        root,
        *arguments,
        text=True,
        strip=True,
        error_factory=lambda stderr: GeneratedOwnerCacheError(
            "Cannot inspect refresh checkout: " + stderr
        ),
    )


def _clean_source(root: Path, expected_head: str) -> dict[str, str]:
    head, tree = _git(root, "rev-parse", "HEAD", "HEAD^{tree}").splitlines()
    if head != expected_head:
        raise RefreshDeferred("checkout_head_differs_from_controller_selection")
    git_dir = Path(_git(root, "rev-parse", "--absolute-git-dir"))
    if any((git_dir / name).exists() for name in _PENDING_OPERATIONS):
        raise RefreshDeferred("unfinished_git_operation_or_index_lock")
    branch = _tooling_run_git(
        root, "symbolic-ref", "--quiet", "HEAD", check=False, return_result=True,
    )
    if branch.returncode == 0:
        raise RefreshDeferred("checkout_is_on_a_branch_instead_of_detached_tracking_mode")
    if branch.returncode != 1:
        raise GeneratedOwnerCacheError("Cannot determine refresh checkout mode")
    if _git(root, "status", "--porcelain=v1", "--untracked-files=normal"):
        raise RefreshDeferred("checkout_contains_local_changes")
    return {"head": head, "tree": tree}


def _hash_outputs(specs: Sequence[GeneratorSpec], root: Path) -> dict[str, str]:
    hashes = {}
    for relative in sorted({path for spec in specs for path in spec.outputs}):
        path = root / relative
        if path.resolve() != root / relative or not path.is_file():
            raise GeneratedOwnerCacheError("Generated refresh output is missing or redirected: " + relative)
        with path.open("rb") as stream:
            hashes[relative] = hashlib.file_digest(stream, "sha256").hexdigest()
    return hashes


def _verify_cached_owners(
    rows: Mapping[str, Any], specs: Sequence[GeneratorSpec], *,
    root: Path, cache_root: Path, database_fingerprint: str | None,
    output_hashes: Mapping[str, str],
) -> None:
    safe = {spec.id: spec for spec in specs if spec.reuse_policy == "safe"}
    if set(rows) != safe.keys():
        raise GeneratedOwnerCacheError("Refresh cache inventory differs from selected reusable owners")
    for owner, spec in safe.items():
        raw = rows[owner]
        if not isinstance(raw, Mapping):
            raise GeneratedOwnerCacheError("Refresh contains a malformed owner receipt")
        receipt = OwnerArtifactReceipt.from_dict(raw)
        if receipt.manifest_fingerprint != generator_manifest_fingerprint(spec):
            raise GeneratedOwnerCacheError("Refresh owner manifest changed: " + owner)
        if {path: raw for path, raw, _blob in receipt.outputs} != {
            path: output_hashes.get(path) for path in spec.outputs
        }:
            raise GeneratedOwnerCacheError("Materialized outputs differ from the warm owner receipt: " + owner)
        if (spec.database_identity == "pinned-card-database"
                and receipt.database_fingerprint != database_fingerprint):
            raise GeneratedOwnerCacheError("Refresh owner database identity changed: " + owner)
        # This snapshot is usable only after exact clean HEAD/tree, actual DB
        # identity and all selected output bytes match a completed prior warm.
        # It is a skip hint, never source rebinding or an acceptance receipt.
        identity = OwnerInputIdentity(
            owner=owner, fingerprint=receipt.input_fingerprint,
            manifest_fingerprint=receipt.manifest_fingerprint, source_entries=(),
            dependency_output_fingerprints=receipt.dependency_output_fingerprints,
            database_fingerprint=receipt.database_fingerprint,
        )
        cached = verify_owner_artifact(
            spec, identity, artifact_dir=owner_cache_directory(cache_root, identity), root=root,
        )
        if cached != receipt:
            # Read-only tracked checks may preserve CRLF bytes while an earlier
            # checkout cached LF. Bind the current bytes and require Git's
            # declared normalization to prove equivalence; artifact payloads
            # still require byte-for-byte identity.
            if (spec.storage != "tracked"
                    or build_owner_receipt(spec, identity, root=root) != receipt
                    or {path: blob for path, _raw, blob in cached.outputs} != {
                        path: blob for path, _raw, blob in receipt.outputs
                    }):
                raise GeneratedOwnerCacheError("Cached payloads differ from the warm owner receipt: " + owner)


def _read_state(path: Path) -> Mapping[str, Any] | None:
    try:
        if path.is_symlink():
            return None
        value = _tooling_read_json(path)
        return value if isinstance(value, Mapping) else None
    except (OSError, ValueError):
        return None


def _write_state(path: Path, value: Mapping[str, Any]) -> None:
    _tooling_write_json(
        path,
        value,
        indent=2,
        sort_keys=True,
        atomic=True,
        trailing_newline=True,
        encoding="utf-8",
    )


def _result_path(path: Path) -> Path:
    candidate = path if path.is_absolute() else ROOT / path
    resolved = candidate.resolve()
    local = ROOT.resolve() / "local"
    if resolved == local or not resolved.is_relative_to(local) or resolved != candidate.absolute():
        raise ValueError("--result-file must be a non-redirected file below this worktree's local/ directory")
    return resolved


def refresh(
    *, expected_head: str, database: Path | None, owner_ids: Sequence[str] = (),
    max_seconds: float | None = None, max_owners: int | None = None,
) -> dict[str, Any]:
    """Run under the controller's existing single-writer lock and hold checks.

    This command never selects a source, changes Git state, manages a timer,
    updates a graph, writes a manual ledger, or certifies a candidate.
    """
    from scripts.finalize_generated import warm_cache

    started = time.monotonic()
    root = ROOT.resolve()
    base = {"kind": "generated_cache_refresh", "acceptance": "not_performed"}

    def outcome(status: str, **fields: Any) -> dict[str, Any]:
        return {**base, "ok": status in {"unchanged", "warmed"}, "status": status,
                "expected_head": expected_head, **fields,
                "elapsed_seconds": round(time.monotonic() - started, 6)}

    if not _GIT_OID.fullmatch(expected_head):
        raise ValueError("--expected-head requires the controller's full verified commit ID")
    if ((max_seconds is not None and (not math.isfinite(max_seconds) or max_seconds <= 0))
            or (max_owners is not None and max_owners < 1)):
        raise ValueError("Refresh budgets must be positive")
    try:
        source = _clean_source(root, expected_head)
        cache_root = repository_owner_cache_root(root=root)
        checkout_key = hashlib.sha256(os.fsencode(str(root))).hexdigest()
        state_dir = cache_root / "_refresh" / checkout_key
        with owner_cache_lease(state_dir):
            source = _clean_source(root, expected_head)
            requested, selected = reusable_owner_selection(
                load_manifest(root / "platform/generated-artifacts.json"), owner_ids,
            )
            needs_database = any(spec.database_identity == "pinned-card-database" for spec in selected)
            if needs_database and database is None:
                raise ValueError("Selected owners require an existing pinned --db; refresh does not bootstrap data")
            db_identity = pinned_database_identity(database, root=root) if needs_database else None
            stamp = {"schema_version": _STATE_SCHEMA, **base, "source": source,
                     "requested_owners": list(requested), "database_fingerprint": db_identity}
            state_path = state_dir / "last_complete.json"
            previous = _read_state(state_path)
            miss_reason = "no_completed_refresh_for_current_inputs"
            if previous is not None and all(previous.get(key) == value for key, value in stamp.items()):
                try:
                    current_outputs = _hash_outputs(selected, root)
                    if previous.get("outputs") != current_outputs:
                        raise GeneratedOwnerCacheError("Materialized generated outputs changed")
                    receipts = previous.get("owner_receipts")
                    if not isinstance(receipts, Mapping):
                        raise GeneratedOwnerCacheError("Refresh cache inventory is missing")
                    _verify_cached_owners(receipts, selected, root=root, cache_root=cache_root,
                                          database_fingerprint=db_identity, output_hashes=current_outputs)
                    if _clean_source(root, expected_head) != source:
                        raise RefreshDeferred("source_changed_during_refresh_verification")
                    if needs_database and pinned_database_identity(database, root=root) != db_identity:
                        raise RefreshDeferred("pinned_database_changed_during_refresh_verification")
                    return outcome("unchanged", source=source, requested_owners=list(requested),
                                   owners_executed=0, cache_reason="completed_refresh_inputs_and_payloads_match")
                except (GeneratedOwnerCacheError, OSError, ValueError) as exc:
                    miss_reason = str(exc)
            result = warm_cache(database=database, owner_ids=requested,
                                max_seconds=max_seconds, max_owners=max_owners)
            if _clean_source(root, expected_head) != source:
                raise RefreshDeferred("source_changed_during_cache_warming")
            if needs_database and pinned_database_identity(database, root=root) != db_identity:
                raise RefreshDeferred("pinned_database_changed_during_cache_warming")
            if not result.get("ok"):
                return outcome("incomplete", source=source, cache_reason=miss_reason, warm_result=result)
            receipts = {}
            for spec in selected:
                if spec.reuse_policy == "safe":
                    envelope = _tooling_read_json(
                        root / "local/cloud-receipts/owners" / f"{spec.id}.json"
                    )
                    if envelope.get("source_commit") != expected_head:
                        raise GeneratedOwnerCacheError("Warm owner envelope belongs to another source: " + spec.id)
                    receipts[spec.id] = envelope.get("artifact_receipt")
            outputs = _hash_outputs(selected, root)
            _verify_cached_owners(receipts, selected, root=root, cache_root=cache_root,
                                  database_fingerprint=db_identity, output_hashes=outputs)
            if _clean_source(root, expected_head) != source:
                raise RefreshDeferred("source_changed_before_refresh_checkpoint")
            _write_state(state_path, {**stamp, "outputs": outputs, "owner_receipts": receipts,
                                     "completed_at": datetime.now(timezone.utc).isoformat()})
            return outcome("warmed", source=source, cache_reason=miss_reason, warm_result=result)
    except (RefreshDeferred, OwnerCacheBusy) as exc:
        return outcome("deferred", reason=str(exc))


def main() -> int:
    require_supported_python()
    parser = argparse.ArgumentParser(description="Warm generated-owner caches after a verified clean controller refresh.")
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--owner", action="append", default=[])
    parser.add_argument("--max-seconds", type=float, help="Budget checked between owners, not a hard timeout.")
    parser.add_argument("--max-owners", type=int)
    parser.add_argument("--result-file", type=Path,
                        help="Atomically write the structured outcome below worktree local/, separately from logs.")
    args = parser.parse_args()
    raw_db = args.db or os.environ.get("MTG_CARD_DB")
    database = Path(raw_db).resolve() if raw_db else None
    result_file = None
    try:
        if args.result_file is not None:
            result_file = _result_path(args.result_file)
        result = refresh(expected_head=args.expected_head, database=database, owner_ids=args.owner,
                         max_seconds=args.max_seconds, max_owners=args.max_owners)
    except (GeneratedOwnerCacheError, OSError, ValueError, RuntimeError, ImportError) as exc:
        result = {"kind": "generated_cache_refresh", "ok": False, "status": "failed",
                  "expected_head": args.expected_head, "acceptance": "not_performed", "reason": str(exc)}
    if result_file is not None:
        try:
            _write_state(result_file, result)
        except OSError as exc:
            result = {"kind": "generated_cache_refresh", "ok": False, "status": "failed",
                      "expected_head": args.expected_head, "acceptance": "not_performed",
                      "reason": "Cannot write refresh result: " + str(exc)}
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 2 if result["status"] in {"deferred", "incomplete"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
