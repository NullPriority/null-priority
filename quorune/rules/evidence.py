from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from threading import RLock
from typing import TYPE_CHECKING, Any, Mapping

from ..native_rules import native as _native
from ..util import stable_json
from . import component_resolution, evidence_storage
from .evidence_storage import read_evidence_document

if TYPE_CHECKING:
    from .capabilities import _NormalizedRegistryBacking


CAPABILITY_EVIDENCE_SCHEMA_VERSION = 1
EVIDENCE_CLASSES = {
    "positive",
    "negative",
    "interaction",
    "multiplayer",
    "privacy",
    "replay",
    "rollback",
    "property",
    "fuzz",
    "mutation",
}
MINIMUM_TRUSTED_EVIDENCE = frozenset(
    {"positive", "negative", "replay", "mutation"}
)
DEFAULT_CAPABILITY_EVIDENCE = (
    Path(__file__).resolve().with_name("capability-evidence.json")
)
_INDEX_FIELDS = {
    "schema_version",
    "registry_fingerprint",
    "declaration_source_fingerprint",
    "declarations",
    "fingerprint",
}
_DECLARATION_FIELDS = {
    "capability_id",
    "evidence_class",
    "test_id",
    "official_rule_ids",
    "supported_profiles",
    "applicability_note",
}
_TEST_ID = re.compile(
    r"^tests\.test_[a-z0-9_]+(?:\.[A-Za-z_][A-Za-z0-9_]*)?\.test_[a-z0-9_]+$"
)


class CapabilityEvidenceError(ValueError):
    """A capability-evidence artifact is stale, ambiguous, or malformed."""


def _hash(value: Any) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


def _strings(value: Any, *, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise CapabilityEvidenceError(
            f"{field} must be a list of nonempty strings"
        )
    result = tuple(str(item) for item in value)
    if len(result) != len(set(result)):
        raise CapabilityEvidenceError(f"{field} must contain unique values")
    return result


def _verified_strings(
    value: Any, *, field: str, verified: dict[tuple[str, ...], tuple[str, ...]],
) -> tuple[str, ...]:
    # Per-index cache of validated immutable string lists from decoded JSON.
    if isinstance(value, list):
        try:
            return verified[tuple(value)]
        except (KeyError, TypeError):
            pass
    result = _strings(value, field=field)
    verified[result] = result
    return result


def _exact_fields(
    value: Mapping[str, Any],
    expected: set[str],
    *,
    field: str,
) -> None:
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        detail = []
        if missing:
            detail.append("missing " + ", ".join(missing))
        if unknown:
            detail.append("unknown " + ", ".join(unknown))
        raise CapabilityEvidenceError(f"{field} fields: {'; '.join(detail)}")


def _checked_evidence_declarations(raw, registry):
    """Check the evidence envelope and return its declarations for validation."""
    _exact_fields(raw, _INDEX_FIELDS, field="capability evidence index")
    if isinstance(raw.get("schema_version"), bool) or raw.get("schema_version") != CAPABILITY_EVIDENCE_SCHEMA_VERSION:
        raise CapabilityEvidenceError("Unsupported capability evidence schema_version")
    if raw.get("registry_fingerprint") != registry.fingerprint:
        raise CapabilityEvidenceError("Capability evidence registry fingerprint is stale")
    declarations = raw.get("declarations")
    if not isinstance(declarations, list):
        raise CapabilityEvidenceError("declarations must be a list")
    return declarations


def _validate_evidence_declaration_row(
    index: int,
    row: Any,
    *,
    declaration_fields: frozenset[str] | set[str],
    declaration_field_count: int,
    capability_rules_profiles: Mapping[str, tuple[frozenset[str], frozenset[str]]],
    known_profiles: frozenset[str],
    evidence_classes: set[str],
    test_id_pattern: re.Pattern[str],
    valid_test_ids: set[str],
    identities: set[tuple[str, str, str]],
    verified_strings: dict[tuple[str, ...], tuple[str, ...]],
    verified_sets: dict[tuple[str, ...], frozenset[str]],
    previous_identity: tuple[str, str, str] | None,
    canonical_order: bool,
) -> tuple[str, str, tuple[str, ...], tuple[str, str, str], bool]:
    if type(row) is dict:
        if len(row) != declaration_field_count or row.keys() != declaration_fields:
            _exact_fields(row, declaration_fields, field=f"declarations[{index}]")
    else:
        if not isinstance(row, Mapping):
            raise CapabilityEvidenceError(
                f"declarations[{index}] must be an object"
            )
        _exact_fields(
            row, declaration_fields, field=f"declarations[{index}]"
        )
    capability_id = str(row.get("capability_id") or "")
    expected_meta = capability_rules_profiles.get(capability_id)
    if expected_meta is None:
        raise CapabilityEvidenceError(
            f"Unknown capability evidence target: {capability_id}"
        )
    expected_rules, expected_cap_profiles = expected_meta
    evidence_class = str(row.get("evidence_class") or "")
    if evidence_class not in evidence_classes:
        raise CapabilityEvidenceError(
            f"Unknown evidence class: {evidence_class}"
        )
    test_id = str(row.get("test_id") or "")
    if test_id not in valid_test_ids:
        if test_id_pattern.fullmatch(test_id) is None:
            raise CapabilityEvidenceError(
                f"Invalid fully qualified test_id: {test_id!r}"
            )
        valid_test_ids.add(test_id)
    identity = (capability_id, evidence_class, test_id)
    if identity in identities:
        raise CapabilityEvidenceError(
            "Duplicate capability evidence declaration: "
            + ":".join(identity)
        )
    identities.add(identity)
    rules = _verified_strings(
        row.get("official_rule_ids"),
        field=f"declarations[{index}].official_rule_ids",
        verified=verified_strings,
    )
    profiles = _verified_strings(
        row.get("supported_profiles"),
        field=f"declarations[{index}].supported_profiles",
        verified=verified_strings,
    )
    if not rules:
        raise CapabilityEvidenceError(
            f"declarations[{index}] requires official_rule_ids"
        )
    rules_set = verified_sets.get(rules)
    if rules_set is None:
        rules_set = frozenset(rules)
        verified_sets[rules] = rules_set
    if rules_set != expected_rules:
        raise CapabilityEvidenceError(
            f"{test_id} must cite the current official rules for "
            f"{capability_id}"
        )
    profiles_set = verified_sets.get(profiles)
    if profiles_set is None:
        profiles_set = frozenset(profiles)
        verified_sets[profiles] = profiles_set
    if not profiles or not (
        profiles_set <= known_profiles and profiles_set <= expected_cap_profiles
    ):
        raise CapabilityEvidenceError(
            f"{test_id} cites unsupported profiles for {capability_id}"
        )
    note = str(row.get("applicability_note") or "").strip()
    if not note:
        raise CapabilityEvidenceError(
            f"{test_id} requires an applicability_note"
        )
    if canonical_order:
        canonical_order = (
            (previous_identity is None or previous_identity < identity)
            and len(row) == declaration_field_count
            and row["capability_id"] == capability_id
            and row["evidence_class"] == evidence_class
            and row["test_id"] == test_id
            and tuple(row["official_rule_ids"]) == rules
            and tuple(row["supported_profiles"]) == profiles
            and row["applicability_note"] == note
        )
    return capability_id, evidence_class, profiles, identity, canonical_order


def _verify_trusted_capability_coverage(
    capabilities: Mapping[str, Mapping[str, Any]],
    evidence_by_capability: Mapping[str, set[str]],
    profiles_by_capability_evidence: Mapping[tuple[str, str], set[str]],
) -> None:
    for capability in capabilities.values():
        if capability["status"] != "trusted":
            continue
        capability_id = capability["id"]
        supplied = evidence_by_capability.get(capability_id, set())
        required = (
            set(capability["required_evidence"])
            | MINIMUM_TRUSTED_EVIDENCE
        )
        missing = required - supplied
        if missing:
            raise CapabilityEvidenceError(
                f"Trusted {capability_id} lacks explicit evidence: "
                + ", ".join(sorted(missing))
            )
        expected_profiles = set(capability["supported_profiles"])
        for evidence_class in sorted(required):
            covered_profiles = profiles_by_capability_evidence.get(
                (capability_id, evidence_class), set()
            )
            missing_profiles = expected_profiles - covered_profiles
            if missing_profiles:
                raise CapabilityEvidenceError(
                    f"Trusted {capability_id} {evidence_class} evidence "
                    "does not cover supported profiles: "
                    + ", ".join(sorted(missing_profiles))
                )


def validate_capability_evidence_index(
    value: Mapping[str, Any],
    *,
    registry: Any,
    _owns_document: bool = False,
) -> str:
    """Validate a generated index without importing or inspecting tests.

    Test discovery belongs to the generator/CI boundary. Runtime validation
    binds the already-validated index to the exact capability registry and
    proves that every trusted capability has its declared evidence classes.
    """

    # The file loader owns its freshly decoded JSON tree. Validation reads its
    # children and only removes the fingerprint from the shallow root copy.
    raw = dict(value) if _owns_document else json.loads(json.dumps(dict(value)))
    declarations = _checked_evidence_declarations(raw, registry)
    known_profiles = frozenset(registry.profiles)
    capabilities = {row["id"]: row for row in registry.capabilities()}
    capability_rules_profiles = {
        cap_id: (frozenset(cap["official_rules"]), frozenset(cap["supported_profiles"]))
        for cap_id, cap in capabilities.items()
    }
    evidence_by_capability: dict[str, set[str]] = {}
    profiles_by_capability_evidence: dict[
        tuple[str, str], set[str]
    ] = {}
    identities: set[tuple[str, str, str]] = set()
    verified_strings: dict[tuple[str, ...], tuple[str, ...]] = {}
    verified_sets: dict[tuple[str, ...], frozenset[str]] = {}
    valid_test_ids: set[str] = set()
    declaration_fields = _DECLARATION_FIELDS
    declaration_field_count = len(declaration_fields)
    test_id_pattern = _TEST_ID
    evidence_classes = EVIDENCE_CLASSES
    previous_identity: tuple[str, str, str] | None = None
    canonical_order = True
    for index, row in enumerate(declarations):
        (
            capability_id,
            evidence_class,
            profiles,
            previous_identity,
            canonical_order,
        ) = _validate_evidence_declaration_row(
            index,
            row,
            declaration_fields=declaration_fields,
            declaration_field_count=declaration_field_count,
            capability_rules_profiles=capability_rules_profiles,
            known_profiles=known_profiles,
            evidence_classes=evidence_classes,
            test_id_pattern=test_id_pattern,
            valid_test_ids=valid_test_ids,
            identities=identities,
            verified_strings=verified_strings,
            verified_sets=verified_sets,
            previous_identity=previous_identity,
            canonical_order=canonical_order,
        )
        evidence_by_capability.setdefault(capability_id, set()).add(
            evidence_class
        )
        profiles_by_capability_evidence.setdefault(
            (capability_id, evidence_class), set()
        ).update(profiles)
    # Check canonical representation after validating every declaration.
    if not canonical_order:
        raise CapabilityEvidenceError(
            "Capability evidence declarations are not canonically ordered"
        )
    _verify_trusted_capability_coverage(
        capabilities,
        evidence_by_capability,
        profiles_by_capability_evidence,
    )
    fingerprint = str(raw.pop("fingerprint") or "")
    if fingerprint != _hash(raw):
        raise CapabilityEvidenceError(
            "Capability evidence fingerprint does not match"
        )
    return fingerprint


def load_capability_evidence_index(
    path: str | Path = DEFAULT_CAPABILITY_EVIDENCE,
    *,
    registry: Any,
) -> tuple[dict[str, Any], str]:
    value = read_evidence_document(path)
    fingerprint = validate_capability_evidence_index(
        value, registry=registry
    )
    return value, fingerprint


def capability_evidence_fingerprint(value: Mapping[str, Any]) -> str:
    payload = dict(value)
    payload.pop("fingerprint", None)
    return _hash(payload)


_VALIDATION_REGISTRY: ContextVar[dict[str, Any] | None] = ContextVar(
    "validation_registry", default=None
)


@contextmanager
def _capability_validation_snapshot():
    """Share validated read-only inputs within one synchronous validation operation."""
    if _VALIDATION_REGISTRY.get() is not None:
        yield
        return
    token = _VALIDATION_REGISTRY.set({})
    try:
        yield
    finally:
        _VALIDATION_REGISTRY.reset(token)


def _packed_fingerprint(registry, manifest_bytes, shard_entries):
    """Use one metadata check per group and a native, ordered reference scan.

    Accept only the exact compact v2 generated format. Any rejected shape or
    noncanonical value is sent to the regular validator for its usual diagnostic.
    Neither generated hashes nor caller-supplied counts establish trust alone.
    """
    encode = getattr(_native, "packed_evidence_rows", None)
    if encode is None:
        return None
    manifest = evidence_storage._parse_evidence_manifest(manifest_bytes)
    raw = {**manifest["document"], "declarations": []}
    _checked_evidence_declarations(raw, registry)
    if type(raw["declaration_source_fingerprint"]) is not str or type(raw["fingerprint"]) is not str:
        return None
    expected = raw.pop("fingerprint")
    # Use the regular canonical encoder for the envelope. Stream only one
    # shard of row bytes at a time, without materializing 87k Python records.
    head, marker, tail = stable_json(raw).partition('"declarations":[]')
    if not marker or not manifest["declaration_count"]:
        return None
    digest = hashlib.sha256((head + '"declarations":[').encode("utf8"))
    capabilities = {row["id"]: row for row in registry.capabilities()}
    rules = {
        key: (frozenset(row["official_rules"]), frozenset(row["supported_profiles"]))
        for key, row in capabilities.items()
    }
    profiles = frozenset(registry.profiles)
    supplied = {}
    covered = {}
    valid_ids = set()
    verified, sets = {}, {}
    prior = None
    for entry, text in evidence_storage._checked_shards(manifest, shard_entries):
        shard = json.loads(text)
        if (type(shard) is not dict or shard.keys() != {"document", "storage_schema_version", "test_ids", "groups"}
                or type(shard["storage_schema_version"]) is not int or shard["storage_schema_version"] != 2
                or shard["document"] != {} or type(shard["groups"]) is not list or type(shard["test_ids"]) is not list
                or entry["count"] > 250_000):
            return None
        for test in shard["test_ids"]:
            if type(test) is not str or (test not in valid_ids and _TEST_ID.fullmatch(test) is None):
                return None
            valid_ids.add(test)
        packed = encode(shard["groups"], shard["test_ids"], entry["count"])
        if packed is None:
            return None
        rows, first, last, classes = packed
        if prior is not None:
            if prior >= first:
                return None
            digest.update(b",")
        prior = last
        digest.update(rows)
        del packed, rows
        # Native checked exact keys, ordinals, references, identities, test
        # table usage and order. Retain the Python owner's metadata policy.
        for group, kinds in zip(shard["groups"], classes, strict=True):
            if not EVIDENCE_CLASSES.issuperset(kinds):
                return None
            position, kind, test = group["references"][0]
            row = {**group["common"], "evidence_class": kind, "test_id": shard["test_ids"][test]}
            key, _, names, _, canonical = _validate_evidence_declaration_row(
                position, row, declaration_fields=_DECLARATION_FIELDS, declaration_field_count=len(_DECLARATION_FIELDS),
                capability_rules_profiles=rules, known_profiles=profiles, evidence_classes=EVIDENCE_CLASSES,
                test_id_pattern=_TEST_ID, valid_test_ids=valid_ids, identities=set(), verified_strings=verified,
                verified_sets=sets, previous_identity=None, canonical_order=True,
            )
            if not canonical:
                return None
            supplied.setdefault(key, set()).update(kinds)
            for kind in kinds:
                covered.setdefault((key, kind), set()).update(names)
    _verify_trusted_capability_coverage(capabilities, supplied, covered)
    digest.update(("]" + tail).encode("utf8"))
    return expected if digest.hexdigest() == expected else None


def _expanded_fingerprint(registry, manifest_bytes, shard_entries):
    value = evidence_storage._decode_evidence_bundle(manifest_bytes, shard_entries, use_cache=False)
    return validate_capability_evidence_index(value, registry=registry, _owns_document=True)


def _validation_policy(registry_type):
    from .. import util
    from .capabilities import _json_decoder_policy

    functions = (
        validate_capability_evidence_index, _checked_evidence_declarations, _exact_fields, _verified_strings,
        _validate_evidence_declaration_row, _verify_trusted_capability_coverage,
        _strings, _hash, component_resolution.decode_utf8_source,
        stable_json, util._python_stable_json, evidence_storage.unpack_evidence_document, evidence_storage._checked_shards,
        evidence_storage._read_evidence_bundle, evidence_storage._decode_evidence_bundle,
        evidence_storage._parse_evidence_manifest, evidence_storage._resolve_shard_path,
        hashlib.sha256, registry_type.capabilities,
        registry_type.profiles.fget, registry_type.fingerprint.fget, _packed_fingerprint, _expanded_fingerprint,
        getattr(_native, "packed_evidence_rows", None), getattr(_native, "canonical_json", None),
    )
    return (
        tuple((function, getattr(function, '__code__', None)) for function in functions),
        _TEST_ID, Mapping,
        CAPABILITY_EVIDENCE_SCHEMA_VERSION, frozenset(EVIDENCE_CLASSES),
        frozenset(MINIMUM_TRUSTED_EVIDENCE), frozenset(_INDEX_FIELDS),
        frozenset(_DECLARATION_FIELDS), registry_type, _json_decoder_policy(),
    )


def _stock_validation_policy():
    from .capabilities import CapabilityRegistry

    return _validation_policy(CapabilityRegistry)


_PACKED_POLICY = _stock_validation_policy()


class _VerifiedEvidenceFingerprintCache:
    """Bound successful validation to exact current bytes and policy, never mutable objects."""

    def __init__(self, capacity=4):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("Cache capacity must be a positive integer")
        self.capacity = capacity
        self._entries = OrderedDict()
        self._lock = RLock()

    def fingerprint(self, registry, path):
        path = Path(path)
        manifest_bytes, shard_entries = evidence_storage._read_evidence_bundle(path)
        # A per-instance reader has no class-level policy identity. Never let
        # it consume or populate a certificate shared by other registries.
        reader = registry.capabilities
        if (getattr(reader, "__self__", None) is not registry
                or getattr(reader, "__func__", None) is not type(registry).capabilities):
            return _expanded_fingerprint(registry, manifest_bytes, shard_entries)
        policy = _validation_policy(type(registry))
        content_digest = hashlib.sha256(manifest_bytes)
        for rel_path, shard_bytes in shard_entries:
            content_digest.update(rel_path.encode('utf-8'))
            content_digest.update(b'\0')
            content_digest.update(hashlib.sha256(shard_bytes).digest())
        key = (str(path.resolve()), registry.fingerprint,
               content_digest.hexdigest(), policy)
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)
                return self._entries[key]
            # Validate the same captured bytes that established identity; a
            # second path read could certify different content under this key.
            fingerprint = None
            if policy == _PACKED_POLICY:
                try:
                    fingerprint = _packed_fingerprint(registry, manifest_bytes, shard_entries)
                except (TypeError, ValueError, OverflowError):
                    # Use the ordinary decoder to preserve error type, ordering and text.
                    pass
            if fingerprint is None:
                fingerprint = _expanded_fingerprint(registry, manifest_bytes, shard_entries)
            self._entries[key] = fingerprint
            while len(self._entries) > self.capacity:
                self._entries.popitem(last=False)
            return fingerprint


_DEFAULT_EVIDENCE_FINGERPRINT_CACHE = _VerifiedEvidenceFingerprintCache()


@dataclass(frozen=True, slots=True)
class _PreparedRegistry:
    path: Path
    source: tuple[bytes, tuple[tuple[str, bytes], ...]]
    root: Path
    manifest: Any
    backing: _NormalizedRegistryBacking
    verified_rows: Mapping[str, bytes] | None = None


_SOURCE_MANIFEST_TYPE = getattr(_native, "CapabilitySourceManifest", None)
_SOURCE_MANIFEST_MATCHES = getattr(_SOURCE_MANIFEST_TYPE, "matches", None)


class _VerifiedRegistryBackingCache:
    """Keep one exact component-source proof and privately normalized registry."""

    def __init__(self):
        self._entry: _PreparedRegistry | None = None
        self._lock = RLock()

    def registry(self, registry_path):
        from . import capabilities

        registry_type = capabilities.CapabilityRegistry
        stock_policy = capabilities._STOCK_REGISTRY_PREPARATION_POLICY
        if (
            _SOURCE_MANIFEST_TYPE is None
            or getattr(_native, "CapabilitySourceManifest", None) is not _SOURCE_MANIFEST_TYPE
            or _SOURCE_MANIFEST_TYPE.matches is not _SOURCE_MANIFEST_MATCHES
            or component_resolution._COMPONENT_SOURCES.get() is not None
            or capabilities._registry_preparation_policy() != stock_policy
        ):
            return registry_type.from_path(registry_path)

        path = Path(registry_path).absolute()
        manifest_bytes, shard_entries = capabilities._read_capability_registry_bundle(path)
        source = (manifest_bytes, shard_entries)
        root = component_resolution.component_source_root()
        with self._lock:
            entry = self._entry
        if (
            entry is not None and entry.path == path and entry.root == root and entry.source == source
            and entry.manifest.matches() and capabilities._registry_preparation_policy() == stock_policy
        ):
            return registry_type._from_normalized_backing(entry.backing)

        with component_resolution._component_source_snapshot(capture_bytes=True) as sources:
            registry = registry_type._from_registry_bundle(manifest_bytes, shard_entries)
        if sources.source_bytes is not None and capabilities._registry_preparation_policy() == stock_policy:
            manifest = _SOURCE_MANIFEST_TYPE(
                list(sources.containing_directories.items()), list(sources.files.items()), list(sources.source_bytes.items()),
            )
            verified_rows = None
            registry_rows = registry._registry_rows()
            if len(registry_rows) >= 64:
                import marshal as _marshal
                from types import MappingProxyType as _MappingProxyType

                try:
                    verified_rows = _MappingProxyType({
                        cap_id: _marshal.dumps(row, 4)
                        for cap_id, row in registry_rows.items()
                    })
                except (TypeError, ValueError):
                    verified_rows = None
            prepared = _PreparedRegistry(path, source, sources.root, manifest, registry._normalized_backing(), verified_rows)
            with self._lock:
                self._entry = prepared
        return registry


_DEFAULT_REGISTRY_BACKING_CACHE = _VerifiedRegistryBackingCache()


def _load_verified_default_capability_registry(registry_path):

    batch = _VALIDATION_REGISTRY.get()
    if batch is not None and "registry" in batch:
        return batch["registry"]
    registry = _DEFAULT_REGISTRY_BACKING_CACHE.registry(registry_path)
    fingerprint = _DEFAULT_EVIDENCE_FINGERPRINT_CACHE.fingerprint(
        registry, DEFAULT_CAPABILITY_EVIDENCE
    )
    registry.mark_evidence_verified(fingerprint)
    if batch is not None:
        batch["registry"] = registry
    return registry
