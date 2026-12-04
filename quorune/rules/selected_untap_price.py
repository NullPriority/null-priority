from __future__ import annotations

"""Closed ordinary mana-and-tap price with a fixed number of creature untaps."""

import re

from ..util import ORDINARY_FIXED_MANA_PATTERN, mana_cost_to_vector


COST_KIND = "untap_controlled_creatures"
CAPABILITY = "activation.selected_untap.fixed_creatures"
_COUNTS = {"a tapped creature": 1, "two tapped creatures": 2, "fifteen tapped creatures": 15}
_COST_TEMPLATE = re.compile(
    rf"(?P<mana>{ORDINARY_FIXED_MANA_PATTERN}), \{{T\}}, Untap "
    rf"(?P<objects>{'|'.join(_COUNTS)}) you control", re.IGNORECASE,
)


def printed_untap_cost(text):
    match = _COST_TEMPLATE.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    mana, _ = mana_cost_to_vector(match["mana"])
    return mana, _COUNTS[match["objects"].casefold()]


def selected_untap_choice(ability):
    return next((choice for choice in ability.choices if choice.kind == COST_KIND), None)


def validate_untap_choice(choice):
    if (choice.zone != "battlefield" or choice.count not in _COUNTS.values() or choice.another
            or any(value is not None for value in (
                choice.card_type, choice.predicate, choice.predicate_union, choice.count_parameter,
                choice.counter_amount, choice.tap_schema_version, choice.return_schema_version,
                choice.sacrifice_schema_version, choice.sacrifice_name,
            ))):
        raise ValueError("Selected untap requires its exact controlled battlefield creature count")


def validate_untap_activation(ability):
    choice = selected_untap_choice(ability)
    if choice is None:
        return
    if (
        ability.choices != (choice,) or not ability.tap_source or ability.zones != ("battlefield",)
        or printed_untap_cost(ability.cost_text) != (dict(ability.mana), choice.count)
        or any((ability.mana_ability, ability.untap_source, ability.sacrifice_source, ability.discard_source,
                ability.exile_source, ability.complex_symbols, ability.mana_cost_options, ability.uncompiled_costs,
                ability.life_payment, ability.energy_payment, ability.random_discard_payment, ability.waterbend,
                ability.announced_x_symbols, ability.loyalty_x, ability.generic_reduction_per_legendary_creature,
                ability.ability_local_mana_reduction, ability.source_library_bottom, ability.exile_library_top,
                ability.mill_library_cost, ability.source_counter_placement_cost, ability.source_counter_removal_cost,
                ability.granting_attachment_payment, ability.announced_energy_reanimation,
                ability.variable_colored_reveal_price, ability.crew_threshold, ability.saddle_threshold))
        or ability.loyalty_delta is not None
    ):
        raise ValueError("The selected untap requires its exact source tap and ordinary mana price")


WIN_CAPABILITY = "activation.selected_untap.game_win"
WIN_MECHANIC = "selected-untap-game-win"
WIN_TEMPLATE = "selected-creature-untaps-direct-win-v1"
_WIN_PRICE = "{W}{W}{W}{W}{W}, {T}, Untap fifteen tapped creatures you control"


def paid_untap_win_effect():
    return {"op": "win_game", "player": "$controller"}


def has_selected_untap_price(cost):
    from collections.abc import Mapping

    choices = cost.get("choices") if isinstance(cost, Mapping) else None
    return isinstance(choices, (tuple, list)) and any(
        isinstance(choice, Mapping) and choice.get("k") == COST_KIND for choice in choices
    )


def selected_untap_win_node_capabilities(effects, target_schema, mechanics, cost_schema):
    from ..replacement.immutable import thaw_value

    if WIN_MECHANIC not in mechanics:
        return None
    if (target_schema is not None or not has_selected_untap_price(cost_schema)
            or cost_schema.get("text") != _WIN_PRICE or cost_schema.get("tap_source") is not True
            or thaw_value(cost_schema.get("choices")) != [{"k": COST_KIND, "n": 15, "z": "battlefield"}]
            or thaw_value(effects) != [paid_untap_win_effect()]):
        return ()
    return (CAPABILITY, WIN_CAPABILITY, "effect.player.game_win")


def selected_untap_win_template(ability, text, *, public_timing):
    choice = selected_untap_choice(ability)
    if (public_timing is not None or choice is None or choice.count != 15
            or ability.cost_text != _WIN_PRICE or text.strip().casefold() != "you win the game."):
        return None
    return WIN_TEMPLATE, (paid_untap_win_effect(),), None, (WIN_MECHANIC,)


def selected_untap_win_runtime_dependencies(program):
    has_win = any(effect.get("op") == "win_game" for effect in program.effects)
    flagged = (WIN_MECHANIC in program.coverage or WIN_CAPABILITY in program.capability_dependencies
               or has_win and has_selected_untap_price(program.cost_schema))
    if not flagged:
        return ()
    requirements = selected_untap_win_node_capabilities(program.effects, program.target_schema,
                                                        program.coverage, program.cost_schema)
    if not requirements or (program.event, program.active_zone) != ("activate", "battlefield"):
        raise ValueError("The direct win requires the original selected creature untap activation price")
    return requirements

def is_closed_selected_untap_win_program(program):
    try:
        required = selected_untap_win_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
