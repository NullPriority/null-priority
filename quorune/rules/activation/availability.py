from __future__ import annotations

from typing import Any, Protocol

from ...abilities import ActivatedAbility
from .query import activation_source_allowed
from ...cast_timing import ActionWindow
from ...life_state import LifeStateError, available_life_for_payment
from .pricing import payable_activation_mana_options
from .x_costs import activation_requirements
from ...crew import CrewAbilityError, activation_power_tap_cost, available_crew_power
from ...haste import summoning_sickness_prohibits_tap_or_untap_cost
from ...mana_restrictions import (
    ability_has_c_if_relevant, ability_has_x_if_relevant, ability_mana_spend_context,
    ability_source_colors_if_relevant,
)
from ...paid_activation_card_types import has_bounded_sacrifice
from ..chosen_color_draw_price import draw_spend_context
from ...station import (
    StationAbilityError,
    station_candidates,
    station_cost_choice,
)
from ...semantic_runtime.activation_restrictions import (
    current_activation_prohibitions,
)
from .conditions import activation_condition_status
from .equip_permissions import equip_instant_timing
from .commander_identity_life import current_commander_identity_life
from .fractional_life_cost import fractional_life_amount


class ActivationAvailabilityHost(Protocol):
    state: Any

    def _loyalty_cost_modifier_present(self) -> bool: ...

    def _effective_card_data(self, card: Any) -> dict[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _may_activate_creature_as_haste(self, seat: str, card: Any) -> bool: ...

    def _ability_choice_payable(
        self, seat: str, source: Any, ability: ActivatedAbility
    ) -> bool: ...

    def _crew_threshold(self, ability: ActivatedAbility) -> int | None: ...

    def _crew_candidates(self, seat: str, source: Any) -> list[Any]: ...

    def _legendary_creatures_controlled(self, seat: str) -> int: ...

    def _cost_is_affordable(
        self,
        seat: str,
        requirements: dict[str, int],
        *,
        exclude_sources: set[str] | None = None,
        spend_context: str | None = None,
        snow_required: int = 0,
    ) -> bool: ...


def activation_availability(
    host: ActivationAvailabilityHost,
    seat: str,
    card: Any,
    ability: ActivatedAbility,
    *,
    priced_ability: ActivatedAbility | None = None,
) -> tuple[str, str | None]:
    """Return the read-only payable status for one typed ability."""

    player = host.state.players[seat]
    zone = card.zone
    if not activation_source_allowed(host, card, ability):
        return "unavailable", "wrong_zone"
    from ...activation_usage import ActivationLimit, ActivationUsageError, exhaust_begun_this_turn
    if ability.activation_limit is ActivationLimit.EXHAUST_ONCE:
        try:
            # A previous start affects conditional permissions, not other exhaust abilities.
            exhaust_begun_this_turn(player, host.state.turn_sequence)
        except ActivationUsageError:
            return "unresolved", "malformed_exhaust_history"
    from ..activation_costs import valid_craft_route
    if not valid_craft_route(ability, card):
        return "unresolved", "invalid_craft_route"
    if not ability.compiled_cost:
        return "unresolved", "unresolved_cost_semantics"
    from ...semantic_runtime.static_cast_rules import split_second_is_active
    if not ability.mana_ability and split_second_is_active(host):
        return 'unavailable','split_second'
    activation_prohibitions = current_activation_prohibitions(
        host,
        card,
        ability,
        actor=seat,
    )
    if activation_prohibitions:
        return "unavailable", activation_prohibitions[0].reason
    condition_status, condition_reason = activation_condition_status(
        host,
        seat, ability, card
    )
    if condition_status != "payable":
        return condition_status, condition_reason
    from ...land_play_mana_model import land_play_mana_output
    from ...turn_history import land_played_this_turn

    if land_play_mana_output(ability) is not None and land_played_this_turn(host.state, seat) is None:
        return "unavailable", "complete_land_play_history_required"
    if (ability.sorcery_speed and not _activation_main_phase_timing(host, seat, ability)
            and not equip_instant_timing(host, seat, card, ability)):
        return "unavailable", "sorcery_timing"
    ability = priced_ability or ability
    loyalty_status = _loyalty_availability(host, seat, card, ability)
    if loyalty_status is not None:
        return loyalty_status
    source_status = _source_cost_availability(host, seat, card, ability)
    if source_status is not None:
        return source_status
    if ability.fractional_life_payment is not None:
        try:
            life_payment = fractional_life_amount(host, seat, ability)
        except LifeStateError:
            return "unavailable", "fractional_life_unavailable"
    else:
        life_payment = current_commander_identity_life(host, seat, ability)
        if life_payment is None:
            return "unavailable", "commander_identity_life_unavailable"
    if life_payment and not ability.mana_ability:
        from ..cast_activation_life_prohibition import cast_activate_life_payment_prohibited

        if cast_activate_life_payment_prohibited(host, seat):
            return "unpayable", "life_payment_prohibited"
    if life_payment and available_life_for_payment(host, seat) < life_payment:
        return "unpayable", "insufficient_life"
    if ability.ticket_payment:
        from ...counter_state import CounterStateError, player_counter_snapshot

        try:
            tickets = player_counter_snapshot(player).get("ticket", 0)
        except CounterStateError:
            return "unresolved", "invalid_player_counters"
        if tickets < ability.ticket_payment:
            return "unpayable", "insufficient_tickets"
    if ability.energy_payment and player.energy < ability.energy_payment:
        return "unpayable", "insufficient_energy"
    if ability.exile_library_top:
        from ..controller_top_exile_activation import current_library_top_exile_cost_object

        if current_library_top_exile_cost_object(host, seat) is None:
            return "unpayable", "insufficient_library_cards_for_exile"
    if ability.mill_library_cost and len(player.zones['library']) < ability.mill_library_cost:
        return 'unpayable', 'insufficient_library_cards_for_mill'
    if ability.random_discard_payment and len(player.zones['hand'])<ability.random_discard_payment:
        return 'unpayable','insufficient_random_discard_cards'
    if ability.source_counter_placement_cost is not None:
        from .counter_costs import source_counter_placement_is_payable

        if not source_counter_placement_is_payable(host, seat, card, cost=ability.source_counter_placement_cost):
            return "unpayable", "source_counter_placement_prohibited"
    if ability.source_counter_removal_cost is not None:
        cost = ability.source_counter_removal_cost
        if zone != "battlefield":
            return "unavailable", "source_counter_cost_wrong_zone"
        if cost.schema_version == 2:
            from .source_counter_choices import source_counter_payment_choices
            if not source_counter_payment_choices(card, cost):
                return 'unpayable', 'insufficient_source_counters'
        elif int(card.counters.get(cost.counter_name, 0)) < cost.amount:
            return "unpayable", "insufficient_source_counters"
    from ..selected_untap_price import selected_untap_choice
    from .selected_untap_payment import selected_untap_candidates

    station_choice = station_cost_choice(ability)
    if untap := selected_untap_choice(ability):
        if len(selected_untap_candidates(host, seat, card)) < untap.count:
            return "unpayable", "mandatory_untap_objects_unavailable"
    elif station_choice is not None:
        try:
            candidates = station_candidates(host, seat, card)
        except StationAbilityError:
            return "unresolved", "unresolved_station_power"
        if not candidates:
            return "unpayable", "station_cost_object_unavailable"
    elif ability.choices and not has_bounded_sacrifice(ability) and not host._ability_choice_payable(
        seat, card, ability
    ):
        return "unpayable", "mandatory_cost_object_unavailable"
    try:
        power_cost = activation_power_tap_cost(host, seat, card, ability)
    except CrewAbilityError:
        return "unresolved", "unresolved_saddle_power"
    if power_cost is not None:
        kind, threshold, candidates = power_cost
        if available_crew_power(candidates) < threshold:
            return "unpayable", f"insufficient_{kind}_power"
    return _activation_mana_availability(host, seat, card, ability)


def _activation_mana_availability(host, seat, card, ability):
    if ability.waterbend is not None:
        from ..waterbend_payments import activation_waterbend_plan
        try:
            requirements,_=activation_requirements(host,seat,card,ability)
        except ValueError:
            return 'unavailable', 'mandatory_target_unavailable'
        if activation_waterbend_plan(host,seat,card,ability,requirements,{},hint=True) is None:return 'unpayable','waterbend_unpayable'
        return 'payable',None
    if ability.mana_cost_options:
        try:payable=payable_activation_mana_options(host, seat, card, ability)
        except ValueError:return 'unresolved','unresolved_activation_price'
        if not payable:
            return "unpayable", "complex_mana_cost_unpayable"
    else:
        try:
            requirements,_ = activation_requirements(host,seat,card,ability)
        except ValueError:
            return 'unavailable', 'mandatory_target_unavailable'
        excluded = {card.object_id} if ability.tap_source else set()
        spend_context = draw_spend_context(host, card, ability, ability_mana_spend_context(
            str(host._effective_card_data(card).get("type_line") or ""), source_zone=card.zone,
            activation_id=ability.ability_id, payer=seat,
            source_colors=ability_source_colors_if_relevant(host, seat, card),
            has_x=ability_has_x_if_relevant(host, seat, ability),
            has_c=ability_has_c_if_relevant(host, seat, ability),
        ))
        from ..class_level_restricted_mana import class_level_context
        spend_context=class_level_context(host,card,ability,spend_context)
        from ..casting.optional_life_costs import black_life_activation_options, payable_black_life_activation_options
        if black_life_activation_options(host, seat, requirements):
            if not payable_black_life_activation_options(
                host, seat, card, ability, requirements,
                exclude_sources=excluded, spend_context=spend_context,
            ):
                return "unpayable", "insufficient_mana"
        elif sum(requirements.values()) and not host._cost_is_affordable(
            seat,
            requirements,
            exclude_sources=excluded,
            spend_context=spend_context,
        ):
            return "unpayable", "insufficient_mana"
    return "payable", None


def _activation_main_phase_timing(host: ActivationAvailabilityHost, seat: str, ability: ActivatedAbility) -> bool:
    if getattr(ability, "saddle_threshold", None) is None:
        return _main_phase_timing(host, seat)
    # Match the Saddle proposal and commit guard. Shared priority alone is
    # insufficient on the other team's turn or while the stack is occupied.
    from ...turn_priority_model import priority_members

    anchor = host.state.active_player
    return seat in priority_members(host.state, anchor) and _main_phase_timing(host, anchor)


def _main_phase_timing(host: ActivationAvailabilityHost, seat: str) -> bool:
    # Availability is also used for prospective costs. The activation proposal
    # checks priority separately. Preserve the scheduler's main-step guard.
    return ActionWindow.capture(host.state, seat).empty_own_main and host.state.step == "main"


def loyalty_usage_block(host: ActivationAvailabilityHost, seat: str, card: Any) -> tuple[str, str] | None:
    """The shared per-permanent allowance, including additional-use permissions."""
    from ...loyalty_permission_history import may_use_additional_loyalty
    from ...loyalty_usage import committed_loyalty_uses
    from ...semantic_runtime.action_permissions import controlled_planeswalker_loyalty_use_limit

    try:
        uses = committed_loyalty_uses(card.annotations, logical_object_id=card.logical_object_id,
                                      turn_sequence=host.state.turn_sequence)
    except ValueError:
        return "unresolved", "invalid_loyalty_usage"
    if (uses and uses >= controlled_planeswalker_loyalty_use_limit(host, seat, card)
            and not may_use_additional_loyalty(host, seat, card)):
        return "unavailable", "loyalty_already_activated"
    return None


def _loyalty_availability(
    host: ActivationAvailabilityHost,
    seat: str,
    card: Any,
    ability: ActivatedAbility,
) -> tuple[str, str] | None:
    if ability.loyalty_delta is None:
        return None
    from .cost_modifiers import loyalty_quote
    try:
        delta = loyalty_quote(host, seat, card, ability).delta
    except ValueError:
        return "unresolved", "unresolved_loyalty_cost_modification"
    if not _main_phase_timing(host, seat):
        from ...semantic_runtime.action_permissions import source_has_instant_loyalty_permission

        if not source_has_instant_loyalty_permission(host, seat, card):
            return "unavailable", "loyalty_timing"
    if usage := loyalty_usage_block(host, seat, card):
        return usage
    # X may cancel a positive modifier. Check placement for the
    # actual announcement in pricing, not just for X=0 in an offer.
    if delta > 0 and not getattr(ability, "loyalty_x", False):
        from ...semantic_runtime.counter_permissions import allows_counter_placement_on_card
        if not allows_counter_placement_on_card(host, card, 'loyalty', delta):
            return "unpayable", "counter_placement_prohibited"
    if delta < 0:
        available = card.counters.get("loyalty", 0)
        if type(available) is not int or available < 0:
            return "unresolved", "invalid_loyalty_counters"
        remaining = available + delta
        if remaining < 0:
            return "unpayable", "insufficient_loyalty"
        # CR 606.6. A counter spent on the loyalty symbol cannot also
        # pay another component of the same activation.
        cost = ability.source_counter_removal_cost
        if cost is not None:
            if cost.schema_version == 2:
                from .source_counter_choices import source_counter_payment_choices
                choices = source_counter_payment_choices(card, cost)
                if not any(dict(choice.removals).get("loyalty", 0) <= remaining
                           for choice in choices):
                    return "unpayable", "insufficient_source_counters"
            elif cost.counter_name == "loyalty" and remaining < cost.amount:
                return "unpayable", "insufficient_loyalty"
    return None


def source_symbol_availability(
    host: ActivationAvailabilityHost,
    seat: str,
    card: Any,
    ability: ActivatedAbility,
) -> tuple[str, str] | None:
    zone = card.zone
    if ability.tap_source:
        if zone != "battlefield":
            return "unavailable", "tap_cost_wrong_zone"
        from .selected_untap_payment import source_tap_can_follow_untap
        if card.tapped and not source_tap_can_follow_untap(host, seat, card, ability):
            return "unavailable", "source_tapped"
    if ability.untap_source:
        from ...tap_state import STUN_COUNTER_NAME
        from ..untap_permissions import untap_is_permitted

        if zone != "battlefield" or not card.tapped:
            return "unavailable", "untap_cost_unavailable"
        if not untap_is_permitted(host, card):
            return "unavailable", "untap_cost_prohibited"
        stun = card.counters.get(STUN_COUNTER_NAME, 0)
        if type(stun) is not int or stun < 0:
            return "unavailable", "untap_cost_unavailable"
    if (
        (ability.tap_source or ability.untap_source)
        and zone == "battlefield"
        and summoning_sickness_prohibits_tap_or_untap_cost(
            host,
            card,
            as_though_haste=host._may_activate_creature_as_haste(seat, card),
        )
    ):
        return "unavailable", "summoning_sickness"
    return None


def _source_cost_availability(
    host: ActivationAvailabilityHost,
    seat: str,
    card: Any,
    ability: ActivatedAbility,
) -> tuple[str, str] | None:
    blocked = source_symbol_availability(host, seat, card, ability)
    if blocked:
        return blocked
    zone = card.zone
    if ability.discard_source and zone != "hand":
        return "unavailable", "discard_source_wrong_zone"
    if ability.sacrifice_source:
        if zone != "battlefield":
            return "unavailable", "sacrifice_source_wrong_zone"
        if card.controller != seat:
            return "unavailable", "sacrifice_source_not_controlled"
        from ...sacrifice_prohibition_model import sacrifice_is_prohibited

        if sacrifice_is_prohibited(host.state, card):
            return "unavailable", "sacrifice_source_prohibited"
    if ability.granting_attachment_payment is not None:
        from .granting_attachment import payable_granting_attachment
        if payable_granting_attachment(host, seat, card, ability.granting_attachment_payment) is None:
            return 'unpayable', 'granting_equipment_payment_unpayable'
    return None


__all__ = ["ActivationAvailabilityHost", "activation_availability"]
