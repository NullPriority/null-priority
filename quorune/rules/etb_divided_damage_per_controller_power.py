"""Neutral CR 115.6 / 120.4 / 400.7 / 603.3d / 608.2b / 608.2h owner for ETB divided power damage with reciprocal damage.

Handles clauses of the form:
    "When this creature enters, it deals X damage divided as you choose among
     up to X target creatures, where X is its power. Each of those creatures
     deals damage equal to its power to this creature."

Key invariants:
- Reuses existing trusted capabilities only (0 new capabilities):
  ``damage.batch.announced_allocation``, ``damage.creature_power.fixed_interaction``,
  ``target.revalidate_resolution``, ``trigger.effect.fixed_event``,
  ``trigger.event.normalized_zone_change``, and ``trigger.placement.apnap``.
- Locks X to the entering creature's effective power (including entry counters
  and static anthems) as the triggered ability is placed onto the stack via
  ``bind_etb_divided_damage_target_schema`` (with LKI fallback if the source
  already left the battlefield).
- Uses native ``semantic.target`` announcement and ``DamageAllocationSpec`` v2
  so each chosen target receives at least 1 damage, shares sum to X (or 0
  targets for 0 damage), and changing power after announcement does not alter
  X or the recorded division.
- Honors CR 608.2b target revalidation by aligning ``item.targets`` (including
  ``None`` slots for illegal targets) with the recorded ``shares`` array:
  illegal targets neither receive their share nor deal damage back, and shares
  are never redistributed.
- Submits all outgoing divided damage and all reciprocal creature-power damage
  (when the original source incarnation remains on the battlefield) in one
  simultaneous ``resolve_damage_batch`` transaction so targeted creatures deal
  damage back before state-based actions check lethal damage.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from ..announced_damage import (
    ANNOUNCED_DAMAGE_CONTEXT,
    DAMAGE_ALLOCATION_FIELD,
    DamageAllocationSpec,
)
from ..damage import DamageError, damage_proposal, resolve_damage_batch
from ..damage_source import DamageSourceSnapshot
from ..errors import GameRuleError
from ..object_query import exact_numeric_characteristic
from ..replacement.immutable import FrozenMap, thaw_value
from .damage_snapshots import source_snapshot
from .effect_shape_walkers import nested_effects


FIELD = "etb_divided_damage_per_controller_power_version"
VERSION = 1
SCHEMA_MARKER = "etb_divided_damage_per_controller_power_schema_version"
SOURCE_POWER_LKI_CONTEXT = "etb_divided_damage_source_power_lki"
SOURCE_SNAPSHOT_LKI_CONTEXT = "etb_divided_damage_source_snapshot"

OPERATION = "etb_divided_damage_per_controller_power"
TEMPLATE_ID = "etb-divided-damage-per-controller-power-v1"
MECHANIC = "etb-divided-damage-per-controller-power"

ACTIVE_ZONE = "battlefield"
EVENT = "permanent.enter.self"

# Literal tuple of existing trusted capabilities only (0 new capabilities;
# avoids circular imports with semantic_runtime.effect_handlers).
DEPENDENCIES: tuple[str, ...] = (
    "damage.batch.announced_allocation",
    "damage.creature_power.fixed_interaction",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    "cr-120-damage",
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

_ALLOWED_BASE_KEYS = frozenset({"op", FIELD})
_ALLOWED_BOUND_KEYS = frozenset({
    "reason",
    "_runtime_source",
    "_stack_ref",
    "_source_ref",
    "_source_object_id",
    "_source_logical_object_id",
    "_source_lki_damage",
    "_divided_damage_bound",
    "_targets_current",
    "_target_snapshots",
    "_announced_allocation",
    "_replacement_event_ids",
    "_replacement_selections",
    "replacement_selections",
})


def etb_divided_damage_effect() -> dict[str, Any]:
    """Build the canonical unbound effect payload for this mechanic."""
    return {"op": OPERATION, FIELD: VERSION}


def etb_divided_damage_target_schema() -> dict[str, Any]:
    """Build the unbound target schema marker resolved when stacked."""
    return {
        "groups": [
            {
                "id": "creatures",
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "min": 0,
                "max": 0,
                "distinct": True,
            }
        ],
        SCHEMA_MARKER: VERSION,
    }


def etb_divided_damage_bound_target_schema(total: int) -> dict[str, Any]:
    """Build the stack-placement target schema with locked integer total X."""
    if type(total) is not int or total < 0:
        raise ValueError("Locked divided damage total must be a nonnegative integer")
    spec = DamageAllocationSpec(total, schema_version=2)
    return {
        "groups": [
            {
                "id": "creatures",
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "min": 0,
                "max": total,
                "distinct": True,
            }
        ],
        DAMAGE_ALLOCATION_FIELD: spec.to_dict(),
    }


def validate_effect_dict(effect: Mapping[str, Any]) -> None:
    """Validate an unbound or runtime-bound effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("ETB divided damage effect must be a mapping")
    unknown = set(effect) - _ALLOWED_BASE_KEYS - _ALLOWED_BOUND_KEYS
    if unknown:
        raise ValueError(f"Unknown keys in ETB divided damage effect: {sorted(unknown)}")
    if effect.get("op") != OPERATION:
        raise ValueError(f"Unexpected op: {effect.get('op')!r}")
    version = effect.get(FIELD)
    if type(version) is not int or version != VERSION:
        raise ValueError(f"Unsupported {FIELD}: {version!r}")


def uses_etb_divided_damage(program: Any) -> bool:
    """Return True when ``program`` carries this mechanic's effect marker."""
    effects = getattr(program, "effects", ())
    return any(isinstance(effect, Mapping) and FIELD in effect for effect in nested_effects(effects))


def etb_divided_damage_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    cost_schema: Any = None,
    active_zone: str | None = ACTIVE_ZONE,
    event: str | None = EVENT,
    event_condition: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """Return existing capability dependencies for an exact matching trigger node."""
    if (
        active_zone != ACTIVE_ZONE
        or event != EVENT
        or cost_schema is not None
        or event_condition not in (None, {})
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or FIELD not in effects[0]
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    try:
        validate_effect_dict(effects[0])
    except (TypeError, ValueError):
        return ()
    if set(effects[0]) - _ALLOWED_BASE_KEYS:
        return ()
    if thaw_value(target_schema) != etb_divided_damage_target_schema():
        return ()
    return DEPENDENCIES


def etb_divided_damage_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Fail-closed runtime dependency resolver for compiled card programs."""
    if not uses_etb_divided_damage(program):
        return ()
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ())
        or getattr(program, "trigger_limit", None) is not None
        or FrozenMap(getattr(program, "event_condition", None) or {}) != FrozenMap({})
    ):
        raise ValueError("ETB divided power damage requires a plain self-enter trigger")
    ability_id = getattr(program, "ability_id", None)
    if type(ability_id) is not str or not ability_id.startswith("trigger:"):
        raise ValueError("ETB divided power damage requires a trigger ability id")
    effects = getattr(program, "effects", ())
    if len(effects) != 1:
        raise ValueError("ETB divided power damage requires exactly one effect")
    validate_effect_dict(effects[0])
    if set(effects[0]) - _ALLOWED_BASE_KEYS:
        raise ValueError("Compiled ETB divided power damage effect cannot carry runtime-bound fields")
    actual_schema = getattr(program, "target_schema", None)
    if not isinstance(actual_schema, Mapping) or thaw_value(actual_schema) != etb_divided_damage_target_schema():
        raise ValueError("ETB divided power damage target_schema does not match its unbound marker")
    return DEPENDENCIES


def _effective_creature_power(
    host: Any,
    card: Any,
    *,
    characteristics: Mapping[str, Any] | None = None,
) -> int | None:
    effective = (
        dict(characteristics)
        if characteristics is not None
        else host._effective_card_data(card)
    )
    card_types = host._type_parts(str(effective.get("type_line") or ""))[0]
    if "creature" not in card_types:
        return None
    power = exact_numeric_characteristic(card, effective, "power")
    return power if type(power) is int else None


def _matching_live_source(host: Any, object_id: Any, logical_object_id: Any) -> Any | None:
    if type(object_id) is not str or not object_id:
        return None
    card = host.state.cards.get(object_id)
    if card is None or getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
        return None
    if (
        type(logical_object_id) is str
        and logical_object_id
        and getattr(card, "logical_object_id", None) != logical_object_id
    ):
        return None
    return card


def capture_etb_divided_damage_source_context(
    host: Any,
    source: Any,
    program: Any,
    event: str,
    source_characteristics: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Capture LKI source power and damage snapshot when a self-enter trigger triggers."""
    if event != EVENT or program is None or not uses_etb_divided_damage(program):
        return {}
    power = _effective_creature_power(host, source, characteristics=source_characteristics)
    snap = source_snapshot(
        host,
        source.ref,
        controller=source.controller,
        source_card=source,
        characteristics=source_characteristics,
        combat=False,
    )
    result: dict[str, Any] = {
        "source_logical_object_id": source.logical_object_id,
        SOURCE_SNAPSHOT_LKI_CONTEXT: snap.to_dict(),
    }
    if type(power) is int:
        result[SOURCE_POWER_LKI_CONTEXT] = power
    return result


def bind_etb_divided_damage_target_schema(
    host: Any,
    item: Any,
    program: Any,
    schema: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    """Bind X from live effective power (or LKI) when stacking the triggered ability."""
    if not isinstance(schema, Mapping) or SCHEMA_MARKER not in schema:
        return schema
    if program is None or not uses_etb_divided_damage(program):
        return schema
    if schema.get(SCHEMA_MARKER) != VERSION or thaw_value(schema) != etb_divided_damage_target_schema():
        raise ValueError("ETB divided power damage target schema marker is invalid")
    context = getattr(item, "context", None) or {}
    existing = context.get(ANNOUNCED_DAMAGE_CONTEXT)
    if isinstance(existing, Mapping) and "total" in existing:
        locked_total = existing["total"]
        if type(locked_total) is not int or locked_total < 0:
            raise ValueError("Recorded divided damage total is malformed")
        return etb_divided_damage_bound_target_schema(locked_total)
    live_source = _matching_live_source(
        host,
        getattr(item, "source_object_id", None),
        context.get("source_logical_object_id"),
    )
    if live_source is not None:
        raw_power = _effective_creature_power(host, live_source)
    else:
        raw_power = context.get(SOURCE_POWER_LKI_CONTEXT)
    if raw_power is None:
        total = 0
    elif type(raw_power) is int:
        total = max(0, raw_power)
    else:
        raise ValueError("Source power for ETB divided damage must be an integer")
    return etb_divided_damage_bound_target_schema(total)


def _snapshot_matches_live_card(card: Any, snapshot: Mapping[str, Any] | None) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
        return False
    if not isinstance(snapshot, Mapping):
        return False
    for field_name in ("object_id", "logical_object_id"):
        expected = snapshot.get(field_name)
        if type(expected) is str and expected and getattr(card, field_name, None) != expected:
            return False
    expected_zcc = snapshot.get("zone_change_counter")
    if type(expected_zcc) is int and getattr(card, "zone_change_counter", None) != expected_zcc:
        return False
    return True


def _require_current_resolving_item(host: Any, stack_ref: Any) -> Any:
    if type(stack_ref) is not str or not stack_ref:
        raise GameRuleError("ETB divided damage resolution is missing its stack ref")
    stack = getattr(getattr(host, "state", None), "stack", ())
    item = stack[-1] if stack else None
    if item is None or getattr(item, "ref", None) != stack_ref:
        raise GameRuleError("ETB divided damage resolving stack item mismatch")
    return item


def bind_etb_divided_damage_per_controller_power(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind revalidated target slots, locked allocation, and source LKI for resolution."""
    if raw_effect.get("_divided_damage_bound") is True and "_stack_ref" in raw_effect:
        return dict(raw_effect)
    validate_effect_dict(raw_effect)
    context = getattr(item, "context", None) or {}
    if context.get("targets_revalidated") is not True:
        raise GameRuleError("ETB divided damage requires revalidated target slots")
    announcement_raw = context.get(ANNOUNCED_DAMAGE_CONTEXT)
    if not isinstance(announcement_raw, Mapping):
        raise GameRuleError("ETB divided damage is missing its announced allocation")
    announcement = dict(thaw_value(announcement_raw))
    total = announcement.get("total")
    spec = DamageAllocationSpec(total, schema_version=2)
    targets = list(getattr(item, "targets", ()))
    spec.read_announcement(announcement, count=len(targets))
    snapshots_raw = context.get("target_snapshots") or {}
    if not isinstance(snapshots_raw, Mapping):
        raise GameRuleError("ETB divided damage has malformed target snapshots")
    bound_snapshots: dict[str, dict[str, Any]] = {}
    for ref in targets:
        if ref is None:
            continue
        if type(ref) is not str or not ref:
            raise GameRuleError("Invalid target ref in ETB divided damage")
        snap = snapshots_raw.get(ref)
        if isinstance(snap, Mapping):
            bound_snapshots[ref] = dict(thaw_value(snap))
    source_obj_id = getattr(item, "source_object_id", None)
    source_logical_id = context.get("source_logical_object_id")
    live_source = _matching_live_source(host, source_obj_id, source_logical_id)
    if live_source is not None:
        source_ref = str(live_source.ref)
        source_lki = source_snapshot(
            host, source_ref, controller=item.controller, source_card=live_source, combat=False,
        ).to_dict()
    else:
        raw_lki = context.get(SOURCE_SNAPSHOT_LKI_CONTEXT)
        source_lki = dict(thaw_value(raw_lki)) if isinstance(raw_lki, Mapping) else None
        source_ref = str(source_lki["ref"]) if source_lki and source_lki.get("ref") else str(item.ref)
    return {
        **etb_divided_damage_effect(),
        "_stack_ref": str(item.ref),
        "_source_ref": source_ref,
        "_source_object_id": source_obj_id,
        "_source_logical_object_id": source_logical_id,
        "_source_lki_damage": source_lki,
        "_divided_damage_bound": True,
        "_targets_current": targets,
        "_target_snapshots": bound_snapshots,
        "_announced_allocation": announcement,
    }


def _build_damage_proposals(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    stack_ref: str,
    reason: str,
) -> tuple[list[Any], list[tuple[str, int]], list[tuple[str, int]], str]:
    targets = effect.get("_targets_current")
    announcement = effect.get("_announced_allocation")
    snapshots = effect.get("_target_snapshots") or {}
    if not isinstance(targets, (list, tuple)) or not isinstance(announcement, Mapping):
        raise GameRuleError("ETB divided damage binding is incomplete")
    total = announcement.get("total")
    spec = DamageAllocationSpec(total, schema_version=2)
    shares = spec.read_announcement(announcement, count=len(targets))
    live_source = _matching_live_source(
        host, effect.get("_source_object_id"), effect.get("_source_logical_object_id"),
    )
    if live_source is not None:
        source_ref = str(live_source.ref)
        source_override = source_snapshot(
            host, source_ref, controller=actor, source_card=live_source, combat=False,
        )
    else:
        raw_lki = effect.get("_source_lki_damage")
        source_override = DamageSourceSnapshot.from_dict(thaw_value(raw_lki)) if isinstance(raw_lki, Mapping) else None
        source_ref = str(effect.get("_source_ref") or (source_override.ref if source_override else stack_ref))
    proposals: list[Any] = []
    outgoing: list[tuple[str, int]] = []
    reciprocal: list[tuple[str, int]] = []
    for index, (ref, share) in enumerate(zip(targets, shares, strict=True)):
        if ref is None:
            continue
        try:
            target_card = host._resolve_object(actor, ref, zones={"battlefield"})
        except Exception:
            continue
        if not _snapshot_matches_live_card(target_card, snapshots.get(ref)):
            continue
        proposals.append(
            damage_proposal(
                host,
                proposal_id=f"damage.etb-divided:{stack_ref}:out:{index}",
                actor=actor,
                source_ref=source_ref,
                target=target_card.ref,
                amount=share,
                combat=False,
                reason=reason,
                source_override=source_override,
            )
        )
        outgoing.append((target_card.ref, share))
        if live_source is not None:
            target_power = _effective_creature_power(host, target_card)
            if type(target_power) is int and target_power > 0:
                target_snap = source_snapshot(
                    host, target_card.ref, controller=target_card.controller, source_card=target_card, combat=False,
                )
                proposals.append(
                    damage_proposal(
                        host,
                        proposal_id=f"damage.etb-divided:{stack_ref}:back:{index}",
                        actor=actor,
                        source_ref=target_card.ref,
                        target=live_source.ref,
                        amount=target_power,
                        combat=False,
                        reason=reason,
                        source_override=target_snap,
                    )
                )
                reciprocal.append((target_card.ref, target_power))
    return proposals, outgoing, reciprocal, source_ref


def execute_etb_divided_damage_per_controller_power_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = OPERATION,
    reason: str = "",
) -> dict[str, Any]:
    """Deal announced divided damage and simultaneous reciprocal damage back."""
    if operation != OPERATION:
        raise GameRuleError(f"Unexpected operation for ETB divided damage: {operation!r}")
    validate_effect_dict(effect)
    if effect.get("_divided_damage_bound") is not True:
        raise GameRuleError("ETB divided damage requires a bound trigger effect")
    item = _require_current_resolving_item(host, effect.get("_stack_ref"))
    if item.controller != actor:
        raise GameRuleError("ETB divided damage controller mismatch")
    label = reason or "Deal divided damage equal to power and receive reciprocal damage"
    proposals, outgoing, reciprocal, source_ref = _build_damage_proposals(
        host, effect, actor=actor, stack_ref=str(item.ref), reason=label,
    )
    if not proposals:
        return {
            "resolved": True,
            "source_ref": source_ref,
            "dealt_amount": 0,
            "outgoing": (),
            "reciprocal": (),
        }
    replacement_ids = effect.get("_replacement_event_ids") or ()
    if replacement_ids:
        if len(replacement_ids) != len(proposals):
            raise GameRuleError("ETB divided damage replacement event IDs mismatch")
        proposals = [
            replace(proposal, proposal_id=str(replacement_ids[index]))
            for index, proposal in enumerate(proposals)
        ]
    selections = tuple(
        effect.get("_replacement_selections") or effect.get("replacement_selections") or ()
    )
    try:
        result = resolve_damage_batch(host, tuple(proposals), replacement_selections=selections)
    except DamageError as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(
        actor,
        "effect.damage",
        f"Dealt {len(outgoing)} divided damage share(s) with {len(reciprocal)} reciprocal hit(s).",
        {
            "source": source_ref,
            "outgoing": [[ref, amt] for ref, amt in outgoing],
            "reciprocal": [[ref, amt] for ref, amt in reciprocal],
            "dealt_amount": result.dealt_amount,
            "reason": label,
            "damage_events": [event.semantic_context() for event in result.events],
        },
        importance=2,
        changed_objects=list(result.changed_objects),
        changed_players=list(result.changed_players),
    )
    return {
        "resolved": True,
        "source_ref": source_ref,
        "dealt_amount": result.dealt_amount,
        "outgoing": tuple(outgoing),
        "reciprocal": tuple(reciprocal),
    }


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SCHEMA_MARKER",
    "SOURCE_POWER_LKI_CONTEXT",
    "SOURCE_SNAPSHOT_LKI_CONTEXT",
    "TEMPLATE_ID",
    "VERSION",
    "bind_etb_divided_damage_per_controller_power",
    "bind_etb_divided_damage_target_schema",
    "capture_etb_divided_damage_source_context",
    "etb_divided_damage_bound_target_schema",
    "etb_divided_damage_effect",
    "etb_divided_damage_node_capabilities",
    "etb_divided_damage_runtime_dependencies",
    "etb_divided_damage_target_schema",
    "execute_etb_divided_damage_per_controller_power_effect",
    "uses_etb_divided_damage",
    "validate_effect_dict",
]
