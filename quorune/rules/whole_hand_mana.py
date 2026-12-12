from ..fixed_mana_results import DISCARD_HAND_MANA_SOURCE, WHOLE_HAND_MANA_CAPABILITY as CAPABILITY


HANDLER_ID = "ability.activated.mana.whole-hand-sacrifice.v9"
DISCARD_HAND_COST_FIELD = "discard_hand"
COST = "discard your hand, sacrifice this artifact"
EFFECT = "add three mana of any one color. activate only as an instant."


def check_discard_hand_activation(ability):
    from ..util import mana_cost_to_vector

    if (ability.cost_text.casefold() not in ("{2}, {t}, discard your hand", "{4}, {t}, discard your hand")
            or dict(ability.mana) != mana_cost_to_vector(ability.cost_text.split(",", 1)[0])[0]
            or not ability.tap_source or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.loyalty_delta is not None or ability.activation_limit is not None
            or any((ability.life_payment, ability.energy_payment, ability.waterbend, ability.mill_library_cost,
                    ability.discard_source, ability.sacrifice_source, ability.exile_source, ability.untap_source,
                    ability.exert_source, ability.source_hand_return, ability.source_library_bottom,
                    ability.exile_library_top, ability.random_discard_payment, ability.uncompiled_costs, ability.choices,
                    ability.complex_symbols, ability.mana_cost_options, ability.granting_attachment_payment,
                    ability.source_counter_placement_cost, ability.source_counter_removal_cost))):
        raise ValueError("Whole-hand discard requires its exact generic mana and tap price")


def is_whole_hand_mana_ability(ability):
    result = ability.fixed_mana_result
    return result is not None and result.kind == DISCARD_HAND_MANA_SOURCE


def whole_hand_mana_text(cost_text, effect_text):
    return (" ".join(cost_text.split()).casefold() == COST
            and " ".join(effect_text.split()).casefold() == EFFECT)
