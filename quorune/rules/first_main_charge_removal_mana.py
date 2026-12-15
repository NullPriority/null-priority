"""First-main mana from the resolving artifact's actually removed charge counters."""

from ..counter_removal import CounterRemovalResult
from ..replacement.immutable import FrozenMap
from ..variable_resolution_mana_model import MANA_COLORS, VariableResolutionManaChoiceSpec
from .committed_quantity_followups import CommittedQuantityFollowup
from .effect_shape_walkers import nested_effects


TEMPLATE = "first-main-charge-removal-mana-choice-v1"
CAPABILITY = "mana.production.first_main_removed_charge_counters"
FIELD = "first_main_charge_removal_mana_version"
FOLLOWUP = "charge_counter_removal_mana_version"
MECHANICS = ("cr-122-counters", "fixed-resolution-mana")
_DEPENDENCIES = (
    CAPABILITY, "counter.removal.fixed_effect", "mana.production.fixed_resolution",
    "mana.production.variable_resolution_choice", "trigger.placement.apnap",
)


def first_main_charge_mana_condition():
    return {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "main"},
        {"field": "phase", "op": "eq", "value": "precombat_main"},
    ]}


def first_main_charge_mana_effect():
    return {"op": "remove_counters", "card": "$source.zone_object", "source": "$source",
            "counter": "charge", "amount": 1, FIELD: 1}


def first_main_charge_mana_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (target_schema is not None or len(effects) != 1 or not set(MECHANICS) <= set(mechanic_ids)
            or FrozenMap(effects[0]) != FrozenMap(first_main_charge_mana_effect())
            or type(effects[0].get("amount")) is not int or type(effects[0].get(FIELD)) is not int):
        return ()
    return _DEPENDENCIES


def first_main_charge_mana_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(FIELD in effect or FOLLOWUP in effect for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = first_main_charge_mana_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(first_main_charge_mana_condition())
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("Charge-counter mana requires its original controller's first main phase")
    return required


def bind_first_main_charge_mana(host, item, raw_effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not first_main_charge_mana_program_dependencies(program) or tuple(program.effects) != (raw_effect,)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or context.get("currently_resolving") is not True
            or (context.get("event"), context.get("phase"), context.get("step"), context.get("player"))
            != ("step.begin", "precombat_main", "main", item.controller)):
        raise ValueError("Charge-counter mana lost its original untargeted first-main trigger")
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != context.get("source_logical_object_id")
            or item.controller not in host.active_seats):
        return None
    count = source.counters.get("charge", 0)
    if not count:
        return None
    return {"op": "remove_counters", "card": source.ref, "source": source.ref,
            "counter": "charge", "amount": count, FOLLOWUP: 1}


def mana_after_charge_removal(result):
    if not isinstance(result, CounterRemovalResult) or result.counter_name != "charge":
        raise ValueError("Mana output requires the actual removed charge counters")
    if not result.removed:
        return CommittedQuantityFollowup(())
    spec = VariableResolutionManaChoiceSpec("combination", tuple(sorted(MANA_COLORS)), result.removed)
    return CommittedQuantityFollowup((FrozenMap(spec.effect()),))
