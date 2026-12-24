"""Wand of Wonder: {4}, {T} d20 exile-until-instant-or-sorcery and free-cast up to X."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..team import TeamLedger
from .rdup_6_common import resolve_die_roll_receipt, validate_unique_ref_selection


CAPABILITY = "activation.d20_opponents_exile_until_spell_free_cast"
MARKER_FIELD = "wand_of_wonder_d20_version"
MECHANIC = "wand-of-wonder-d20-exile-free-cast"
OUTCOME_CONTEXT = "bound_wand_of_wonder_roll"
CAST_SCOPE = "opponent_spell_exile_die_limit"
CAST_OPERATION = "wand_of_wonder_free_cast"
CAST_HANDLER_ID = "choice.activation.wand-of-wonder-free-cast.v1"
SIDES = 20

DEPENDENCIES = (
    CAPABILITY,
    "permanent.exile.effect",
    "zone.exile.fixed_top_resolving_cast",
    "casting.permission.one_shot_exile_without_mana",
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
    from ..fixed_top_exile import FIXED_TOP_EXILE_OPERATION

    return {"op": FIXED_TOP_EXILE_OPERATION, "scope": CAST_SCOPE, "player": "$controller", MARKER_FIELD: 1}


def cost_schema() -> dict[str, object]:
    return {
        "text": "{4}, {T}",
        "tap_source": True,
        "untap_source": False,
        "mana": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 4},
        "complex_symbols": [], "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None, "source_counter_removal_cost": None,
        "choices": [], "uncompiled_costs": [],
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
    hits = {}
    misses = {seat: [] for seat in opponents}
    # Advance all still-scanning opponents together, exposing only the current tops.
    scanning = opponents
    while scanning:
        tops = {seat: library[-1] for seat in scanning if (library := host.state.players[seat].zones["library"])}
        if not tops:
            break
        owner.move_cards_simultaneously(
            [(oid, "exile") for oid in tops.values()], reason=reason, log=True,
            exiling_controllers={oid: seat for seat, oid in tops.items()},
        )
        scanning = []
        for seat, oid in tops.items():
            card = host.state.cards[oid]
            if card.zone == "library" and host.state.players[seat].zones["library"][-1:] == [oid]:
                continue
            if card.zone == "exile":
                if _is_instant_or_sorcery(host, card):
                    hits[seat] = card
                    continue
                misses[seat].append(card)
            scanning.append(seat)
    returns = [(card.object_id, "library") for cards in misses.values() for card in cards]
    if returns:
        owner.move_cards_simultaneously(returns, reason=reason, log=True)
    for seat in opponents:
        host.shuffle_library(seat, reason=reason)
    return {
        "castable": tuple(hits[seat].ref for seat in opponents if seat in hits),
        "opponents": {seat: {"hit": hits[seat].ref if seat in hits else None,
                             "shuffled_back": tuple(c.ref for c in misses[seat])} for seat in opponents},
    }


def validate_activation(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or program.target_schema is not None or program.event_condition is not None
            or program.trigger_limit is not None or len(program.handlers) != 1
            or len(program.effects) != 1 or type(program.effects[0].get(MARKER_FIELD)) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(effect_spec())
            or FrozenMap(program.cost_schema or {}) != FrozenMap(cost_schema())
            or not set(DEPENDENCIES) <= set(program.capability_dependencies)):
        raise ValueError("The opponent exile roll requires its original source tap and four mana")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None
            or ability.zones != ("battlefield",) or ability.target_schema is not None
            or activated_ability_cost(ability) != cost_schema()):
        raise ValueError("The opponent exile roll lost its activation catalog binding")


def checked_offer(host, item, actor):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {"activated_ability", "activated_ability_copy"} or actor != item.controller
            or not item.context.get("currently_resolving") or program is None
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("The free cast requires the original resolving activation")
    validate_activation(program)
    roll = item.context[OUTCOME_CONTEXT]
    result = item.context["wand_of_wonder_result"]
    if (roll["stack_ref"] != item.ref or roll["result"] != result["roll"]
            or d20_cast_limit(roll["result"]) != result["limit"]):
        raise GameRuleError("The exile cast lost its original d20 result")
    used = result["cast"]
    remaining = [row for row in result["results"] if row["identity"]["ref"] not in used]
    slots = result["limit"] - len(used)
    if slots < 1 or not remaining:
        raise GameRuleError("No exile cast remains")
    return slots, remaining


def execute_wand_of_wonder(host, item, raw_effect: Mapping[str, object], *, instruction_pointer: int) -> dict[str, Any]:
    data = thaw_value(raw_effect)
    if type(data.get(MARKER_FIELD)) is not int or data != effect_spec() or "wand_of_wonder_result" in item.context:
        raise GameRuleError("Malformed Wand of Wonder instruction")
    if item.kind not in {"activated_ability", "activated_ability_copy"} or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Wand of Wonder requires its resolving activated ability")
    controller = item.controller
    if controller not in host.active_seats:
        return None
    roll = resolve_roll(host, item, instruction_pointer=instruction_pointer)
    limit = d20_cast_limit(roll)
    exile_result = exile_until_instant_or_sorcery_per_opponent(host, controller, reason="Wand of Wonder")
    receipt = {
        "roll": roll,
        "limit": limit,
        **exile_result,
    }
    from ..fixed_top_exile import FIXED_TOP_EXILE_OFFER_OPERATION
    from .library_selection import LibrarySelectionObjectIdentity

    cards = {card.ref: card for card in host.state.cards.values() if card.zone == "exile"}
    results = []
    for ref in exile_result["castable"]:
        card = cards[ref]
        identity = LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, ref)
        results.append({"owner": card.owner, "identity": identity.to_dict()})
    item.context["wand_of_wonder_result"] = {**receipt, "results": results, "cast": []}
    if not results:
        return None
    return {"op": FIXED_TOP_EXILE_OFFER_OPERATION, "results": results,
            "instruction": {**effect_spec(), "player": controller, "remaining": limit}}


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
