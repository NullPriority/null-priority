from __future__ import annotations

"""Commit the existing activation payment and usage transaction together."""

from ...activation_usage import ActivationLimit, ActivationUsageError, activation_usage_verdict, commit_activation_usage
from ...errors import GameRuleError
from ...life_state import LifeStateError, pay_life_cost
from ...paid_activation_card_types import has_bounded_sacrifice
from ..action_proposals import thaw_json


def _record_usage(host, source, ability, maximum, incarnation):
    # A source moved by its own cost is now a different object.
    if source.logical_object_id != incarnation:
        return
    try:
        commit_activation_usage(
            source,
            ability_id=ability.ability_id,
            limit=ability.activation_limit,
            turn_sequence=host.state.turn_sequence,
            maximum=maximum,
        )
        if maximum == 1 and ability.activation_limit not in {None, ActivationLimit.TWICE_PER_TURN} and activation_usage_verdict(
            source,
            ability_id=ability.ability_id,
            limit=ability.activation_limit,
            turn_sequence=host.state.turn_sequence,
        ).available:
            raise ActivationUsageError(
                "Activation usage commit did not consume the typed limit"
            )
    except ActivationUsageError as exc:
        raise GameRuleError(str(exc)) from exc


def capture_activation_mana_lots(host, proposal, ability, capture_treasure: bool):
    """Snapshot mana origins before payment for undo and Treasure spending."""

    capture_lots = (
        (
            ability.mana_ability
            and getattr(host.state, "mana_undo_version", None) == 2
            and (sum(ability.mana.values()) or ability.mana_cost_options)
        )
        or capture_treasure
    )
    lots_before = ()
    if capture_lots:
        from ...mana_provenance import mana_origin_lots
        from ...printed_mana_cost_model import records_mana_origins

        if records_mana_origins(host.state):
            lots_before = mana_origin_lots(host.state.players[proposal.seat])
    return capture_lots, lots_before


def activation_life_payment_amount(ability, details, mana_option) -> int:
    """Use the same locked cost for payment and the activation journal."""
    from .fractional_life_cost import activation_life_payment_from_proposal

    quoted = activation_life_payment_from_proposal(ability, details)
    return quoted + (mana_option.life_payment if mana_option is not None else 0)


def commit_activation_life_payment(host, proposal, source, ability, mana_option) -> None:
    """Pay the quoted life cost at the resource step of the activation transaction."""
    from .model import ActivationProposalError

    amount = activation_life_payment_amount(ability, proposal.details, mana_option)
    if not amount:
        return
    if not ability.mana_ability:
        from ..cast_activation_life_prohibition import cast_activate_life_payment_prohibited

        if cast_activate_life_payment_prohibited(host, proposal.seat):
            raise ActivationProposalError(
                "Players can't pay life to activate abilities that aren't mana abilities",
                status="unpayable",
                reason="life_payment_prohibited",
            )
    try:
        pay_life_cost(host, proposal.seat, amount, source_ref=source.ref)
    except LifeStateError as exc:
        raise ActivationProposalError(
            "Cannot pay more life than the player has",
            status="unpayable",
            reason="life_cost_unpayable",
        ) from exc


def commit_activation_payments(host, proposal, source, ability, response, mana_option):
    from .commit import _commit_symbol_costs, _pay_object_and_mana_costs, _commit_activation_resource_costs

    from ..boast_allowance import maximum_boast_activations
    from ..whole_hand_mana import is_whole_hand_mana_ability
    from ..selected_untap_price import selected_untap_choice

    maximum = maximum_boast_activations(host, proposal.seat, ability, source)
    incarnation = source.logical_object_id
    try:
        verdict = activation_usage_verdict(
            source, ability_id=ability.ability_id, limit=ability.activation_limit,
            turn_sequence=host.state.turn_sequence, maximum=maximum,
        )
    except ActivationUsageError as exc:
        raise GameRuleError(str(exc)) from exc
    if not verdict.available:
        raise GameRuleError(verdict.reason or "Activation limit already consumed")
    if selected_untap_choice(ability) is None:
        _commit_symbol_costs(host, proposal, source, ability)
    if is_whole_hand_mana_ability(ability):
        from .whole_hand_mana_costs import commit_whole_hand_mana_cost

        commit_whole_hand_mana_cost(host, proposal.seat, source, ability, response)
        _record_usage(host, source, ability, maximum, incarnation)
        return [], [], {}, None
    if ability.mill_library_cost:
        from .mill_library_cost import pay_mill_library_activation_cost

        pay_mill_library_activation_cost(host, proposal.seat, ability, response)
    from ...mana_source_discovery import capture_hand_mana_window

    reserves_source = (ability.discard_source or ability.exile_source
                       or ability.source_library_bottom or ability.source_hand_return)
    reserved = source if reserves_source else None
    with capture_hand_mana_window(host, proposal.seat, reserved_source=reserved):
        if has_bounded_sacrifice(ability):
            from .bounded_type_sacrifice import pay_bounded_type_sacrifice
            paid_objects, activations, spent, special_cost_context = pay_bounded_type_sacrifice(
                host, proposal, source, ability, response,
            )
        else:
            paid_objects, activations, spent, special_cost_context = _pay_object_and_mana_costs(
                host, proposal, source, ability, response,
            )
    from ..token_tap_mana import is_ability as is_token_tap_mana, pay as pay_token_tap_mana
    if ability.discard_hand:
        from .whole_hand_mana_costs import commit_whole_hand_mana_cost
        commit_whole_hand_mana_cost(host, proposal.seat, source, ability, response)
    if is_token_tap_mana(ability):
        paid_objects = [*paid_objects, *pay_token_tap_mana(host, proposal.seat, source,
            thaw_json(proposal.details).get('token_tap_mana_payment'), response)]
    _commit_activation_resource_costs(
        host,
        proposal,
        source,
        ability,
        response,
        mana_option,
    )
    if ability.exile_library_top:
        from ..controller_top_exile_activation import pay_library_top_exile_activation_cost

        if special_cost_context is not None:
            raise GameRuleError("Library-top exile requires the sole captured activation payment")
        special_cost_context = pay_library_top_exile_activation_cost(host, proposal.seat, response)
    if ability.source_counter_placement_cost is not None:
        from .counter_costs import pay_source_counter_placement

        pay_source_counter_placement(host, proposal, source, response, cost=ability.source_counter_placement_cost)
    if ability.granting_attachment_payment is not None:
        from .granting_attachment import pay_granting_attachment
        equipment_id = pay_granting_attachment(host, actor=proposal.seat, source=source,
                                                payment=ability.granting_attachment_payment, response=response)
        paid_objects = [*paid_objects, equipment_id]
    _record_usage(host, source, ability, maximum, incarnation)
    from ..noted_mana import capture_noted_mana_payment

    special_cost_context = capture_noted_mana_payment(host.semantics.get(proposal.semantic_key), spent, special_cost_context)
    return paid_objects, activations, spent, special_cost_context


def announce_targeted_activation(host,proposal,source,ability,response,attachment_snapshot,source_context):
    """CR 602.2a: establish the ability before paying its source away.

    The ordinary command transaction rolls this frame back with any failed or
    suspended payment. Canonical departure capture can then refresh its source
    LKI during selected-object costs and mana abilities alike. Current games
    capture every nonmana ability; absent-version records keep targeted frames.
    """
    program=host.semantics.get(proposal.semantic_key)
    from ...ability_source_information import complete_ability_source_information
    from ...combat_entry_activations import (
        FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND, announce_ninjutsu_reveal,
    )
    combat_return = any(choice.kind == FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND
                        for choice in getattr(ability, "choices", ()))
    if ability.mana_ability or not (combat_return or ability.target_schema or getattr(program,'target_schema',None)
            or complete_ability_source_information(host.state)):return None
    from .commit import _activation_stack_item
    from ...target_source import capture_targeting_source, TARGETING_SOURCE_CONTEXT
    prepared_source = thaw_json(proposal.details).get("builtin_context", {}).get(TARGETING_SOURCE_CONTEXT)
    targeting_source = prepared_source if prepared_source is not None else capture_targeting_source(host, source).to_dict()
    frame=_activation_stack_item(host,proposal,source,source.logical_object_id,ability,response,(),attachment_snapshot,None,
        {**dict(source_context or {}),TARGETING_SOURCE_CONTEXT:targeting_source})
    continuous = combat_return and announce_ninjutsu_reveal(host, source, frame, ability)
    if source.zone == "hand" and not continuous:
        from ..revealed_hand_zone_move import CAPABILITY
        from .revealed_hand_land_entry import reveal_activated_hand_land_entry_source

        if CAPABILITY in getattr(program, "capability_dependencies", ()):
            reveal_activated_hand_land_entry_source(host, proposal, source, frame)
        elif not ability.forecast and complete_ability_source_information(host.state):
            # A one-time announcement confers knowledge. Continuous reveals
            # (including ninjutsu) retain their own expiry and prior audience.
            from ...effect_runtime.hand_inspection import commit_selected_hand_reveal

            commit_selected_hand_reveal(host, {
                "object_id": source.object_id, "logical_object_id": source.logical_object_id,
                "player": proposal.seat, "ref": source.ref, "oracle_id": source.oracle_id,
                "name": host.display_name(source.object_id),
            }, source_ref=source.ref, summary="The activating card was revealed from hand.")
    host.state.stack.append(frame)
    return frame


def activation_payment_context(host, paid_objects, special_cost_context):
    """Finalize paid-object facts without replacing announced source information."""
    from ...replacement.immutable import thaw_value
    from .model import ActivationProposalError

    if special_cost_context is not None:
        from ..paid_artifact_library_search import validate_paid_artifact_search_payment
        from .paid_mana_value_damage import validate_paid_damage_mana_value_payment

        validate_paid_artifact_search_payment(paid_objects, special_cost_context)
        from .paid_characteristic_price import PAID_ENCHANTMENT_MANA_VALUE_CONTEXT

        if (special_cost_context[0] == PAID_ENCHANTMENT_MANA_VALUE_CONTEXT
                and list(paid_objects) != [special_cost_context[1]["paid_object_id"]]):
            raise ActivationProposalError("The paid enchantment did not match the captured mana value")
        validate_paid_damage_mana_value_payment(paid_objects, special_cost_context)
    from copy import deepcopy

    snapshots = [deepcopy(host._target_snapshot(host.state.cards[object_id].ref)) for object_id in paid_objects]
    return {
        "cost_objects": [
            host.state.cards[object_id].ref for object_id in paid_objects
        ],
        "cost_object_snapshots": snapshots,
        **(
            {
                special_cost_context[0]: deepcopy(thaw_value(special_cost_context[1]))
            }
            if special_cost_context is not None
            else {}
        ),
        "cost_mana_value_plus_one": (
            float(snapshots[0].get("mana_value", 0)) + 1
            if len(snapshots) == 1
            else None
        ),
    }
