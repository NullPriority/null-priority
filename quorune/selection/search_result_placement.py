"""Commit ordered search results and the original land’s post-shuffle untap."""

from typing import Any, Mapping

from ..errors import GameRuleError
from ..library_search_model import (
    LINKED_SAGA_LIBRARY_SEARCH_VERSION, SEARCHED_LAND_UNTAP_VERSION, search_result_move_options,
)
from ..model import CardInstance
from ..object_predicate import ObjectQuerySpec
from ..object_query import object_matches_query

SEARCH_ENTRY_LIFE_CHOICE = "entry_pay_life"


def search_entry_life_choice(response: Mapping[str, Any]) -> bool:
    return bool(response.get(SEARCH_ENTRY_LIFE_CHOICE, response.get("pay_life", False)))


def untap_searched_land(host, seat, item, identity):
    object_id, logical_object_id = identity
    card = host.state.cards.get(object_id)
    if (
        card is None or card.zone != "battlefield" or card.phased_out
        or card.logical_object_id != logical_object_id
    ):
        return
    controlled_lands = ObjectQuerySpec(
        zones=("battlefield",), controller=seat, types_all=("land",)
    )
    if sum(
        object_matches_query(row, controlled_lands) for row in host.affected_permanent_object_rows(seat)
    ) >= 4:
        from ..tap_state import set_permanent_tapped

        set_permanent_tapped(
            host, card.ref, actor=seat, tapped=False, reason=f"{item.label} search",
            logical_object_id=logical_object_id,
        )


def move_counted_public_search_batch(owner, seat, cards, destination, item, reveal, replacements):
    if destination == "hand":
        owner.reveal_library_search_results(seat, tuple(card.object_id for card in cards), public=reveal)
    ordered = reversed(cards) if destination == "graveyard" else cards
    moved = owner.move_cards_simultaneously(
        tuple((card.object_id, destination) for card in ordered),
        reason=f"{item.label} search", log=False, replacement_selections=replacements,
    )
    if reveal and destination == "hand":
        owner.reveal_library_search_results(
            seat, tuple(card.object_id for card in moved if card.zone == "hand"), public=True, expected_zone="hand",
        )
    return moved


def move_individual_search_results(
    host, owner, context, cards, *, destination, position, reveal, replacements,
) -> list[CardInstance]:
    """Commit the already validated search selections in their recorded order."""
    from ..linked_ability_exile_state import retain_linked_artifact_search_result

    seat, item, effect, response = context.seat, context.item, context.effect, context.response
    version = effect.get("schema_version")
    searched_land_untap = version == SEARCHED_LAND_UNTAP_VERSION
    uses_typed_zone_move = searched_land_untap or version == LINKED_SAGA_LIBRARY_SEARCH_VERSION
    move_card = owner.move_card if uses_typed_zone_move else host.move_card
    moved: list[CardInstance] = []
    for card in cards:
        tapped = bool(effect.get("enters_tapped_override", False))
        pay_entry_life = False
        if (
            destination == "battlefield"
            and effect.get("enters_tapped_override") is None
        ):
            record = host.card_record(card)
            pay_entry_life = search_entry_life_choice(response)
            entry_life = (
                host._land_entry_life_amount(record)
                if record is not None
                else 0
            )
            if pay_entry_life and entry_life <= 0:
                raise GameRuleError(
                    "This search result does not authorize an entry life payment"
                )
        from ..named_search_model import LITERAL_NAME_BATTLEFIELD_SEARCH_VERSION

        moved_card = move_card(
            card.object_id,
            destination,
            controller=seat if destination == "battlefield" else None,
            **({"putting_player": seat} if destination == "battlefield" else {}),
            tapped=tapped,
            entry_pay_life=pay_entry_life,
            position=position,
            **({"aura_target_ref": response["_aura_target_ref"]}
               if effect.get("schema_version") == LITERAL_NAME_BATTLEFIELD_SEARCH_VERSION
               and destination == "battlefield" and isinstance(response, Mapping)
               and response.get("_aura_target_ref") is not None else {}),
            **search_result_move_options(effect, seat=seat, viewers=host.seats, destination=destination, reveal=reveal),
            reason=f"{item.label} search",
            log=False,
            replacement_selections=replacements,
            **({"hidden_search_result_viewer": seat} if searched_land_untap else {}),
        )
        moved.append(retain_linked_artifact_search_result(host, item, effect, moved_card, actor=seat))
    return moved
