"""Closed rule for an optional graveyard return with a Plains entry alternative."""

from collections.abc import Mapping
from ..native_rules import native
native_land_entry_damage_mana_scope = native.native_land_entry_damage_mana_scope
from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from .effect_shape_walkers import contains_nested_key
from .graveyard_card_targets import GraveyardCardTargetKind, OwnGraveyardCardTargetSpec


CAPABILITY = "trigger.result.landfall_plains_graveyard_return"
FIELD = "landfall_plains_graveyard_return_version"
MECHANIC = "landfall-plains-graveyard-return"
TEMPLATE = "landfall-plains-graveyard-return-v1"
LAND_CONDITION = FrozenMap({"field": "controller", "op": "eq", "value": "$source.controller"})
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "target.revalidate_resolution", "card.return.own_graveyard_to_owner_hand",
    "zone.reanimate.fixed_target", "attachment.aura.typed_restriction", "zone.change.destination_replacement",
)
EXPECTED_EVENT = ("land.enter", "battlefield")


LANDFALL_DAMAGE_MANA_FIELD = "landfall_subtype_mana"
LANDFALL_DAMAGE_MANA_CAPABILITY = "trigger.result.landfall_damage_then_subtype_mana"
LANDFALL_DAMAGE_MANA_MECHANIC = "landfall-damage-then-subtype-mana"
LANDFALL_DAMAGE_MANA_TEMPLATE = "landfall-damage-then-subtype-mana-v1"


def uses_landfall_damage_mana(effect):
    amount = effect.get("amount")
    return isinstance(amount, Mapping) and LANDFALL_DAMAGE_MANA_FIELD in amount


def landfall_damage_mana_subtype(effects):
    return native_land_entry_damage_mana_scope(thaw_value(freeze_value(effects)))


def _landfall_damage_mana_capabilities(effects, target_schema, cost_schema):
    if target_schema is not None or cost_schema is not None or landfall_damage_mana_subtype(effects) is None:
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    damage = fixed_damage_node_capabilities(effects=effects[:1], target_schema=None, mechanic_ids=("cr-120-damage",))
    return (LANDFALL_DAMAGE_MANA_CAPABILITY, *damage, "mana.production.fixed_resolution",
            "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap") if damage else ()


def landfall_return_effect():
    return {"op": "choose_option", "player": "$controller", "card": "$target.0", FIELD: 1}


def landfall_return_schema():
    return OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.NONLAND_PERMANENT_CARD).to_target_schema()


def uses_landfall_return(effect):
    return isinstance(effect, Mapping) and FIELD in effect


def landfall_return_capabilities(*, effects, target_schema, mechanics, cost_schema=None):
    if any(uses_landfall_damage_mana(effect) for effect in effects):
        return _landfall_damage_mana_capabilities(effects, target_schema, cost_schema)
    if (MECHANIC not in mechanics or cost_schema is not None
            or len(effects) != 1 or type(effects[0].get(FIELD)) is not int
            or thaw_value(effects[0]) != landfall_return_effect()
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or thaw_value(target_schema) != landfall_return_schema()):
        return ()
    return DEPENDENCIES


def landfall_return_runtime_dependencies(program):
    if (LANDFALL_DAMAGE_MANA_CAPABILITY in program.capability_dependencies
            or contains_nested_key((program.effects, program.handlers), LANDFALL_DAMAGE_MANA_FIELD)):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        dependencies = _landfall_damage_mana_capabilities(program.effects, program.target_schema, program.cost_schema)
        if (not dependencies or (program.event, program.active_zone) != EXPECTED_EVENT
                or LAND_CONDITION != program.event_condition or program.handlers or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("Land entry damage and mana require the whole original controlled land trigger")
        return dependencies
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    required = landfall_return_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        cost_schema=program.cost_schema,
    )
    if (not required or (program.event, program.active_zone) != EXPECTED_EVENT
            or LAND_CONDITION != program.event_condition or program.handlers
            or program.trigger_limit is not None):
        raise ValueError("Plains return requires its complete targeted controlled land-entry trigger")
    return required


def landfall_return_options(actor, card_ref, *, plains):
    options = [{"id": "hand", "label": "Return to your hand"}]
    effects = {"hand": [{"op": "return_graveyard_card_to_owner_hand", "card": card_ref}]}
    if plains:
        options.append({"id": "battlefield", "label": "Return to the battlefield"})
        effects["battlefield"] = [{"op": "reanimate", "card": card_ref, "controller": actor}]
    options.append({"id": "decline", "label": "Leave it in your graveyard"})
    effects["decline"] = []
    return {
        "op": "choose_option", "player": actor, "prompt": "You may return the targeted card",
        "options": options, "then_by_choice": effects,
    }
