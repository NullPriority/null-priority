"""Sharded capability registry manifest/bundle storage helpers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

CAPABILITY_REGISTRY_SHARD_FORMAT = "sharded-v1"
DEFAULT_CAPABILITY_REGISTRY_SHARD_COUNT = 5
_CAPABILITY_REGISTRY_MANIFEST_META_FIELDS = (
    "schema_version",
    "registry_version",
    "effective_date",
    "source_sha256",
    "profiles",
    "aggregates",
)
_CAPABILITY_REGISTRY_MANIFEST_FIELDS = frozenset({
    *_CAPABILITY_REGISTRY_MANIFEST_META_FIELDS,
    "format",
    "capability_count",
    "shard_count",
    "shards",
})
_CAPABILITY_REGISTRY_SHARD_ENTRY_FIELDS = frozenset({
    "path",
    "count",
    "first_id",
    "last_id",
    "sha256",
})


class CapabilityRegistryError(ValueError):
    """The capability graph is malformed or cannot be resolved safely."""


def _resolve_registry_shard_path(manifest_path: Path, rel_path: Any) -> Path:
    if type(rel_path) is not str or not rel_path or "\\" in rel_path:
        raise CapabilityRegistryError(f"Invalid capability registry shard path: {rel_path!r}")
    posix = PurePosixPath(rel_path)
    if posix.is_absolute() or ".." in posix.parts or posix.parts != tuple(p for p in posix.parts if p and p != "."):
        raise CapabilityRegistryError(f"Unsafe capability registry shard path: {rel_path!r}")
    base_dir = manifest_path.parent.resolve()
    resolved = (base_dir / Path(*posix.parts)).resolve()
    try:
        resolved.relative_to(base_dir)
    except ValueError as exc:
        raise CapabilityRegistryError(
            f"Capability registry shard path escapes manifest directory: {rel_path!r}"
        ) from exc
    return resolved


def _parse_capability_registry_manifest(manifest_bytes: bytes) -> dict[str, Any]:
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CapabilityRegistryError(f"Malformed capability registry manifest JSON: {exc}") from exc
    if not isinstance(manifest, Mapping):
        raise CapabilityRegistryError("Capability registry manifest must be a JSON object")
    if manifest.get("format") != CAPABILITY_REGISTRY_SHARD_FORMAT:
        raise CapabilityRegistryError(
            f"Unsupported capability registry manifest format: expected {CAPABILITY_REGISTRY_SHARD_FORMAT!r}, "
            f"got {manifest.get('format')!r}"
        )
    if set(manifest) != _CAPABILITY_REGISTRY_MANIFEST_FIELDS:
        raise CapabilityRegistryError("Invalid capability registry manifest fields")
    capability_count = manifest["capability_count"]
    shard_count = manifest["shard_count"]
    shards = manifest["shards"]
    if (
        type(capability_count) is not int
        or capability_count < 0
        or type(shard_count) is not int
        or shard_count < 0
        or not isinstance(shards, list)
        or len(shards) != shard_count
    ):
        raise CapabilityRegistryError("Invalid capability registry manifest shard counts")
    seen_paths: set[str] = set()
    total = 0
    previous_last_id: str | None = None
    for entry in shards:
        if not isinstance(entry, Mapping) or set(entry) != _CAPABILITY_REGISTRY_SHARD_ENTRY_FIELDS:
            raise CapabilityRegistryError("Invalid capability registry shard entry")
        rel_path = entry["path"]
        count = entry["count"]
        first_id = entry["first_id"]
        last_id = entry["last_id"]
        digest = entry["sha256"]
        if type(rel_path) is not str or not rel_path or rel_path in seen_paths:
            raise CapabilityRegistryError(f"Duplicate or invalid capability registry shard path: {rel_path!r}")
        if type(count) is not int or count <= 0:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} must have positive count")
        if type(first_id) is not str or not first_id or type(last_id) is not str or not last_id:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} has invalid id bounds")
        if first_id > last_id:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} has inverted id bounds")
        if previous_last_id is not None and first_id <= previous_last_id:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} overlaps previous shard ids")
        if type(digest) is not str or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise CapabilityRegistryError(f"Invalid sha256 digest for capability registry shard {rel_path!r}")
        seen_paths.add(rel_path)
        previous_last_id = last_id
        total += count
    if total != capability_count:
        raise CapabilityRegistryError(
            f"Capability registry manifest capability_count {capability_count} does not match shard sum {total}"
        )
    return dict(manifest)


def _read_capability_registry_bundle(path: str | Path) -> tuple[bytes, tuple[tuple[str, bytes], ...]]:
    manifest_path = Path(path)
    manifest_bytes = manifest_path.read_bytes()
    manifest = _parse_capability_registry_manifest(manifest_bytes)
    shard_entries: list[tuple[str, bytes]] = []
    for entry in manifest["shards"]:
        rel_path = entry["path"]
        shard_path = _resolve_registry_shard_path(manifest_path, rel_path)
        if not shard_path.is_file():
            raise FileNotFoundError(f"Missing capability registry shard: {shard_path}")
        shard_entries.append((rel_path, shard_path.read_bytes()))
    return manifest_bytes, tuple(shard_entries)


def _decode_capability_registry_bundle(
    manifest_bytes: bytes,
    shard_entries: tuple[tuple[str, bytes], ...],
) -> dict[str, Any]:
    manifest = _parse_capability_registry_manifest(manifest_bytes)
    expected_shards = manifest["shards"]
    if len(shard_entries) != len(expected_shards):
        raise CapabilityRegistryError("Capability registry shard bundle count does not match manifest")
    capabilities: list[Any] = []
    previous_id: str | None = None
    for entry, (rel_path, raw_bytes) in zip(expected_shards, shard_entries):
        if rel_path != entry["path"]:
            raise CapabilityRegistryError(
                f"Capability registry shard order mismatch: expected {entry['path']!r}, got {rel_path!r}"
            )
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha != entry["sha256"]:
            raise CapabilityRegistryError(
                f"Capability registry shard {rel_path!r} sha256 mismatch: "
                f"expected {entry['sha256']}, got {actual_sha}"
            )
        try:
            shard_doc = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CapabilityRegistryError(f"Malformed capability registry shard {rel_path!r}: {exc}") from exc
        if not isinstance(shard_doc, dict) or set(shard_doc) != {"capabilities"}:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} must contain only capabilities")
        rows = shard_doc["capabilities"]
        if not isinstance(rows, list) or len(rows) != entry["count"]:
            raise CapabilityRegistryError(
                f"Capability registry shard {rel_path!r} count mismatch: expected {entry['count']}, "
                f"got {len(rows) if isinstance(rows, list) else type(rows).__name__}"
            )
        for row in rows:
            if not isinstance(row, Mapping) or type(row.get("id")) is not str or not row["id"]:
                raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} contains invalid capability row")
            cap_id = row["id"]
            if previous_id is not None and cap_id <= previous_id:
                raise CapabilityRegistryError(
                    f"Capability registry shard {rel_path!r} capabilities are not strictly sorted by id: {cap_id!r}"
                )
            previous_id = cap_id
        if rows[0]["id"] != entry["first_id"] or rows[-1]["id"] != entry["last_id"]:
            raise CapabilityRegistryError(f"Capability registry shard {rel_path!r} id bounds do not match contents")
        capabilities.extend(rows)
    if len(capabilities) != manifest["capability_count"]:
        raise CapabilityRegistryError("Assembled capability registry count does not match manifest")
    document = {key: manifest[key] for key in _CAPABILITY_REGISTRY_MANIFEST_META_FIELDS}
    document["capabilities"] = capabilities
    return document


def read_capability_registry_document(path: str | Path) -> dict[str, Any]:
    manifest_bytes, shard_entries = _read_capability_registry_bundle(path)
    return _decode_capability_registry_bundle(manifest_bytes, shard_entries)


def write_capability_registry_document(
    path: str | Path,
    doc: Mapping[str, Any],
    *,
    shard_count: int = DEFAULT_CAPABILITY_REGISTRY_SHARD_COUNT,
) -> dict[str, Any]:
    if type(shard_count) is not int or shard_count < 1:
        raise CapabilityRegistryError("shard_count must be a positive integer")
    if not isinstance(doc, Mapping):
        raise CapabilityRegistryError("Capability registry document must be an object")
    if "format" in doc:
        raise CapabilityRegistryError("Capability registry document must not already contain 'format'")
    expected_keys = frozenset({*_CAPABILITY_REGISTRY_MANIFEST_META_FIELDS, "capabilities"})
    if set(doc) != expected_keys:
        raise CapabilityRegistryError("Invalid capability registry document fields")
    raw_caps = doc["capabilities"]
    if not isinstance(raw_caps, list):
        raise CapabilityRegistryError("Capability registry capabilities must be a list")
    cap_ids: list[str] = []
    for row in raw_caps:
        if not isinstance(row, Mapping) or type(row.get("id")) is not str or not row["id"]:
            raise CapabilityRegistryError("Capability registry row must be an object with a string id")
        cap_ids.append(row["id"])
    if len(cap_ids) != len(set(cap_ids)):
        raise CapabilityRegistryError("Capability registry contains duplicate capability ids")
    sorted_caps = sorted(raw_caps, key=lambda item: item["id"])

    manifest_path = Path(path)
    shard_dir_name = f"{manifest_path.stem}-shards"
    shard_dir = manifest_path.parent / shard_dir_name
    actual_shards = min(shard_count, len(sorted_caps)) if sorted_caps else 0
    shards_meta: list[dict[str, Any]] = []
    shard_files: list[tuple[str, str]] = []
    if actual_shards:
        q, r = divmod(len(sorted_caps), actual_shards)
        start = 0
        for index in range(actual_shards):
            end = start + q + (1 if index < r else 0)
            chunk = sorted_caps[start:end]
            shard_text = json.dumps({"capabilities": chunk}, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
            rel_path = f"{shard_dir_name}/shard-{index:02d}.json"
            digest = hashlib.sha256(shard_text.encode("utf-8")).hexdigest()
            shards_meta.append({
                "count": len(chunk),
                "first_id": chunk[0]["id"],
                "last_id": chunk[-1]["id"],
                "path": rel_path,
                "sha256": digest,
            })
            shard_files.append((rel_path, shard_text))
            start = end

    manifest = {key: doc[key] for key in _CAPABILITY_REGISTRY_MANIFEST_META_FIELDS}
    manifest.update({
        "capability_count": len(sorted_caps),
        "format": CAPABILITY_REGISTRY_SHARD_FORMAT,
        "shard_count": actual_shards,
        "shards": shards_meta,
    })
    manifest_text = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n"

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    expected_names = set()
    if shard_files:
        shard_dir.mkdir(parents=True, exist_ok=True)
        for rel_path, shard_text in shard_files:
            shard_path = _resolve_registry_shard_path(manifest_path, rel_path)
            shard_path.write_text(shard_text, encoding="utf-8", newline="\n")
            expected_names.add(shard_path.name)
    if shard_dir.is_dir():
        for existing in sorted(shard_dir.iterdir()):
            if existing.is_file() and existing.name not in expected_names:
                existing.unlink()
        if not expected_names:
            shard_dir.rmdir()
    manifest_path.write_text(manifest_text, encoding="utf-8", newline="\n")
    return json.loads(manifest_text)
