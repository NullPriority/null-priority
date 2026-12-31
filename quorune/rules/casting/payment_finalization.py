from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from ...printed_mana_cost_model import cast_snow_payment_kwargs
from ...public_alternative_costs import ANNOUNCED_X_PITCH_POLICY
from ..action_proposals import CastCostOption
from ..casting_additional_costs import (
    AdditionalCostError,
    fixed_counter_additional_cost,
    fixed_counter_cost_candidates,
)
from .affordable_x import _maximum_affordable_x_with_mechanics
from .colored_hand_credit import (
    HAND_CREDIT_AMOUNT,
    bind_hand_credit_choice,
    hand_credit_reserved_ids,
)
from .emerge_costs import finalize_emerge_selection
from .multikicker_costs import multikicker_payment_choice_schema
from .offering_costs import finalize_offering_selection
from .targeted_costs import target_cost_for_x_preview

if TYPE_CHECKING:
    from .costs import CastCostHost


def _validate_random_leaf(option):
    """Only the single validated terminal leaf may request a random draw."""
    from .model import CastProposalError
    from ..random_discard_additional_cost import RANDOM_SPELL_COST_KIND, random_spell_cost_dependencies

    costs = option.get("additional_costs", ())
    selections = option.get("selected_additional_costs", ())
    if any(not isinstance(group, (tuple, list)) or any(not isinstance(row, Mapping) for row in group)
           for group in (costs, selections)):
        raise CastProposalError("Malformed additional cost rows", reason="additional_cost_malformed")
    declared = any(row.get("kind") == RANDOM_SPELL_COST_KIND for row in costs)
    if not declared and not any(row.get("kind") == RANDOM_SPELL_COST_KIND for row in selections):
        return
    try:
        deps = random_spell_cost_dependencies({"additional_costs": costs})
    except AdditionalCostError as exc:
        raise CastProposalError(str(exc), reason="additional_cost_malformed") from exc
    if (not deps or len(selections) != 1 or type(selections[0].get("cost_position")) is not int
            or selections[0] != {"kind": RANDOM_SPELL_COST_KIND, "cost_position": len(costs) - 1}):
        raise CastProposalError("Random payment selection changed", reason="additional_cost_malformed")


def _select_counter_additional_cost(
    host: CastCostHost,
    seat: str,
    option: dict[str, Any],
    mandatory_costs: Sequence[Mapping[str, Any]],
    additional: Mapping[str, Any],
    response: Mapping[str, Any],
    *,
    index: int,
    hint: bool,
    choice_schema: dict[str, Any],
    spend_context: Any,
    exclude_sources: set[str],
) -> tuple[bool, dict[str, Any] | None] | None:
    try:
        counter_cost = fixed_counter_additional_cost(additional)
    except AdditionalCostError:
        return False, None
    if counter_cost is None:
        return None
    from ..graveyard_three_cast import is_kotis_use
    if len(mandatory_costs) != 1 and not (is_kotis_use(option) and len(mandatory_costs) == 2):
        return False, None
    if counter_cost.schema_version == 2:
        from .blight_costs import payable_blight_cast_candidates

        if option.get("kind") != "additional_alternative":
            return False, None
        candidates = list(payable_blight_cast_candidates(
            host, seat, counter_cost, option["requirements"],
            spend_context=spend_context, exclude_sources=exclude_sources,
            **cast_snow_payment_kwargs(option),
        ))
    else:
        candidates = list(fixed_counter_cost_candidates(host, actor=seat, cost=counter_cost))
    if not candidates:
        return False, None
    choice_schema[counter_cost.choice_field] = {
        "type": "object_ref",
        "legal_refs": candidates,
        "zone": "battlefield",
        "payment": "counter_placement",
        "counter": counter_cost.counter_name,
        "amount": counter_cost.amount,
    }
    if hint:
        return True, None
    selected = response.get(counter_cost.choice_field)
    if type(selected) is not str or selected not in candidates:
        return False, None
    return True, {
        "kind": counter_cost.kind,
        "card": selected,
        "cost_position": index,
    }


def _hand_exile_selection(response, option):
    """The legacy single-card price can also use a singleton array."""
    selected = response.get("exile_card")
    if "exile_card" not in response:
        refs = response.get("exile_cards")
        if not isinstance(refs, (list, tuple)) or len(refs) != 1:
            return None
        selected = refs[0]
    if type(selected) is not str or selected not in option["exile_candidates"]:
        return None
    for cost in option.get("selected_additional_costs", ()):
        if cost.get("kind") == "discard" and selected in cost.get("cards", ()):
            return None
        if cost.get("operation") and selected == cost.get("card"):
            return None
    return selected


def _finalize_option_payment(host,seat,card,option,program,mandatory_costs,mechanics,response,*,
        hint,spend_context,has_x,cast_type_line,reserved_cards=(),tap_choice_schema=None):
    """Complete the ordinary payment after fixed tap resources are reserved."""
    from .costs import _apply_additional_costs, _apply_payment_mechanics

    exile_spec=option.get('exile_from_hand')
    payment = _apply_payment_mechanics(
        host,
        seat,
        option,
        mechanics,
        response,
        hint=hint,
        spend_context=spend_context,
        reserved_cards=reserved_cards,
    )
    if payment is None:
        return None
    choice_schema, selected_cards = payment
    choice_schema = multikicker_payment_choice_schema(option, choice_schema)
    bind_hand_credit_choice(choice_schema, option)
    if tap_choice_schema is not None:choice_schema.update(tap_choice_schema)
    from .conspire_costs import conspire_payment_cards
    selected_cards = conspire_payment_cards(host, seat, card, option, selected_cards)
    if selected_cards is None:
        return None
    selection = _finalize_flash_taps(host, seat, card, option, response, hint, selected_cards, choice_schema)
    if selection is None:
        return None
    option, tap_flash_cards = selection
    from .assist_costs import ASSIST_OPTION_FIELD, select_assist_cost
    excluded = (
        {payment_card.object_id for payment_card in selected_cards}
        | {flash_card.object_id for flash_card in tap_flash_cards}
        | hand_credit_reserved_ids(option)
    )
    if option.get(ASSIST_OPTION_FIELD) == 1:
        if not select_assist_cost(host, seat, option, response, card=card, hint=hint, choice_schema=choice_schema,
                                  spend_context=spend_context, exclude_sources=excluded):
            return None
    elif not host._cost_is_affordable(
        seat, option["requirements"], exclude_sources=excluded, spend_context=spend_context,
        **cast_snow_payment_kwargs(option),
    ):
        return None
    if hint and (option.get(ASSIST_OPTION_FIELD) != 1 or "assist_helper" not in choice_schema):
        from ..hand_artifact_mana import artifact_hand_mana_payment_fields
        from .source_placement import cast_payment_read_host

        choice_schema.update(artifact_hand_mana_payment_fields(
            cast_payment_read_host(host, seat), seat, spend_context=spend_context, exclude_sources=excluded,
        ))
    if selected_cards:
        option["selected_tap_cost_cards"] = [card.ref for card in selected_cards]
    from ...kicker import POSITIVE_GENERIC_KICKER_X

    kicker_x = option.get(POSITIVE_GENERIC_KICKER_X)
    x_value_policy = option.get("x_value_policy")
    if x_value_policy == "zero":
        if response.get("x") is not None and (type(response["x"]) is not int or response["x"] != 0):
            return None
    elif x_value_policy not in (None, ANNOUNCED_X_PITCH_POLICY):
        return None
    elif (has_x or kicker_x is not None) and x_value_policy is None:
        from ...semantic_runtime.battlefield_blitz import GRANTED_BLITZ_FIELD
        granted_blitz = option.get(GRANTED_BLITZ_FIELD)
        minimum_x = max(
            option.get('library_top_minimum_x', 0), int(kicker_x is not None),
            granted_blitz['minimum_x'] if granted_blitz is not None else 0,
        )
        from ...harmonize import FINGERPRINT as HARMONIZE_FINGERPRINT, harmonize_generic_reduction
        from .affordable_x import quoted_printed_x_price
        quoted_price = (quoted_printed_x_price(host, card, option, response)
                        if hint or option.get("id") == "miracle" or kicker_x is not None
                        or (option.get("id") == "bestow" and option.get("x_symbols"))
                        or HARMONIZE_FINGERPRINT in option or granted_blitz is not None else None)
        maximum = _maximum_affordable_x_with_mechanics(
            host,
            seat,
            card,
            program,
            mechanics,
            spend_context=spend_context,
            minimum=minimum_x,
            reserved_cards=(*reserved_cards, *tap_flash_cards),
            targeted_cost=target_cost_for_x_preview(option),
            generic_credit=option.get(HAND_CREDIT_AMOUNT, 0) + harmonize_generic_reduction(option),
            reserved_credit_sources=hand_credit_reserved_ids(option),
            quoted_price=quoted_price,
        )
        from .target_cardinality import target_count_preview_maximum
        maximum = target_count_preview_maximum(option, maximum)
        if maximum < minimum_x:
            return None
        choice_schema["x"] = {"type": "integer", "minimum": minimum_x, "maximum": maximum,
            **({'default': minimum_x} if minimum_x else {})}
    if not _apply_additional_costs(
        host,
        seat,
        card,
        option,
        mandatory_costs,
        response,
        hint=hint,
        choice_schema=choice_schema,
        spend_context=spend_context,
        exclude_sources={
            payment_card.object_id for payment_card in (*selected_cards, *tap_flash_cards)
        },
    ):
        return None
    if not finalize_emerge_selection(host, seat, card, option, response, choice_schema, hint=hint):
        return None
    if not finalize_offering_selection(host, seat, card, option, response, choice_schema, hint=hint):
        return None
    from .optional_life_costs import optional_life_payment_affordable
    if not optional_life_payment_affordable(host,seat,option,response):
        return None
    if isinstance(exile_spec, Mapping):
        choice_schema["exile_card"] = {
            "type": "object_ref",
            "legal_refs": list(option["exile_candidates"]),
            "zone": "hand",
            "destination": "exile",
        }
        if not hint:
            selected = _hand_exile_selection(response, option)
            if selected is None:
                return None
            option["selected_exile_card"] = selected
    if choice_schema:
        option["choice_schema"] = choice_schema
    from .turn_cast_grants import finalize_turn_cast_grant_option
    finalize_turn_cast_grant_option(option)
    from .casualty_costs import finalize_casualty_option
    if not finalize_casualty_option(host,seat,card,option,hint=hint):return None
    from .bargain_costs import finalize_bargain_option
    if not finalize_bargain_option(host,seat,card,option,hint=hint):return None
    return CastCostOption.from_dict(option)


def _announcement_for_payment(
    option: Mapping[str, Any], submission: Mapping[str, Any], *, hint: bool,
    host=None, seat=None,
) -> Mapping[str, Any] | None:
    """Bind each target and mode search to its own server-derived payment X."""
    from .additional_zone_costs import ANNOUNCED_PITCH_X
    from ..casting_additional_costs import CostXBinding, valid_announced_x
    from .proposal import _strict_cast_declaration

    declared = submission.get("x")
    strict_x = host is None or _strict_cast_declaration(host.state)
    if declared is not None and strict_x and not valid_announced_x(declared):
        return None
    policy = option.get("x_value_policy")
    if policy == "zero":
        return submission if declared is None or CostXBinding(0).matches(declared) else None
    if policy == ANNOUNCED_X_PITCH_POLICY:
        value = option.get(ANNOUNCED_PITCH_X)
        if not valid_announced_x(value):
            return None
        if host is not None and "exile_cards" in submission:
            from .additional_zone_costs import announced_pitch_candidates
            chosen = submission["exile_cards"]
            if (not isinstance(chosen, (list, tuple)) or len(chosen) != 1
                    or type(chosen[0]) is not str
                    or not announced_pitch_candidates(host, seat, option, chosen)):
                return None
        # A quote may infer X from the later payment. A commitment must
        # still announce it explicitly and pass the zone cost recheck.
        if not hint and submission.get("x") is None:
            return None
    else:
        return submission if policy is None else None
    if declared is not None and not CostXBinding(value).matches(declared):
        return None
    return {**submission, "x": value}


def _bind_payment_allocation(host, seat, card, schema, option, announcement, *, hint, has_x):
    from ...announced_damage import bind_cast_allocation_option

    # Only open-ended X offers need the full capacity preview. A pitch
    # branch is already an exact quote even before its card is selected.
    open_quote = hint and option.get("x_value_policy") != ANNOUNCED_X_PITCH_POLICY
    return bind_cast_allocation_option(
        host, seat, card, schema, option, announcement, hint=open_quote, has_x=has_x,
    )


def _finalize_flash_taps(host, seat, card, option, response, hint, selected_cards, choice_schema):
    from ..tap_creatures_flash_cost import (
        TAP_FLASH_CHOICE_FIELD,
        TapPermanentsFlashError,
        finalize_tap_permanents_flash_selection,
        has_tap_permanents_flash_option,
        validate_tap_permanents_flash_payment,
    )
    tap_flash_cards: tuple[Any, ...] = ()
    if has_tap_permanents_flash_option(option):
        finalized_tap = finalize_tap_permanents_flash_selection(
            host, seat, card, option, response, hint=hint,
        )
        if finalized_tap is None:
            return None
        try:
            tap_flash_cards = validate_tap_permanents_flash_payment(
                host, seat, card, finalized_tap,
            )
        except TapPermanentsFlashError:
            return None
        reserved_ids = {payment_card.object_id for payment_card in selected_cards}
        if any(flash_card.object_id in reserved_ids for flash_card in tap_flash_cards):
            return None
        option = finalized_tap
        tap_choice_entry = (option.get("choice_schema") or {}).get(TAP_FLASH_CHOICE_FIELD)
        if isinstance(tap_choice_entry, Mapping):
            choice_schema[TAP_FLASH_CHOICE_FIELD] = dict(tap_choice_entry)
    return option, tap_flash_cards


def _validate_flash_taps(host, proposal, card, selected_option, *, status):
    from .model import CastProposalError
    from ..tap_creatures_flash_cost import validate_tap_permanents_flash_payment

    try:
        cards = validate_tap_permanents_flash_payment(host, proposal.seat, card, selected_option)
        if any(c.ref in proposal.tap_cost_refs for c in cards):
            raise ValueError("Tap-flash permanent overlaps another tap cost")
        return cards
    except ValueError as exc:
        raise CastProposalError(str(exc), status=status, reason="stale_tap_flash_cost") from exc


def revalidate_cast_tap_reservations(host, proposal, card, selected_option):
    from .model import CastProposalError
    from .waterbend_costs import validate_cast_waterbend

    try:
        waterbend = validate_cast_waterbend(host, proposal.seat, card, selected_option)
        if not {c.ref for c in waterbend} <= set(proposal.tap_cost_refs):
            raise ValueError("Waterbend reservation changed")
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="stale_waterbend_cost") from exc
    _validate_flash_taps(host, proposal, card, selected_option, status="unavailable")


def cast_payment_exclusions(host, proposal, card, selected_option, tap_cards):
    tap_flash_cards = _validate_flash_taps(host, proposal, card, selected_option, status="unpayable")
    return (
        {
            card.object_id,
            *(payment_card.object_id for payment_card in tap_cards),
            *(flash_card.object_id for flash_card in tap_flash_cards),
        }
        | hand_credit_reserved_ids(selected_option)
    )


def commit_cast_flash_taps(host, proposal, card, selected_option):
    from .model import CastProposalError
    from ..tap_creatures_flash_cost import commit_tap_permanents_flash_payment

    try:
        commit_tap_permanents_flash_payment(
            host,
            proposal.seat,
            card,
            selected_option,
            cost_option_id=proposal.cost_option_id,
        )
    except ValueError as exc:
        raise CastProposalError(str(exc), status="unpayable", reason="stale_tap_flash_cost") from exc


def bind_paid_zone_and_convoke_costs(host, item, card, selected_option, committed_taps, seat, costs):
    """Bind paid object identities only after the final stack item exists."""
    if costs.beheld_linked_exile is not None:
        from ...beheld_exile_state import bind_paid_beheld_exile

        bind_paid_beheld_exile(item, card, costs.beheld_linked_exile)
    if costs.delve_linked_exile:
        from ..attack_return_linked_exile import bind_paid_delve_exile

        bind_paid_delve_exile(item, card, costs.delve_linked_exile)
    from ..etb_counter_on_convoke_payers import bind_paid_convoke_payers
    bind_paid_convoke_payers(host, item, card, selected_option, committed_taps, seat)
