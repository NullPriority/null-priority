"""Full-consumption compilation for the bounded fixed loyalty results."""

from ..impulse_access_model import top_free_instant_sorcery_effect
from ..library_search_model import FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID, colorless_nonland_exile_cast_search
from ..next_spell_cost_model import MECHANIC as NEXT_COST_MECHANIC, next_turn_spell_cost_effect
from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC, other_blue_permanent_draw_effect
from ..rules.conditional_artifact_results import UNTAP_MECHANICS, untap_artifact_creature_result
from ..rules.captured_counter_keyword_grant import (
    CAPTURED_COUNTER_FLYING_MECHANICS, CAPTURED_COUNTER_FLYING_VERSION,
    CAPTURED_COUNTER_TRAMPLE_MECHANICS, CAPTURED_COUNTER_TRAMPLE_VERSION,
    captured_counter_keyword_instruction,
)
from ..rules.loyalty_spell_results import (
    CAPABILITY, COLORED_EXILE_TEXT, COUNTER_SUBTYPE_KEYWORD_MECHANICS, DRAW_EMPTY_LIBRARY_WIN_MECHANICS,
    DRAW_MECHANIC, HAND_DEPLOYMENT_TEXT,
    LOYALTY_IMPULSE_TEXT, MECHANIC, draw_then_empty_library_win_effects, loyalty_colored_exile_effect,
    hand_count_counter_instructions, loyalty_hand_deployment_effects, loyalty_impulse_choice, loyalty_spell_result_capabilities,
    loyalty_counter_subtype_keyword_effects, loyalty_counter_subtype_keyword_target,
    loyalty_vampire_grant_effects, loyalty_vampire_grant_target_schema,
)
from ..rules.source_references import SourceReferenceSpec
from .activated_costs import activated_ability_cost
from .announced_damage_templates import fixed_announced_damage_template
from .dependency_gate import DependencyGate, explicit_capabilities_gate
from .impulse_access_templates import IMPULSE_ACCESS_MECHANIC_ID
from . import regex_working_set as re


def fixed_loyalty_spell_result(ability, *, source_name, text, public_timing):
    if (ability.loyalty_delta not in (0, 1, -2, -3, -6, -8, -10, -11) or ability.zones != ("battlefield",)
            or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
            or public_timing is not None):
        return None
    from ..rules.reanimation_entry_subtype import (
        COLORED_MECHANIC, COLORED_TEXT, OWN_CREATURE_TARGET, black_zombie_reanimation_effect,
    )

    from ..native_rules import native

    delta = ability.loyalty_delta
    normalized = " ".join(text.strip().split())
    untap = untap_artifact_creature_result(normalized) if delta == 0 else None
    if delta == 1 and native.TemporaryInteractionCompiler.loyalty_vampire_grant_counter_text(normalized):
        result = ("loyalty-grant-and-vampire-counter-v1", loyalty_vampire_grant_effects(),
                  loyalty_vampire_grant_target_schema(),
                  (MECHANIC, "cr-611-continuous-effects", "cr-115-targets", "cr-122-counters", "deathtouch", "lifelink"))
    elif untap is not None:
        effects, target_schema = untap
        result = ("loyalty-untap-artifact-creature-counter-v1", effects, target_schema, (MECHANIC, *UNTAP_MECHANICS))
    elif ability.loyalty_x and normalized.casefold() == COLORED_EXILE_TEXT.casefold():
        result = ("loyalty-announced-colored-exile-v1", (loyalty_colored_exile_effect(),), None, (MECHANIC,))
    elif delta == -10 and normalized.casefold() == HAND_DEPLOYMENT_TEXT.casefold():
        from ..private_hand_entry_model import PRIVATE_HAND_COLLECTION_MECHANICS

        result = ("loyalty-gain-draw-hand-deployment-v1", loyalty_hand_deployment_effects(), None,
                  (MECHANIC, "cr-119-life", DRAW_MECHANIC, *PRIVATE_HAND_COLLECTION_MECHANICS))
    elif (delta == 0 and normalized.casefold() ==
            "put a +1/+1 counter on each creature you control. those creatures gain flying until your next turn."):
        effect = captured_counter_keyword_instruction(version=CAPTURED_COUNTER_FLYING_VERSION)
        result = ("loyalty-captured-counter-flying-v1", (effect,), None, (MECHANIC, *CAPTURED_COUNTER_FLYING_MECHANICS))
    elif (delta == -8 and normalized.casefold() ==
            "put three +1/+1 counters on each creature you control. those creatures gain trample until end of turn."):
        effect = captured_counter_keyword_instruction(version=CAPTURED_COUNTER_TRAMPLE_VERSION)
        result = ("loyalty-captured-counter-trample-v1", (effect,), None, (MECHANIC, *CAPTURED_COUNTER_TRAMPLE_MECHANICS))
    elif delta == 0 and normalized.casefold() == LOYALTY_IMPULSE_TEXT.casefold():
        result = ("loyalty-committed-counter-removal-impulse-v1", (loyalty_impulse_choice(),), None, (MECHANIC,))
    elif delta == 1 and normalized.casefold() == "until your next turn, instant and sorcery spells you cast cost {1} less to cast.":
        result = ("loyalty-next-turn-spell-cost-v1", (next_turn_spell_cost_effect(),), None, (MECHANIC, NEXT_COST_MECHANIC))
    elif (delta == -8 and normalized.casefold() ==
            "draw seven cards. then if your library has no cards in it, you win the game."):
        result = ("loyalty-draw-then-empty-library-win-v1", draw_then_empty_library_win_effects(), None,
                  DRAW_EMPTY_LIBRARY_WIN_MECHANICS)
    elif (delta == -8 and normalized.casefold() == "exile the top eight cards of your library. "
            "you may cast instant and sorcery spells from among them this turn without paying their mana costs."):
        result = ("loyalty-top-eight-instant-sorcery-v1", (top_free_instant_sorcery_effect(),), None,
                  (MECHANIC, IMPULSE_ACCESS_MECHANIC_ID))
    elif (delta == -11 and normalized.casefold() ==
          "search your library for any number of colorless nonland cards, exile them, then shuffle. "
          "until end of turn, you may cast those cards without paying their mana costs."):
        result = ("loyalty-colorless-nonland-exile-cast-v1", (colorless_nonland_exile_cast_search(),), None,
                  (MECHANIC, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID))
    elif delta == -3 and normalized.casefold() == COLORED_TEXT:
        result = ("loyalty-reanimate-add-black-zombie-v1", (black_zombie_reanimation_effect(),),
                  dict(OWN_CREATURE_TARGET), (MECHANIC, COLORED_MECHANIC, "cr-115-targets"))
    elif delta == -6 and normalized.casefold() == (
        "draw three cards. then put x +1/+1 counters on each creature you control, "
        "where x is the number of cards in your hand."
    ):
        result = ("loyalty-draw-three-then-hand-count-counters-v1", hand_count_counter_instructions(), None,
                  (MECHANIC, DRAW_MECHANIC, "cr-122-counters"))
    elif delta == -2 and native.TemporaryInteractionCompiler.loyalty_counter_subtype_keyword_text(normalized):
        result = ("loyalty-counter-subtype-keyword-v1", loyalty_counter_subtype_keyword_effects(),
                  loyalty_counter_subtype_keyword_target(), COUNTER_SUBTYPE_KEYWORD_MECHANICS)
    elif delta == -2:
        match = re.fullmatch(
            r"(?P<damage>.+ deals 2 damage divided as you choose among one or two targets\.) "
            r"Draw a card if you control a blue permanent other than (?P<subject>[^.]+)\.",
            normalized, re.I,
        )
        if match is None or not SourceReferenceSpec(source_name).matches(match["subject"]):
            return None
        damage = fixed_announced_damage_template(match["damage"], card_name=source_name, allow_source_pronoun=True)
        if damage is None:
            return None
        _template, effects, targets, mechanics = damage
        result = ("loyalty-divided-damage-then-conditional-draw-v1", (*effects, other_blue_permanent_draw_effect()),
                  targets, (MECHANIC, *mechanics, RESOLUTION_CONDITION_MECHANIC, DRAW_MECHANIC))
    else:
        return None
    _, effects, target_schema, mechanics = result
    return result if loyalty_spell_result_capabilities(
        effects=effects, target_schema=target_schema, active_zone="battlefield",
        cost_schema=activated_ability_cost(ability), mechanics=mechanics,
    ) else None


def fixed_loyalty_spell_result_gate(*, effects, target_schema, active_zone, cost_schema, mechanics,
                                    capability_registry, capability_profile):
    if MECHANIC not in mechanics:
        return None
    dependencies = loyalty_spell_result_capabilities(
        effects=effects, target_schema=target_schema, active_zone=active_zone,
        cost_schema=cost_schema, mechanics=mechanics,
    )
    if not dependencies:
        return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
    return explicit_capabilities_gate(
        dependencies, capability_registry=capability_registry, capability_profile=capability_profile,
    )
