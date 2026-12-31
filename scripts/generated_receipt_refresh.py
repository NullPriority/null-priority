"""Local recovery of verified reusable payloads after a manual history commit.

A generated history row changes the commit but is not a source input for most
owners. A previous envelope is only a locator. The immutable artifact, local
outputs, canonical owner inputs and live database must independently agree.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import os
import hashlib
import json
import re
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from scripts import generated_owner_timing as timings
from scripts.generated_artifacts import GeneratorSpec
from scripts.generated_finalization_receipt import database_identity
from scripts.generated_owner_cache import (
    GeneratedOwnerCacheError, OwnerArtifactReceipt, build_owner_receipt,
    database_builder_input_fingerprint, owner_cache_directory,
    revalidate_owner_receipt, verify_owner_artifact,
)
from scripts.source_tree_fingerprint import tracked_worktree_source_fingerprint
from scripts.tooling_io import read_json, run_git, write_json


HISTORY = "harvest-outcome-history"
_LEDGER = "coverage/harvest-outcome-history.json"
OWNER_SCHEMA_VERSION = 3
_RENEWAL = "verified_history_only_inputs"


def owner_envelope(
    spec: GeneratorSpec, *, source: str, tree: str, snapshot: dict,
    identity, artifact_dir: Path | None, receipt: OwnerArtifactReceipt | None,
    hashes: dict[str, str], builder: str | None, hit: bool, reason: str,
    execution: str, force_reason: str | None, duration: float,
    prior: dict[str, str] | None = None,
) -> dict:
    """The single envelope format used by generation and verified local reuse."""
    envelope = {
        "schema_version": OWNER_SCHEMA_VERSION, "kind": "generated_owner", "owner": spec.id,
        "storage": spec.storage, "cache_hit": hit,
        "input_fingerprint": identity.fingerprint if identity is not None else None,
        "cache_path": str(artifact_dir) if identity is not None else None,
        "output_hashes": hashes, "cache_reason": reason, "execution": execution,
        "duration_seconds": round(duration, 6), "force_reason": force_reason,
        "source_commit": source, "source_tree_fingerprint": tree, "outputs": hashes,
        "artifact_receipt": receipt.to_dict() if receipt is not None else None,
        "database_builder_input_fingerprint": builder, **snapshot,
    }
    if prior is not None:
        envelope["prior_envelope"] = prior
    envelope["validation"] = {
        "source": source, "execution_id": uuid.uuid4().hex,
        "binding": _binding(envelope),
    }
    return envelope


def _binding(envelope):
    keys = ("schema_version", "kind", "storage", "cache_reason", "prior_envelope",
            "source_commit", "source_tree_fingerprint", "owner", "input_fingerprint",
            "database_builder_input_fingerprint", "artifact_receipt", "outputs", "output_hashes")
    raw = json.dumps({k: envelope.get(k) for k in keys}, sort_keys=True, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _check_binding(envelope):
    """A binding is a consistency check. Never use it in place of payload validation."""
    record = envelope.get("validation")
    if (envelope.get("schema_version") != OWNER_SCHEMA_VERSION
            or not isinstance(record, Mapping) or record.get("source") != envelope.get("source_commit")
            or record.get("binding") != _binding(envelope)
            or not isinstance(record.get("execution_id"), str) or not record["execution_id"]):
        raise GeneratedOwnerCacheError("Owner validation record does not match the envelope")


def check_validation(envelope, *, folder: Path):
    """Follow retained evidence back to the original producer, never a caller-supplied path."""
    seen = set()
    while True:
        _check_binding(envelope)
        if envelope.get("cache_reason") != _RENEWAL and "prior_envelope" not in envelope:
            return
        prior = envelope.get("prior_envelope")
        digest = prior.get("sha256") if isinstance(prior, Mapping) else None
        if (envelope.get("cache_reason") != _RENEWAL or not isinstance(digest, str)
                or not re.fullmatch("[0-9a-f]{64}", digest) or digest in seen):
            raise GeneratedOwnerCacheError("Invalid prior owner evidence")
        seen.add(digest)
        path = folder.parent / "prior-owners" / f"{digest}.json"
        try:
            if path.resolve() != path or not path.is_file():
                raise GeneratedOwnerCacheError("Missing or redirected prior owner evidence")
            raw = path.read_bytes()
            parent = json.loads(raw)
        except (OSError, ValueError) as exc:
            raise GeneratedOwnerCacheError("Unreadable prior owner evidence") from exc
        if (hashlib.sha256(raw).hexdigest() != digest or not isinstance(parent, Mapping)
                or parent.get("source_commit") != prior.get("source")
                or parent.get("source_commit") == envelope.get("source_commit")
                or parent.get("owner") != envelope.get("owner")
                or parent.get("artifact_receipt") != envelope.get("artifact_receipt")):
            raise GeneratedOwnerCacheError("Contradictory prior owner evidence")
        envelope = parent


def _history_parent(root: Path, source: str) -> str | None:
    if run_git(root, "status", "--porcelain=v1", "--untracked-files=normal"):
        return None
    parents = run_git(root, "rev-list", "--parents", "-1", "HEAD").decode("ascii").split()
    if len(parents) != 2 or parents[0] != source:
        return None
    changed = run_git(root, "diff", "--no-renames", "--name-only", "-z", parents[1], source)
    if changed != _LEDGER.encode() + b"\0":
        return None
    if not (root / _LEDGER).is_file() or (root / _LEDGER).resolve() != root / _LEDGER:
        return None
    return parents[1]


def _verify_owner(spec, specs, root, database, groups, snapshot, tree, old, cache):
    from scripts import cloud_generated_artifacts as cloud

    start = time.monotonic()
    pinned = spec.database_identity == "pinned-card-database"
    if pinned and database is None:
        raise GeneratedOwnerCacheError(f"History refresh needs the pinned database: {spec.id}")
    if not isinstance(old.get("artifact_receipt"), Mapping):
        raise GeneratedOwnerCacheError(f"Missing producer receipt: {spec.id}")
    producer = OwnerArtifactReceipt.from_dict(old["artifact_receipt"])
    identity = revalidate_owner_receipt(
        spec, producer, specs=specs, input_groups=groups, root=root,
        database=database if pinned else None,
    )
    artifact_dir = owner_cache_directory(cache, identity)
    verified = verify_owner_artifact(spec, identity, artifact_dir=artifact_dir, root=root)
    for name in spec.outputs:
        if (root / name).resolve() != root / name:
            raise GeneratedOwnerCacheError(f"Redirected generated output: {name}")
    observed = build_owner_receipt(spec, identity, root=root)
    if observed != producer or verified != observed:
        raise GeneratedOwnerCacheError(f"Installed output or immutable cache changed: {spec.id}")
    hashes = {p: raw for p, raw, _ in observed.outputs}
    builder = database_builder_input_fingerprint(root=root) if pinned else None
    required = dict(snapshot, owner=spec.id, kind="generated_owner",
                    schema_version=OWNER_SCHEMA_VERSION, storage=spec.storage,
                    input_fingerprint=identity.fingerprint, source_tree_fingerprint=tree,
                    output_hashes=hashes, outputs=hashes,
                    database_builder_input_fingerprint=builder)
    if any(key not in old or old[key] != value for key, value in required.items()):
        raise GeneratedOwnerCacheError(f"Contradictory owner envelope: {spec.id}")
    return identity, observed, hashes, builder, artifact_dir, time.monotonic() - start


def refresh_history_receipts(
    specs: Sequence[GeneratorSpec], *, root: Path, database: Path | None,
) -> tuple[str, ...]:
    """Reissue only stale parent evidence. Never write payloads, history, or acceptance."""
    from scripts import cloud_generated_artifacts as cloud

    if os.environ.get("GITHUB_ACTIONS") == "true" or root.resolve() != cloud.ROOT.resolve():
        return ()
    root = root.resolve()
    return _refresh_local_history(specs, root=root, database=database)


@timings.trace_history
def _refresh_local_history(specs, *, root, database):
    from scripts import cloud_generated_artifacts as cloud

    history = [spec for spec in specs if spec.id == HISTORY]
    if (len(history) != 1 or history[0].outputs != (_LEDGER,)
            or history[0].storage != "tracked" or history[0].write_policy != "manual"
            or history[0].reuse_policy == "safe"):
        return ()
    source = cloud._source_commit()
    timings.source_commit(source)
    parent = _history_parent(root, source)
    if not parent:
        return ()
    folder = root / cloud._RECEIPT_RELATIVE_ROOT / "owners"
    safe = [spec for spec in specs if spec.reuse_policy == "safe"]
    pending = []
    for spec in safe:
        path = folder / f"{spec.id}.json"
        if path.resolve() != path or not path.is_file():
            raise GeneratedOwnerCacheError(f"Missing or redirected owner receipt: {spec.id}")
        raw = path.read_bytes()
        try:
            old = read_json(path)
        except (OSError, ValueError) as exc:
            raise GeneratedOwnerCacheError(f"Malformed owner envelope: {spec.id}") from exc
        if (not isinstance(old, Mapping) or old.get("source_commit") not in (parent, source)
                or old.get("owner") != spec.id or path.read_bytes() != raw):
            raise GeneratedOwnerCacheError(f"Invalid owner receipt or source: {spec.id}")
        check_validation(old, folder=folder)
        pending.append((spec, path, raw, old))
    if not any(old["source_commit"] == parent for _, _, _, old in pending):
        return ()

    tree = tracked_worktree_source_fingerprint(root)
    groups = cloud.load_input_groups()
    snapshot = cloud._snapshot_metadata()
    cache = cloud._cache_root(None)
    initial_database = database_identity(database)
    replacements = {}
    with TemporaryDirectory(prefix=".verified-", dir=folder) as temp:
        # Validate the complete chain before spending time on any commands.
        for spec, _, _, old in pending:
            with timings.phase("history_preflight"):
                _verify_owner(spec, specs, root, database, groups, snapshot, tree, old, cache)
        for spec, _, _, old in pending:
            if old["source_commit"] == parent:
                try:
                    with timings.phase("history_owner_check"):
                        cloud._check_reused_owner(spec)
                except cloud.CloudGeneratedArtifactError as exc:
                    raise ValueError(f"History owner check failed: {spec.id}") from exc
        # An owner check can change an earlier owner's inputs, payload or cache.
        for spec, path, raw, old in pending:
            check_validation(old, folder=folder)
            with timings.phase("history_recheck"):
                identity, receipt, hashes, builder, directory, duration = _verify_owner(
                    spec, specs, root, database, groups, snapshot, tree, old, cache,
                )
            if old["source_commit"] == source:
                continue
            fresh = owner_envelope(
                spec, source=source, tree=tree, snapshot=snapshot,
                identity=identity, artifact_dir=directory, receipt=receipt, hashes=hashes,
                builder=builder, hit=True, reason=_RENEWAL,
                execution="cache", force_reason=None, duration=duration,
                prior={"source": parent, "sha256": hashlib.sha256(raw).hexdigest()},
            )
            stage = Path(temp) / path.name
            write_json(stage, fresh)
            replacements[path] = (stage, fresh)
        if (database_identity(database) != initial_database
                or cloud._source_commit() != source or _history_parent(root, source) != parent
                or tracked_worktree_source_fingerprint(root) != tree
                or any(path.resolve() != path or path.read_bytes() != raw
                       for _, path, raw, _ in pending)):
            raise GeneratedOwnerCacheError("Source or receipts changed while revalidating history")
        # Preserve original producer provenance, including the pre-history source.
        origins = folder.parent / "prior-owners"
        if origins.resolve() != origins:
            raise GeneratedOwnerCacheError("Redirected owner provenance")
        origins.mkdir(exist_ok=True)
        for _, path, raw, _ in pending:
            if path not in replacements:
                continue
            retained = origins / (hashlib.sha256(raw).hexdigest() + ".json")
            if not retained.exists():
                with retained.open("xb") as stream:
                    stream.write(raw)
            if retained.resolve() != retained or retained.read_bytes() != raw:
                raise GeneratedOwnerCacheError("Prior owner evidence is unavailable")
        for path, (stage, fresh) in replacements.items():
            stage.replace(path)
            timings.link_envelope(fresh)
    # Only the caller's strict current inventory and post-checks can accept the result.
    return tuple(sorted(path.stem for path in replacements))
