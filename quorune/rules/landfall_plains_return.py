"""Closed rule for an optional graveyard return with a Plains entry alternative."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap, thaw_value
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


def landfall_return_effect():
    return {"op": "choose_option", "player": "$controller", "card": "$target.0", FIELD: 1}


def landfall_return_schema():
    return OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.NONLAND_PERMANENT_CARD).to_target_schema()


def uses_landfall_return(effect):
    return isinstance(effect, Mapping) and FIELD in effect


def landfall_return_capabilities(*, effects, target_schema, mechanics, cost_schema=None):
    if (MECHANIC not in mechanics or cost_schema is not None
            or len(effects) != 1 or type(effects[0].get(FIELD)) is not int
            or thaw_value(effects[0]) != landfall_return_effect()
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or thaw_value(target_schema) != landfall_return_schema()):
        return ()
    return DEPENDENCIES


def landfall_return_runtime_dependencies(program):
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
