from __future__ import annotations

from .characteristic_read_frames import read_characteristic_field

"""Read-only typed mana-source discovery for authoritative auto-payment."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from typing import Any, Mapping, Protocol, Sequence

from .abilities import ActivatedAbility
from .fixed_mana_abilities import supports_hybrid_filter_price
from .characteristic_read_frames import characteristic_read_method, memoized_characteristic_read
from .haste import summoning_sickness_prohibits_tap_or_untap_cost
from .mana import ManaMode, ManaSource
from .mana_ability_runtime import (
    has_ordinary_mana_mode_price,
    payable_mana_modes,
    typed_mana_modes_for_abilities,
)
from .rules.activation.conditions import activation_condition_status
from .mana_restriction_model import valid_produced_mana_spend_restriction
from .triggered_mana import fixed_mana_providers, modes_with_triggered_mana


class ManaSourceDiscoveryHost(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _may_activate_creature_as_haste(
        self, seat: str, card: Any
    ) -> bool: ...

    def display_name(self, object_id: str) -> str: ...

    def card_record(self, card: Any) -> Any: ...

    def _recordless_mana_modes(
        self, seat: str, card: Any
    ) -> Sequence[ManaMode]: ...

    def _activated_abilities(
        self, card: Any
    ) -> tuple[ActivatedAbility, ...]: ...

    def _mana_restriction_allows(
        self, restriction: str, spend_context: str | None
    ) -> bool: ...


def _unrestricted_when_payable(
    host: ManaSourceDiscoveryHost,
    modes: tuple[ManaMode, ...],
    *,
    spend_context: str | None,
    intermediate_contexts: frozenset[str] = frozenset(),
    include_unspendable: bool = False,
) -> tuple[ManaMode, ...]:
    result: list[ManaMode] = []
    for mode in modes:
        restriction = mode.restriction or None
        if restriction is None:
            result.append(mode)
            continue
        if host._mana_restriction_allows(restriction, spend_context):
            result.append(replace(mode, conditional=False))
        elif (include_unspendable or mode.triggered_mana) and valid_produced_mana_spend_restriction(restriction):
            result.append(replace(mode, conditional=False, base_fundable=False))
        elif any(host._mana_restriction_allows(restriction, context) for context in intermediate_contexts):
            result.append(replace(mode, conditional=True, intermediate_only=True))
    return tuple(result)


def _mana_plan_cost_is_supported(host, seat, card, ability: ActivatedAbility) -> bool:
    """Admit an existing closed priced mode or a currently free source."""
    from .rules.forage import has_forage_cost

    # Automatic payment cannot reserve energy or choose a card to discard.
    if ability.energy_payment or has_forage_cost(ability) or any(c.kind == "discard_one" for c in ability.choices):
        return False
    if has_ordinary_mana_mode_price(ability):
        return True
    from .rules.whole_hand_mana import is_whole_hand_mana_ability

    if is_whole_hand_mana_ability(ability):
        return False
    if ability.mana_cost_options:
        return supports_hybrid_filter_price(ability, ability.mana_cost_options, ability.fixed_mana_outputs)
    from .rules.activation.x_costs import activation_requirements
    requirements, _value = activation_requirements(host, seat, card, ability)
    return not any(requirements.values())


_hand_mana_window: ContextVar[tuple[str, Mapping[str, str]] | None] = ContextVar(
    "hand_mana_window", default=None,
)


@contextmanager
def capture_hand_mana_window(host, seat, *, reserved_source=None):
    """Mana activation precedes the selected object costs of the announcement."""
    eligible = {
        oid: host.state.cards[oid].logical_object_id
        for oid in host.state.players[seat].zones["hand"]
        if reserved_source is None or oid != reserved_source.object_id
    }
    token = _hand_mana_window.set((seat, eligible))
    try:
        yield
    finally:
        _hand_mana_window.reset(token)


def _hand_mana_plan_abilities(host, seat, card):
    if card.owner != seat or card.object_id not in host.state.players[seat].zones["hand"]:
        return ()
    window = _hand_mana_window.get()
    if window is not None and window[0] == seat and window[1].get(card.object_id) != card.logical_object_id:
        return ()
    from .semantic_runtime.activation_restrictions import current_activation_prohibitions

    return tuple(
        ability for ability in host._activated_abilities(card)
        if ability.mana_ability and ability.exile_source and ability.zones == ("hand",)
        and ability.fixed_mana_outputs and not current_activation_prohibitions(host, card, ability, actor=seat)
    )


def mana_plan_abilities(host: Any, seat: str, card: Any, *, card_types=None) -> tuple[ActivatedAbility, ...]:
    """Discover typed mana modes from the current authorized source zone."""
    if card.zone == "hand":
        return _hand_mana_plan_abilities(host, seat, card)
    if card.zone!='battlefield' or card.controller!=seat or card.phased_out:
        return ()
    from .sacrifice_prohibition_model import sacrifice_is_prohibited

    sacrifice_prohibited = sacrifice_is_prohibited(host.state, card)
    abilities=tuple(ability for ability in host._activated_abilities(card)
        if ability.mana_ability and card.zone in ability.zones
        and (not ability.sacrifice_source or not sacrifice_prohibited))
    blocked_tap=card.tapped
    if not blocked_tap and any(ability.tap_source for ability in abilities):
        if card_types is None:
            card_types=host._type_parts(str(read_characteristic_field(host, card, 'type_line') or ''))[0]
        if 'creature' in card_types:
            blocked_tap=summoning_sickness_prohibits_tap_or_untap_cost(host,card,
                as_though_haste=host._may_activate_creature_as_haste(seat,card))
    from .rules.storage_mana import charge_output_admitted

    result=[]
    for ability in abilities:
        from .semantic_runtime.activation_restrictions import current_activation_prohibitions
        if not charge_output_admitted(host, card, ability):
            continue
        # An unpayable tap cost rules out this mode, not the entire permanent.
        # A tapped source can still have a separate sacrifice ability.
        if blocked_tap and ability.tap_source:
            continue
        if current_activation_prohibitions(host, card, ability, actor=seat):
            continue
        from .mana_source_counter_payment_model import exact_mana_source_counter_payment
        if exact_mana_source_counter_payment(host.state) and ability.source_counter_removal_cost is not None:
            from .rules.activation.counter_costs import plan_source_counter_removal_payment,SourceCounterActivationCostError
            if ability.source_counter_removal_cost.schema_version == 1:
                try:
                    plan_source_counter_removal_payment(host, card, ability.source_counter_removal_cost)
                except SourceCounterActivationCostError:
                    continue
            else:
                from .rules.storage_mana import colors

                # Only the fixed-color tap has a zero-removal base mode.
                # Each larger mode carries its own exact counter payment.
                if len(colors(ability) or "") != 1:
                    continue
        if not _mana_plan_cost_is_supported(host,seat,card,ability):
            continue
        if not ability.tap_source and not (ability.sacrifice_source and not any((sum(ability.mana.values()),ability.choices,
                ability.untap_source,ability.discard_source,ability.exile_source,ability.life_payment,
                ability.energy_payment,ability.random_discard_payment,ability.loyalty_delta is not None,
                ability.source_counter_removal_cost is not None,ability.fixed_mana_result is not None))):
            continue
        result.append(ability)
    return tuple(result)


def _discover_battlefield_mana_sources(
    host: ManaSourceDiscoveryHost, seat: str,
) -> tuple[list[ManaSource], set[str]]:
    from .spell_mana_counts import is_treasure_mana_source

    sources: list[ManaSource] = []
    recordless_sources: set[str] = set()
    for object_id in host.state.players[seat].zones["battlefield"]:
        card = host.state.cards[object_id]
        if card.controller != seat or card.phased_out:
            continue
        data = host._effective_card_data(card)
        card_types, subtypes, supertypes = host._type_parts(
            str(data.get("type_line") or "")
        )
        treasure = is_treasure_mana_source(host.state, card_types, subtypes)
        record = host.card_record(card)
        if not record:
            # mana_plan_abilities checks tap costs per ability. Sacrificing
            # a tapped or newly created token can still produce mana.
            compiled_modes = typed_mana_modes_for_abilities(host, seat, card,
                tuple(ability for ability in mana_plan_abilities(host, seat, card, card_types=card_types)
                    if activation_condition_status(host, seat, ability, card)[0] == 'payable'))
            if compiled_modes:
                recordless_sources.add(object_id)
                sources.append(
                    ManaSource(
                        object_id,
                        card.ref,
                        host.display_name(object_id),
                        compiled_modes,
                        snow="snow" in supertypes,
                        treasure=treasure,
                    )
                )
            continue
        mana_abilities = mana_plan_abilities(host,seat,card,card_types=card_types)
        if any(
            ability.activation_limit is not None
            for ability in mana_abilities
        ):
            # Auto-payment plans currently identify a source and output, not
            # a specific ability. Usage-limited mana therefore remains an
            # explicit activation so the authoritative usage owner commits it.
            continue
        mana_abilities=tuple(ability for ability in mana_abilities
            if activation_condition_status(host,seat,ability,card)[0]=='payable')
        modes = payable_mana_modes(
            typed_mana_modes_for_abilities(host, seat, card, mana_abilities)
        )
        if modes:
            sources.append(
                ManaSource(
                    object_id,
                    card.ref,
                    host.display_name(object_id),
                    modes,
                    snow="snow" in supertypes,
                    treasure=treasure,
                )
            )
    return sources, recordless_sources


def _discover_hand_mana_sources(host: ManaSourceDiscoveryHost, seat: str) -> list[ManaSource]:
    sources = []
    for object_id in host.state.players[seat].zones["hand"]:
        card = host.state.cards[object_id]
        abilities = _hand_mana_plan_abilities(host, seat, card)
        if abilities:
            modes = payable_mana_modes(typed_mana_modes_for_abilities(host, seat, card, abilities))
            _, _, supertypes = host._type_parts(str(read_characteristic_field(host, card, "type_line") or ""))
            sources.append(ManaSource(object_id, card.ref, host.display_name(object_id), modes, snow="snow" in supertypes))
    return sources


@characteristic_read_method
def available_mana_sources(
    host: ManaSourceDiscoveryHost,
    seat: str,
    *,
    spend_context: str | None = None,
    include_unspendable: bool = False,
) -> list[ManaSource]:
    """Discover legal mana modes, optionally including typed outputs that cannot fund this payment."""
    state = host.state
    boundary = (id(state), getattr(state, "revision", None))
    hand_window = _hand_mana_window.get()
    hand_scope = None if hand_window is None else (hand_window[0], tuple(hand_window[1].items()))
    sources, intermediate = memoized_characteristic_read(
        host, ("funding-mana-sources", boundary, seat, hand_scope), lambda: _funding_sources(host, seat, boundary),
    )
    result = []
    for source, legacy_recordless in sources:
        modes = source.modes if legacy_recordless else _unrestricted_when_payable(
            host, source.modes, spend_context=spend_context, intermediate_contexts=intermediate,
            include_unspendable=include_unspendable,
        )
        if modes:
            result.append(replace(source, modes=modes))
    return result


def _funding_sources(host, seat, boundary):
    state = host.state
    providers = memoized_characteristic_read(
        host, ("fixed-mana-providers", boundary), lambda: fixed_mana_providers(host),
    )
    sources, recordless_sources = memoized_characteristic_read(
        host, ("battlefield-mana-sources", boundary, seat), lambda: _discover_battlefield_mana_sources(host, seat),
    )
    # Only hand candidates depend on the current announcement's reserved card.
    # Apply triggered departures and restrictions to the combined current set.
    sources.extend(_discover_hand_mana_sources(host, seat))
    intermediate = frozenset(mode.price.spend_context for source in sources for mode in source.modes if mode.price)
    departures = frozenset(source.object_id for source in sources if any(mode.consumes_source for mode in source.modes))
    result = []
    for source in sources:
        with_triggers = modes_with_triggered_mana(
            host, seat, state.cards[source.object_id], source.modes, providers, departures=departures,
        )
        legacy_recordless = source.object_id in recordless_sources and not any(mode.triggered_mana for mode in with_triggers)
        result.append((replace(source, modes=with_triggers), legacy_recordless))
    return tuple(result), intermediate


__all__ = ["ManaSourceDiscoveryHost", "available_mana_sources"]
