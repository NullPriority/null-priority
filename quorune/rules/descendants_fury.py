"""Descendants' Fury: combat damage batch participant binding, optional sacrifice, shared-type reveal-until."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import random
from typing import Any

from ..errors import GameRuleError
from ..shared_creature_type_model import canonical_creature_types
from ..zone_transitions import ZoneTransitionOwner


CAPABILITY = "trigger.combat_damage_batch.optional_sacrifice_shared_type_reveal"
MARKER_FIELD = "descendants_fury_version"
MECHANIC = "descendants-fury-combat-sacrifice-reveal"
SACRIFICE_OPERATION = "descendants_fury_sacrifice_reveal"
SACRIFICE_HANDLER_ID = "choice.trigger.descendants-fury-sacrifice.v1"

DEPENDENCIES = (
    CAPABILITY,
    "trigger.placement.apnap",
    "trigger.event.normalized_damage",
    "zone.change.destination_replacement",
)


def event_condition() -> dict[str, object]:
    return {
        "all": [
            {"field": "source_zone", "op": "eq", "value": "battlefield"},
            {"field": "source_controller", "op": "eq", "value": "$source.controller"},
            {"field": "source_types", "op": "contains_any", "value": ["creature"]},
            {"field": "combat", "op": "truthy", "value": True},
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "amount", "op": "gte", "value": 1},
        ]
    }


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


def _card_is_creature(host, card) -> bool:
    effective = host._effective_card_data(card)
    types = host._type_parts(str(effective.get("type_line") or ""))[0]
    return "creature" in types


def _card_has_changeling(host, card) -> bool:
    effective = host._effective_card_data(card)
    keywords = {str(k).casefold() for k in (effective.get("keywords") or ())}
    if "changeling" in keywords:
        return True
    oracle = str(effective.get("oracle_text") or "").casefold()
    return "changeling" in oracle.splitlines() or oracle.startswith("changeling")


def creature_types_snapshot(host, card) -> tuple[frozenset[str], bool]:
    """Capture a card's canonical creature types and Changeling status (CR 205.3m / CR 702.73a)."""
    effective = host._effective_card_data(card)
    raw_subtypes = host._type_parts(str(effective.get("type_line") or ""))[1]
    subtypes = frozenset(canonical_creature_types(tuple(raw_subtypes)))
    return subtypes, _card_has_changeling(host, card)


def shares_creature_type(
    subtypes_a: frozenset[str],
    changeling_a: bool,
    subtypes_b: frozenset[str],
    changeling_b: bool,
) -> bool:
    """Return True iff two creatures/creature cards share at least one creature type."""
    if changeling_a:
        return changeling_b or bool(subtypes_b)
    if changeling_b:
        return bool(subtypes_a)
    return not subtypes_a.isdisjoint(subtypes_b)


def _candidate_card_by_token(host, token: object):
    if isinstance(token, Mapping):
        for key in ("ref", "card_ref", "object_id"):
            val = token.get(key)
            if type(val) is str and val:
                found = _candidate_card_by_token(host, val)
                if found is not None:
                    return found
        return None
    if type(token) is not str or not token:
        return None
    card = host.state.cards.get(token)
    if card is not None:
        return card
    for candidate in host.state.cards.values():
        if candidate.ref == token:
            return candidate
    return None


def extract_batch_participants(host, item) -> tuple[str, ...]:
    """Return live controlled creature refs that dealt combat damage in this trigger batch."""
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    raw_tokens: list[object] = []
    for key in (
        "batch_sources",
        "source_objects",
        "damage_sources",
        "participants",
        "combat_damage_sources",
    ):
        val = ctx.get(key)
        if isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
            raw_tokens.extend(val)
    if not raw_tokens:
        for key in ("damage_source", "source_ref", "source"):
            val = ctx.get(key)
            if val is not None:
                raw_tokens.append(val)
    seen: set[str] = set()
    live_refs: list[str] = []
    for token in raw_tokens:
        card = _candidate_card_by_token(host, token)
        if card is None:
            continue
        if card.zone != "battlefield" or card.controller != item.controller:
            continue
        if not _card_is_creature(host, card):
            continue
        if card.ref in seen:
            continue
        seen.add(card.ref)
        live_refs.append(card.ref)
    return tuple(sorted(live_refs))


def _resolve_random_order(host, item, refs: list[str], *, instruction_pointer: int) -> list[str]:
    if len(refs) <= 1:
        return list(refs)
    seed = getattr(host.state, "seed", 0)
    rng = random.Random(f"{seed}|{item.ref}|{instruction_pointer}|descendants-fury-bottom|{item.controller}")
    ordered = list(refs)
    rng.shuffle(ordered)
    return ordered


def execute_descendants_fury_sacrifice_and_reveal(
    host,
    item,
    *,
    chosen_ref: str | None,
    instruction_pointer: int = 0,
) -> dict[str, Any]:
    """Execute optional sacrifice of one batch creature, then shared-type reveal-until onto battlefield."""
    controller = item.controller
    if controller not in host.active_seats:
        return {"sacrificed": None, "revealed": (), "put_onto_battlefield": None, "bottomed": ()}

    participants = extract_batch_participants(host, item)
    if chosen_ref is None:
        return {"sacrificed": None, "revealed": (), "put_onto_battlefield": None, "bottomed": ()}

    if chosen_ref not in participants:
        raise GameRuleError(
            f"Descendants' Fury must sacrifice a creature you control that dealt combat damage in this batch ({chosen_ref!r})"
        )
    sac_card = _candidate_card_by_token(host, chosen_ref)
    if sac_card is None or sac_card.zone != "battlefield" or sac_card.controller != controller:
        raise GameRuleError("Chosen creature is no longer on the battlefield under your control")

    # Capture last-known creature types and Changeling before sacrificing (CR 608.2h).
    sac_subtypes, sac_changeling = creature_types_snapshot(host, sac_card)

    owner = ZoneTransitionOwner(host)
    if hasattr(host, "sacrifice"):
        host.sacrifice(controller, sac_card.ref, reason="Descendants' Fury")
    else:
        owner.move_card(sac_card.object_id, "graveyard", reason="Descendants' Fury")

    library = host.state.players[controller].zones["library"]
    revealed_cards: list[Any] = []
    match_card = None

    # Library list stores top card at the end (index -1).
    for idx in range(len(library) - 1, -1, -1):
        oid = library[idx]
        card = host.state.cards.get(oid)
        if card is None:
            continue
        card.revealed_to = list(host.seats)
        card.known_to = list(host.seats)
        revealed_cards.append(card)
        if _card_is_creature(host, card):
            cand_subtypes, cand_changeling = creature_types_snapshot(host, card)
            if shares_creature_type(sac_subtypes, sac_changeling, cand_subtypes, cand_changeling):
                match_card = card
                break

    revealed_refs = tuple(c.ref for c in revealed_cards)
    put_ref: str | None = None
    bottom_candidates = [c for c in revealed_cards if match_card is None or c.object_id != match_card.object_id]

    if match_card is not None:
        owner.move_card(
            match_card.object_id,
            "battlefield",
            controller=controller,
            reason="Descendants' Fury",
        )
        moved = host.state.cards.get(match_card.object_id)
        if moved is not None and moved.zone == "battlefield":
            put_ref = moved.ref

    # Put the rest on the bottom of the library in a random order (index 0 is bottom).
    bottom_oids_by_ref = {c.ref: c.object_id for c in bottom_candidates}
    ordered_bottom_refs = _resolve_random_order(
        host,
        item,
        list(bottom_oids_by_ref.keys()),
        instruction_pointer=instruction_pointer,
    )
    bottom_set = set(bottom_oids_by_ref.values())
    if bottom_set:
        remaining_lib = [oid for oid in library if oid not in bottom_set]
        # Placed at index 0..k-1 so index 0 is the very bottom.
        bottom_oids = [bottom_oids_by_ref[r] for r in ordered_bottom_refs]
        host.state.players[controller].zones["library"] = bottom_oids + remaining_lib
        for oid in bottom_oids:
            c = host.state.cards.get(oid)
            if c is not None:
                c.known_to = []
                c.revealed_to = []

    if hasattr(host, "_log"):
        host._log(
            controller,
            "descendants_fury.resolve",
            f"{controller} sacrificed {chosen_ref} to Descendants' Fury, revealed {len(revealed_refs)} card(s), "
            f"put {put_ref or 'none'} onto the battlefield.",
            {
                "player": controller,
                "sacrificed": chosen_ref,
                "revealed": list(revealed_refs),
                "put_onto_battlefield": put_ref,
                "bottomed": ordered_bottom_refs,
            },
            importance=2,
        )

    return {
        "sacrificed": chosen_ref,
        "revealed": revealed_refs,
        "put_onto_battlefield": put_ref,
        "bottomed": tuple(ordered_bottom_refs),
    }


def prepare_descendants_fury(host, item, raw_effect: Mapping[str, Any], *, instruction_pointer: int) -> dict[str, Any]:
    """Bind Descendants' Fury instruction when executed via stack_instruction_preparation."""
    chosen_ref = raw_effect.get("chosen_ref")
    if chosen_ref is None and item.context.get("descendants_fury_decline") is True:
        receipt = execute_descendants_fury_sacrifice_and_reveal(
            host, item, chosen_ref=None, instruction_pointer=instruction_pointer,
        )
        return {**raw_effect, "receipt": receipt}
    if chosen_ref is None:
        chosen_ref = item.context.get("descendants_fury_sacrifice")
    receipt = execute_descendants_fury_sacrifice_and_reveal(
        host, item, chosen_ref=chosen_ref, instruction_pointer=instruction_pointer,
    )
    return {**raw_effect, "receipt": receipt}
