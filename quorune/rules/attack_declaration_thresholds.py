"""Fixed threshold results for the canonical attacking-player declaration."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import thaw_value
from .attack_declaration_mana import EVENT


CAPABILITY = "trigger.event.player_attack_declared_count"
VARIANT = "player_attack_declared_count_threshold"
TEMPLATE = "fixed-player-attack-count-result-v1"
COUNT_FIELD = "attacker_count"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def threshold_condition(minimum):
    if type(minimum) is not int or minimum not in (3, 5):
        raise ValueError("Unsupported declaration threshold")
    return {"field": COUNT_FIELD, "op": "gte", "value": minimum}


def threshold_effects(minimum):
    threshold_condition(minimum)
    if minimum == 3:
        return ({"op": "draw", "player": "$controller", "count": 1, "private": True},)
    return (
        {"op": "damage_each_opponent", "source": "$source", "amount": 3},
        {"op": "life", "player": "$controller", "delta": 3},
    )


def program_dependencies(program):
    condition = thaw_value(program.event_condition)
    if (program.event != EVENT or program.active_zone != "battlefield"
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or not isinstance(condition, dict)
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Attack thresholds require an untargeted current source declaration trigger")
    minimum = condition.get("value")
    expected = threshold_effects(minimum)
    if condition != threshold_condition(minimum) or tuple(thaw_value(effect) for effect in program.effects) != expected:
        raise ValueError("Attack thresholds require their exact independent declaration results")
    return DEPENDENCIES
