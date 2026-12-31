"""A mandatory draw followed by the exact inverse public graveyard threshold."""

from dataclasses import replace

from ..continuous_conditions import FixedPublicStateConditionKind
from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION
from ..rules.source_counter_kind_draw import source_combat_damage_to_player_condition_is_exact
from .affected_player_discard_templates import standalone_controller_discard_effect_template
from .draw_templates import fixed_draw_effect_template
from .public_state_queries import fixed_public_state_condition


TEMPLATE = "source-combat-damage-draw-graveyard-threshold-loot-v1"


def source_combat_threshold_loot_result(binding, body, *, source_name):
    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("damage.dealt.self", "source_combat_damage_player", "battlefield")
            or body != binding.body
            or not source_combat_damage_to_player_condition_is_exact(binding.event_condition)):
        return None
    from ..native_rules import native
    native_source_combat_threshold_loot = native.native_source_combat_threshold_loot

    if not native_source_combat_threshold_loot(body):
        return None
    seven = fixed_public_state_condition("there are seven or more cards in your graveyard", source_name=source_name)
    condition = replace(seven, kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST, amount=6)
    _, draws, _, draw_mechanics = fixed_draw_effect_template("Draw a card.")
    _, discard, _, discard_mechanics = standalone_controller_discard_effect_template("Discard a card.")
    conditional_discard = {
        "op": RESOLUTION_CONDITION_OPERATION, "player": "$controller",
        "condition": condition.to_dict(), "effects": list(discard),
        "mechanic_ids": list(discard_mechanics), "prefix_mechanic_ids": list(draw_mechanics),
    }
    return TEMPLATE, (*draws, conditional_discard), None, (
        RESOLUTION_CONDITION_MECHANIC, *draw_mechanics, *discard_mechanics,
    )
