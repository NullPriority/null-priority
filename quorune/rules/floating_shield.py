"""Typed rules module for Floating Shield's sacrifice-for-chosen-color-protection activation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict
from ..continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from ..designation_prevention import SACRIFICED_COLOR_PROTECTION, source_entry_designation_value
from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY, EntryDesignationKind, validate_designation
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from ..util import stable_json

CAPABILITY = "activation.sacrifice.lki_chosen_color_target_protection"
MECHANIC = "floating-shield-lki-chosen-color-protection"
OPERATION = "grant_keyword_until_end_of_turn"
TEMPLATE_ID = "floating-shield-sacrifice-chosen-color-protection-v1"
DEPENDENCIES = (
    CAPABILITY,
    ENTRY_DESIGNATION_CAPABILITY,
    "activation.source_zone_change.fixed",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "target.revalidate_resolution",
)

COLOR_LABELS = {
    "W": "White",
    "U": "Blue",
    "B": "Black",
    "R": "Red",
    "G": "Green",
}


def target_schema() -> dict[str, Any]:
    """Closed target schema for 'Target creature'."""
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "count": 1,
        "types_any": ["creature"],
    }


def floating_shield_protection_instruction(*, card="$target.0") -> dict[str, Any]:
    """Return the closed semantic instruction for Floating Shield's activated ability."""
    return {
        "op": OPERATION,
        "card": card,
        "keyword": "Protection",
        SACRIFICED_COLOR_PROTECTION: 1,
    }


def _source_only_cost(cost) -> bool:
    if not isinstance(cost, Mapping) or type(cost.get("text")) is not str or not cost["text"]:
        return False
    expected = {
        "text": cost["text"], "mana": dict.fromkeys((*"WUBRGC", "GENERIC"), 0),
        "complex_symbols": [], "tap_source": False, "untap_source": False,
        "discard_source": False, "sacrifice_source": True, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None,
        "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
    }
    return stable_json(thaw_value(cost)) == stable_json(expected)


def runtime_dependencies(program) -> tuple[str, ...]:
    """Validate the targeted, sacrifice-only activation and its catalog descriptor."""
    if (program.provenance.get("template_id") != TEMPLATE_ID and MECHANIC not in program.coverage
            and CAPABILITY not in program.capability_dependencies
            and not any(SACRIFICED_COLOR_PROTECTION in effect for effect in program.effects)):
        return ()
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (program.provenance.get("template_id") != TEMPLATE_ID or MECHANIC not in program.coverage
            or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or program.trigger_limit is not None
            or program.provenance.get("granted_only") is True
            or not _source_only_cost(program.cost_schema) or len(program.handlers) != 1
            or stable_json(thaw_value(program.target_schema)) != stable_json(target_schema())
            or stable_json(thaw_value(program.effects)) != stable_json([floating_shield_protection_instruction()])):
        raise ValueError("Protection requires a source sacrifice and one creature target")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.mana_ability or not ability.sacrifice_source or ability.builtin_semantic_key != program.key
            or ability.zones != ("battlefield",) or ability.sorcery_speed or ability.activation_conditions
            or ability.activation_limit is not None or ability.complex_symbols or ability.mana_cost_options
            or ability.source_counter_removal_cost is not None or ability.loyalty_delta is not None
            or ability.tap_source or ability.untap_source or ability.choices or any(ability.mana.values())
            or ability.life_payment or ability.energy_payment or ability.exile_source or ability.discard_source
            or ability.uncompiled_costs or thaw_value(ability.target_schema) != target_schema()):
        raise ValueError("Protection requires the corresponding sacrifice activation")
    return DEPENDENCIES


def bind_sacrificed_color_protection(host, effect, *, actor):
    """Bind the pre-cost source designation to the normal resolution grant."""
    from ..continuous_effect_state import resolution_effect_source

    ref = effect.get("card")
    instruction = {k: value for k, value in effect.items() if k not in {"_runtime_source", "reason"}}
    if (type(ref) is not str or not ref or ref.startswith("$")
            or type(instruction.get(SACRIFICED_COLOR_PROTECTION)) is not int
            or instruction != floating_shield_protection_instruction(card=ref)):
        raise ValueError("Invalid resolving chosen-color protection grant")
    source = resolution_effect_source(host, effect)
    item = next((entry for entry in host.state.stack if entry.ref == source.stack_ref), None)
    if (item is None or item.controller != actor or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True or item.targets != [ref]):
        raise ValueError("Protection requires the revalidated target of its resolving ability")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or runtime_dependencies(program) != DEPENDENCIES):
        raise ValueError("Protection requires a trusted sacrifice ability")
    color = source_entry_designation_value(item, EntryDesignationKind.COLOR)
    if color is None:
        raise ValueError("The sacrificed source has no chosen color")
    fragment = ProtectionSpec(ProtectionQualityKind.COLOR, color)
    return {**effect, "ability_fragment": ability_fragment_to_dict(fragment)}


def capture_chosen_color_lki(source_card: Any) -> str:
    """Extract and validate the chosen color from a source Aura or its LKI mapping (CR 608.2h).

    Because Floating Shield is sacrificed as a cost of activating this ability, the color
    chosen as it entered the battlefield must be captured from its last known information
    before it leaves the battlefield.
    """
    raw: Any = None
    if isinstance(source_card, Mapping):
        raw = source_card.get("chosen_color")
        if raw is None and isinstance(source_card.get("designations"), Mapping):
            raw = source_card["designations"].get("chosen_color")
    else:
        annotations = getattr(source_card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("chosen_color")
        if raw is None:
            designations = getattr(source_card, "designations", None)
            if isinstance(designations, Mapping):
                raw = designations.get("chosen_color")
        if raw is None:
            lki = getattr(source_card, "last_known_information", None)
            if isinstance(lki, Mapping):
                raw = lki.get("chosen_color")
        if raw is None:
            raw = getattr(source_card, "chosen_color", None)
    if raw is None:
        raise ValueError("Floating Shield requires a retained chosen color in LKI")
    return validate_designation(EntryDesignationKind.COLOR, raw)


def build_temporary_color_protection_effect(
    *,
    source_object_id: str,
    target_card: Any,
    color: str,
    timestamp: int,
    effect_id: str | None = None,
) -> ContinuousEffect:
    """Build a Layer 6 until-end-of-turn protection-from-color ContinuousEffect for target_card.

    Unlike Floating Shield's static ability, this activated effect does NOT carry an Aura
    retention exemption because Floating Shield was sacrificed to pay the activation cost.
    """
    validated_color = validate_designation(EntryDesignationKind.COLOR, color)
    fragment = ProtectionSpec(ProtectionQualityKind.COLOR, validated_color, 1)
    target_id = getattr(target_card, "instance_id", None) or getattr(target_card, "object_id", None)
    if not target_id:
        raise ValueError("Temporary protection effect requires a target object identity")
    logical_id = getattr(target_card, "logical_object_id", None) or f"{target_id}@0"
    identity = ContinuousObjectIdentity(object_id=target_id, logical_object_id=logical_id)
    resolved_effect_id = effect_id or f"{source_object_id}:floating_shield:{target_id}:{timestamp}:6"
    return ContinuousEffect(
        effect_id=resolved_effect_id,
        source_id=source_object_id,
        timestamp=timestamp,
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        layer=Layer.ABILITY,
        sublayer="6",
        relation=ContinuousEffectRelation.NONE,
        applies=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        locked_objects=(identity,),
        operations=(
            ContinuousOperation("add_ability", "Protection"),
            ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(fragment)),
        ),
    )


def _find_battlefield_creature(state: Any, target_id: str) -> Any | None:
    battlefield = getattr(state, "battlefield", None)
    if battlefield is None:
        return None
    card = battlefield.get(target_id) if isinstance(battlefield, Mapping) else None
    if card is None and not isinstance(battlefield, Mapping):
        for candidate in battlefield:
            if getattr(candidate, "instance_id", None) == target_id:
                card = candidate
                break
    if card is None:
        return None
    card_types = getattr(card, "card_types", None)
    if card_types is not None:
        if "creature" not in {str(t).casefold() for t in card_types}:
            return None
    else:
        type_line = str(getattr(card, "type_line", "") or "").casefold()
        if "creature" not in type_line:
            return None
    return card


def execute_floating_shield_protection(
    state: Any,
    *,
    source_object_id: str,
    target_id: str,
    lki_chosen_color: str,
    timestamp: int | None = None,
) -> ContinuousEffect | None:
    """Resolve Floating Shield's activated ability using the sacrificed Aura's LKI color.

    Returns None if the target creature is no longer on the battlefield or is no longer
    a creature (CR 608.2b fizzle).
    """
    validated_color = validate_designation(EntryDesignationKind.COLOR, lki_chosen_color)
    target = _find_battlefield_creature(state, target_id)
    if target is None:
        return None
    if timestamp is None:
        seq = getattr(state, "timestamp_seq", None)
        if isinstance(seq, int):
            timestamp = seq
            state.timestamp_seq = seq + 1
        else:
            existing = getattr(state, "continuous_effects", ())
            timestamp = len(existing) + 1
    effect = build_temporary_color_protection_effect(
        source_object_id=source_object_id,
        target_card=target,
        color=validated_color,
        timestamp=timestamp,
    )
    effects = getattr(state, "continuous_effects", None)
    if isinstance(effects, list):
        effects.append(effect)
    elif effects is not None and hasattr(effects, "append"):
        effects.append(effect)
    else:
        state.continuous_effects = [effect]
    return effect


def clear_end_of_turn_protection_effects(state: Any) -> int:
    """Remove until-end-of-turn protection effects during cleanup (CR 514.2)."""
    effects = getattr(state, "continuous_effects", None)
    if not effects:
        return 0
    kept = [
        eff
        for eff in effects
        if getattr(eff, "duration", None) != ContinuousEffectDuration.UNTIL_END_OF_TURN
    ]
    removed = len(effects) - len(kept)
    if isinstance(effects, list):
        effects[:] = kept
    else:
        state.continuous_effects = kept
    return removed
