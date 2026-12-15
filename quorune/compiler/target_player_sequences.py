"""Materialize native player-result sequences with the existing leaf compilers."""

from ..native_rules import native
from .affected_player_discard_templates import (
    AffectedPlayerDiscardSubject, FixedAffectedPlayerDiscardTemplate,
    fixed_affected_player_discard_effect_template, fixed_affected_player_hand_exile_effect_template,
    fixed_affected_player_hand_top_effect_template,
)
from .counter_placement_templates import fixed_player_counter_placement_effect_template
from .draw_templates import fixed_draw_effect_template
from .life_templates import fixed_life_effect_template
from .mill_templates import fixed_mill_effect_template


TARGET_PLAYER_SEQUENCE_CAPABILITY = "resolution.effect.fixed_target_player_sequence"
TARGET_PLAYER_SEQUENCE_MECHANIC = "fixed-target-player-effect-sequence"


def _observe_target_hand():
    from .hand_inspection_templates import FixedHandInspectionTemplate, HandInspectionAction, HandInspectionMode

    return FixedHandInspectionTemplate(
        relation="any", mode=HandInspectionMode.REVEAL, action=HandInspectionAction.OBSERVE,
    ).compiled()


def opponent_sacrifice_discard_trigger_result(binding, body):
    from ..rules.target_player_sequences import OPPONENT_SACRIFICE_DISCARD_TEMPLATE, opponent_sacrifice_discard_sequence

    if not native.is_opponent_sacrifice_discard_trigger(binding, body):
        return None
    return OPPONENT_SACRIFICE_DISCARD_TEMPLATE, *opponent_sacrifice_discard_sequence()


def _sequence_discard(text):
    if text.casefold() == "target player discards four cards.":
        return FixedAffectedPlayerDiscardTemplate(AffectedPlayerDiscardSubject.TARGET_PLAYER, 4)
    return fixed_affected_player_discard_effect_template(text)


def fixed_target_player_sequence_template(text, *, partition_source=None):
    from ..fractional_quantity_model import HALF_LIBRARY_DRAW_MECHANIC, half_library_draw_effect
    from .fractional_player_templates import fractional_player_result_template

    return native.compile_fixed_player_sequence(
        text if partition_source is not None else " ".join(text.strip().split()),
        (fixed_draw_effect_template, fixed_mill_effect_template, fixed_life_effect_template,
         _sequence_discard, fixed_affected_player_hand_exile_effect_template,
         fixed_affected_player_hand_top_effect_template, fixed_player_counter_placement_effect_template),
        _observe_target_hand, half_library_draw_effect, fractional_player_result_template,
        HALF_LIBRARY_DRAW_MECHANIC,
        **({"partition_source": partition_source} if partition_source is not None else {}),
    )
