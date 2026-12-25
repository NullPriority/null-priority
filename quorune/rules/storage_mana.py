"""Activated mana from an announced named-counter cost."""
from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import GameRuleError
from .activation_counter_cost import SourceCounterRemovalCost, announced_named_counter_cost, named_counter_x

CAPABILITY = "mana.activated.storage_split"
HANDLER = "ability.activated.mana.storage-split.v1"
PREFIX = "storage_split:"
ORDER = "WUBRGC"


def colors(ability):
    value = ability.dynamic_mana_output
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return None
    pair = value[len(PREFIX):]
    cost = announced_named_counter_cost(ability)
    common_invalid = any((
        ability.untap_source, ability.choices, ability.sacrifice_source,
        ability.exile_source, ability.discard_source, ability.life_payment, ability.energy_payment,
        ability.mana_cost_options, ability.uncompiled_costs, ability.complex_symbols,
        ability.fixed_mana_outputs, ability.fixed_mana_result, ability.color_set_mana_output,
        ability.activation_limit, ability.activation_conditions,
        ability.target_schema, ability.announced_x_minimum, ability.generic_reduction_per_legendary_creature,
        ability.power_up, ability.forecast, ability.reconfigure, ability.boast, ability.mill_library_cost,
        ability.granting_attachment_payment, ability.source_counter_placement_cost,
        ability.crew_threshold is not None, ability.saddle_threshold is not None,
        ability.ability_local_mana_reduction, ability.variable_colored_reveal_price,
        ability.exile_library_top, ability.library_search_types, ability.exert_source, ability.discard_hand, ability.source_library_bottom,
        ability.source_hand_return, ability.loyalty_x, ability.announced_energy_reanimation,
    )) or (
        cost is None or cost.counter_name != "storage" or not ability.mana_ability
        or ability.zones != ("battlefield",)
        or ability.announced_x_symbols is not None or ability.loyalty_delta is not None
        or ability.sorcery_speed or ability.waterbend or ability.random_discard_payment
    )
    if pair == "WUBRG":
        effect_text = " ".join(ability.effect_text.split())
        valid_effect = (
            effect_text.rstrip(".") == "Add X mana in any combination of colors"
            or (effect_text.startswith("Add X mana in any combination of colors. Spend this mana only to ")
                and bool(ability.mana_spend_restriction))
        )
        if (common_invalid or not valid_effect
                or " ".join(ability.cost_text.split()) != "{T}, Remove X storage counters from this land"
                or not ability.tap_source or sum(ability.mana.values()) != 0):
            raise ValueError("Invalid five-color storage activation")
        return pair
    if (common_invalid or len(pair) != 2 or len(set(pair)) != 2 or not set(pair) <= set("WUBRG")
            or " ".join(ability.effect_text.split()).rstrip(".") != f"Add X mana in any combination of {{{pair[0]}}} and/or {{{pair[1]}}}"
            or " ".join(ability.cost_text.split()) != "{1}, Remove X storage counters from this land"
            or ability.mana.get("GENERIC") != 1 or sum(ability.mana.values()) != 1
            or ability.tap_source or ability.mana_spend_restriction):
        raise ValueError("Invalid two-color storage activation")
    return pair


@dataclass(frozen=True, slots=True)
class StorageSpec:
    ability: object

    def __post_init__(self):
        if not colors(self.ability):
            raise ValueError("Missing storage mana output")

    def to_dict(self):
        return self.ability.to_dict()

    def to_activated_ability(self):
        return self.ability


def split(pair, x, output):
    from ..native_rules import native
    storage_split = native.storage_split

    if (type(x) is not int or x < 0 or not isinstance(output, Mapping)
            or set(output).difference(ORDER)
            or any(type(n) is not int or n < 0 for n in output.values())):
        raise GameRuleError("Storage mana requires an integer split")
    try:
        amounts = storage_split(pair, x, tuple(output.get(c, 0) for c in ORDER))
    except OverflowError as exc:
        raise GameRuleError("Storage amount outside supported range") from exc
    if amounts is None:
        raise GameRuleError("Distribute exactly X mana between the printed colors")
    return dict(zip(ORDER, amounts, strict=True))


def modes(source, ability, pair):
    maximum = named_counter_x(source, announced_named_counter_cost(ability))
    tap_source = bool(ability.tap_source)
    restriction = ability.mana_spend_restriction or ""
    if pair == "WUBRG":
        # Unit and pure modes avoid combinatorial blowup; arbitrary splits bind through output.
        if maximum:
            for color in pair:
                yield mode(pair, {color: 1}, tap_source=tap_source, restriction=restriction)
        if maximum > 1:
            for color in pair:
                yield mode(pair, {color: maximum}, tap_source=tap_source, restriction=restriction)
        return
    a, b = pair
    # The two unit modes avoid emptying a land to pay one colored pip.
    # For larger demands every affordable split is dominated by a split
    # of the full balance at the same price. Manual plans bind arbitrary X.
    if maximum:
        yield mode(pair, {a: 1}, tap_source=tap_source, restriction=restriction)
        yield mode(pair, {b: 1}, tap_source=tap_source, restriction=restriction)
    if maximum > 1:
        for first in range(maximum + 1):
            yield mode(pair, {a: first, b: maximum - first}, tap_source=tap_source, restriction=restriction)


def mode(pair, output, *, tap_source=False, restriction=""):
    from ..mana import ManaMode

    x = sum(output.values())
    cost = SourceCounterRemovalCost("storage", x)
    return ManaMode(split(pair, x, output), tap_source=tap_source, restriction=restriction,
                    side_effects=({"op": "remove_source_counters", "cost": cost.to_dict()},))


def payable_modes(host, seat, source, output=None):
    from ..mana_ability_runtime import _priced_mana_modes
    from ..mana_source_counter_payment_model import exact_mana_source_counter_payment
    from ..semantic_runtime.activation_restrictions import current_activation_prohibitions

    if (source.zone != "battlefield" or source.controller != seat or source.phased_out
            or not source.counters.get("storage") or not exact_mana_source_counter_payment(host.state)):
        return ()
    result = []
    for ability in host._activated_abilities(source):
        pair = colors(ability)
        if not pair or current_activation_prohibitions(host, source, ability, actor=seat):
            continue
        if ability.tap_source and source.tapped:
            continue
        if host._activation_condition_status(seat, ability, source)[0] != "payable":
            continue
        if output is None:
            choices = modes(source, ability, pair)
        else:
            amount = sum(output.values())
            if not 0 < amount <= named_counter_x(source, announced_named_counter_cost(ability)):
                continue
            if any(value and key not in pair for key, value in output.items()):
                continue
            choices = (mode(pair, output, tap_source=bool(ability.tap_source), restriction=ability.mana_spend_restriction or ""),)
        if sum(ability.mana.values()):
            result.extend(_priced_mana_modes(host, seat, source, ability, choices))
        else:
            result.extend(choices)
    return tuple(result)


def append_sources(host, seat, sources):
    from ..mana import ManaSource

    # Keep the tap and non-tap budgets independent, preserving object ID
    # for source exclusions. One combined withdrawal can fund the entire cost.
    for oid in host.state.players[seat].zones["battlefield"]:
        source = host.state.cards[oid]
        if not source.counters.get("storage"):
            continue
        if options := payable_modes(host, seat, source):
            _, _, supertypes = host._type_parts(str(host._effective_card_data(source).get("type_line") or ""))
            sources.append(ManaSource(oid, source.ref, host.display_name(oid), options, snow="snow" in supertypes))
    return sources
