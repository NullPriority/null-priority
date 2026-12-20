"""Wand of Wonder: {4}, {T} d20 exile-until-instant-or-sorcery and free-cast up to X."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..team import TeamLedger
from .rdup_6_common import resolve_die_roll_receipt, validate_unique_ref_selection


CAPABILITY = "activation.d20_opponents_exile_until_spell_free_cast"
MARKER_FIELD = "wand_of_wonder_d20_version"
MECHANIC = "wand-of-wonder-d20-exile-free-cast"
OUTCOME_CONTEXT = "bound_wand_of_wonder_roll"
CAST_OPERATION = "wand_of_wonder_free_cast"
CAST_HANDLER_ID = "choice.activation.wand-of-wonder-free-cast.v1"
SIDES = 20

DEPENDENCIES = (
    CAPABILITY,
    "permanent.exile.effect",
    "library.shuffle.fixed_controller",
    "zone.change.destination_replacement",
)


def d20_cast_limit(roll: int) -> int:
    if type(roll) is not int or not 1 <= roll <= 20:
        raise ValueError(f"Wand of Wonder requires a d20 roll between 1 and 20, got {roll!r}")
    if roll <= 9:
        return 1
    if roll <= 19:
        return 2
    return 3


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


def cost_schema() -> dict[str, object]:
    return {
        "text": "{4}, {T}",
        "tap_source": True,
        "untap_source": False,
        "mana": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "generic": 4},
    }


def _is_instant_or_sorcery(host, card) -> bool:
    effective = host._effective_card_data(card)
    types = host._type_parts(str(effective.get("type_line") or ""))[0]
    return "instant" in types or "sorcery" in types


def resolve_roll(host, item, *, instruction_pointer: int) -> int:
    return resolve_die_roll_receipt(
        host,
        item,
        instruction_pointer=instruction_pointer,
        outcome_context=OUTCOME_CONTEXT,
        sides=SIDES,
        error_message="Wand of Wonder roll receipt is stale or malformed",
    )


def exile_until_instant_or_sorcery_per_opponent(
    host,
    controller: str,
    *,
    reason: str = "Wand of Wonder",
) -> dict[str, Any]:
    """Each opponent exiles from top until instant/sorcery (kept exiled), then shuffles rest back."""
    ledger = TeamLedger.read(host.state)
    opponents = [
        seat for seat in host.active_seats
        if seat != controller and ledger.are_opponents(controller, seat)
    ]
    from ..zone_transitions import ZoneTransitionOwner

    owner = ZoneTransitionOwner(host)
    castable_refs: list[str] = []
    per_opponent: dict[str, dict[str, Any]] = {}

    for opp in opponents:
        hit_card = None
        missed: list[Any] = []
        while host.state.players[opp].zones["library"]:
            top_oid = host.state.players[opp].zones["library"][-1]
            card = host.state.cards.get(top_oid)
            if card is None:
                break
            owner.move_card(top_oid, "exile", reason=reason)
            moved = host.state.cards.get(top_oid)
            if moved is None:
                break
            if moved.zone == "exile":
                moved.face_down = False
                moved.known_to = list(host.seats)
                moved.revealed_to = list(host.seats)
            if _is_instant_or_sorcery(host, card):
                hit_card = moved
                if moved is not None and moved.zone == "exile":
                    castable_refs.append(moved.ref)
                break
            if moved is not None and moved.zone == "exile":
                missed.append(moved)
        shuffled_back: list[str] = []
        if missed:
            owner.move_cards_simultaneously(
                [(c.object_id, "library") for c in missed],
                reason=f"{reason} (shuffle rest into library)",
            )
            shuffled_back = [c.ref for c in missed]
        if missed or hit_card is None:
            host.shuffle_library(opp, reason=reason)
        per_opponent[opp] = {
            "hit": hit_card.ref if hit_card is not None and hit_card.zone == "exile" else None,
            "shuffled_back": tuple(shuffled_back),
        }

    return {"opponents": per_opponent, "castable": tuple(castable_refs)}


def execute_wand_of_wonder(host, item, raw_effect: Mapping[str, object], *, instruction_pointer: int) -> dict[str, Any]:
    data = thaw_value(raw_effect)
    if data != effect_spec():
        raise GameRuleError("Malformed Wand of Wonder instruction")
    if item.kind not in {"activated_ability", "activated_ability_copy"} or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Wand of Wonder requires its resolving activated ability")
    controller = item.controller
    if controller not in host.active_seats:
        return {"roll": None, "limit": 0, "castable": (), "opponents": {}}
    roll = resolve_roll(host, item, instruction_pointer=instruction_pointer)
    limit = d20_cast_limit(roll)
    exile_result = exile_until_instant_or_sorcery_per_opponent(host, controller, reason="Wand of Wonder")
    receipt = {
        "roll": roll,
        "limit": limit,
        **exile_result,
    }
    item.context["wand_of_wonder_result"] = receipt
    return None


def validate_free_cast_selection(
    chosen_refs: Sequence[str],
    *,
    castable_refs: Sequence[str],
    limit: int,
) -> tuple[str, ...]:
    return validate_unique_ref_selection(
        chosen_refs,
        allowed_refs=castable_refs,
        max_count=limit,
        max_count_error=f"May cast at most {limit} spell(s) from Wand of Wonder",
        sequence_error="Wand of Wonder cast selection must be a sequence of exiled spell refs",
        item_error="Each cast spell must be a canonical card ref",
        duplicate_template="Duplicate spell ref in Wand of Wonder selection: {ref}",
        disallowed_template="Card was not exiled as a castable spell by Wand of Wonder: {ref}",
    )
