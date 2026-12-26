from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import marshal
from operator import attrgetter
import threading
from typing import Any, Iterable, Mapping, Sequence

from ..semantic_runtime.activated_abilities import (
    is_structural_activated_ability_catalog_program,
)
from ..util import stable_json


TRUST_BASES = {
    "capability_closed",
    "legacy_reviewed",
    "mixed",
    "provisional",
    "unresolved",
    "non_rules_governed",
}
FORMAT_PROFILE_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "traditional": (),
    "commander_duel": (),
    "commander_review": (),
}


# Pins are independent review decisions, never generated from the current
# declarations. Each binds the sorted direct roots for one complete profile.
# The live registry still checks their transitive closure and evidence.
FORMAT_INVENTORY_PINS: dict[str, str] = {}


def _hash(value: Any) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


def _clone(value: Any) -> Any:
    return json.loads(json.dumps(value))


def _copy_json_value(value: Any) -> Any:
    kind = type(value)
    if kind is dict:
        return {k: _copy_json_value(v) for k, v in value.items()}
    if kind is list:
        return [_copy_json_value(item) for item in value]
    if kind in (str, int, float, bool) or value is None:
        return value
    return _clone(value)


_TRUST_CLOSURE_CACHE_MAX = 4096
_TRUST_CLOSURE_CACHE: OrderedDict[bytes, dict[str, Any]] = OrderedDict()
_TRUST_CLOSURE_LOCK = threading.Lock()
_TRUST_CLOSURE_HITS = 0
_TRUST_CLOSURE_MISSES = 0
_TRUST_CLOSURE_BYPASSES = 0
_TRUST_SEMANTIC_PROGRAM_TYPE = None
_TRUST_SEMANTIC_PROGRAM_KEY_VALUES = None
_TRUST_RUNTIME_REQ_MOD = None
_TRUST_NONHUMAN_UNDYING_MOD = None
_STOCK_NONHUMAN_UNDYING_CHECK = None
_STOCK_NONHUMAN_UNDYING_CHECK_CODE = None


def _get_trust_program_accessors():
    global _TRUST_SEMANTIC_PROGRAM_TYPE, _TRUST_SEMANTIC_PROGRAM_KEY_VALUES
    program_type = _TRUST_SEMANTIC_PROGRAM_TYPE
    if program_type is None:
        from ..semantics import SemanticProgram

        program_type = SemanticProgram
        _TRUST_SEMANTIC_PROGRAM_KEY_VALUES = attrgetter(*SemanticProgram.__slots__)
        _TRUST_SEMANTIC_PROGRAM_TYPE = program_type
    return program_type, _TRUST_SEMANTIC_PROGRAM_KEY_VALUES


def _trust_closure_cache_key(
    abilities: Sequence[Any],
    residuals: Sequence[Mapping[str, Any]],
    *,
    oracle_source_hash: str,
    rulings_source_hash: str,
) -> bytes | None:
    if type(oracle_source_hash) is not str or type(rulings_source_hash) is not str:
        return None
    if type(abilities) not in (tuple, list) or type(residuals) not in (tuple, list):
        return None
    program_type, key_values = _get_trust_program_accessors()
    if not all(type(ability) is program_type for ability in abilities):
        return None
    if not all(type(residual) is dict for residual in residuals):
        return None
    try:
        raw = marshal.dumps(
            (
                oracle_source_hash,
                rulings_source_hash,
                tuple(key_values(ability) for ability in abilities),
                tuple(residuals),
            ),
            2,
        )
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(raw).digest()


def _trust_cache_valid() -> bool:
    if (
        _hash is not _STOCK_TRUST_HASH
        or getattr(_hash, "__code__", None) is not _STOCK_TRUST_HASH_CODE
        or _layer is not _STOCK_TRUST_LAYER
        or getattr(_layer, "__code__", None) is not _STOCK_TRUST_LAYER_CODE
        or _ambient_surfaces is not _STOCK_TRUST_AMBIENT_SURFACES
        or getattr(_ambient_surfaces, "__code__", None) is not _STOCK_TRUST_AMBIENT_SURFACES_CODE
        or _compatibility_row is not _STOCK_TRUST_COMPATIBILITY_ROW
        or getattr(_compatibility_row, "__code__", None) is not _STOCK_TRUST_COMPATIBILITY_ROW_CODE
        or _semantic_ability_trust_inputs is not _STOCK_TRUST_SEMANTIC_INPUTS
        or getattr(_semantic_ability_trust_inputs, "__code__", None) is not _STOCK_TRUST_SEMANTIC_INPUTS_CODE
        or _ability_input_blockers is not _STOCK_TRUST_ABILITY_BLOCKERS
        or getattr(_ability_input_blockers, "__code__", None) is not _STOCK_TRUST_ABILITY_BLOCKERS_CODE
        or is_structural_activated_ability_catalog_program is not _STOCK_TRUST_CATALOG_CHECK
        or getattr(is_structural_activated_ability_catalog_program, "__code__", None) is not _STOCK_TRUST_CATALOG_CHECK_CODE
    ):
        return False
    global _TRUST_RUNTIME_REQ_MOD, _TRUST_NONHUMAN_UNDYING_MOD
    global _STOCK_NONHUMAN_UNDYING_CHECK, _STOCK_NONHUMAN_UNDYING_CHECK_CODE
    rr_mod = _TRUST_RUNTIME_REQ_MOD
    if rr_mod is None:
        from . import runtime_requirements as rr_mod
        _TRUST_RUNTIME_REQ_MOD = rr_mod
    current_rr = getattr(rr_mod, "program_dynamic_runtime_requirements", None)
    stock_rr = getattr(rr_mod, "_STOCK_PROGRAM_DYNAMIC", None)
    stock_rr_code = getattr(rr_mod, "_STOCK_PROGRAM_DYNAMIC_CODE", None)
    if (
        stock_rr is None
        or current_rr is not stock_rr
        or getattr(current_rr, "__code__", None) is not stock_rr_code
    ):
        return False
    if not rr_mod.persistent_requirements_cache_valid():
        return False
    nh_mod = _TRUST_NONHUMAN_UNDYING_MOD
    if nh_mod is None:
        from ..rules import nonhuman_undying_anthem as nh_mod
        _TRUST_NONHUMAN_UNDYING_MOD = nh_mod
        _STOCK_NONHUMAN_UNDYING_CHECK = nh_mod.nonhuman_undying_anthem_linkage_blockers
        _STOCK_NONHUMAN_UNDYING_CHECK_CODE = getattr(_STOCK_NONHUMAN_UNDYING_CHECK, "__code__", None)
    current_nh = getattr(nh_mod, "nonhuman_undying_anthem_linkage_blockers", None)
    if (
        current_nh is not _STOCK_NONHUMAN_UNDYING_CHECK
        or getattr(current_nh, "__code__", None) is not _STOCK_NONHUMAN_UNDYING_CHECK_CODE
    ):
        return False
    return True


def trust_closure_cache_stats() -> dict[str, int]:
    """Return a snapshot of persistent trust closure cache counters."""
    with _TRUST_CLOSURE_LOCK:
        size = len(_TRUST_CLOSURE_CACHE)
    return {
        "hits": _TRUST_CLOSURE_HITS,
        "misses": _TRUST_CLOSURE_MISSES,
        "bypasses": _TRUST_CLOSURE_BYPASSES,
        "size": size,
        "max_size": _TRUST_CLOSURE_CACHE_MAX,
    }


def _layer(
    *,
    kind: str,
    status: str,
    direct: Iterable[str] = (),
    reachable: Iterable[str] = (),
    profiles: Iterable[str] = (),
    registry_fingerprints: Iterable[str] = (),
    evidence_fingerprints: Iterable[str] = (),
    blockers: Iterable[str] = (),
    trusted: bool,
) -> dict[str, Any]:
    value = {
        "kind": kind,
        "status": status,
        "direct": sorted(set(str(item) for item in direct)),
        "reachable": sorted(set(str(item) for item in reachable)),
        "profiles": sorted(set(str(item) for item in profiles)),
        "registry_fingerprints": sorted(
            set(str(item) for item in registry_fingerprints)
        ),
        "evidence_fingerprints": sorted(
            set(str(item) for item in evidence_fingerprints)
        ),
        "blockers": sorted(set(str(item) for item in blockers)),
        "trusted": bool(trusted),
    }
    value["fingerprint"] = _hash(value)
    return value


def _ambient_surfaces(abilities: Sequence[Any]) -> list[str]:
    surfaces: set[str] = set()
    for ability in abilities:
        surfaces.add(f"event:{ability.event}")
        surfaces.add(f"zone:{ability.active_zone}")
        for effect in ability.effects:
            operation = str(effect.get("op") or "").strip()
            if operation:
                surfaces.add(f"effect:{operation}")
        for handler in ability.handlers:
            handler_id = str(handler.get("handler_id") or "").strip()
            if handler_id:
                surfaces.add(f"handler:{handler_id}")
        schema = ability.target_schema
        if isinstance(schema, Mapping):
            for category in schema.get("categories", []):
                surfaces.add(f"target:{category}")
            for zone in schema.get("zones", []):
                surfaces.add(f"target-zone:{zone}")
    return sorted(surfaces)


def _compatibility_row(
    ability: Any,
    *,
    oracle_source_hash: str,
    rulings_source_hash: str,
) -> dict[str, Any]:
    component_ids = sorted(
        {
            str(value)
            for value in ability.provenance.get(
                "runtime_component_ids", []
            )
        }
    )
    handler_ids = sorted(
        {
            str(handler.get("handler_id"))
            for handler in ability.handlers
            if handler.get("handler_id")
        }
    )
    return {
        "ability_id": ability.ability_id,
        "semantic_key": ability.key,
        "source_oracle_hash": oracle_source_hash,
        "source_rulings_hash": rulings_source_hash,
        "handler_ids": handler_ids,
        "component_ids": component_ids,
        "tests": sorted(set(str(value) for value in ability.tests)),
        "replay_provenance": {
            "semantic_key": ability.key,
            "semantic_schema_version": ability.semantic_schema_version,
            "version": ability.version,
        },
        "removal_condition": str(
            ability.provenance.get("compatibility_removal_condition")
            or "Replace this reviewed compatibility ability with a current "
            "CardProgram whose complete runtime dependency closure is trusted."
        ),
    }


def _semantic_ability_trust_inputs(
    abilities: Sequence[Any],
) -> tuple[tuple[Any, ...], bool]:
    values = tuple(
        ability
        for ability in abilities
        if not is_structural_activated_ability_catalog_program(ability)
    )
    return values, bool(values)


def _ability_input_blockers(ability: Any, *, oracle_source_hash: str, rulings_source_hash: str) -> set[str]:
    """Validate one ability's descriptor minima and pinned source identity."""
    blockers: set[str] = set()
    if ability.capability_closure is not None:
        from .runtime_requirements import program_dynamic_runtime_requirements
        required, runtime_blockers = program_dynamic_runtime_requirements(ability)
        blockers.update(f'ability:{ability.ability_id}:{value}' for value in runtime_blockers)
        blockers.update(f'ability:{ability.ability_id}:capability:undeclared_runtime_dependency:{value}'
                        for value in required - set(ability.capability_dependencies))
    if ability.requires_arbiter:
        blockers.add(f'ability:{ability.ability_id}:requires_arbiter')
    if ability.provenance.get('source_oracle_hash') != oracle_source_hash:
        blockers.add(f'ability:{ability.ability_id}:stale_oracle_source')
    if ability.provenance.get('source_rulings_hash') != rulings_source_hash:
        blockers.add(f'ability:{ability.ability_id}:stale_rulings_source')
    return blockers


def build_program_trust_closure(
    abilities: Sequence[Any],
    residuals: Sequence[Mapping[str, Any]],
    *,
    oracle_source_hash: str,
    rulings_source_hash: str,
) -> dict[str, Any]:
    global _TRUST_RUNTIME_REQ_MOD
    rr_mod = _TRUST_RUNTIME_REQ_MOD
    if rr_mod is None:
        from . import runtime_requirements as rr_mod
        _TRUST_RUNTIME_REQ_MOD = rr_mod
    if rr_mod._deck_requirement_cache.get() is None:
        with rr_mod.deck_requirement_snapshot():
            return _build_program_trust_closure_inner(
                abilities,
                residuals,
                oracle_source_hash=oracle_source_hash,
                rulings_source_hash=rulings_source_hash,
            )
    return _build_program_trust_closure_inner(
        abilities,
        residuals,
        oracle_source_hash=oracle_source_hash,
        rulings_source_hash=rulings_source_hash,
    )


def _collect_trust_closure_inputs(
    abilities: Sequence[Any],
    residuals: Sequence[Mapping[str, Any]],
    *,
    oracle_source_hash: str,
    rulings_source_hash: str,
) -> tuple[
    set[str],
    set[str],
    set[str],
    set[str],
    set[str],
    set[str],
    list[str],
    list[str],
    list[dict[str, Any]],
    bool,
    bool,
]:
    semantic_abilities, all_ignored = _semantic_ability_trust_inputs(abilities)
    direct: set[str] = set()
    reachable: set[str] = set()
    blockers: set[str] = set()
    profiles: set[str] = set()
    registries: set[str] = set()
    evidence: set[str] = set()
    legacy: list[str] = []
    capability_closed: list[str] = []
    compatibility: list[dict[str, Any]] = []
    provisional = False
    for ability in semantic_abilities:
        direct.update(ability.capability_dependencies)
        closure = ability.capability_closure
        if closure is None:
            legacy.append(ability.ability_id)
            reviewed = (
                ability.trust_level in {"trusted", "intentionally_ignored"}
                and ability.provenance.get("review_status") == "reviewed"
                and bool(ability.tests)
            )
            if reviewed:
                compatibility.append(
                    _compatibility_row(
                        ability,
                        oracle_source_hash=oracle_source_hash,
                        rulings_source_hash=rulings_source_hash,
                    )
                )
            else:
                provisional = True
        else:
            capability_closed.append(ability.ability_id)
            reachable.update(
                str(value) for value in closure.get("reachable", [])
            )
            blockers.update(
                str(value) for value in closure.get("blockers", [])
            )
            if closure.get("profile"):
                profiles.add(str(closure["profile"]))
            if closure.get("registry_fingerprint"):
                registries.add(str(closure["registry_fingerprint"]))
            if closure.get("evidence_fingerprint"):
                evidence.add(str(closure["evidence_fingerprint"]))
            if closure.get("trusted") is not True:
                blockers.add(
                    f"ability:{ability.ability_id}:capability_untrusted"
                )
        if ability.trust_level not in {"trusted", "intentionally_ignored"}:
            provisional = True
        if ability.trust_level != "intentionally_ignored":
            all_ignored = False
        blockers.update(_ability_input_blockers(ability, oracle_source_hash=oracle_source_hash,
                                                rulings_source_hash=rulings_source_hash))
    from ..rules.nonhuman_undying_anthem import nonhuman_undying_anthem_linkage_blockers
    blockers.update(nonhuman_undying_anthem_linkage_blockers(semantic_abilities))
    for residual in residuals:
        if residual.get("material", True):
            residual_id = str(residual.get("residual_id") or "unknown")
            face_id = str(residual.get("face_id") or "unknown")
            blockers.add(f"residual:{face_id}:{residual_id}")
    return (
        direct,
        reachable,
        blockers,
        profiles,
        registries,
        evidence,
        legacy,
        capability_closed,
        compatibility,
        provisional,
        all_ignored,
    )


def _assemble_trust_closure_result(
    abilities: Sequence[Any],
    direct: set[str],
    reachable: set[str],
    blockers: set[str],
    profiles: set[str],
    registries: set[str],
    evidence: set[str],
    legacy: list[str],
    capability_closed: list[str],
    compatibility: list[dict[str, Any]],
    provisional: bool,
    all_ignored: bool,
) -> dict[str, Any]:
    if blockers:
        trust_basis = "unresolved"
    elif provisional:
        trust_basis = "provisional"
    elif all_ignored:
        trust_basis = "non_rules_governed"
    elif capability_closed and legacy:
        trust_basis = "mixed"
    elif legacy:
        trust_basis = "legacy_reviewed"
    else:
        trust_basis = "capability_closed"
    trusted = trust_basis in {
        "capability_closed",
        "legacy_reviewed",
        "mixed",
        "non_rules_governed",
    }
    intrinsic = _layer(
        kind="intrinsic",
        status="resolved" if not blockers else "blocked",
        direct=direct,
        reachable=reachable,
        profiles=profiles,
        registry_fingerprints=registries,
        evidence_fingerprints=evidence,
        blockers=blockers,
        trusted=trusted,
    )
    if profiles:
        format_layer = _layer(
            kind="format",
            status="declared_empty",
            profiles=profiles,
            registry_fingerprints=registries,
            evidence_fingerprints=evidence,
            trusted=True,
        )
    else:
        format_layer = _layer(
            kind="format",
            status="unbound",
            blockers=("format_profile:unbound",),
            trusted=False,
        )
    result = {
        "capability_dependencies": sorted(direct),
        "capability_reachable": sorted(reachable),
        "profiles": sorted(profiles),
        "registry_fingerprints": sorted(registries),
        "evidence_fingerprints": sorted(evidence),
        "legacy_ability_ids": sorted(set(legacy)),
        "capability_closed_ability_ids": sorted(set(capability_closed)),
        "ambient_interaction_surfaces": _ambient_surfaces(abilities),
        "compatibility_provenance": sorted(
            compatibility, key=lambda row: row["ability_id"]
        ),
        "trust_basis": trust_basis,
        "strict_capability_ready": (
            trust_basis == "capability_closed" and trusted
        ),
        "closure_layers": {
            "intrinsic": intrinsic,
            "format": format_layer,
            "match": _layer(
                kind="match",
                status="unbound",
                blockers=("match_context:unbound",),
                trusted=False,
            ),
            "dynamic": _layer(
                kind="dynamic",
                status="unbound",
                blockers=("dynamic_state:unbound",),
                trusted=False,
            ),
        },
        "blockers": sorted(blockers),
        "trusted": trusted,
    }
    result["fingerprint"] = _hash(result)
    return result


def _build_program_trust_closure_inner(
    abilities: Sequence[Any],
    residuals: Sequence[Mapping[str, Any]],
    *,
    oracle_source_hash: str,
    rulings_source_hash: str,
) -> dict[str, Any]:
    global _TRUST_CLOSURE_HITS, _TRUST_CLOSURE_MISSES, _TRUST_CLOSURE_BYPASSES
    cache_key = _trust_closure_cache_key(
        abilities,
        residuals,
        oracle_source_hash=oracle_source_hash,
        rulings_source_hash=rulings_source_hash,
    )
    can_cache = cache_key is not None and _trust_cache_valid()
    if can_cache:
        with _TRUST_CLOSURE_LOCK:
            cached = _TRUST_CLOSURE_CACHE.get(cache_key)
            if cached is not None:
                _TRUST_CLOSURE_CACHE.move_to_end(cache_key)
        if cached is not None:
            _TRUST_CLOSURE_HITS += 1
            return _copy_json_value(cached)
    elif cache_key is not None:
        _TRUST_CLOSURE_BYPASSES += 1

    inputs = _collect_trust_closure_inputs(
        abilities,
        residuals,
        oracle_source_hash=oracle_source_hash,
        rulings_source_hash=rulings_source_hash,
    )
    result = _assemble_trust_closure_result(abilities, *inputs)
    if cache_key is not None and _trust_cache_valid():
        stored = _copy_json_value(result)
        with _TRUST_CLOSURE_LOCK:
            _TRUST_CLOSURE_CACHE[cache_key] = stored
            _TRUST_CLOSURE_CACHE.move_to_end(cache_key)
            while len(_TRUST_CLOSURE_CACHE) > _TRUST_CLOSURE_CACHE_MAX:
                _TRUST_CLOSURE_CACHE.popitem(last=False)
        _TRUST_CLOSURE_MISSES += 1
    return result


_STOCK_TRUST_HASH = _hash
_STOCK_TRUST_HASH_CODE = _hash.__code__
_STOCK_TRUST_LAYER = _layer
_STOCK_TRUST_LAYER_CODE = _layer.__code__
_STOCK_TRUST_AMBIENT_SURFACES = _ambient_surfaces
_STOCK_TRUST_AMBIENT_SURFACES_CODE = _ambient_surfaces.__code__
_STOCK_TRUST_COMPATIBILITY_ROW = _compatibility_row
_STOCK_TRUST_COMPATIBILITY_ROW_CODE = _compatibility_row.__code__
_STOCK_TRUST_SEMANTIC_INPUTS = _semantic_ability_trust_inputs
_STOCK_TRUST_SEMANTIC_INPUTS_CODE = _semantic_ability_trust_inputs.__code__
_STOCK_TRUST_ABILITY_BLOCKERS = _ability_input_blockers
_STOCK_TRUST_ABILITY_BLOCKERS_CODE = _ability_input_blockers.__code__
_STOCK_TRUST_CATALOG_CHECK = is_structural_activated_ability_catalog_program
_STOCK_TRUST_CATALOG_CHECK_CODE = is_structural_activated_ability_catalog_program.__code__


def compute_match_trust_closure(
    programs: Iterable[Any],
    *,
    registry: Any,
    profile: str,
    dynamic_capabilities: Iterable[str] = (),
) -> dict[str, Any]:
    """Conservatively bind all loaded programs to one match environment."""

    values = tuple(programs)
    intrinsic = sorted(
        {
            dependency
            for program in values
            for dependency in program.capability_dependencies
        }
    )
    format_dependencies = FORMAT_PROFILE_CAPABILITIES.get(profile)
    blockers: set[str] = set()
    compatibility_blockers: set[str] = set()
    if format_dependencies is None:
        format_dependencies = ()
        blocker = f"format_profile:unknown:{profile}"
        blockers.add(blocker)
        compatibility_blockers.add(blocker)
    elif not isinstance(format_dependencies, tuple) or not all(
        isinstance(root, str) and root and root == root.strip()
        for root in format_dependencies
    ):
        format_dependencies = ()
        blocker = f"format_profile:invalid_inventory:{profile}"
        blockers.add(blocker)
        compatibility_blockers.add(blocker)
    elif (
        not format_dependencies
        or len(set(format_dependencies)) != len(format_dependencies)
        or FORMAT_INVENTORY_PINS.get(profile) != _hash(sorted(format_dependencies))
    ):
        # Partial inventories still participate in ordinary dependency checks.
        blockers.add(f"format_profile:capability_inventory_incomplete:{profile}")
    match_requested = sorted(set(intrinsic) | set(format_dependencies))
    match = registry.closure(match_requested, profile=profile)
    dynamic_requested = sorted(set(str(value) for value in dynamic_capabilities))
    dynamic = registry.closure(dynamic_requested, profile=profile)
    blockers.update(match.blockers)
    blockers.update(dynamic.blockers)
    compatibility_blockers.update(match.blockers)
    compatibility_blockers.update(dynamic.blockers)
    for program in values:
        basis = str(program.trust_closure.get("trust_basis") or "unresolved")
        if basis in {"provisional", "unresolved"}:
            blocker = f"program:{program.oracle_id}:trust_basis:{basis}"
            blockers.add(blocker)
            compatibility_blockers.add(blocker)
        elif basis in {"legacy_reviewed", "mixed"}:
            blockers.add(f"program:{program.oracle_id}:trust_basis:{basis}")
    result = {
        "profile": profile,
        "program_fingerprints": sorted(program.fingerprint for program in values),
        "intrinsic_capabilities": intrinsic,
        "format_capabilities": sorted(format_dependencies),
        "match_closure": match.to_dict(),
        "dynamic_closure": dynamic.to_dict(),
        "legacy_reviewed_programs": sorted(
            program.oracle_id
            for program in values
            if program.trust_closure.get("trust_basis")
            in {"legacy_reviewed", "mixed"}
        ),
        "blockers": sorted(blockers),
        "compatibility_blockers": sorted(compatibility_blockers),
        "strict_capability_ready": (
            not blockers
            and all(
                program.trust_closure.get("strict_capability_ready") is True
                for program in values
            )
        ),
        "compatible_ready": not compatibility_blockers,
    }
    result["fingerprint"] = _hash(result)
    return result
