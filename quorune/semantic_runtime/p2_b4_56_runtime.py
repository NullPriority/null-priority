"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-176`` (``p2-b4-56``).

Cards covered:
1. Tempt with Reflections (``76c142ef-0f07-4215-8d11-d25f7114c70d``)
   - ``Tempting offer — Choose target creature you control. Create a token
     that's a copy of that creature. Each opponent may create a token that's a
     copy of that creature. For each opponent who does, create a token that's a
     copy of that creature.``

2. Widespread Panic (``853a3c2b-3d37-453a-8a77-4d90bd3a1cb7``)
   - ``Whenever a spell or ability causes its controller to shuffle their
     library, that player puts a card from their hand on top of their
     library.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TEMPT_WITH_REFLECTIONS_ORACLE_ID = "76c142ef-0f07-4215-8d11-d25f7114c70d"
TEMPT_WITH_REFLECTIONS_NAME = "Tempt with Reflections"
TEMPT_WITH_REFLECTIONS_CAPABILITY = "spell.tempt_with_reflections.tempting_offer_token_copy"
TEMPT_WITH_REFLECTIONS_TEMPLATE_ID = "p2-b4-56-tempt-with-reflections-v1"
TEMPT_WITH_REFLECTIONS_OP = "p2_b4_56_tempt_with_reflections"
TEMPT_WITH_REFLECTIONS_HANDLER_ID = "choice.p2_b4_56.tempt_with_reflections.v1"
TEMPT_WITH_REFLECTIONS_RESOLVED_EVENT = "p2.b4_56.tempt_with_reflections.resolved"
TEMPT_WITH_REFLECTIONS_FIZZLED_EVENT = "p2.b4_56.tempt_with_reflections.fizzled"
TEMPT_WITH_REFLECTIONS_STATS_KEY = "p2_b4_56_tempt_with_reflections"

WIDESPREAD_PANIC_ORACLE_ID = "853a3c2b-3d37-453a-8a77-4d90bd3a1cb7"
WIDESPREAD_PANIC_NAME = "Widespread Panic"
WIDESPREAD_PANIC_CAPABILITY = "trigger.shuffle.widespread_panic_hand_to_top"
WIDESPREAD_PANIC_TEMPLATE_ID = "p2-b4-56-widespread-panic-v1"
WIDESPREAD_PANIC_OP = "p2_b4_56_widespread_panic"
WIDESPREAD_PANIC_HANDLER_ID = "choice.p2_b4_56.widespread_panic.v1"
WIDESPREAD_PANIC_RESOLVED_EVENT = "p2.b4_56.widespread_panic.resolved"
WIDESPREAD_PANIC_SKIPPED_EVENT = "p2.b4_56.widespread_panic.skipped"
WIDESPREAD_PANIC_STATS_KEY = "p2_b4_56_widespread_panic"

P2_B4_56_ORACLE_IDS: dict[str, str] = {
    TEMPT_WITH_REFLECTIONS_NAME: TEMPT_WITH_REFLECTIONS_ORACLE_ID,
    WIDESPREAD_PANIC_NAME: WIDESPREAD_PANIC_ORACLE_ID,
}

P2_B4_56_OPS: frozenset[str] = frozenset(
    {
        TEMPT_WITH_REFLECTIONS_OP,
        WIDESPREAD_PANIC_OP,
    }
)

_SPELL_OR_ABILITY_CAUSES: frozenset[str] = frozenset(
    {
        "spell",
        "ability",
        "activated_ability",
        "triggered_ability",
        "mana_ability",
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    db = getattr(host_or_query, "card_db", None) or getattr(host_or_query, "db", None)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    for fn_name, arg in (
        ("lookup", name),
        ("by_oracle_id", oracle_id),
        ("get_by_oracle_id", oracle_id),
        ("by_name", name),
        ("get", name),
    ):
        if not arg:
            continue
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                rec = fn(arg)
                if rec is not None:
                    return rec
            except Exception:
                continue
    return None


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    created: list[dict[str, Any]] = []
    stats[key] = created
    return created


def _emit_event(sink: Any, event_code: str, summary: str, payload: dict[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        actor = str(payload.get("controller") or payload.get("player") or "")
        try:
            log_fn(actor, event_code, summary, dict(payload))
            return
        except Exception:
            pass
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(event_code, dict(payload))
            return
        except TypeError:
            pass
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        turn_seq = int(payload.get("turn_sequence") or _current_turn_sequence(sink))
        actor = str(payload.get("controller") or payload.get("player") or "") or None
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=turn_seq,
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=event_code,
                summary=summary,
                details=dict(payload),
            )
        )


def _card_type_line(host_or_query: Any, card: Any) -> str:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("type_line"):
            return str(copied["type_line"])
        if anns.get("type_line"):
            return str(anns["type_line"])
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("is_creature") is True:
        return True
    return False


def _card_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("colors") is not None:
            return tuple(str(c).upper() for c in copied["colors"] if str(c).strip())
        if anns.get("colors") is not None:
            raw = anns["colors"]
            if isinstance(raw, (list, tuple, set, frozenset)):
                return tuple(str(c).upper() for c in raw if str(c).strip())
            if isinstance(raw, str) and raw.strip():
                return tuple(ch for ch in raw.upper() if ch in "WUBRG")
    raw_colors = getattr(card, "colors", None)
    if raw_colors is not None:
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return tuple(str(c).upper() for c in raw_colors if str(c).strip())
        if isinstance(raw_colors, str) and raw_colors.strip():
            return tuple(ch for ch in raw_colors.upper() if ch in "WUBRG")
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_colors = getattr(rec, "colors", None)
        if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
            return tuple(str(c).upper() for c in rec_colors if str(c).strip())
        mana_cost = str(getattr(rec, "mana_cost", "") or "")
    else:
        mana_cost = str(getattr(card, "mana_cost", "") or "")
    found: list[str] = []
    for ch in mana_cost.upper():
        if ch in "WUBRG" and ch not in found:
            found.append(ch)
    return tuple(found)


def _active_seat(state: Any, fallback: str = "") -> str:
    for attr in ("active_player", "active_seat"):
        val = getattr(state, attr, None)
        if isinstance(val, str) and val:
            return val
    turn_order = getattr(state, "turn_order", None)
    if turn_order:
        return str(turn_order[0])
    return fallback


def _ordered_opponents(state: Any, controller: str) -> tuple[str, ...]:
    """Return active opponents of ``controller`` in APNAP turn order (CR 101.4)."""
    players = getattr(state, "players", None) or {}
    raw_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not raw_order:
        return ()
    active = _active_seat(state, controller)
    if active not in raw_order:
        active = raw_order[0]
    ordered = apnap_order(raw_order, active)
    result: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        pstate = players.get(seat)
        if pstate is None:
            continue
        if getattr(pstate, "in_game", True) is False:
            continue
        result.append(seat)
    return tuple(result)


def _next_token_seq(state: Any) -> int:
    seq = int(getattr(state, "_p2_b4_56_token_seq", 0) or 0) + 1
    try:
        setattr(state, "_p2_b4_56_token_seq", seq)
    except Exception:
        pass
    return seq


def _build_token_copy_profile(host_or_query: Any, target: Any) -> dict[str, Any]:
    """Snapshot copiable values of ``target`` for a token copy (CR 707.2)."""
    anns = getattr(target, "annotations", None)
    existing_copy = anns.get("copied_characteristics") if isinstance(anns, Mapping) else None
    if isinstance(existing_copy, Mapping):
        profile = dict(existing_copy)
        profile["is_token"] = True
        return profile

    rec = _lookup_card_record(host_or_query, target)
    name = str(
        getattr(target, "printed_name", None)
        or getattr(target, "name", None)
        or (getattr(rec, "name", None) if rec is not None else "")
        or ""
    )
    mana_cost = str(
        getattr(target, "mana_cost", None)
        or (anns.get("mana_cost") if isinstance(anns, Mapping) else None)
        or (getattr(rec, "mana_cost", None) if rec is not None else "")
        or ""
    )
    type_line = _card_type_line(host_or_query, target)
    power = (
        getattr(target, "power", None)
        if getattr(target, "power", None) is not None
        else (
            anns.get("power")
            if isinstance(anns, Mapping) and anns.get("power") is not None
            else (getattr(rec, "power", None) if rec is not None else None)
        )
    )
    toughness = (
        getattr(target, "toughness", None)
        if getattr(target, "toughness", None) is not None
        else (
            anns.get("toughness")
            if isinstance(anns, Mapping) and anns.get("toughness") is not None
            else (getattr(rec, "toughness", None) if rec is not None else None)
        )
    )
    oracle_text = str(
        getattr(target, "oracle_text", None)
        or (anns.get("oracle_text") if isinstance(anns, Mapping) else None)
        or (getattr(rec, "oracle_text", None) if rec is not None else "")
        or ""
    )
    colors = _card_colors(host_or_query, target)
    return {
        "name": name,
        "mana_cost": mana_cost,
        "type_line": type_line,
        "power": str(power) if power is not None else None,
        "toughness": str(toughness) if toughness is not None else None,
        "oracle_text": oracle_text,
        "colors": colors,
        "is_token": True,
    }


def _create_token_copy(
    sink: Any,
    target: Any,
    owner_controller: str,
    profile: Mapping[str, Any],
) -> Any:
    """Create a token copy of ``target`` on the battlefield under ``owner_controller``."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    seq = _next_token_seq(state)
    oid = f"tok-b4-56-{seq}"
    ref = f"tok-ref-b4-56-{seq}"
    oracle_id = str(getattr(target, "oracle_id", "") or TEMPT_WITH_REFLECTIONS_ORACLE_ID)
    printed_name = str(profile.get("name") or getattr(target, "printed_name", "Token Copy"))
    annotations: dict[str, Any] = {
        "is_token": True,
        "is_creature": True,
        "copied_characteristics": dict(profile),
        "copied_source_object_id": str(getattr(target, "object_id", "") or ""),
        "copied_source_ref": str(getattr(target, "ref", "") or ""),
        "type_line": str(profile.get("type_line") or ""),
        "colors": tuple(profile.get("colors") or ()),
    }
    if profile.get("power") is not None:
        annotations["power"] = profile["power"]
    if profile.get("toughness") is not None:
        annotations["toughness"] = profile["toughness"]
    if profile.get("mana_cost") is not None:
        annotations["mana_cost"] = profile["mana_cost"]
    if profile.get("oracle_text") is not None:
        annotations["oracle_text"] = profile["oracle_text"]

    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=annotations,
        zone="battlefield",
        owner=owner_controller,
        controller=owner_controller,
    )
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(owner_controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.setdefault("battlefield", [])
            if isinstance(bf, list) and oid not in bf:
                bf.append(oid)
    return token


def _zone_list(pstate: Any, zone_name: str) -> list[str] | None:
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    z = zones.get(zone_name)
    return z if isinstance(z, list) else None


def _hand_card_refs(host_or_query: Any, player: str) -> tuple[str, ...]:
    """Return refs of all cards currently in ``player``'s hand."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    pstate = players.get(player)
    refs: list[str] = []
    if pstate is not None:
        hand = _zone_list(pstate, "hand")
        if hand is not None:
            for entry in hand:
                card = _card_by_object_id_or_ref(state, str(entry))
                if card is not None and str(getattr(card, "zone", "") or "").lower() == "hand":
                    ref = str(getattr(card, "ref", "") or "")
                    if ref and ref not in refs:
                        refs.append(ref)
            return tuple(refs)
    for card in cards.values():
        if str(getattr(card, "zone", "") or "").lower() != "hand":
            continue
        owner = str(getattr(card, "owner", None) or getattr(card, "controller", "") or "")
        if owner == player:
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def _move_hand_card_to_top_of_library(sink: Any, player: str, card: Any) -> bool:
    """Move ``card`` from ``player``'s hand to the top of ``player``'s library.

    In Quorune, the top of a library zone list is index ``-1``.
    """
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    if str(getattr(card, "zone", "") or "").lower() != "hand":
        return False
    card_owner = str(getattr(card, "owner", None) or getattr(card, "controller", "") or "")
    if card_owner != player:
        return False

    moved = False
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            move_fn(oid, "library", controller=player)
            moved = str(getattr(card, "zone", "") or "").lower() == "library"
        except Exception:
            moved = False

    players = getattr(state, "players", None) or {}
    pstate = players.get(player)
    if pstate is not None:
        hand = _zone_list(pstate, "hand")
        lib = _zone_list(pstate, "library")
        if hand is not None and oid in hand:
            hand.remove(oid)
        if lib is not None:
            if oid in lib:
                lib.remove(oid)
            lib.append(oid)
            moved = True

    if not moved:
        setattr(card, "zone", "library")
        moved = True
    else:
        setattr(card, "zone", "library")
    return moved


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_targets_for_tempt_with_reflections(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def ordered_opponents_for_tempt_with_reflections(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return active opponents of ``controller`` in APNAP order (CR 101.4)."""
    return _ordered_opponents(_resolve_state(host_or_query), controller)


def widespread_panic_should_trigger(
    host_or_query: Any,
    source_controller: str,
    shuffling_player: str,
    *,
    cause_kind: str = "spell",
) -> bool:
    """Return True iff a spell or ability caused its controller to shuffle their library."""
    del host_or_query
    if str(cause_kind or "").lower() not in _SPELL_OR_ABILITY_CAUSES:
        return False
    if not source_controller or not shuffling_player:
        return False
    return source_controller == shuffling_player


def legal_cards_for_widespread_panic(
    host_or_query: Any,
    player: str,
) -> tuple[str, ...]:
    """Return refs of cards in ``player``'s hand eligible to be placed on top."""
    return _hand_card_refs(host_or_query, player)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TemptWithReflectionsIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    target_object_id: str
    accepted_opponents: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class WidespreadPanicIntent:
    controller: str
    source_ref: str
    source_object_id: str
    shuffling_player: str
    chosen_ref: str | None = None
    turn_sequence: int = 0


P2_B4_56_INTENT_TYPES = (
    TemptWithReflectionsIntent,
    WidespreadPanicIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_tempt_with_reflections(
    sink: Any,
    intent: TemptWithReflectionsIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    target = _card_by_object_id_or_ref(state, intent.target_object_id or intent.target_ref)

    # CR 608.2b: target must still be a creature on the battlefield under controller.
    if (
        target is None
        or not _on_battlefield(target)
        or (intent.target_object_id and str(getattr(target, "object_id", "")) != intent.target_object_id)
        or _card_controller(target) != intent.controller
        or not _is_creature_card(sink, target)
    ):
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "target_object_id": intent.target_object_id,
            "target_ref": intent.target_ref,
            "controller_token_ids": (),
            "opponent_token_ids": {},
            "accepted_opponents": (),
            "reason": "illegal_target",
            "turn_sequence": turn_seq,
        }
        _emit_event(
            sink,
            TEMPT_WITH_REFLECTIONS_FIZZLED_EVENT,
            f"{TEMPT_WITH_REFLECTIONS_NAME} fizzled due to illegal target.",
            payload,
        )
        return {"status": "fizzled", **payload}

    profile = _build_token_copy_profile(sink, target)
    controller_token_ids: list[str] = []
    opponent_token_ids: dict[str, str] = {}

    # 1. Controller's mandatory initial token copy.
    initial_token = _create_token_copy(sink, target, intent.controller, profile)
    controller_token_ids.append(str(initial_token.object_id))

    # 2. Each accepting opponent (in APNAP order) creates a token copy.
    active_opponents = set(_ordered_opponents(state, intent.controller))
    accepted_ordered = tuple(
        opp for opp in _ordered_opponents(state, intent.controller)
        if opp in set(intent.accepted_opponents) and opp in active_opponents
    )
    for opp in accepted_ordered:
        opp_token = _create_token_copy(sink, target, opp, profile)
        opponent_token_ids[opp] = str(opp_token.object_id)

    # 3. For each opponent who accepted, controller creates an additional token copy.
    for _ in accepted_ordered:
        bonus_token = _create_token_copy(sink, target, intent.controller, profile)
        controller_token_ids.append(str(bonus_token.object_id))

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, TEMPT_WITH_REFLECTIONS_STATS_KEY)
        records.append(
            {
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "target_object_id": str(getattr(target, "object_id", "")),
                "target_ref": str(getattr(target, "ref", "")),
                "copied_name": profile.get("name", ""),
                "controller_token_ids": tuple(controller_token_ids),
                "opponent_token_ids": dict(opponent_token_ids),
                "accepted_opponents": accepted_ordered,
                "turn_sequence": turn_seq,
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "target_object_id": str(getattr(target, "object_id", "")),
        "target_ref": str(getattr(target, "ref", "")),
        "copied_name": profile.get("name", ""),
        "controller_token_ids": tuple(controller_token_ids),
        "opponent_token_ids": dict(opponent_token_ids),
        "accepted_opponents": accepted_ordered,
        "turn_sequence": turn_seq,
    }
    _emit_event(
        sink,
        TEMPT_WITH_REFLECTIONS_RESOLVED_EVENT,
        f"{TEMPT_WITH_REFLECTIONS_NAME} created {len(controller_token_ids)} token(s) for {intent.controller} and {len(opponent_token_ids)} for opponents.",
        payload,
    )
    return {"status": "resolved", **payload}


def _execute_widespread_panic(
    sink: Any,
    intent: WidespreadPanicIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    shuffling_player = intent.shuffling_player

    hand_refs = _hand_card_refs(sink, shuffling_player)
    if not hand_refs:
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "shuffling_player": shuffling_player,
            "moved": False,
            "reason": "empty_hand",
            "turn_sequence": turn_seq,
        }
        _emit_event(
            sink,
            WIDESPREAD_PANIC_SKIPPED_EVENT,
            f"{WIDESPREAD_PANIC_NAME} skipped because {shuffling_player} has no cards in hand.",
            payload,
        )
        return {"status": "skipped", **payload}

    chosen_ref = intent.chosen_ref
    if not chosen_ref or chosen_ref not in hand_refs:
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "shuffling_player": shuffling_player,
            "moved": False,
            "reason": "invalid_card",
            "turn_sequence": turn_seq,
        }
        _emit_event(
            sink,
            WIDESPREAD_PANIC_SKIPPED_EVENT,
            f"{WIDESPREAD_PANIC_NAME} skipped due to invalid card choice.",
            payload,
        )
        return {"status": "skipped", **payload}

    card = _card_by_ref(state, chosen_ref)
    if card is None:
        return {
            "status": "skipped",
            "controller": intent.controller,
            "shuffling_player": shuffling_player,
            "moved": False,
            "reason": "missing_card",
            "turn_sequence": turn_seq,
        }

    moved = _move_hand_card_to_top_of_library(sink, shuffling_player, card)
    pstate = (getattr(state, "players", None) or {}).get(shuffling_player)
    if pstate is not None:
        records = _ensure_stats_list(pstate, WIDESPREAD_PANIC_STATS_KEY)
        records.append(
            {
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "shuffling_player": shuffling_player,
                "moved": moved,
                "turn_sequence": turn_seq,
            }
        )

    # Hidden information: do NOT include card name/oracle_id/ref in public event payload.
    payload = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "shuffling_player": shuffling_player,
        "moved": moved,
        "turn_sequence": turn_seq,
    }
    _emit_event(
        sink,
        WIDESPREAD_PANIC_RESOLVED_EVENT,
        f"{shuffling_player} put a card from their hand on top of their library for {WIDESPREAD_PANIC_NAME}.",
        payload,
    )
    return {"status": "resolved", **payload}


def execute_p2_b4_56_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, TemptWithReflectionsIntent):
        return _execute_tempt_with_reflections(sink, intent)
    if isinstance(intent, WidespreadPanicIntent):
        return _execute_widespread_panic(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_56 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_56_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_56_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or "")
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_oid:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    bound = dict(raw_effect)
    bound["player"] = controller
    bound["_source_object_id"] = source_oid
    bound["_source_ref"] = source_ref
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in (
            "target_ref",
            "target_object_id",
            "accepted_opponents",
            "opponent_decisions",
            "shuffling_player",
            "chosen_ref",
        ):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


__all__ = [
    "TEMPT_WITH_REFLECTIONS_ORACLE_ID",
    "TEMPT_WITH_REFLECTIONS_NAME",
    "TEMPT_WITH_REFLECTIONS_CAPABILITY",
    "TEMPT_WITH_REFLECTIONS_TEMPLATE_ID",
    "TEMPT_WITH_REFLECTIONS_OP",
    "TEMPT_WITH_REFLECTIONS_HANDLER_ID",
    "TEMPT_WITH_REFLECTIONS_RESOLVED_EVENT",
    "TEMPT_WITH_REFLECTIONS_FIZZLED_EVENT",
    "TEMPT_WITH_REFLECTIONS_STATS_KEY",
    "WIDESPREAD_PANIC_ORACLE_ID",
    "WIDESPREAD_PANIC_NAME",
    "WIDESPREAD_PANIC_CAPABILITY",
    "WIDESPREAD_PANIC_TEMPLATE_ID",
    "WIDESPREAD_PANIC_OP",
    "WIDESPREAD_PANIC_HANDLER_ID",
    "WIDESPREAD_PANIC_RESOLVED_EVENT",
    "WIDESPREAD_PANIC_SKIPPED_EVENT",
    "WIDESPREAD_PANIC_STATS_KEY",
    "P2_B4_56_ORACLE_IDS",
    "P2_B4_56_OPS",
    "P2_B4_56_INTENT_TYPES",
    "TemptWithReflectionsIntent",
    "WidespreadPanicIntent",
    "legal_targets_for_tempt_with_reflections",
    "ordered_opponents_for_tempt_with_reflections",
    "widespread_panic_should_trigger",
    "legal_cards_for_widespread_panic",
    "execute_p2_b4_56_intent",
    "bind_p2_b4_56_effect",
]
