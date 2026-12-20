"""Semantic runtime handlers for Warriors' Lesson (grant up to two target
creatures you control 'Whenever this creature deals combat damage to a player,
draw a card.' until end of turn) and Into the Wilds (at the beginning of your
upkeep, look at the top card of your library; if it's a land card, you may put
it onto the battlefield).
"""
from __future__ import annotations

from dataclasses import dataclass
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

WARRIORS_LESSON_NAME = "Warriors' Lesson"
WARRIORS_LESSON_ORACLE_ID = "1d4605c0-47c5-4561-ab53-9cff677330aa"
WARRIORS_LESSON_TEMPLATE_ID = "warriors-lesson-up-to-two-combat-damage-draw-v1"
WARRIORS_LESSON_OP = "warriors_lesson_grant_combat_damage_draw"
WARRIORS_LESSON_HANDLER_ID = "choice.combat_damage_draw.warriors_lesson.v1"
WARRIORS_LESSON_CAPABILITY = (
    "spell.grant_up_to_two_creatures_combat_damage_draw_eot"
)
WARRIORS_LESSON_EVENT = "combat_damage_draw.warriors_lesson.resolved"
WARRIORS_LESSON_TRIGGER_EVENT = "combat_damage_draw.warriors_lesson.triggered"
WARRIORS_LESSON_STATS_KEY = "warriors_lesson_records"
WARRIORS_LESSON_GRANTED_KEY = "warriors_lesson_combat_damage_draw_grants"
WARRIORS_LESSON_ABILITY_TEXT = (
    "Whenever this creature deals combat damage to a player, draw a card."
)
WARRIORS_LESSON_MAX_TARGETS = 2

INTO_THE_WILDS_NAME = "Into the Wilds"
INTO_THE_WILDS_ORACLE_ID = "70d6cd9c-6311-4d8e-b74a-8edc11d1c05e"
INTO_THE_WILDS_TEMPLATE_ID = "into-the-wilds-upkeep-top-land-to-battlefield-v1"
INTO_THE_WILDS_OP = "into_the_wilds_upkeep_top_land"
INTO_THE_WILDS_HANDLER_ID = "choice.upkeep_top_land.into_the_wilds.v1"
INTO_THE_WILDS_CAPABILITY = (
    "trigger.upkeep_look_top_may_put_land_onto_battlefield"
)
INTO_THE_WILDS_EVENT = "upkeep_top_land.into_the_wilds.resolved"
INTO_THE_WILDS_STATS_KEY = "into_the_wilds_records"

COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_OPS: frozenset[str] = frozenset(
    {
        WARRIORS_LESSON_OP,
        INTO_THE_WILDS_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WarriorsLessonIntent:
    """Intent for Warriors' Lesson: until end of turn, up to two target
    creatures you control each gain 'Whenever this creature deals combat damage
    to a player, draw a card.'
    """

    controller: str
    source_ref: str
    target_refs: tuple[str, ...] = ()
    had_targets: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class IntoTheWildsIntent:
    """Intent for Into the Wilds: at the beginning of your upkeep, look at the
    top card of your library. If it's a land card, you may put it onto the
    battlefield (does not count as playing a land; otherwise stays on top).
    """

    controller: str
    source_ref: str
    top_card_ref: str = ""
    put_onto_battlefield: bool = False
    active_player: str = ""
    turn_sequence: int | None = None


COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_INTENT_TYPES: tuple[type[Any], ...] = (
    WarriorsLessonIntent,
    IntoTheWildsIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, zone, and turn helpers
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


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def is_land_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "land" in types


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


def _player_zone_list(pstate: Any, zone_name: str) -> list[Any] | None:
    """Return the mutable zone list for ``zone_name``, preferring
    ``PlayerState.zones[zone_name]`` over legacy list attributes.
    """
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        z = zones.get(zone_name)
        if isinstance(z, list):
            return z
    attr = getattr(pstate, zone_name, None)
    if isinstance(attr, list):
        return attr
    return None


def _has_shroud(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "shroud", False)):
        return True
    kw = getattr(card, "keywords", None)
    if isinstance(kw, (set, frozenset, list, tuple)):
        if any(str(k).casefold() == "shroud" for k in kw):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("shroud")):
            return True
        ann_kw = ann.get("keywords") or ()
        if any(str(k).casefold() == "shroud" for k in ann_kw):
            return True
    return False


def is_legal_warriors_lesson_target(
    host_or_query: Any,
    controller: str,
    card: Any,
) -> bool:
    """A legal target for Warriors' Lesson is a creature on the battlefield
    currently controlled by ``controller`` without shroud (hexproof does not
    prevent its controller from targeting it).
    """
    if not controller or card is None:
        return False
    if not is_creature_on_battlefield(host_or_query, card):
        return False
    if _card_controller(card) != controller:
        return False
    if _has_shroud(card):
        return False
    return True


def legal_controlled_creature_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of creatures you control that are legal targets for
    Warriors' Lesson.
    """
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_legal_warriors_lesson_target(host_or_query, controller, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def _find_card_by_id_or_ref(state: Any, host_or_query: Any, ident: Any) -> Any:
    if ident is None:
        return None
    if not isinstance(ident, str):
        return ident
    cards = getattr(state, "cards", None) if state is not None else None
    if isinstance(cards, Mapping) and ident in cards:
        return cards[ident]
    card = _card_by_ref(host_or_query, ident)
    if card is not None:
        return card
    for candidate in _iter_state_cards(host_or_query):
        if str(getattr(candidate, "object_id", "") or "") == ident:
            return candidate
        if str(getattr(candidate, "ref", "") or "") == ident:
            return candidate
    return None


def top_library_card_for(host_or_query: Any, seat: str) -> Any | None:
    """Return the top card of ``seat``'s library without mutating any zone.

    Uses ``PlayerState.zones["library"][-1]`` (top of library convention in
    ``PlayerState``), falling back to ``player.library`` if present.
    """
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    pstate = (getattr(state, "players", None) or {}).get(seat)
    lib_list = _player_zone_list(pstate, "library")
    if lib_list:
        return _find_card_by_id_or_ref(state, host_or_query, lib_list[-1])
    # Fallback scan for minimal stubs without a library list
    if lib_list is None:
        for card in reversed(_iter_state_cards(host_or_query)):
            if (
                str(getattr(card, "zone", "") or "") == "library"
                and _card_owner(card) == seat
            ):
                return card
    return None


def _draw_one_card(state: Any, host_or_query: Any, seat: str) -> str | None:
    """Draw the top card of ``seat``'s library into ``seat``'s hand.

    Returns the drawn card's ref, or ``None`` if the library is empty.
    """
    if state is None or not seat:
        return None
    pstate = (getattr(state, "players", None) or {}).get(seat)
    lib_list = _player_zone_list(pstate, "library")
    hand_list = _player_zone_list(pstate, "hand")
    card = None
    if lib_list is not None:
        if not lib_list:
            return None
        top_ident = lib_list.pop()
        card = _find_card_by_id_or_ref(state, host_or_query, top_ident)
    else:
        card = top_library_card_for(host_or_query, seat)
        if card is None:
            return None
    if card is None:
        return None
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or oid)
    card.zone = "hand"
    if hand_list is not None:
        entry = oid or ref
        if entry and entry not in hand_list:
            hand_list.append(entry)
    return ref


def _move_top_land_to_battlefield(
    state: Any,
    host_or_query: Any,
    controller: str,
    card: Any,
) -> None:
    """Put ``card`` from the top of ``controller``'s library onto the
    battlefield under ``controller``'s control. Does NOT count as playing a land.
    """
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or oid)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    lib_list = _player_zone_list(pstate, "library")
    if lib_list is not None:
        if oid and oid in lib_list:
            lib_list.remove(oid)
        elif ref and ref in lib_list:
            lib_list.remove(ref)
        elif card in lib_list:
            lib_list.remove(card)
    if oid:
        _remove_from_all_zones(state, oid)
    card.zone = "battlefield"
    card.controller = controller
    bf_list = _player_zone_list(pstate, "battlefield")
    if bf_list is not None:
        entry = oid or ref
        if entry and entry not in bf_list:
            bf_list.append(entry)
    global_bf = getattr(state, "battlefield", None)
    if isinstance(global_bf, list):
        entry = oid or ref
        if entry and entry not in global_bf:
            global_bf.append(entry)


# ---------------------------------------------------------------------------
# Warriors' Lesson grant queries & trigger resolution
# ---------------------------------------------------------------------------


def warriors_lesson_grant_count_for_turn(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> int:
    """Return the number of Warriors' Lesson combat-damage draw triggers
    granted to ``card`` for the given turn (0 if none or expired).
    """
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return 0
    ref = str(getattr(card, "ref", "") or "")
    if not ref:
        return 0
    turn_seq = _current_turn_sequence(host_or_query, turn_sequence)
    turn_key = str(turn_seq)
    total = 0
    state = _resolve_state(host_or_query)
    if state is not None:
        for pstate in (getattr(state, "players", None) or {}).values():
            stats = getattr(pstate, "stats", None) or {}
            by_turn = stats.get(WARRIORS_LESSON_GRANTED_KEY)
            if isinstance(by_turn, Mapping):
                counts = by_turn.get(turn_key)
                if isinstance(counts, Mapping):
                    total += int(counts.get(ref, 0) or 0)
    if total > 0:
        return total
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        by_turn = ann.get(WARRIORS_LESSON_GRANTED_KEY)
        if isinstance(by_turn, Mapping):
            return int(by_turn.get(turn_key, 0) or 0)
    return 0


def has_warriors_lesson_combat_damage_draw(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> bool:
    return (
        warriors_lesson_grant_count_for_turn(
            host_or_query, card, turn_sequence=turn_sequence
        )
        > 0
    )


def resolve_warriors_lesson_combat_damage_draw(
    sink: Any,
    creature_ref: str,
    damaged_player: str,
    amount: int,
    *,
    is_combat_damage: bool = True,
    turn_sequence: int | None = None,
) -> dict[str, Any]:
    """Resolve Warriors' Lesson's granted trigger when ``creature_ref`` deals
    damage. Draws one card per granted instance only if ``is_combat_damage`` is
    True, ``amount > 0``, ``damaged_player`` is non-empty, and the creature has
    an active grant on ``turn_sequence``.
    """
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink, turn_sequence)
    card = _card_by_ref(sink, creature_ref)
    grant_count = warriors_lesson_grant_count_for_turn(
        sink, card, turn_sequence=turn_seq
    )
    controller = _card_controller(card) if card is not None else ""
    triggered = (
        card is not None
        and grant_count > 0
        and bool(is_combat_damage)
        and int(amount) > 0
        and bool(damaged_player)
    )
    drawn_refs: list[str] = []
    attempted_empty_library = False
    if triggered and controller:
        for _ in range(grant_count):
            drawn = _draw_one_card(state, sink, controller)
            if drawn is not None:
                drawn_refs.append(drawn)
            else:
                attempted_empty_library = True
    details: dict[str, Any] = {
        "creature_ref": creature_ref,
        "controller": controller,
        "damaged_player": str(damaged_player or ""),
        "damage_amount": int(amount),
        "is_combat_damage": bool(is_combat_damage),
        "turn_sequence": turn_seq,
        "grant_count": grant_count,
        "triggered": triggered,
        "drawn_refs": drawn_refs,
        "cards_drawn": len(drawn_refs),
        "attempted_empty_library": attempted_empty_library,
    }
    if triggered:
        _log_event(
            sink,
            controller,
            WARRIORS_LESSON_TRIGGER_EVENT,
            (
                f"{WARRIORS_LESSON_NAME}: {creature_ref} dealt {int(amount)} "
                f"combat damage to {damaged_player}; {controller} drew "
                f"{len(drawn_refs)} card(s)"
            ),
            details,
        )
    return details


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_warriors_lesson(
    sink: Any,
    intent: WarriorsLessonIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    turn_key = str(turn_seq)

    # Deduplicate while preserving order.
    requested_refs: list[str] = []
    for ref in intent.target_refs:
        ref_s = str(ref or "")
        if ref_s and ref_s not in requested_refs:
            requested_refs.append(ref_s)
    if len(requested_refs) > WARRIORS_LESSON_MAX_TARGETS:
        raise SemanticNodeError(
            f"{WARRIORS_LESSON_NAME}: at most {WARRIORS_LESSON_MAX_TARGETS} "
            f"targets allowed (got {len(requested_refs)})"
        )

    had_targets = bool(intent.had_targets or requested_refs)
    legal_refs: list[str] = []
    illegal_refs: list[str] = []
    for ref_s in requested_refs:
        card = _card_by_ref(sink, ref_s)
        if is_legal_warriors_lesson_target(sink, intent.controller, card):
            legal_refs.append(ref_s)
        else:
            illegal_refs.append(ref_s)

    # CR 608.2b: if the spell had targets and all are now illegal, it fizzles.
    # Choosing 0 targets for "up to two" resolves normally with no effect.
    fizzled = had_targets and not legal_refs

    ctrl_state = players.get(intent.controller)
    granted_refs: list[str] = []
    if not fizzled and legal_refs:
        if ctrl_state is not None:
            stats = getattr(ctrl_state, "stats", None)
            if not isinstance(stats, dict):
                stats = {}
                ctrl_state.stats = stats
            by_turn = dict(stats.get(WARRIORS_LESSON_GRANTED_KEY) or {})
            counts = dict(by_turn.get(turn_key) or {})
            for ref_s in legal_refs:
                counts[ref_s] = int(counts.get(ref_s, 0) or 0) + 1
                granted_refs.append(ref_s)
            by_turn[turn_key] = counts
            stats[WARRIORS_LESSON_GRANTED_KEY] = by_turn
        for ref_s in legal_refs:
            card = _card_by_ref(sink, ref_s)
            if card is not None:
                ann = getattr(card, "annotations", None)
                if not isinstance(ann, dict):
                    ann = dict(ann) if isinstance(ann, Mapping) else {}
                    card.annotations = ann
                card_by_turn = dict(ann.get(WARRIORS_LESSON_GRANTED_KEY) or {})
                card_by_turn[turn_key] = int(card_by_turn.get(turn_key, 0) or 0) + 1
                ann[WARRIORS_LESSON_GRANTED_KEY] = card_by_turn
                ann["warriors_lesson_until_eot_turn"] = turn_seq
                if ctrl_state is None:
                    granted_refs.append(ref_s)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "requested_target_refs": requested_refs,
        "granted_refs": granted_refs,
        "illegal_target_refs": illegal_refs,
        "had_targets": had_targets,
        "fizzled": fizzled,
        "granted_ability": WARRIORS_LESSON_ABILITY_TEXT,
        "turn_sequence": turn_seq,
    }
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, WARRIORS_LESSON_STATS_KEY).append(dict(details))
    summary = (
        f"{WARRIORS_LESSON_NAME}: fizzled (all targets illegal)"
        if fizzled
        else (
            f"{WARRIORS_LESSON_NAME}: granted combat-damage draw trigger to "
            f"{len(granted_refs)} creature(s) until end of turn"
        )
    )
    _log_event(sink, intent.controller, WARRIORS_LESSON_EVENT, summary, details)
    return intent.controller, details


def _execute_into_the_wilds(
    sink: Any,
    intent: IntoTheWildsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)

    active_player = str(
        intent.active_player or getattr(state, "active_player", "") or ""
    )
    wrong_turn = bool(active_player and active_player != intent.controller)

    top_card = None if wrong_turn else top_library_card_for(sink, intent.controller)
    top_found = top_card is not None
    actual_top_ref = str(getattr(top_card, "ref", "") or "") if top_card is not None else ""
    is_land = is_land_card(sink, top_card) if top_card is not None else False
    put_onto_bf = False
    stayed_on_top = False

    if not wrong_turn and top_card is not None:
        matches_expected = (
            not intent.top_card_ref or actual_top_ref == intent.top_card_ref
        )
        if is_land and bool(intent.put_onto_battlefield) and matches_expected:
            # Ruling 1 (2013-07-01): does NOT count as playing a land.
            _move_top_land_to_battlefield(state, sink, intent.controller, top_card)
            put_onto_bf = True
        else:
            # Ruling 2 (2013-07-01): non-land or declined land stays on top.
            stayed_on_top = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "active_player": active_player,
        "wrong_turn": wrong_turn,
        "top_card_found": top_found,
        "is_land": is_land,
        "put_onto_battlefield": put_onto_bf,
        "stayed_on_top": stayed_on_top,
        "counts_as_land_play": False,
        "revealed_to_opponents": False,
        "turn_sequence": turn_seq,
    }
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, INTO_THE_WILDS_STATS_KEY).append(dict(details))
    if wrong_turn:
        summary = f"{INTO_THE_WILDS_NAME}: ignored (not controller's upkeep)"
    elif not top_found:
        summary = f"{INTO_THE_WILDS_NAME}: library empty"
    elif put_onto_bf:
        summary = (
            f"{INTO_THE_WILDS_NAME}: {intent.controller} put a land card from top "
            "of library onto the battlefield (does not count as playing a land)"
        )
    elif is_land:
        summary = (
            f"{INTO_THE_WILDS_NAME}: {intent.controller} declined to put top land "
            "onto the battlefield (left on top)"
        )
    else:
        summary = (
            f"{INTO_THE_WILDS_NAME}: {intent.controller} looked at top card "
            "(not a land; left on top)"
        )
    # Public event log deliberately omits the card identity (private look).
    _log_event(sink, intent.controller, INTO_THE_WILDS_EVENT, summary, details)
    return intent.controller, details


def execute_combat_damage_draw_and_upkeep_top_land_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WarriorsLessonIntent):
        return _execute_warriors_lesson(sink, intent)
    if isinstance(intent, IntoTheWildsIntent):
        return _execute_into_the_wilds(sink, intent)
    raise TypeError(
        "Unsupported combat_damage_draw_and_upkeep_top_land intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_combat_damage_draw_and_upkeep_top_land_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == WARRIORS_LESSON_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_refs",
                "targets_explicit",
                "had_targets",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_refs" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_refs"] = tuple(str(t) for t in item_targets if t)
                bound.setdefault("had_targets", True)
    elif op == INTO_THE_WILDS_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "top_card_ref",
                "put_onto_battlefield",
                "active_player",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_INTENT_TYPES",
    "COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_OPS",
    "INTO_THE_WILDS_CAPABILITY",
    "INTO_THE_WILDS_EVENT",
    "INTO_THE_WILDS_HANDLER_ID",
    "INTO_THE_WILDS_NAME",
    "INTO_THE_WILDS_OP",
    "INTO_THE_WILDS_ORACLE_ID",
    "INTO_THE_WILDS_STATS_KEY",
    "INTO_THE_WILDS_TEMPLATE_ID",
    "IntoTheWildsIntent",
    "WARRIORS_LESSON_ABILITY_TEXT",
    "WARRIORS_LESSON_CAPABILITY",
    "WARRIORS_LESSON_EVENT",
    "WARRIORS_LESSON_GRANTED_KEY",
    "WARRIORS_LESSON_HANDLER_ID",
    "WARRIORS_LESSON_MAX_TARGETS",
    "WARRIORS_LESSON_NAME",
    "WARRIORS_LESSON_OP",
    "WARRIORS_LESSON_ORACLE_ID",
    "WARRIORS_LESSON_STATS_KEY",
    "WARRIORS_LESSON_TEMPLATE_ID",
    "WARRIORS_LESSON_TRIGGER_EVENT",
    "WarriorsLessonIntent",
    "bind_combat_damage_draw_and_upkeep_top_land_effect",
    "execute_combat_damage_draw_and_upkeep_top_land_intent",
    "has_warriors_lesson_combat_damage_draw",
    "is_creature_on_battlefield",
    "is_land_card",
    "is_legal_warriors_lesson_target",
    "legal_controlled_creature_refs",
    "resolve_warriors_lesson_combat_damage_draw",
    "top_library_card_for",
    "warriors_lesson_grant_count_for_turn",
)
