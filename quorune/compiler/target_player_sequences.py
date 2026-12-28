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


def compared_opponent_activation(ability, text, *, public_timing):
    """Lower the activation-only comparison separately from ordinary target legality."""
    if not text.casefold().startswith("choose target opponent who "):
        return None
    from ..rules.target_player_sequences import OpponentComparison, COMPARISON_TEMPLATE
    from .activated_costs import activated_ability_cost

    if (public_timing is not None or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None
            or ability.zones != ("battlefield",) or ability.target_schema is not None):
        return None
    condition, timing, result = " ".join(text.casefold().split()).partition(" as you activate this ability. ")
    if not timing:
        return None
    comparison = {
        "choose target opponent who has more life than you do": OpponentComparison.MORE_LIFE,
        "choose target opponent who has at least two more cards in hand than you do": OpponentComparison.HAND,
        "choose target opponent who controls more creatures than you do": OpponentComparison.CREATURES,
        "choose target opponent who has at least two fewer creature cards in their graveyard than you do":
            OpponentComparison.GRAVEYARD,
    }.get(condition)
    if comparison is None:
        return None
    if result == "you gain 3 life.":
        effect = fixed_life_effect_template(result).effect
        mechanic = "cr-119-life"
    elif result == "draw a card.":
        effect, = fixed_draw_effect_template(result)[1]
        mechanic = "cr-121-drawing-a-card"
    elif result == "this creature deals 2 damage to that player.":
        from .damage_templates import FixedDamageEffectTemplate, FixedDamageRecipient

        effect, = FixedDamageEffectTemplate(2, FixedDamageRecipient.OPPONENT, source_kind="creature").effects
        mechanic = "cr-120-damage"
    elif result == "create a 2/2 green beast creature token.":
        from .token_templates import fixed_token_creation_effect_template

        effect = fixed_token_creation_effect_template("Create a 2/2 green Beast creature token.").effect
        mechanic = "cr-111-tokens"
    elif result == "destroy target nonblack creature that player controls.":
        effect = {"op": "destroy", "card": "$target.1"}
        mechanic = "destroy"
    else:
        return None
    schema = comparison.schema()
    mechanics = ("cr-115-targets", mechanic)
    if not comparison.dependencies((effect,), schema, mechanics, activated_ability_cost(ability)):
        return None
    return COMPARISON_TEMPLATE, (effect,), schema, mechanics


def compared_opponent_gate(**scope):
    from ..rules.target_player_sequences import COMPARISON_FIELD, OpponentComparison
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    schema = scope["target_schema"]
    if not schema or COMPARISON_FIELD not in schema:
        return None
    try:
        required = OpponentComparison(schema[COMPARISON_FIELD]).dependencies(
            scope["effects"], schema, scope["mechanics"], scope["cost_schema"],
        )
    except (ValueError, TypeError):
        required = ()
    if not required or scope["active_zone"] != "battlefield":
        return DependencyGate(blockers=("capability:activation.condition.public_query",))
    from ..rules.target_player_sequences import comparison_profile_blocker

    if blocker := comparison_profile_blocker(schema, scope["capability_profile"]):
        return DependencyGate(blockers=(blocker,), capabilities=tuple(sorted(required)))
    return explicit_capabilities_gate(
        required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )
