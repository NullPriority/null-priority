"""Turn-bounded delayed trigger for subtype combat damage dealt to any player.

CR 603.7, 603.3d, 608.2b, 608.2h, 400.7, 613.1d:
"Until end of turn, whenever a/an <Subtype> deals combat damage to a player,
it deals that much damage to target creature that player controls."
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..commander_damage_identity_model import PhysicalCommanderDamageIdentities
from ..continuous_effect_state import ResolutionEffectSource
from ..creature_subtypes import canonical_creature_subtype
from ..damage_source import DamageSourceSnapshot
from ..permanent_event_state_model import PermanentEventState
from ..replacement.immutable import thaw_value
from ..target_source import (
    TARGETING_SOURCE_CONTEXT,
    TargetingSourceBinding,
    capture_targeting_source,
)
from .effect_shape_walkers import contains_nested_key


FIELD = "eot_subtype_combat_damage_version"
VERSION = 1
SUBTYPE_FIELD = "subtype"
CAPABILITY = "trigger.delayed.eot_subtype_combat_damage"
MECHANIC = "eot-subtype-combat-damage-trigger"
TEMPLATE = "eot-subtype-combat-damage-target-creature-v1"
SOURCE_SNAPSHOT_CONTEXT = "eot_subtype_combat_damage_source_snapshot"
OCCURRENCE_CONTEXT = "eot_subtype_combat_damage_occurrence"

DEPENDENCIES = (
    CAPABILITY,
    "damage.amount.positive",
    "damage.result.creature_mark",
    "damage.source.event_object_current_or_lki",
    "target.permanent.characteristic_predicate",
    "target.revalidate_resolution",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", "controller", FIELD, SUBTYPE_FIELD})
_ALLOWED_CONDITION_KEYS = frozenset({FIELD, SUBTYPE_FIELD, "combat"})
_ALLOWED_TEMPLATE_KEYS = frozenset({"label", "context"})
_ALLOWED_SAGA_EVENTS = frozenset(
    {f"saga.chapter.{n}" for n in range(1, 7)}
)


def canonical_watched_subtype(value: Any) -> str:
    """Return the canonical lowercase CR 205.3m creature subtype or raise."""
    if type(value) is not str:
        raise ValueError("EOT subtype combat-damage trigger requires a string creature subtype")
    canonical = canonical_creature_subtype(value)
    if canonical is None:
        raise ValueError(f"Unsupported creature subtype for EOT combat-damage trigger: {value!r}")
    return canonical


def eot_subtype_combat_damage_effect(subtype: str) -> dict[str, Any]:
    """Return the closed effect dict scheduling this delayed trigger."""
    canonical = canonical_watched_subtype(subtype)
    return {
        "op": "delayed_trigger",
        "controller": "$controller",
        FIELD: VERSION,
        SUBTYPE_FIELD: canonical,
    }


def eot_subtype_combat_damage_label(subtype: str) -> str:
    canonical = canonical_watched_subtype(subtype)
    return f"Deal combat damage dealt by a {canonical.title()} to target creature that player controls"


def eot_subtype_combat_damage_target_schema(damaged_player: str) -> dict[str, Any]:
    """Target schema for 'target creature that player controls'."""
    if type(damaged_player) is not str or not damaged_player.strip():
        raise ValueError("Damaged player seat must be a nonempty string")
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "controller_seat": damaged_player,
        "count": 1,
    }


def _extract_effect_subtype(effect: Any) -> str | None:
    if not isinstance(effect, Mapping):
        return None
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != "delayed_trigger"
        or raw.get("controller") != "$controller"
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        return None
    raw_subtype = raw.get(SUBTYPE_FIELD)
    if type(raw_subtype) is not str:
        return None
    canonical = canonical_creature_subtype(raw_subtype)
    if canonical is None or raw_subtype != canonical:
        return None
    return canonical


def eot_subtype_combat_damage_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    if _extract_effect_subtype(effects[0]) is None:
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "event_condition", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    if (event, active_zone) == ("resolve", "stack"):
        return True
    if event in _ALLOWED_SAGA_EVENTS and active_zone == "battlefield":
        return True
    return False


def eot_subtype_combat_damage_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = eot_subtype_combat_damage_node_capabilities(
        effects, getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "EOT subtype combat-damage delayed trigger requires its exact untargeted spell or Saga chapter program"
        )
    return required


def validate_eot_subtype_combat_damage_trigger(trigger: Any) -> str:
    """Validate one waiting DelayedTrigger instance and return its canonical subtype."""
    condition = getattr(trigger, "condition", None)
    if not isinstance(condition, Mapping) or set(condition) != _ALLOWED_CONDITION_KEYS:
        raise ValueError("EOT subtype combat-damage trigger condition is malformed")
    if type(condition.get(FIELD)) is not int or condition[FIELD] != VERSION:
        raise ValueError("Unsupported EOT subtype combat-damage trigger version")
    if condition.get("combat") is not True:
        raise ValueError("EOT subtype combat-damage trigger must watch combat damage only")
    raw_subtype = condition.get(SUBTYPE_FIELD)
    if type(raw_subtype) is not str:
        raise ValueError("EOT subtype combat-damage trigger subtype must be a string")
    subtype = canonical_watched_subtype(raw_subtype)
    if raw_subtype != subtype:
        raise ValueError("EOT subtype combat-damage trigger subtype must be canonical lowercase")
    if getattr(trigger, "event_kind", None) != "damage.dealt":
        raise ValueError("EOT subtype combat-damage trigger must listen to damage.dealt")
    if getattr(trigger, "once", None) is not False:
        raise ValueError("EOT subtype combat-damage trigger must remain active until end of turn")
    created = getattr(trigger, "created_turn_sequence", None)
    expires = getattr(trigger, "expires_turn_sequence", None)
    if type(created) is not int or created < 0 or type(expires) is not int or expires != created:
        raise ValueError("EOT subtype combat-damage trigger must expire at end of its creation turn")
    if getattr(trigger, "referred_object_ids", ()):
        raise ValueError("EOT subtype combat-damage trigger cannot carry referred object IDs")
    template = getattr(trigger, "stack_template", None)
    if not isinstance(template, Mapping) or not set(template) <= _ALLOWED_TEMPLATE_KEYS:
        raise ValueError("EOT subtype combat-damage trigger stack template has unexpected keys")
    if "label" in template and (type(template["label"]) is not str or not template["label"].strip()):
        raise ValueError("EOT subtype combat-damage trigger label must be a nonempty string")
    if "context" in template:
        ctx = template["context"]
        if not isinstance(ctx, Mapping) or not set(ctx) <= {TARGETING_SOURCE_CONTEXT}:
            raise ValueError("EOT subtype combat-damage trigger template context is malformed")
        if TARGETING_SOURCE_CONTEXT in ctx:
            bound = TargetingSourceBinding.from_dict(dict(ctx[TARGETING_SOURCE_CONTEXT]))
            if (
                bound.object_id != getattr(trigger, "source_object_id", None)
                or bound.logical_object_id != getattr(trigger, "source_logical_object_id", None)
            ):
                raise ValueError("EOT subtype combat-damage trigger changed its source binding")
    return subtype


def _capture_parent_targeting_source(host: Any, item: Any, source: ResolutionEffectSource) -> dict[str, Any] | None:
    raw = item.context.get(TARGETING_SOURCE_CONTEXT)
    if isinstance(raw, Mapping):
        bound = TargetingSourceBinding.from_dict(dict(raw))
        if (bound.object_id, bound.logical_object_id) != (source.object_id, source.logical_object_id):
            raise ValueError("EOT subtype combat-damage source binding conflicts with resolving parent")
        return bound.to_dict()
    if source.object_id:
        card = host.state.cards.get(source.object_id)
        if card is not None and card.logical_object_id == source.logical_object_id:
            return capture_targeting_source(host, card).to_dict()
    return None


def schedule_eot_subtype_combat_damage(host: Any, effect: Mapping[str, Any], *, actor: str) -> str:
    """Schedule one turn-bounded EOT subtype combat-damage delayed trigger."""
    from ..trigger_processing import DelayedTriggerOrigin, schedule_delayed_trigger

    if (
        not isinstance(effect, Mapping)
        or effect.get("controller") != actor
        or type(effect.get(FIELD)) is not int
        or effect.get(FIELD) != VERSION
    ):
        raise ValueError("EOT subtype combat-damage schedule requires its exact controller and version")
    subtype = canonical_watched_subtype(effect.get(SUBTYPE_FIELD))
    if effect.get(SUBTYPE_FIELD) != subtype:
        raise ValueError("EOT subtype combat-damage schedule requires a canonical lowercase subtype")

    source = ResolutionEffectSource.from_effect(effect)
    item, origin = DelayedTriggerOrigin.resolve_parent(host, effect, require_runtime=True)
    if item is None or origin is None or origin.controller != actor or item.controller != actor:
        raise ValueError("EOT subtype combat-damage trigger requires its resolving spell or ability")
    if item.context.get("currently_resolving") is not True or item.targets:
        raise ValueError("EOT subtype combat-damage trigger lost its untargeted resolving parent")
    if (origin.object_id, origin.logical_id) != (source.object_id, source.logical_object_id):
        raise ValueError("EOT subtype combat-damage trigger source conflicts with resolving parent")

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (
        program is None
        or not host.semantic_program_is_current_trusted(program)
        or not (required := eot_subtype_combat_damage_runtime_dependencies(program))
        or not set(required).issubset(program.capability_dependencies)
        or _extract_effect_subtype(program.effects[0]) != subtype
    ):
        raise ValueError("EOT subtype combat-damage trigger lost its trusted resolving program")

    label = eot_subtype_combat_damage_label(subtype)
    source_binding = _capture_parent_targeting_source(host, item, source)
    template_context = {TARGETING_SOURCE_CONTEXT: source_binding} if source_binding is not None else {}
    return schedule_delayed_trigger(
        host,
        origin=origin,
        controller=actor,
        label=label,
        event_kind="damage.dealt",
        condition={FIELD: VERSION, SUBTYPE_FIELD: subtype, "combat": True},
        stack_template={
            "label": label,
            **({"context": template_context} if template_context else {}),
        },
        source_object_id=source.object_id,
        source_logical_object_id=source.logical_object_id,
        once=False,
        expires_turn_sequence=host.state.turn_sequence,
    ).ref


def _string_tuple(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(str(value) for value in raw if type(value) is str and value)


def extract_damage_source_snapshot(context: Mapping[str, Any]) -> DamageSourceSnapshot:
    """Capture an immutable LKI DamageSourceSnapshot from a damage.dealt event context."""
    source_ref = context.get("source")
    object_id = context.get("source_object_id")
    logical_id = context.get("source_logical_object_id")
    controller = context.get("source_controller")
    owner = context.get("source_owner")
    zone = context.get("source_zone") or "battlefield"
    if any(type(v) is not str or not v for v in (source_ref, object_id, logical_id, controller, owner, zone)):
        raise ValueError("Damage event context is missing source identity facts")

    types = _string_tuple(context.get("source_types"))
    subtypes = _string_tuple(context.get("source_subtypes"))
    supertypes = _string_tuple(context.get("source_supertypes"))
    colors = _string_tuple(context.get("source_colors"))
    keywords = _string_tuple(context.get("source_keywords"))
    oracle_id = context.get("source_oracle_id")
    if oracle_id is not None and type(oracle_id) is not str:
        raise ValueError("Damage source oracle_id must be a string or None")
    is_commander = context.get("source_is_commander", False)
    if type(is_commander) is not bool:
        raise ValueError("Damage source commander flag must be a boolean")
    designation_id = context.get("source_commander_designation_id")
    if designation_id is not None and type(designation_id) is not str:
        raise ValueError("Damage source commander designation must be a string or None")
    if not is_commander:
        designation_id = None
    toxic_value = context.get("source_toxic_value", 0)
    if toxic_value is not None and (type(toxic_value) is not int or toxic_value < 0):
        raise ValueError("Damage source toxic value must be a nonnegative int or None")

    physical_raw = context.get("source_physical_commander_identities")
    physical = (
        PhysicalCommanderDamageIdentities.from_dict(thaw_value(physical_raw))
        if isinstance(physical_raw, Mapping)
        else None
    )
    permanent_raw = context.get("source_permanent_state")
    permanent = (
        PermanentEventState.from_dict(thaw_value(permanent_raw))
        if isinstance(permanent_raw, Mapping)
        else None
    )

    extra_bools: dict[str, bool | None] = {}
    if zone == "battlefield" and "creature" in {t.casefold() for t in types}:
        for key in (
            "source_had_plus_one_counter",
            "source_had_any_counter",
            "source_power_above_base",
            "source_is_creature_token",
        ):
            val = context.get(key)
            if type(val) is bool:
                extra_bools[key.removeprefix("source_")] = val

    return DamageSourceSnapshot(
        ref=source_ref,
        object_id=object_id,
        logical_object_id=logical_id,
        controller=controller,
        owner=owner,
        zone=zone,
        oracle_id=oracle_id,
        commander_designation_id=designation_id,
        types=types,
        subtypes=subtypes,
        supertypes=supertypes,
        colors=colors,
        keywords=keywords,
        mana_value=None,
        is_commander=is_commander,
        toxic_value=toxic_value,
        physical_commander_identities=physical,
        permanent_state=permanent,
        **extra_bools,
    )


def eot_subtype_combat_damage_occurrence(
    host: Any,
    context: Any,
    *,
    subtype: str,
) -> tuple[DamageSourceSnapshot, str, int] | None:
    """Return ``(source_snapshot, damaged_player, amount)`` when a combat hit matches."""
    if not isinstance(context, Mapping):
        return None
    canonical = canonical_watched_subtype(subtype)
    if context.get("combat") is not True:
        return None
    if context.get("target_kind") != "player":
        return None
    damaged_player = context.get("target")
    if (
        type(damaged_player) is not str
        or not damaged_player
        or damaged_player not in host.active_seats
    ):
        return None
    if "player" in context and context["player"] is not None and context["player"] != damaged_player:
        return None
    amount = context.get("amount")
    if type(amount) is not int or amount <= 0:
        return None
    source_types = {t.casefold() for t in _string_tuple(context.get("source_types"))}
    if "creature" not in source_types:
        return None
    source_subtypes = {s.casefold() for s in _string_tuple(context.get("source_subtypes"))}
    if canonical not in source_subtypes:
        return None
    snapshot = extract_damage_source_snapshot(context)
    return snapshot, damaged_player, amount


def validate_damage_target_for_player(
    host: Any,
    target_ref: str,
    *,
    damaged_player: str,
) -> bool:
    """True iff ``target_ref`` is a live battlefield creature controlled by ``damaged_player``."""
    if type(target_ref) is not str or not target_ref or damaged_player not in host.active_seats:
        return False
    card = next(
        (
            entry
            for entry in host.state.cards.values()
            if entry.ref == target_ref and entry.zone == "battlefield" and not entry.phased_out
        ),
        None,
    )
    if card is None or card.controller != damaged_player:
        return False
    data = host._effective_card_data(card)
    card_types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    return "creature" in card_types


def build_noncombat_damage_effect(
    snapshot: DamageSourceSnapshot,
    *,
    target_ref: str,
    amount: int,
    use_snapshot: bool = True,
) -> dict[str, Any]:
    """Build the noncombat damage effect dict executed at trigger resolution."""
    if type(amount) is not int or amount <= 0:
        raise ValueError("Triggered noncombat damage amount must be a positive integer")
    effect: dict[str, Any] = {
        "op": "damage",
        "source": snapshot.ref,
        "target": target_ref,
        "amount": amount,
    }
    if use_snapshot:
        effect["source_snapshot"] = snapshot.to_dict()
    return effect


def collect_eot_subtype_combat_damage_triggers(
    host: Any,
    context: Mapping[str, Any],
    trigger_batch: list[Any],
) -> None:
    """Collect all active EOT subtype combat-damage delayed triggers matching this hit."""
    from ..trigger_processing import TriggerProcessingOwner

    owner = TriggerProcessingOwner(host)
    for trigger in owner._active_delays():
        if FIELD not in trigger.condition:
            continue
        if (
            trigger.expires_turn_sequence is not None
            and trigger.expires_turn_sequence < host.state.turn_sequence
        ):
            continue
        subtype = validate_eot_subtype_combat_damage_trigger(trigger)
        if eot_subtype_combat_damage_occurrence(host, context, subtype=subtype) is not None:
            trigger_batch.append(owner.materialize_delayed_trigger(trigger, event_context=context))


def bind_eot_subtype_combat_damage_occurrence(
    host: Any,
    trigger: Any,
    item: Any,
    context: Mapping[str, Any] | None,
) -> None:
    """Bind one matching combat-damage occurrence onto the triggered ability stack item."""
    subtype = validate_eot_subtype_combat_damage_trigger(trigger)
    if (
        trigger.expires_turn_sequence is not None
        and trigger.expires_turn_sequence < host.state.turn_sequence
    ):
        raise ValueError("EOT subtype combat-damage trigger has expired")
    occurrence = eot_subtype_combat_damage_occurrence(host, context, subtype=subtype)
    if occurrence is None:
        raise ValueError(
            "EOT subtype combat-damage trigger requires positive combat damage dealt by a matching creature to a player"
        )
    snapshot, damaged_player, amount = occurrence
    item.context.update({
        "target_schema_override": eot_subtype_combat_damage_target_schema(damaged_player),
        "trigger_target_selection_pending": True,
        SOURCE_SNAPSHOT_CONTEXT: snapshot.to_dict(),
        OCCURRENCE_CONTEXT: {
            "subtype": subtype,
            "damaged_player": damaged_player,
            "amount": amount,
            "source_object_id": snapshot.object_id,
            "source_logical_object_id": snapshot.logical_object_id,
        },
        "dynamic_effects": [
            build_noncombat_damage_effect(snapshot, target_ref="$target.0", amount=amount, use_snapshot=True),
        ],
    })


def resolve_eot_subtype_damage_effects(
    host: Any,
    item: Any,
    effects: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Use the live creature if it is still the same battlefield object; else keep LKI.

    Optional resolution-time helper (CR 608.2h / 400.7): without this hook,
    the captured ``source_snapshot`` guarantees safe LKI even after departure.
    """
    occ = item.context.get(OCCURRENCE_CONTEXT)
    raw_snap = item.context.get(SOURCE_SNAPSHOT_CONTEXT)
    if not isinstance(occ, Mapping) or not isinstance(raw_snap, Mapping):
        return effects
    snapshot = DamageSourceSnapshot.from_dict(dict(thaw_value(raw_snap)))
    live = host.state.cards.get(snapshot.object_id)
    use_live = (
        live is not None
        and live.zone == "battlefield"
        and not live.phased_out
        and live.logical_object_id == snapshot.logical_object_id
    )
    resolved: list[dict[str, Any]] = []
    for effect in effects:
        if (
            isinstance(effect, Mapping)
            and effect.get("op") == "damage"
            and effect.get("source") == snapshot.ref
            and effect.get("amount") == occ.get("amount")
        ):
            updated = dict(effect)
            if use_live:
                updated.pop("source_snapshot", None)
            else:
                updated["source_snapshot"] = snapshot.to_dict()
            resolved.append(updated)
        else:
            resolved.append(effect)
    return resolved


def expire_eot_subtype_combat_damage_triggers(
    host: Any,
    *,
    include_current_turn: bool = False,
) -> None:
    """Deactivate expired EOT subtype combat-damage triggers at cleanup."""
    turn = host.state.turn_sequence
    for trigger in host.state.delayed_triggers:
        if not trigger.active or FIELD not in trigger.condition:
            continue
        expires = trigger.expires_turn_sequence
        if expires is not None and (expires <= turn if include_current_turn else expires < turn):
            trigger.active = False


__all__ = [
    "CAPABILITY",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OCCURRENCE_CONTEXT",
    "SOURCE_SNAPSHOT_CONTEXT",
    "SUBTYPE_FIELD",
    "TEMPLATE",
    "VERSION",
    "bind_eot_subtype_combat_damage_occurrence",
    "build_noncombat_damage_effect",
    "canonical_watched_subtype",
    "collect_eot_subtype_combat_damage_triggers",
    "eot_subtype_combat_damage_effect",
    "eot_subtype_combat_damage_label",
    "eot_subtype_combat_damage_node_capabilities",
    "eot_subtype_combat_damage_occurrence",
    "eot_subtype_combat_damage_runtime_dependencies",
    "eot_subtype_combat_damage_target_schema",
    "expire_eot_subtype_combat_damage_triggers",
    "extract_damage_source_snapshot",
    "resolve_eot_subtype_damage_effects",
    "schedule_eot_subtype_combat_damage",
    "validate_damage_target_for_player",
    "validate_eot_subtype_combat_damage_trigger",
]
