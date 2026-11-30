"""A linked death replacement and the original source's paid exile return."""

from __future__ import annotations

from collections.abc import Mapping
from hashlib import sha256

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..linked_exile_return_model import ExiledObjectIdentity, LinkedExileReturnSpec
from ..replacement.immutable import thaw_value
from .linked_graveyard_play import LinkedGraveyardPlaySpec


DEATH_EXILE_LIFE_HANDLER = "replacement.zone.linked-opponent-death-exile-life.v1"
DEATH_EXILE_LIFE_CAPABILITY = "zone.change.linked_opponent_death_exile_life"
DEATH_EXILE_RETURN_CAPABILITY = "activation.resolution.linked_death_exile_return"
DEATH_EXILE_RETURN_MECHANIC = "linked-death-exile-entry"
DEATH_EXILE_RETURN_FIELD = "linked_death_exile_return_v1"
DEATH_EXILE_LIFE_DEPENDENCIES = (
    DEATH_EXILE_LIFE_CAPABILITY, "zone.change.destination_replacement", "zone.exile.linked_ability_pair",
    "life.change.effect",
)
DEATH_EXILE_RETURN_DEPENDENCIES = (
    DEATH_EXILE_RETURN_CAPABILITY, DEATH_EXILE_LIFE_CAPABILITY, "zone.exile.linked_ability_pair",
    "target.revalidate_resolution", "zone.change.destination_replacement", "counter.producer.effect_entry",
    "counter.placement.quantity_replacement", "zone.linked_exile_return.fixed",
)


def linked_death_exile_pair(source_name):
    identity = " ".join(source_name.casefold().split())
    return "ability-exile:" + sha256(("exile-death-and-gain:" + identity).encode()).hexdigest()[:24]


def death_exile_life_descriptor(ability_pair):
    pair = LinkedGraveyardPlaySpec(ability_pair)
    return {"handler_id": DEATH_EXILE_LIFE_HANDLER, "schema_version": 1, "event": "zone.change",
            "ability_pair": pair.ability_pair}


def parse_death_exile_life_descriptor(descriptor):
    if not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int:
        raise ValueError("Linked death exile requires its versioned descriptor")
    expected = death_exile_life_descriptor(descriptor.get("ability_pair"))
    if dict(descriptor) != expected:
        raise ValueError("Linked death exile has a closed descriptor")
    return expected["ability_pair"]


def death_exile_life_event_scope(event, effect_id):
    from ..replacement.applicability import condition_matches
    from ..zone_object_qualifications import ZONE_OBJECT_QUALIFICATIONS_V1

    return (
        effect_id.startswith(DEATH_EXILE_LIFE_HANDLER + ":") and event.kind == "zone.change"
        and condition_matches({
            "origin": {"eq": "battlefield"}, "destination": {"eq": "graveyard"},
            ZONE_OBJECT_QUALIFICATIONS_V1: {"contains": "nontoken_creature_permanent"},
        }, event)
    )


def validate_death_exile_life_application(event, payload, marker, effect_id):
    from .linked_graveyard_play import EXILE_LINK_FIELD, ZONE_LIFE_FIELD, checked_exile_marker

    if (not death_exile_life_event_scope(event, effect_id) or payload.get("destination") != "exile"
            or ZONE_LIFE_FIELD in payload or not isinstance(marker, Mapping)
            or set(marker) != {"effect_id", "source", "controller", "amount"}
            or marker["effect_id"] != effect_id or type(marker["amount"]) is not int or marker["amount"] != 2
            or type(marker["controller"]) is not str or not marker["controller"]
            or event.affected_object is None or marker["controller"] == event.affected_object.controller):
        raise ValueError("The life result must belong to the selected linked opponent death replacement")
    source, _pair = checked_exile_marker(payload.get(EXILE_LINK_FIELD), effect_id)
    if ContinuousObjectIdentity.from_dict(marker["source"]) != source:
        raise ValueError("The life result changed the source incarnation of its exile link")


def death_exile_return_effect(ability_pair):
    pair = LinkedGraveyardPlaySpec(ability_pair)
    return {"op": "return_linked_exiled_objects", DEATH_EXILE_RETURN_FIELD: 1,
            "target": "$target.0", "ability_pair": pair.ability_pair}


def _closed_return_cost(cost):
    return thaw_value(cost) == {
        "text": "{4}{B}{B}, {T}", "mana": {"GENERIC": 4, **dict.fromkeys("WURGC", 0), "B": 2},
        "complex_symbols": [], "tap_source": True, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None,
        "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
    }


def death_exile_return_node_capabilities(effects, target_schema, cost_schema):
    from .linked_exile_copy import linked_exile_copy_target_schema

    if len(effects) != 1 or not isinstance(effects[0], Mapping) or not _closed_return_cost(cost_schema):
        return ()
    effect = effects[0]
    if type(effect.get(DEATH_EXILE_RETURN_FIELD)) is not int:
        return ()
    try:
        pair = LinkedGraveyardPlaySpec(effect.get("ability_pair")).ability_pair
    except ValueError:
        return ()
    if thaw_value(effect) != death_exile_return_effect(pair) or thaw_value(target_schema) != linked_exile_copy_target_schema(pair):
        return ()
    return DEATH_EXILE_RETURN_DEPENDENCIES


def death_exile_return_runtime_dependencies(program):
    if (DEATH_EXILE_RETURN_CAPABILITY not in program.capability_dependencies
            and not any(isinstance(effect, Mapping) and DEATH_EXILE_RETURN_FIELD in effect for effect in program.effects)):
        return ()
    required = death_exile_return_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or len(program.handlers) != 1):
        raise ValueError("Linked death return requires its complete paid battlefield activation")
    ability, = activated_abilities_from_descriptors(program.handlers)
    if (ability.builtin_semantic_key != program.key or ability.sorcery_speed or ability.mana_ability
            or ability.activation_conditions or ability.zones != ("battlefield",)
            or thaw_value(activated_ability_cost(ability)) != thaw_value(program.cost_schema)):
        raise ValueError("Linked death return changed its printed price or timing")
    return required


def is_closed_death_exile_return_program(program):
    try:
        required = death_exile_return_runtime_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def current_linked_death_return_activation(host, card, ability, fragments):
    """Recognize the current printed death pair; the ordinary offer checks actual targets."""
    from ..ability_fragments import StaticComponentSpec

    if card.zone != "battlefield" or card.phased_out:
        return False
    program = host.semantics.get(host._semantic_key_for_ability(card, ability))
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_death_exile_return_program(program)
            or thaw_value(ability.target_schema) != thaw_value(program.target_schema)):
        return False
    expected = death_exile_life_descriptor(program.effects[0]["ability_pair"])
    for fragment in fragments:
        if not isinstance(fragment, StaticComponentSpec):
            continue
        writer = host.semantics.get(fragment.semantic_key)
        if (writer is not None and (writer.event, writer.active_zone) == ("zone.change", "battlefield")
                and expected in writer.handlers and host.semantic_program_is_current_trusted(writer)):
            return True
    return False


def apply_death_exile_return(host, effect, *, actor, reason):
    from ..linked_exile_return import return_linked_exiled_objects
    from .linked_exile_copy import linked_exile_copy_target_matches

    source = ResolutionEffectSource.from_effect(effect)
    item = next((entry for entry in host.state.stack if entry.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    ref = effect.get("target")
    pair = effect.get("ability_pair")
    if (
        item is None or item.kind not in {"activated_ability", "activated_ability_copy"} or item.controller != actor
        or not item.context.get("currently_resolving") or item.context.get("targets_revalidated") is not True
        or type(ref) is not str or tuple(item.targets) != (ref,)
        or program is None or not host.semantic_program_is_current_trusted(program)
        or not is_closed_death_exile_return_program(program)
    ):
        raise GameRuleError("Linked death return needs its original resolving activation and target")
    if program.effects[0]["ability_pair"] != pair:
        raise GameRuleError("Linked death return changed its original ability pair")
    incarnation = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    card = host._resolve_object(actor, ref, zones={"exile"})
    if not linked_exile_copy_target_matches(card, source_incarnation=incarnation.logical_object_id, ability_pair=pair):
        raise GameRuleError("Linked death return lost the announced exile incarnation")
    identity = ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
    return return_linked_exiled_objects(
        host, {"op": "return_linked_exiled_objects", "objects": [identity.to_dict()],
               "spec": LinkedExileReturnSpec(controller="actor", tapped=True, entry_counters=(("+1/+1", 2),)).to_dict(),
               "_runtime_source": effect["_runtime_source"],
               "_replacement_selections": effect.get("_replacement_selections", ())},
        actor=actor, operation="return_linked_exiled_objects", reason=reason,
    )
