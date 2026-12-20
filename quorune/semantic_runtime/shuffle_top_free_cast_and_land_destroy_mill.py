"""Semantic runtime handlers for Unexpected Results (shuffle library, reveal
top card, cast nonland without paying its mana cost or put land onto the
battlefield and return Unexpected Results directly from the stack to its
owner's hand) and Destroy the Evidence (destroy target land; its controller
reveals cards from the top of their library until they reveal a land card,
then puts those cards into their graveyard).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import random
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

UNEXPECTED_RESULTS_NAME = "Unexpected Results"
UNEXPECTED_RESULTS_ORACLE_ID = "048bdc4a-4d26-420c-88ed-23a073c30fff"
UNEXPECTED_RESULTS_TEMPLATE_ID = (
    "unexpected-results-shuffle-reveal-cast-or-land-return-v1"
)
UNEXPECTED_RESULTS_OP = "unexpected_results_shuffle_reveal_cast_or_land_return"
UNEXPECTED_RESULTS_HANDLER_ID = (
    "choice.shuffle_top_free_cast.unexpected_results.v1"
)
UNEXPECTED_RESULTS_CAPABILITY = (
    "spell.shuffle_reveal_top_free_cast_or_land_return_self"
)
UNEXPECTED_RESULTS_EVENT = "shuffle_top_free_cast.unexpected_results.resolved"
UNEXPECTED_RESULTS_STATS_KEY = "unexpected_results_records"

DESTROY_THE_EVIDENCE_NAME = "Destroy the Evidence"
DESTROY_THE_EVIDENCE_ORACLE_ID = "79aa86f5-bee4-498c-a0cd-719c05b136b2"
DESTROY_THE_EVIDENCE_TEMPLATE_ID = (
    "destroy-the-evidence-destroy-land-mill-to-land-v1"
)
DESTROY_THE_EVIDENCE_OP = "destroy_the_evidence_destroy_land_mill_to_land"
DESTROY_THE_EVIDENCE_HANDLER_ID = (
    "choice.land_destroy_mill.destroy_the_evidence.v1"
)
DESTROY_THE_EVIDENCE_CAPABILITY = (
    "spell.destroy_target_land_controller_mills_until_land"
)
DESTROY_THE_EVIDENCE_EVENT = "land_destroy_mill.destroy_the_evidence.resolved"
DESTROY_THE_EVIDENCE_STATS_KEY = "destroy_the_evidence_records"

SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_OPS: frozenset[str] = frozenset(
    {
        UNEXPECTED_RESULTS_OP,
        DESTROY_THE_EVIDENCE_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class UnexpectedResultsIntent:
    """Intent for Unexpected Results: shuffle your library, reveal the top
    card; if nonland you may cast it without paying its mana cost (ignoring
    type-based timing, forcing X=0, forbidding alternative costs, allowing
    additional costs); if land you may put it onto the battlefield and return
    Unexpected Results directly from the stack to its owner's hand.
    """

    controller: str
    source_ref: str
    revealed_card_ref: str = ""
    decision: str = ""
    already_shuffled: bool = False
    shuffle_seed: str = ""
    timing_ok: bool = True
    has_legal_targets: bool = True
    mandatory_additional_costs_paid: bool = True
    additional_costs: tuple[str, ...] = ()
    alternative_cost: str = ""
    chosen_x: int | None = None
    turn_sequence: int | None = None


@dataclass(frozen=True)
class DestroyTheEvidenceIntent:
    """Intent for Destroy the Evidence: destroy target land; its controller
    reveals cards from the top of their library until they reveal a land card,
    then puts those cards into their graveyard.
    """

    controller: str
    source_ref: str
    target_land_ref: str = ""
    had_target: bool = True
    target_illegal: bool = False


SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_INTENT_TYPES: tuple[type[Any], ...] = (
    UnexpectedResultsIntent,
    DestroyTheEvidenceIntent,
)


# ---------------------------------------------------------------------------
# Shared classification & zone helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _card_by_object_id(state: Any, object_id: str) -> Any:
    if state is None or not object_id:
        return None
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        if object_id in cards:
            return cards[object_id]
        for card in cards.values():
            if str(getattr(card, "object_id", "") or "") == object_id:
                return card
    elif isinstance(cards, (list, tuple)):
        for card in cards:
            if str(getattr(card, "object_id", "") or "") == object_id:
                return card
    return None


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(str(s).casefold() for s in (ann.get("supertypes") or ()) if s)
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def is_land_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "land" in types


def card_has_x_in_mana_cost(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    rec = _card_record_for(host_or_query, card)
    mana_cost = str(getattr(rec, "mana_cost", "") or "") if rec is not None else ""
    if not mana_cost:
        mana_cost = str(getattr(card, "mana_cost", "") or "")
    if not mana_cost:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            mana_cost = str(ann.get("mana_cost") or "")
    return "{x}" in mana_cost.casefold()


def _current_turn_sequence(host_or_query: Any, explicit: int | None = None) -> int:
    if explicit is not None:
        return int(explicit)
    state = _resolve_state(host_or_query)
    if state is None:
        return 1
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 1


def _player_zone_list(pstate: Any, zone_name: str) -> list[str] | None:
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        z = zones.get(zone_name)
        if isinstance(z, list):
            return z
        if z is None:
            new_list: list[str] = []
            zones[zone_name] = new_list
            return new_list
    return None


def _ensure_card_in_zone(state: Any, card: Any, zone_name: str, owner: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if oid:
        _remove_from_all_zones(state, oid)
    card.zone = zone_name
    pstate = (getattr(state, "players", None) or {}).get(owner)
    if pstate is None:
        return
    zlist = _player_zone_list(pstate, zone_name)
    if isinstance(zlist, list) and oid and oid not in zlist:
        zlist.append(oid)


def library_object_ids_for(host_or_query: Any, seat: str) -> list[str]:
    """Return object IDs in ``seat``'s library in bottom-to-top order
    (index ``-1`` is the top card of the library).
    """
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return []
    pstate = (getattr(state, "players", None) or {}).get(seat)
    zlist = _player_zone_list(pstate, "library")
    if isinstance(zlist, list):
        return list(zlist)
    return []


def top_library_card_for(host_or_query: Any, seat: str) -> Any:
    """Return the top card of ``seat``'s library, or None if empty."""
    state = _resolve_state(host_or_query)
    lib = library_object_ids_for(host_or_query, seat)
    if not lib or state is None:
        return None
    return _card_by_object_id(state, lib[-1])


def _shuffle_library(
    state: Any,
    seat: str,
    seed_material: str = "",
) -> list[str]:
    pstate = (getattr(state, "players", None) or {}).get(seat)
    zlist = _player_zone_list(pstate, "library")
    if not isinstance(zlist, list) or len(zlist) <= 1:
        return list(zlist) if isinstance(zlist, list) else []
    digest = hashlib.sha256(
        f"{seat}:{seed_material}:{','.join(zlist)}".encode("utf-8")
    ).hexdigest()
    rng = random.Random(int(digest[:16], 16))
    rng.shuffle(zlist)
    return list(zlist)


def _card_is_indestructible(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("indestructible")):
        return True
    kws = getattr(card, "keywords", None) or ()
    if any(str(k).casefold() == "indestructible" for k in kws):
        return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rkws = getattr(rec, "keywords", None) or ()
        if any(str(k).casefold() == "indestructible" for k in rkws):
            return True
    return False


def _card_is_targetable_by(host_or_query: Any, controller: str, card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("shroud")):
            return False
        if bool(ann.get("hexproof")) and _card_controller(card) != controller:
            return False
    kws = getattr(card, "keywords", None) or ()
    kw_lower = {str(k).casefold() for k in kws}
    if "shroud" in kw_lower:
        return False
    if "hexproof" in kw_lower and _card_controller(card) != controller:
        return False
    return True


def is_legal_target_land(
    host_or_query: Any,
    controller: str,
    card: Any,
) -> bool:
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if not is_land_card(host_or_query, card):
        return False
    return _card_is_targetable_by(host_or_query, controller, card)


def legal_target_land_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of legal land permanents on the battlefield."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_legal_target_land(host_or_query, controller, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def _remove_from_stack(state: Any, source_ref: str) -> None:
    if state is None or not source_ref:
        return
    stack = getattr(state, "stack", None)
    if isinstance(stack, list):
        kept = [
            entry
            for entry in stack
            if str(getattr(entry, "ref", "") or "") != source_ref
        ]
        if len(kept) != len(stack):
            stack[:] = kept


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_unexpected_results(
    sink: Any,
    intent: UnexpectedResultsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.controller
    ctrl_state = players.get(controller)
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)

    if intent.alternative_cost:
        raise SemanticNodeError(
            f"{UNEXPECTED_RESULTS_NAME}: cannot pay alternative cost "
            f"{intent.alternative_cost!r} when casting without paying mana cost"
        )

    shuffled = False
    if not intent.already_shuffled:
        _shuffle_library(
            state,
            controller,
            intent.shuffle_seed or intent.source_ref,
        )
        shuffled = True

    revealed_card = None
    if intent.revealed_card_ref:
        revealed_card = _card_by_ref(sink, intent.revealed_card_ref)
    if revealed_card is None:
        revealed_card = top_library_card_for(sink, controller)

    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_owner = _card_owner(source_card) if source_card is not None else controller

    revealed_ref = str(getattr(revealed_card, "ref", "") or "") if revealed_card else ""
    revealed_is_land = False
    cast_performed = False
    land_put_onto_battlefield = False
    spell_destination = "graveyard"
    touched_graveyard = True
    forced_x_value: int | None = None
    additional_costs = tuple(str(c) for c in intent.additional_costs if str(c))
    cannot_cast_reason = ""
    decision = str(intent.decision or "")

    if revealed_card is None:
        decision = "empty_library"
    elif is_land_card(sink, revealed_card):
        revealed_is_land = True
        if decision == "put_onto_battlefield":
            land_owner = _card_owner(revealed_card) or controller
            _ensure_card_in_zone(state, revealed_card, "battlefield", land_owner)
            revealed_card.controller = controller
            revealed_card.tapped = False
            if hasattr(revealed_card, "entered_battlefield_turn_sequence"):
                revealed_card.entered_battlefield_turn_sequence = turn_seq
            land_put_onto_battlefield = True
            # Ruling 2013-01-24: return directly from the stack to its owner's
            # hand; it does NOT touch any graveyard.
            spell_destination = "hand"
            touched_graveyard = False
            _remove_from_stack(state, intent.source_ref)
            if source_card is not None:
                _ensure_card_in_zone(state, source_card, "hand", source_owner)
        else:
            decision = "decline"
            # Ruling 2013-01-24: if you don't put the land onto the battlefield,
            # Unexpected Results goes to its owner's graveyard.
            spell_destination = "graveyard"
            touched_graveyard = True
            _remove_from_stack(state, intent.source_ref)
            if source_card is not None:
                _ensure_card_in_zone(state, source_card, "graveyard", source_owner)
    else:
        revealed_is_land = False
        has_x = card_has_x_in_mana_cost(sink, revealed_card)
        if has_x:
            if intent.chosen_x is not None and int(intent.chosen_x) != 0:
                raise SemanticNodeError(
                    f"{UNEXPECTED_RESULTS_NAME}: must choose 0 for {{X}} when casting "
                    "without paying its mana cost"
                )
            forced_x_value = 0

        if not intent.timing_ok:
            cannot_cast_reason = "timing_restriction"
        elif not intent.has_legal_targets:
            cannot_cast_reason = "no_legal_targets"
        elif not intent.mandatory_additional_costs_paid:
            cannot_cast_reason = "unpaid_mandatory_additional_cost"

        if decision == "cast" and not cannot_cast_reason:
            card_owner = _card_owner(revealed_card) or controller
            _ensure_card_in_zone(state, revealed_card, "stack", card_owner)
            revealed_card.controller = controller
            cast_performed = True
        else:
            if not decision:
                decision = "leave_on_top"
            elif decision == "cast" and cannot_cast_reason:
                decision = "leave_on_top"

        spell_destination = "graveyard"
        touched_graveyard = True
        _remove_from_stack(state, intent.source_ref)
        if source_card is not None:
            _ensure_card_in_zone(state, source_card, "graveyard", source_owner)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "shuffled": shuffled,
        "revealed_card_ref": revealed_ref,
        "revealed_is_land": revealed_is_land,
        "decision": decision,
        "cast_performed": cast_performed,
        "cast_without_paying_mana_cost": cast_performed,
        "ignores_type_timing": cast_performed,
        "forced_x_value": forced_x_value,
        "additional_costs": list(additional_costs),
        "alternative_costs_allowed": False,
        "cannot_cast_reason": cannot_cast_reason,
        "land_put_onto_battlefield": land_put_onto_battlefield,
        "spell_destination": spell_destination,
        "touched_graveyard": touched_graveyard,
    }
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, UNEXPECTED_RESULTS_STATS_KEY).append(
            dict(details)
        )
    summary = (
        f"{UNEXPECTED_RESULTS_NAME}: revealed {revealed_ref or 'none'}, "
        f"decision={decision}, spell_destination={spell_destination}"
    )
    _log_event(sink, controller, UNEXPECTED_RESULTS_EVENT, summary, details)
    return controller, details


def _execute_destroy_the_evidence(
    sink: Any,
    intent: DestroyTheEvidenceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.controller
    ctrl_state = players.get(controller)
    target_ref = str(intent.target_land_ref or "")
    target_card = _card_by_ref(sink, target_ref) if target_ref else None

    legal = (
        not intent.target_illegal
        and bool(intent.had_target)
        and target_card is not None
        and is_legal_target_land(sink, controller, target_card)
    )
    fizzled = not legal
    destroyed = False
    land_controller = ""
    revealed_refs: list[str] = []
    milled_refs: list[str] = []
    found_land_ref = ""
    emptied_library = False

    if not fizzled and target_card is not None:
        land_controller = _card_controller(target_card)
        target_owner = _card_owner(target_card) or land_controller
        if not _card_is_indestructible(sink, target_card):
            _ensure_card_in_zone(state, target_card, "graveyard", target_owner)
            destroyed = True

        # Ruling 2012-10-01: its controller reveals cards from the top of
        # their library until they reveal a land card, then puts those cards
        # into their graveyard (all cards if no land exists in library).
        land_ctrl_state = players.get(land_controller)
        lib = _player_zone_list(land_ctrl_state, "library")
        revealed_cards: list[Any] = []
        found_land = False
        if isinstance(lib, list):
            while lib:
                top_oid = lib.pop()
                top_card = _card_by_object_id(state, top_oid)
                if top_card is None:
                    continue
                revealed_cards.append(top_card)
                top_ref = str(getattr(top_card, "ref", "") or top_oid)
                revealed_refs.append(top_ref)
                if is_land_card(sink, top_card):
                    found_land = True
                    found_land_ref = top_ref
                    break
            if not found_land:
                emptied_library = True

        for card in revealed_cards:
            card_owner = _card_owner(card) or land_controller
            _ensure_card_in_zone(state, card, "graveyard", card_owner)
            milled_refs.append(str(getattr(card, "ref", "") or getattr(card, "object_id", "")))

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "target_land_ref": target_ref,
        "land_controller": land_controller,
        "fizzled": fizzled,
        "destroyed": destroyed,
        "revealed_refs": revealed_refs,
        "milled_refs": milled_refs,
        "found_land_ref": found_land_ref,
        "emptied_library": emptied_library,
    }
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, DESTROY_THE_EVIDENCE_STATS_KEY).append(
            dict(details)
        )
    summary = (
        f"{DESTROY_THE_EVIDENCE_NAME}: fizzled (illegal target land)"
        if fizzled
        else (
            f"{DESTROY_THE_EVIDENCE_NAME}: target={target_ref} destroyed={destroyed}, "
            f"{land_controller} milled {len(milled_refs)} card(s)"
        )
    )
    _log_event(sink, controller, DESTROY_THE_EVIDENCE_EVENT, summary, details)
    return controller, details


def execute_shuffle_top_free_cast_and_land_destroy_mill_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, UnexpectedResultsIntent):
        return _execute_unexpected_results(sink, intent)
    if isinstance(intent, DestroyTheEvidenceIntent):
        return _execute_destroy_the_evidence(sink, intent)
    raise TypeError(
        "Unsupported shuffle_top_free_cast_and_land_destroy_mill intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_shuffle_top_free_cast_and_land_destroy_mill_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == UNEXPECTED_RESULTS_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "revealed_card_ref",
                "decision",
                "already_shuffled",
                "shuffle_seed",
                "timing_ok",
                "has_legal_targets",
                "mandatory_additional_costs_paid",
                "additional_costs",
                "alternative_cost",
                "chosen_x",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    elif op == DESTROY_THE_EVIDENCE_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("target_land_ref", "had_target", "target_illegal"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_land_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_land_ref"] = str(item_targets[0])
    return bound


__all__: Sequence[str] = (
    "DESTROY_THE_EVIDENCE_CAPABILITY",
    "DESTROY_THE_EVIDENCE_EVENT",
    "DESTROY_THE_EVIDENCE_HANDLER_ID",
    "DESTROY_THE_EVIDENCE_NAME",
    "DESTROY_THE_EVIDENCE_OP",
    "DESTROY_THE_EVIDENCE_ORACLE_ID",
    "DESTROY_THE_EVIDENCE_STATS_KEY",
    "DESTROY_THE_EVIDENCE_TEMPLATE_ID",
    "DestroyTheEvidenceIntent",
    "SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_INTENT_TYPES",
    "SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_OPS",
    "UNEXPECTED_RESULTS_CAPABILITY",
    "UNEXPECTED_RESULTS_EVENT",
    "UNEXPECTED_RESULTS_HANDLER_ID",
    "UNEXPECTED_RESULTS_NAME",
    "UNEXPECTED_RESULTS_OP",
    "UNEXPECTED_RESULTS_ORACLE_ID",
    "UNEXPECTED_RESULTS_STATS_KEY",
    "UNEXPECTED_RESULTS_TEMPLATE_ID",
    "UnexpectedResultsIntent",
    "bind_shuffle_top_free_cast_and_land_destroy_mill_effect",
    "card_has_x_in_mana_cost",
    "execute_shuffle_top_free_cast_and_land_destroy_mill_intent",
    "is_land_card",
    "is_legal_target_land",
    "legal_target_land_refs",
    "library_object_ids_for",
    "top_library_card_for",
)
