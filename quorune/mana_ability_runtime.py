from __future__ import annotations

"""Runtime output selection for compiler-pinned activated mana abilities."""

from dataclasses import replace
import re
from typing import Any, Mapping, Protocol

from .abilities import ActivatedAbility
from .color_set_mana_abilities import (
    ColorSetRelation,
    ColorSetSelection,
)
from .errors import GameRuleError
from .land_mana_potential import LandManaPotential, land_mana_potential_output
from .land_play_mana_model import land_play_mana_output
from .mana import ManaMode, ManaModePrice
from .mana_spend_rules import (
    DRAGON_LIFE_GAIN_MANA_RESTRICTION,
    BarracksGnomeTriggerMana,
    CommanderEntryCounterMana,
    CommanderScryMana,
    DragonLifeGainMana,
    CommanderSpendScryMana,
    bind_mana_spend_rule, is_source_bound_cast_mana,
)
from .object_query import object_query_result, query_objects
from .turn_history import land_played_this_turn
from .util import normalize_mana_bundle
from .chosen_color_mana_runtime import chosen_color_mana_output, chosen_color_mana_modes
from .public_quantity_mana_runtime import (
    chosen_subtype_mana_output, public_quantity_output, public_quantity_mana_modes, select_public_quantity_mana,
)


class ManaAbilityRuntimeHost(Protocol):
    active_seats: list[str]
    state: Any

    def card_record(self, card: Any) -> Any: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _commander_identity(self, seat: str) -> set[str]: ...

    def _activated_abilities(
        self, card: Any
    ) -> tuple[ActivatedAbility, ...]: ...


_DAMAGE_CONTROLLER_RESULT = re.compile(
    r"^builtin:mana-result-damage-controller:(?P<amount>[1-9][0-9]*)$"
)


def _mana_result_effects(
    ability: ActivatedAbility,
) -> tuple[dict[str, Any], ...]:
    if ability.fixed_mana_result is not None:
        from .rules.whole_hand_mana import is_whole_hand_mana_ability

        if is_whole_hand_mana_ability(ability):
            return ()
        return (ability.fixed_mana_result.mode_effect(),)
    key = ability.builtin_semantic_key or ""
    match = _DAMAGE_CONTROLLER_RESULT.fullmatch(key)
    if match is None:
        return ()
    return (
        {
            "op": "damage_self",
            "amount": int(match.group("amount")),
        },
    )


def _one_mana_color_modes(colors) -> tuple[ManaMode, ...]:
    modes = tuple(ManaMode(normalize_mana_bundle({color: 1})) for color in "WUBRG" if color in colors)
    return modes or (ManaMode(normalize_mana_bundle(None)),)


def _color_set_mana_modes(
    host: ManaAbilityRuntimeHost,
    seat: str,
    source: Any,
    ability: ActivatedAbility,
) -> tuple[ManaMode, ...]:
    spec = ability.color_set_mana_output
    if spec is None:
        return ()
    if spec.commander_spend_scry:
        return _one_mana_color_modes("WUBRG")
    if spec.uses_commander_identity:
        return _one_mana_color_modes(host._commander_identity(seat))
    if spec.linked_exile_pair is not None:
        from .continuous_effect_model import ContinuousObjectIdentity
        from .linked_ability_exile_state import current_linked_ability_exile

        identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        linked = current_linked_ability_exile(host, source=identity, ability_pair=spec.linked_exile_pair)
        current = (host.state.cards[entry.object_id] for entry in linked)
        colors = {color for card in current if not card.face_down
                  for color in host._effective_card_data(card).get("colors", ())}
        modes = _one_mana_color_modes(colors)
        if not modes and spec.relation is ColorSetRelation.LINKED_GRAVEYARD_EXILE:
            return (ManaMode(normalize_mana_bundle(None)),)
        return modes
    query = replace(
        spec.query,
        controller=(
            seat if spec.relation is ColorSetRelation.CONTROLLER else None
        ),
        owner=(seat if spec.relation is ColorSetRelation.OWNER else None),
    )
    rows = []
    for card in host.state.cards.values():
        if card.zone not in spec.query.zones:
            continue
        if (
            spec.relation is ColorSetRelation.CONTROLLER
            and card.controller != seat
        ):
            continue
        if spec.relation is ColorSetRelation.OWNER and card.owner != seat:
            continue
        effective = host._effective_card_data(card)
        rows.append(
            object_query_result(
                card,
                effective,
                type_parts=host._type_parts(
                    str(effective.get("type_line") or "")
                ),
                known_to_actor=True,
                attached_to_ref=None,
            )
        )
    matches = query_objects(rows, query)
    colors = tuple(
        color
        for color in "WUBRG"
        if any(color in row.colors for row in matches)
    )
    if spec.selection is ColorSetSelection.ONE_EACH:
        return (
            ManaMode(
                normalize_mana_bundle({color: 1 for color in colors})
            ),
        )
    if spec.selection is ColorSetSelection.CHOOSE_ONE:
        return _one_mana_color_modes(colors)
    raise GameRuleError("Unsupported typed color-set mana selection")


def _fixed_output_modes(ability, source):
    from .fixed_mana_abilities import LUCK_COUNTER_MANA_OUTPUT

    if ability.dynamic_mana_output == LUCK_COUNTER_MANA_OUTPUT and source.counters.get("luck", 0) > 0:
        return _one_mana_color_modes("WUBRG")
    from .mana import ProductionChoice

    # Use the same complete bundles for automatic discovery and manual choice.
    # Equivalent arms must not create a spurious choice on manual activation.
    try:
        outputs = ProductionChoice.from_modes(ability.fixed_mana_outputs)
    except ValueError as exc:
        raise GameRuleError("Invalid fixed mana production descriptor") from exc
    fixed_outputs = tuple(ManaMode(bundle) for bundle in outputs.bundles())
    if all(sum(1 for amount in mode.bundle.values() if amount) == 1 for mode in fixed_outputs):
        color_order = {color: index for index, color in enumerate('WUBRGC')}
        fixed_outputs = tuple(sorted(fixed_outputs, key=lambda mode: min(
            color_order[color] for color, amount in mode.bundle.items() if amount)))
    return fixed_outputs


def activated_mana_spending_rule(
    ability: ActivatedAbility,
    source: Any,
    controller: str,
    *,
    host: Any = None,
) -> str | None:
    spec = ability.color_set_mana_output
    if spec is not None and spec.commander_type_scry:
        return CommanderScryMana(controller, source.object_id, source.logical_object_id).encode()
    if spec is not None and spec.commander_spend_scry:
        return CommanderSpendScryMana(controller, source.object_id, source.logical_object_id).encode()
    if spec is not None and spec.commander_entry_counters:
        return CommanderEntryCounterMana(controller, source.object_id, source.logical_object_id).encode()
    if ability.mana_spend_restriction == DRAGON_LIFE_GAIN_MANA_RESTRICTION:
        return DragonLifeGainMana(controller, source.object_id, source.logical_object_id).encode()
    if ability.mana_spend_restriction is None and ability.color_set_mana_output is None:
        from .rules.thousand_moons_smithy import is_barracks_of_the_thousand

        if is_barracks_of_the_thousand(source, host=host):
            return BarracksGnomeTriggerMana(controller, source.object_id, source.logical_object_id).encode()
    return bind_mana_spend_rule(ability.mana_spend_restriction, source)


def require_untargeted_mana(ability: ActivatedAbility) -> None:
    if ability.target_schema is not None:
        raise GameRuleError("A targeted ability cannot resolve as a mana ability")


def mana_modes_for_ability(
    host: ManaAbilityRuntimeHost,
    seat: str,
    source: Any,
    ability: ActivatedAbility,
) -> tuple[ManaMode, ...]:
    """Return the output modes for one selected activated mana ability."""
    from .fixed_mana_results import doubles_unspent_mana

    if ability.target_schema is not None:
        return ()
    if doubles_unspent_mana(ability):
        return (ManaMode(normalize_mana_bundle(None), double_unspent=True),)
    from .rules.mana_activation_limit_eot_sacrifice import mana_activation_limit_eot_sacrifice_spec
    if (limit_spec := mana_activation_limit_eot_sacrifice_spec(host, source, ability)) is not None:
        return (ManaMode(normalize_mana_bundle({limit_spec["mana_color"]: 1})),)

    from .artifact_hand_mana_model import is_artifact_hand_mana
    if is_artifact_hand_mana(ability):
        from .rules.hand_artifact_mana import current_artifact_hand_cards

        potential = normalize_mana_bundle({"C": 2 * len(current_artifact_hand_cards(host, seat))})
        return (ManaMode(potential, requires_choice=True, artifact_hand_mana=ability.ability_id),)
    side_effects: list[dict[str, Any]] = []
    if ability.sacrifice_source:
        side_effects.append({"op": "sacrifice_source"})
    if ability.zones == ("hand",) and ability.exile_source and ability.fixed_mana_outputs:
        side_effects.append({"op": "exile_hand_source"})
    if ability.life_payment:
        side_effects.append(
            {"op": "pay_life", "amount": ability.life_payment}
        )
    from .mana_source_counter_payment_model import exact_mana_source_counter_payment
    counter_cost=ability.source_counter_removal_cost
    from .rules import paid_x_combination_mana, storage_mana
    if paid_x_combination_mana.is_ability(ability):
        return ()
    if pair := storage_mana.colors(ability):
        if not exact_mana_source_counter_payment(host.state):
            return ()
        return tuple(storage_mana.modes(source, ability, pair))
    if exact_mana_source_counter_payment(host.state) and counter_cost is not None and counter_cost.schema_version==1:
        side_effects.append({'op':'remove_source_counters','cost':counter_cost.to_dict()})
    side_effects.extend(_mana_result_effects(ability))
    restriction = activated_mana_spending_rule(ability, source, seat, host=host)

    def decorated(modes: tuple[ManaMode, ...]) -> tuple[ManaMode, ...]:
        return tuple(
            ManaMode(
                mode.bundle,
                conditional=mode.conditional,
                restriction=restriction or mode.restriction,
                side_effects=tuple(side_effects) or mode.side_effects,
                requires_choice=bool(ability.choices) or mode.requires_choice,
                tap_source=ability.tap_source,
                devotion_color=mode.devotion_color,
            )
            for mode in modes
        )

    from .rules.token_tap_mana import is_ability as is_token_tap_mana
    if is_token_tap_mana(ability):
        return (ManaMode(normalize_mana_bundle(None),requires_choice=True,tap_source=True),)
    from .rules.exile_creature_value_mana import is_ability as is_exile_creature_mana

    if is_exile_creature_mana(ability):
        return (ManaMode(normalize_mana_bundle(None), requires_choice=True, tap_source=False),)
    if ability.color_set_mana_output is not None:
        return decorated(_color_set_mana_modes(host, seat, source, ability))
    if public_quantity_output(ability) is not None:
        return decorated(public_quantity_mana_modes(host, seat, source, ability))
    if land_play := land_play_mana_output(ability):
        played = land_played_this_turn(host.state, seat)
        if played is None:
            return ()
        color = land_play.played_color if played else land_play.normal_color
        return decorated((ManaMode(normalize_mana_bundle({color: 1})),))
    if ability.fixed_mana_outputs:
        return decorated(_fixed_output_modes(ability, source))
    if chosen_color_mana_output(ability) is not None:
        return decorated(chosen_color_mana_modes(source, ability))
    potential = land_mana_potential_output(ability)
    if potential is not None:
        outputs = _land_potential_types(host, seat, potential)
        amount = potential.amount(source.counters)
        modes = tuple(ManaMode(normalize_mana_bundle({color: amount})) for color in outputs)
        return decorated(modes or (ManaMode(normalize_mana_bundle(None)),))
    if ability.dynamic_mana_output == "opponent_land_colors":
        return decorated(_one_mana_color_modes(_opponent_land_colors(host, seat)))
    return ()


def _land_ability_colors(host, seat, land, ability):
    """Return the legacy colored-land contribution for one ability."""
    if ability.fixed_mana_outputs:
        modes = _fixed_output_modes(ability, land)
    elif ability.color_set_mana_output is not None:
        modes = _color_set_mana_modes(host, seat, land, ability)
    elif public_quantity_output(ability) is not None:
        return {color for color in public_quantity_output(ability).colors if color in 'WUBRG'}
    elif chosen_color_mana_output(ability) is not None:
        modes = chosen_color_mana_modes(land, ability)
    elif land_play_mana_output(ability) is not None:
        modes = mana_modes_for_ability(host, seat, land, ability)
    else:
        return set()
    return {color for mode in modes for color, amount in mode.bundle.items() if color in 'WUBRG' and amount}

def _independent_land_mana_types(host, seat, land, ability, *, legacy, production=None):
    from .rules.storage_mana import colors as storage_colors
    if ability is not None and (pair := storage_colors(ability)):
        # Potential production ignores whether activation costs can be paid.
        return set(pair)
    if legacy:
        return _land_ability_colors(host, seat, land, ability)
    quantity = public_quantity_output(ability)
    if quantity is not None and quantity.chosen_devotion:
        # Include even abilities omitted from automatic payment for their price.
        from .devotion import current_devotion

        bundles = ({color: amount} for color in quantity.colors
                   if (amount := current_devotion(host, seat, (color,))) > 0)
    else:
        bundles = (host.state.players[seat].mana_pool if mode.double_unspent else mode.bundle
                   for mode in mana_modes_for_ability(host, seat, land, ability))
    if production is None or not production[1]:
        return {color for base in bundles for color, amount in base.items() if amount}
    factors, replacements = production
    return {
        color for base in bundles if any(base.values()) for bundle in land_mana_outputs(base, factors, replacements)
        for color, amount in bundle.items() if amount
    }


def _land_mana_types_by_controller(host: ManaAbilityRuntimeHost, *, legacy: bool,
                                   basic_only: bool = False) -> dict[str, list[str]]:
    """Collect each typed land's live potential before following mirror dependencies."""
    from .native_rules import native
    from .semantic_runtime.mana_spending import has_tap_mana_multiplier_program
    from .triggered_mana import tap_mana_source

    evaluate_replacements = not legacy and has_tap_mana_multiplier_program(host)
    rows = []
    mirrors = []
    for seat in host.active_seats:
        types, basic_types = set(), set()
        for object_id in host.state.players[seat].zones["battlefield"]:
            land = host.state.cards[object_id]
            if land.controller != seat or land.phased_out:
                continue
            data = host._effective_card_data(land)
            card_types, _, supertypes = host._type_parts(str(data.get("type_line") or ""))
            if "land" not in card_types:
                continue
            is_basic = "basic" in supertypes
            for ability in host._activated_abilities(land):
                if not ability.mana_ability or ability.target_schema is not None or land.zone not in ability.zones:
                    continue
                output = land_mana_potential_output(ability)
                if ability.dynamic_mana_output == "opponent_land_colors":
                    output = LandManaPotential.OPPONENT_COLORS
                factors, replacements = (), 0
                if evaluate_replacements and ability.tap_source:
                    snapshot = tap_mana_source(host, land, tap_source=True)
                    replacements = len(tap_mana_replacement_providers(host, seat, snapshot))
                    if replacements:
                        factors = tuple(factor for _, factor in _current_tap_mana_multipliers(
                            host, seat, snapshot, current_source=False,
                        ))
                if output is not None:
                    mirrors.append((seat, is_basic, output.value, output.amount(land.counters),
                                    factors.count(2), factors.count(3), replacements))
                    continue
                contribution = _independent_land_mana_types(
                    host, seat, land, ability, legacy=legacy, production=(factors, replacements),
                )
                types.update(contribution)
                if is_basic:
                    basic_types.update(contribution)
        rows.append((seat, sorted(types), sorted(basic_types)))
    return native.land_mana_potential_by_controller(rows, mirrors, basic_only)


def _land_potential_types(host: ManaAbilityRuntimeHost, seat: str, potential: LandManaPotential,
                          *, legacy: bool = False) -> tuple[str, ...]:
    outputs = _land_mana_types_by_controller(
        host, legacy=legacy, basic_only=potential is LandManaPotential.CONTROLLED_BASIC_COLORS,
    )
    if potential is not LandManaPotential.OPPONENT_COLORS:
        types = outputs.get(seat, set())
    else:
        types = {color for other, candidate_types in outputs.items() if other != seat for color in candidate_types}
    return tuple(color for color in potential.types if color in types)


def _opponent_land_colors(host: ManaAbilityRuntimeHost, seat: str) -> tuple[str, ...]:
    return _land_potential_types(host, seat, LandManaPotential.OPPONENT_COLORS, legacy=True)


def _select_land_potential_mana(host, seat, potential, response, *, amount):
    types = _land_potential_types(host, seat, potential)
    choice = response.get("mana_choice")
    bundle = response.get("mana_output")
    if choice is not None:
        if bundle is not None or type(choice) is not str or choice not in types:
            raise GameRuleError("Choose one currently available land mana type")
        return normalize_mana_bundle({choice: amount})
    if bundle is None:
        if len(types) > 1:
            raise GameRuleError("Choose which mana this ability produces")
        return normalize_mana_bundle({types[0]: amount} if types else None)
    if not isinstance(bundle, Mapping) or any(
        type(color) is not str or color not in "WUBRGC" or len(color) != 1
        or type(value) is not int or value not in {0, amount} for color, value in bundle.items()
    ):
        raise GameRuleError("Select an exact single mana output")
    selected = tuple(color for color, value in bundle.items() if value)
    if (not types and not selected) or (len(selected) == 1 and selected[0] in types):
        return normalize_mana_bundle(bundle)
    raise GameRuleError("Declared mana output is not a currently legal mana mode")


def _current_tap_mana_multipliers(host, seat, source, *, current_source):
    from .semantic_runtime.action_permissions import controller_action_permissions
    from .semantic_runtime.mana_spending import (
        TAP_MANA_PRODUCTION_MULTIPLIERS, has_tap_mana_multiplier_program,
    )

    if source is None or not has_tap_mana_multiplier_program(host):
        return ()
    types, supertypes = source.types, source.supertypes
    if current_source:
        current = host.state.cards.get(source.object_id)
        if (current is not None and current.zone == "battlefield" and not current.phased_out
                and current.logical_object_id == source.logical_object_id):
            types, _, supertypes = host._type_parts(str(host._effective_card_data(current).get("type_line") or ""))
    is_basic_land = "land" in types and "basic" in supertypes
    providers = {card.logical_object_id: card.object_id for card in host.state.cards.values()
                 if card.zone == "battlefield" and card.controller == seat and not card.phased_out}
    return tuple(
        (providers[permission.source_logical_object_id], factor)
        for permission in controller_action_permissions(host, seat)
        if permission.kind in TAP_MANA_PRODUCTION_MULTIPLIERS
        for _, factor, basics_only in (TAP_MANA_PRODUCTION_MULTIPLIERS[permission.kind],)
        if (not basics_only or is_basic_land) and permission.source_logical_object_id in providers
    )


def tap_mana_production_factor(host, seat, source):
    from math import prod

    return prod(factor for _, factor in _current_tap_mana_multipliers(host, seat, source, current_source=True))


LAND_MANA_REPLACEMENT_OUTPUT = "land_mana_replacement_output"


def tap_mana_replacement_providers(host, seat, source):
    from .semantic_runtime.action_permissions import ActionPermissionKind, controller_action_permissions
    from .semantic_runtime.mana_spending import has_tap_mana_multiplier_program

    if source is None or "land" not in source.types or not has_tap_mana_multiplier_program(host):
        return ()
    providers = {card.logical_object_id: card.object_id for card in host.state.cards.values()
                 if card.zone == "battlefield" and not card.phased_out}
    return tuple(
        providers[permission.source_logical_object_id]
        for permission in controller_action_permissions(host, seat)
        if permission.kind is ActionPermissionKind.LAND_MANA_REPLACEMENT
        and permission.source_logical_object_id in providers
    )


def scaled_production(bundle, factor):
    return {color: amount * factor for color, amount in declared_production(bundle).items()}


def land_mana_outputs(bundle, factors, replacement_count):
    from .mana import MANA_COLORS
    from .native_rules import native

    normalized = declared_production(bundle)
    amounts = tuple(normalized[color] for color in MANA_COLORS)
    raw = native.land_mana_replacement_outputs(
        amounts, factors.count(2), factors.count(3), replacement_count,
    )
    return tuple(dict(zip(MANA_COLORS, value, strict=True)) for value in raw)


def select_tap_mana_output(host, seat, source, bundle, *, selected_output=None, planned=False):
    providers = tap_mana_replacement_providers(host, seat, source)
    if not providers:
        if selected_output is not None:
            raise GameRuleError("No land-mana replacement is available for this activation")
        factor = tap_mana_production_factor(host, seat, source)
        return scaled_production(bundle, factor)
    factors = tuple(factor for _, factor in _current_tap_mana_multipliers(host, seat, source, current_source=True))
    outputs = land_mana_outputs(bundle, factors, len(providers))
    if planned or (len(outputs) == 1 and selected_output is None):
        return max(outputs, key=lambda output: sum(output.values()))
    if not isinstance(selected_output, Mapping) or any(
        key not in {"W", "U", "B", "R", "G", "C"} for key in selected_output
    ):
        raise GameRuleError("Choose the mana produced after applying the land's replacement effects")
    selected = declared_production(selected_output)
    if selected not in outputs:
        raise GameRuleError("Choose the mana produced after applying the land's replacement effects")
    return selected


def _surviving_tap_providers(source, ability, multipliers, replacements):
    if not ability.sacrifice_source:
        return multipliers, replacements
    return (
        tuple(pair for pair in multipliers if pair[0] != source.object_id),
        tuple(provider for provider in replacements if provider != source.object_id),
    )


def land_mana_replacement_choice_schema(host, seat, source, ability):
    from .triggered_mana import tap_mana_source

    snapshot = tap_mana_source(host, source, tap_source=ability.tap_source)
    providers = tap_mana_replacement_providers(host, seat, snapshot)
    if not providers:
        return None
    multipliers, providers = _surviving_tap_providers(
        source, ability,
        _current_tap_mana_multipliers(host, seat, snapshot, current_source=False),
        providers,
    )
    if not providers:
        return None
    factors = tuple(factor for _, factor in multipliers)
    if not factors:
        return None
    choices = {}
    for mode in mana_modes_for_ability(host, seat, source, ability):
        outputs = land_mana_outputs(mode.bundle, factors, len(providers))
        if len(outputs) > 1:
            for output in outputs:
                bundle = {color: count for color, count in output.items() if count}
                choices[tuple(bundle.items())] = {
                    "value": bundle,
                    "label": "Add " + "".join(f"{{{color}}}" * count for color, count in bundle.items()),
                }
    return {
        "type": "mana_bundle", "label": "Choose the output after mana replacements",
        "options": list(choices.values()),
    } if choices else None


def typed_mana_modes_for_abilities(
    host: ManaAbilityRuntimeHost,
    seat: str,
    source: Any,
    abilities: tuple[ActivatedAbility, ...] | list[ActivatedAbility],
) -> tuple[ManaMode, ...]:
    """Return deduplicated modes owned by typed mana descriptors."""

    from .semantic_runtime.mana_spending import has_tap_mana_multiplier_program
    from .triggered_mana import tap_mana_source

    result = {}
    source_snapshot = (tap_mana_source(host, source, tap_source=True)
                       if has_tap_mana_multiplier_program(host) else None)
    multipliers = _current_tap_mana_multipliers(host, seat, source_snapshot, current_source=False)
    replacements = tap_mana_replacement_providers(host, seat, source_snapshot)
    from .mana_activation import available_mana_abilities

    for ability in available_mana_abilities(host, source, abilities):
        if not ability.mana_ability:
            continue
        modes = mana_modes_for_ability(host, seat, source, ability)
        if ability.tap_source and (multipliers or replacements):
            surviving, surviving_replacements = _surviving_tap_providers(
                source, ability, multipliers, replacements,
            )
            modes = tuple(replace(mode, tap_mana_multipliers=surviving,
                                  land_mana_replacement_providers=surviving_replacements) for mode in modes)
        if ability.mana_cost_options or has_ordinary_mana_mode_price(ability):
            modes = _priced_mana_modes(host, seat, source, ability, modes)
        for mode in modes:
            result.setdefault(_production_mode_key(mode), replace(mode, activation_ability_id=ability.ability_id))
    return tuple(result.values())


def has_ordinary_mana_mode_price(ability: ActivatedAbility) -> bool:
    from .rules.storage_mana import colors
    if colors(ability):
        return True
    from .fixed_mana_abilities import (
        supports_fixed_mana_price,
        supports_paid_distinct_planeswalker_mana, supports_paid_five_color_combination,
        supports_sacrifice_distinct_color_mana,
    )
    from .rules.exert_mana import is_exert_mana
    from .fixed_mana_results import doubles_unspent_mana
    from .rules.next_cast_library_access import NEXT_CAST_LIBRARY_ACCESS

    if (supports_fixed_mana_price(ability)
            or is_exert_mana(ability)
            or doubles_unspent_mana(ability)
            or supports_paid_five_color_combination(ability)
            or supports_paid_distinct_planeswalker_mana(ability)
            or supports_sacrifice_distinct_color_mana(ability)
            or ability.fixed_mana_result is not None and ability.fixed_mana_result.kind == NEXT_CAST_LIBRARY_ACCESS):
        return True
    spec = ability.color_set_mana_output
    return (chosen_subtype_mana_output(ability) is not None
            or (spec is not None and (spec.commander_entry_counters or spec.commander_spend_scry)))


def _priced_mana_modes(host, seat, source, ability, modes):
    from .activation_mana_cost import ActivationManaCostOption
    from .fixed_mana_abilities import supports_hybrid_filter_price
    from .mana_restrictions import ability_mana_spend_context
    from .rules.activation.pricing import ordinary_activation_prices, targetless_activation_prices
    from .semantic_runtime.mana_spending import current_mana_spending_policy

    if has_ordinary_mana_mode_price(ability):
        prices, _, _ = ordinary_activation_prices(host, seat, source, ability, targets=())
        options = tuple(ActivationManaCostOption(price.order, price.requirements) for price in prices)
    elif supports_hybrid_filter_price(ability, ability.mana_cost_options, ability.fixed_mana_outputs):
        options = targetless_activation_prices(host, seat, source, ability)
    else:
        return ()
    context = ability_mana_spend_context(
        str(host._effective_card_data(source).get("type_line") or ""), source_zone=source.zone,
        activation_id=ability.ability_id, payer=seat,
    )
    policy = current_mana_spending_policy(host, seat, context)
    return tuple(
        replace(mode, price=ManaModePrice(ability.ability_id, option, context, policy))
        if any(option.requirements.values()) else mode
        for mode in modes for option in options
    )


def _production_mode_key(mode: ManaMode) -> tuple:
    """Keep the same production identity through discovery and plan validation."""
    bundle = declared_production(mode.bundle)
    output = tuple((color, bundle[color]) for color in "WUBRGC" if bundle[color])
    return (
        output, mode.tap_source, mode.price.key if mode.price else None,
        mode.tap_mana_multipliers, mode.land_mana_replacement_providers,
        mode.artifact_hand_mana,
        mode.restriction if is_source_bound_cast_mana(mode.restriction) else None,
    )


def payable_mana_modes(
    *groups: tuple[ManaMode, ...] | list[ManaMode],
) -> tuple[ManaMode, ...]:
    """Merge source modes canonically, excluding outputs that cannot pay."""

    result = {}
    for mode in (mode for group in groups for mode in group):
        key = _production_mode_key(mode)
        if key[0] or mode.artifact_hand_mana is not None or mode.double_unspent:
            result.setdefault(key, mode)
    return tuple(result.values())


def declared_production(bundle):
    """Validate before normalization can merge aliases in a submitted mode."""
    from .mana import ProductionChoice

    try:
        return ProductionChoice.normalize(bundle)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def mana_output_for_ability(
    host: ManaAbilityRuntimeHost,
    seat: str,
    source: Any,
    ability: ActivatedAbility,
    response: Mapping[str, Any],
    *,
    source_information=None,
) -> dict[str, int]:
    """Validate the submitted output against the advertised mode set."""
    from .rules import paid_x_combination_mana, storage_mana
    if paid_x_combination_mana.is_ability(ability):
        if "mana_choice" in response:
            raise GameRuleError("Specify a paid-X mana split only once")
        return paid_x_combination_mana.split(response.get("x"), response.get("mana_output", {}))
    if pair := storage_mana.colors(ability):
        if "mana_choice" in response:
            raise GameRuleError("Specify a storage split only once")
        return storage_mana.split(pair, response.get("x"), response.get("mana_output", {}))
    from .fixed_mana_results import doubles_unspent_mana

    require_untargeted_mana(ability)
    if doubles_unspent_mana(ability):
        output = normalize_mana_bundle(host.state.players[seat].mana_pool)
        if ("mana_output" in response and declared_production(response["mana_output"]) != output
                or response.get("mana_choice")):
            raise GameRuleError("Mana doubling output must match the unspent pool after payment")
        return output

    from .rules.token_tap_mana import is_ability as is_token_tap_mana, output as token_tap_mana_output
    if is_token_tap_mana(ability):return token_tap_mana_output(ability,response)
    from .rules.exile_creature_value_mana import is_ability as is_exile_creature_mana, output as exile_creature_output

    if is_exile_creature_mana(ability):
        if not isinstance(source_information, Mapping) or response.get("mana_color") != source_information.get("color"):
            raise GameRuleError("The original creature mana quote changed")
        return exile_creature_output(source_information)
    if public_quantity_output(ability) is not None:
        return select_public_quantity_mana(host, seat, source, ability, response,
            source_information=source_information)
    potential = land_mana_potential_output(ability)
    if potential is not None:
        return _select_land_potential_mana(host, seat, potential, response,
                                           amount=potential.amount(source.counters))
    spec = ability.color_set_mana_output
    if spec is not None and spec.relation is ColorSetRelation.LINKED_GRAVEYARD_EXILE and "mana_choice" in response:
        choice = response["mana_choice"]
        if type(choice) is not str or choice.upper() not in {"W", "U", "B", "R", "G"}:
            raise GameRuleError("Choose a current linked-exile color")
    legal_modes = (chosen_color_mana_modes(source, ability, source_information=source_information)
                   if chosen_color_mana_output(ability) is not None else mana_modes_for_ability(host, seat, source, ability))
    raw_output = response.get("mana_output")
    if raw_output is not None:
        from .fixed_mana_abilities import (
            supports_paid_distinct_planeswalker_mana, supports_paid_five_color_combination,
            supports_tap_only_distinct_color_mana, supports_sacrifice_distinct_color_mana,
        )

        if (supports_paid_distinct_planeswalker_mana(ability) or supports_tap_only_distinct_color_mana(ability)
                or supports_sacrifice_distinct_color_mana(ability)) and (
            not isinstance(raw_output, Mapping)
            or any(type(amount) is not int for amount in raw_output.values())
        ):
            raise GameRuleError("A distinct-color pair requires integer mana quantities")
        if supports_paid_five_color_combination(ability) and (
            not isinstance(raw_output, Mapping)
            or any(type(amount) is not int for amount in raw_output.values())
        ):
            raise GameRuleError("A five-color combination requires integer mana quantities")
    declared = declared_production(raw_output if "mana_output" in response else {})
    choice = response.get("mana_choice")
    if choice is not None and choice != "":
        if type(choice) is not str or choice.upper() not in declared:
            raise GameRuleError("Choose one mana type")
        if "mana_output" in response:
            raise GameRuleError("Choose a mana type or submit a complete output, not both")
        declared[choice.upper()] = 1
    if legal_modes:
        from .mana import ProductionChoice

        if sum(declared.values()) or "mana_output" in response:
            try:
                return ProductionChoice.from_modes(legal_modes).select(declared)
            except ValueError as exc:
                raise GameRuleError(
                    "Declared mana output is not a currently legal mana mode"
                ) from exc
        if len(legal_modes) == 1:
            return declared_production(legal_modes[0].bundle)
        raise GameRuleError("Choose which mana this ability produces")

    raise GameRuleError("Mana ability has no compiler-pinned output descriptor")


__all__ = [
    "ManaAbilityRuntimeHost",
    "has_ordinary_mana_mode_price",
    "mana_modes_for_ability",
    "mana_output_for_ability",
    "payable_mana_modes",
    "typed_mana_modes_for_abilities",
]
