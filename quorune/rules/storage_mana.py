"""Activated mana from an announced named-counter cost."""
from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import GameRuleError
from .activation_counter_cost import SourceCounterRemovalCost, announced_named_counter_cost, named_counter_x

CAPABILITY = "mana.activated.storage_split"
CHARGE_CAPABILITY = "mana.activated.charge_counter_bonus"
HANDLER = "ability.activated.mana.storage-split.v1"
PREFIX = "storage_split:"
ORDER = "WUBRGC"
CHARGE_COST = "{T}, Remove any number of charge counters from this artifact"


def is_charge_output(output):
    """The single printed color distinguishes base-plus-charge from a storage split."""
    return isinstance(output, str) and output.startswith(PREFIX) and len(output) == len(PREFIX) + 1


def charge_output_admitted(host, source, ability, *, as_donor=False):
    """Require a current printed activation or a currently derived grant of it."""
    if not is_charge_output(ability.dynamic_mana_output):
        return True
    from dataclasses import replace
    from ..card_program_faces import normalized_program_face_id, selected_face_id
    from ..card_programs.admission import program_has_complete_card_program_admission
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors
    from ..util import stable_json
    from .activation.query import current_charge_grant
    from .activation_counter_cost import ANNOUNCED_NAMED_COUNTER_CAPABILITY

    live = host.state.cards.get(source.object_id)
    if (live is None or live.logical_object_id != source.logical_object_id or type(ability.line_index) is not int
            or (not as_donor and (live.zone != "battlefield" or live.phased_out))):
        return False
    source = live
    program = host.semantics.get(host._semantic_key_for_ability(source, ability))
    if (program is None or program.event != "activate" or program.active_zone != "battlefield"
            or not {CAPABILITY, ANNOUNCED_NAMED_COUNTER_CAPABILITY, CHARGE_CAPABILITY}.issubset(
                program.capability_dependencies)
            or (program.capability_closure or {}).get("trusted") is not True
            or len(program.handlers) != 2 or not any(row.get("handler_id") == HANDLER for row in program.handlers)
            or not program_has_complete_card_program_admission(program)
            or not host.semantic_program_is_current_trusted(program)):
        return False
    try:
        printed, = activated_abilities_from_descriptors(program.handlers)
        if program.ability_id != "ability:" + printed.ability_id or printed.builtin_semantic_key != program.key:
            return False
        if ability.ability_id == printed.ability_id:
            record = host.card_record(source)
            if (record is None or record.oracle_id != program.oracle_id
                    or selected_face_id(record, source) != normalized_program_face_id(record, program)):
                return False
        else:
            if not current_charge_grant(host, source, ability, as_donor=as_donor):
                return False
            # Only the occurrence and its display order change during rebinding.
            ability = replace(ability, ability_id=printed.ability_id, line_index=printed.line_index)
        return stable_json(ability.to_dict()) == stable_json(printed.to_dict())
    except (KeyError, TypeError, ValueError):
        return False


def charge_effect(color):
    return f"Add {{{color}}}, then add an additional {{{color}}} for each charge counter removed this way."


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
        cost is None or cost.counter_name != ("charge" if len(pair) == 1 else "storage") or not ability.mana_ability
        or ability.zones != ("battlefield",)
        or ability.announced_x_symbols is not None or ability.loyalty_delta is not None
        or ability.sorcery_speed or ability.waterbend or ability.random_discard_payment
    )
    if len(pair) == 1:
        if (common_invalid or pair not in "WUBRG" or not ability.tap_source
                or any(ability.mana.values()) or ability.mana_spend_restriction
                or " ".join(ability.cost_text.split()) != CHARGE_COST
                or " ".join(ability.effect_text.split()) != charge_effect(pair)):
            raise ValueError("Invalid charge-counter mana activation")
        return pair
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
    if len(pair) == 1 and pair in "WUBRG":
        if output:
            raise GameRuleError("The announced charge count fixes the mana output")
        return {symbol: x + 1 if symbol == pair else 0 for symbol in ORDER}
    try:
        amounts = storage_split(pair, x, tuple(output.get(c, 0) for c in ORDER))
    except OverflowError as exc:
        raise GameRuleError("Storage amount outside supported range") from exc
    if amounts is None:
        raise GameRuleError("Distribute exactly X mana between the printed colors")
    return dict(zip(ORDER, amounts, strict=True))


def modes(source, ability, pair):
    maximum = named_counter_x(source, announced_named_counter_cost(ability))
    if len(pair) == 1:
        from ..mana import ManaMode

        # Tapping alone produces one mana. Only the additional units cost counters.
        for x in range(maximum + 1):
            effects = ()
            if x:
                cost = SourceCounterRemovalCost("charge", x)
                effects = ({"op": "remove_source_counters", "cost": cost.to_dict()},)
            yield ManaMode(split(pair, x, {}), tap_source=True, side_effects=effects)
        return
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
        # Single-color charge output already uses the ordinary tap budget.
        if not pair or len(pair) == 1 or current_activation_prohibitions(host, source, ability, actor=seat):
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
