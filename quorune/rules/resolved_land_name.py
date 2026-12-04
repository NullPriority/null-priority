"""The original entry trigger that links a land name to current abilities."""

from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


FIELD = "resolving_entry_land_name"
SOURCE_LOGICAL_FIELD = "_land_name_source_incarnation"
SOURCE_PHYSICAL_FIELD = "_land_name_source_object"
SOURCE_PROGRAM_FIELD = "_land_name_source_program"
DESIGNATION_FIELD = "resolved_land_name_choice"
CAPABILITY = "designation.card_name.resolving_land"
MECHANIC = "resolving-entry-land-name"
TEMPLATE = "resolving-entry-land-name-v1"
GRANT_CAPABILITY = "continuous.ability.chosen_name_land_mana"
GRANT_TEMPLATE = "chosen-name-land-colorless-mana-v1"
CHOICE = FrozenMap({"op": "choose_card_name", "player": "$controller", FIELD: 1})


def matches_choice(effect, *, actor="$controller"):
    return (type(effect.get(FIELD)) is int and FrozenMap(effect) == FrozenMap({**CHOICE, "player": actor}))


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC in mechanic_ids and target_schema is None and len(effects) == 1
            and matches_choice(effects[0])):
        return (CAPABILITY, "trigger.event.normalized_zone_change", "trigger.placement.apnap")
    return ()


def program_dependencies(program):
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    from ..compiler.source_self_effect_templates import normalized_source_self_zone_event

    owned = node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not owned or program.event != normalized_source_self_zone_event("enters", TEMPLATE)
            or program.active_zone != "battlefield" or program.cost_schema is not None
            or program.handlers or program.event_condition is not None):
        raise ValueError("Land name choice requires its original source entry trigger")
    return owned


def current_linked_land_names(card, program):
    from collections.abc import Mapping

    fact = card.annotations.get(DESIGNATION_FIELD)
    if (not isinstance(fact, Mapping)
            or set(fact) != {"schema_version", "source_incarnation", "oracle_id", "face", "names"}
            or type(fact["schema_version"]) is not int or fact["schema_version"] != 1
            or fact["source_incarnation"] != card.logical_object_id
            or fact["oracle_id"] != program.oracle_id or fact["face"] != program.provenance.get("face_id")):
        return ()
    names = fact["names"]
    if not isinstance(names, (tuple, list)) or not all(type(name) is str and name for name in names):
        raise ValueError("Linked land designation names are malformed")
    return tuple(names)


def land_name_designation_fact(card, program, chosen):
    return {
        "schema_version": 1, "source_incarnation": card.logical_object_id,
        "oracle_id": program.oracle_id, "face": program.provenance.get("face_id"),
        "names": sorted({*current_linked_land_names(card, program), chosen}),
    }
