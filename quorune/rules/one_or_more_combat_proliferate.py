"""Admission for a whole combat damage batch, independent of defender count."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap


CAPABILITY = "trigger.effect.controlled_combat_damage_players_proliferate"
TEMPLATE = "controlled-combat-damage-players-proliferate-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "counter.producer.proliferate",
)


def condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "source_zone", "op": "eq", "value": "battlefield"},
        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
    ]}


def effect():
    return {"op": "proliferate"}


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and program.provenance.get("template_id") != TEMPLATE):
        return ()
    if ((program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or tuple(map(FrozenMap, program.effects)) != (FrozenMap(effect()),)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"} <= set(program.coverage)):
        raise ValueError("Combat damage Proliferate requires the original untargeted whole-step occurrence")
    return DEPENDENCIES
