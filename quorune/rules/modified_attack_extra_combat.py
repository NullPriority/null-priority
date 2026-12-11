"""Validate the limited triggered result of attacks by modified creatures."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..extra_combat_model import (
    ExtraCombatUntap, MODIFIED_ATTACK_EXTRA_COMBAT_CAPABILITY, MODIFIED_ATTACK_EXTRA_COMBAT_VERSION,
    _uses_combat_untap_result, decode_extra_combat_effect, extra_combat_effect,
    extra_combat_effect_capabilities, modified_attack_extra_combat_condition,
)
from ..replacement.immutable import FrozenMap
from .trigger_limits import TriggerLimitSpec


def modified_attack_extra_combat_program_dependencies(program):
    scope = ExtraCombatUntap.CONTROLLED_MODIFIED_CREATURES
    if (MODIFIED_ATTACK_EXTRA_COMBAT_CAPABILITY not in program.capability_dependencies
            and not any(_uses_combat_untap_result(effect, MODIFIED_ATTACK_EXTRA_COMBAT_VERSION, scope.value)
                        for effect in program.effects)):
        return ()
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit != FrozenMap(TriggerLimitSpec().to_dict())
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"} <= set(program.coverage)
            or "intervening_condition" in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(modified_attack_extra_combat_condition())
            or len(program.effects) != 1 or decode_extra_combat_effect(program.effects[0]) is not scope):
        raise ValueError("Modified-creature extra combat requires its original limited grouped attack trigger")
    return (*extra_combat_effect_capabilities(program.effects[0]),
            "trigger.event.qualified_attack_batch", "trigger.event.normalized_public_action",
            "trigger.effect.fixed_event", "trigger.placement.apnap", "trigger.usage.once_per_turn")
