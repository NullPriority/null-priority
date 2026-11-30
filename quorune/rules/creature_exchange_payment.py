"""Closed control exchange with an energy payment for the original target."""

from collections.abc import Mapping

from ..control_exchange_model import PERMANENT_CONTROL_EXCHANGE_DEPENDENCIES, PERMANENT_CONTROL_EXCHANGE_MECHANIC
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "creature_exchange_energy_version"
QUOTE = "creature_exchange_energy_quote"
CAPABILITY = "continuous.control.creature_exchange_energy_retention"
MECHANICS = (PERMANENT_CONTROL_EXCHANGE_MECHANIC, "cr-115-targets", "cr-611-continuous-effects")
DEPENDENCIES = (
    CAPABILITY, *PERMANENT_CONTROL_EXCHANGE_DEPENDENCIES,
    "counter.producer.fixed_player_effect", "counter.placement.quantity_replacement",
    "cost.energy.fixed_resolution_payment", "zone.change.destination_replacement",
)
EVENT = "permanent.enter.self"


def exchange_energy_effect():
    return {"op": "choose_option", "player": "$controller", "source": "$source.zone_object", "target": "$target.0", FIELD: 1}


def exchange_energy_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "controller_relation": "opponent", "count": 1}


def exchange_energy_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (not set(MECHANICS).issubset(mechanic_ids) or len(effects) != 1
            or type(effects[0].get(FIELD)) is not int or thaw_value(effects[0]) != exchange_energy_effect()
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or thaw_value(target_schema) != exchange_energy_schema()):
        return ()
    return DEPENDENCIES


def exchange_energy_runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    required = exchange_energy_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or program.event_condition is not None or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None):
        raise ValueError("The energy exchange requires the complete original creature entry trigger")
    return required


def energy_exchange_followup(intent, subject, *, committed):
    """Emit energy and the single payment only after the ordinary exchange commits."""
    from .committed_quantity_followups import CommittedQuantityFollowup

    if tuple(committed) != intent.references:
        return CommittedQuantityFollowup(())
    source, target = intent.references
    quote = {"op": "choose_option", "player": intent.actor, "source": source,
             "target": target, QUOTE: subject.logical_object_id}
    gain = {"op": "place_player_counters", "subjects": "controller", "counter": "energy", "amount": 4, "source": source}
    return CommittedQuantityFollowup((FrozenMap(gain), FrozenMap(quote)))
