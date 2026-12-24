"""Resolve one Surveil instruction from its committed graveyard arrivals."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .library_surveillance import SurveilResult


CAPABILITY = "library.surveil.committed_noncreature_nonland_return"
FIELD = "surveil_noncreature_nonland_return_version"
MECHANIC = "surveil-one-return-noncreature-nonland"
TEMPLATE = "loyalty-surveil-one-return-noncreature-nonland-v1"
DEPENDENCIES = (
    CAPABILITY, "library.surveil.fixed_controller", "card.return.own_graveyard_to_owner_hand",
    "zone.change.destination_replacement",
)


def recovery_surveil_effect(player="$controller"):
    return {"op": "surveil", "player": player, "count": 1, FIELD: 1}


def is_recovery_surveil(effect):
    return isinstance(effect, Mapping) and FIELD in effect


def validate_recovery_surveil(effect, player):
    if (type(effect.get(FIELD)) is not int or type(effect.get("count")) is not int
            or FrozenMap(effect) != FrozenMap(recovery_surveil_effect(player))):
        raise ValueError("Surveil recovery requires its exact controller and one-card instruction")


def recovery_surveil_activation_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    from .linked_loyalty_exile_shapes import _LOYALTY_COST_DEFAULTS

    if (len(effects) != 1 or target_schema is not None or MECHANIC not in mechanics or active_zone != "battlefield"
            or type((cost_schema or {}).get("loyalty_delta")) is not int
            or FrozenMap(cost_schema) != FrozenMap({**_LOYALTY_COST_DEFAULTS, "text": "+1", "loyalty_delta": 1})):
        return ()
    try:
        validate_recovery_surveil(effects[0], "$controller")
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def recovery_surveil_runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    from .linked_loyalty_exile_shapes import has_plain_loyalty_catalog

    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    required = recovery_surveil_activation_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (not required or program.provenance.get("template_id") != TEMPLATE
            or not has_plain_loyalty_catalog(program, require_semantic_key=True)):
        raise ValueError("Surveil recovery requires its complete ordinary loyalty activation")
    return required


def is_closed_recovery_surveil_program(program):
    try:
        required = recovery_surveil_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def graveyard_recovery_effects(host, intent, result):
    """Bind each selected incarnation once, in committed partition order."""
    looked = {row.ref: row for row in intent.arrangement.looked}
    selected = tuple(looked[ref] for ref in intent.arrangement.graveyard_refs)
    if (not isinstance(result, SurveilResult) or result.player != intent.player or intent.player != intent.actor
            or result.requested_count != intent.requested_count or result.requested_count != 1
            or result.looked_count != len(looked)
            or tuple(row.identity for row in result.cards) != selected):
        raise ValueError("Surveil recovery lost the committed selected-card result")
    effects = []
    for moved in result.cards:
        if moved.destination != "graveyard":
            continue
        card = host.state.cards.get(moved.identity.object_id)
        if (card is None or card.zone != "graveyard" or card.owner != intent.actor
                or card.ref != moved.identity.ref or card.object_id != moved.identity.object_id
                or card.logical_object_id != moved.destination_logical_object_id or not card.is_card_object):
            continue
        types = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
        if not types or types.intersection({"creature", "land"}):
            continue
        effects.append(FrozenMap({
            "op": "return_graveyard_card_to_owner_hand", "card": card.ref,
            "target_snapshot": {"ref": card.ref, "object_id": card.object_id,
                                "zone_change_counter": card.zone_change_counter},
        }))
    return tuple(effects)
