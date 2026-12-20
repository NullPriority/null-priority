"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-233`` (``p2-b5-53``).

Cards covered:
1. Bison Whistle (``47e77918-13ec-47ce-9256-5a3b5bf8d315``)
   - ``{1}, {T}: Look at the top card of your library. If it's a Bison card,
     you may put it onto the battlefield. If it's a creature card, you may
     reveal it and put it into your hand. Otherwise, you may put it into your
     graveyard.``

2. Chong and Lily, Nomads (``faffc9fb-32b3-4015-8c3f-e6b45002c050``)
   - ``Whenever one or more Bards you control attack, choose one —
     • Put a lore counter on each of any number of target Sagas you control.
     • Creatures you control get +1/+0 until end of turn for each lore counter
       among Sagas you control.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BISON_WHISTLE_ORACLE_ID = "47e77918-13ec-47ce-9256-5a3b5bf8d315"
BISON_WHISTLE_NAME = "Bison Whistle"
BISON_WHISTLE_CAPABILITY = "activated.bison_whistle.look_top_bison_bf_creature_hand_else_gy"
BISON_WHISTLE_TEMPLATE_ID = "p2-b5-53-bison-whistle-v1"
BISON_WHISTLE_OP = "p2_b5_53_bison_whistle"
BISON_WHISTLE_HANDLER_ID = "choice.p2_b5_53.bison_whistle.v1"
BISON_WHISTLE_EVENT = "p2.b5_53.bison_whistle.resolved"

BISON_WHISTLE_DEST_BATTLEFIELD = "battlefield"
BISON_WHISTLE_DEST_HAND = "hand"
BISON_WHISTLE_DEST_GRAVEYARD = "graveyard"
BISON_WHISTLE_DEST_DECLINE = "decline"

CHONG_AND_LILY_ORACLE_ID = "faffc9fb-32b3-4015-8c3f-e6b45002c050"
CHONG_AND_LILY_NAME = "Chong and Lily, Nomads"
CHONG_AND_LILY_CAPABILITY = "trigger.attack.bards_modal_saga_lore_or_team_pump"
CHONG_AND_LILY_TEMPLATE_ID = "p2-b5-53-chong-and-lily-nomads-v1"
CHONG_AND_LILY_OP = "p2_b5_53_chong_and_lily_nomads"
CHONG_AND_LILY_SAGA_TARGETS_OP = "p2_b5_53_chong_and_lily_nomads_saga_targets"
CHONG_AND_LILY_HANDLER_ID = "choice.p2_b5_53.chong_and_lily_nomads.v1"
CHONG_AND_LILY_SAGA_TARGETS_HANDLER_ID = "choice.p2_b5_53.chong_and_lily_nomads_saga_targets.v1"
CHONG_AND_LILY_EVENT = "p2.b5_53.chong_and_lily_nomads.resolved"
CHONG_AND_LILY_LORE_EVENT = "p2.b5_53.chong_and_lily_nomads.lore_counter_added"

CHONG_AND_LILY_MODE_LORE = "put_lore_counters"
CHONG_AND_LILY_MODE_PUMP = "creatures_get_power_boost"
CHONG_AND_LILY_MODES: tuple[str, ...] = (
    CHONG_AND_LILY_MODE_LORE,
    CHONG_AND_LILY_MODE_PUMP,
)

P2_B5_53_ORACLE_IDS: dict[str, str] = {
    BISON_WHISTLE_NAME: BISON_WHISTLE_ORACLE_ID,
    CHONG_AND_LILY_NAME: CHONG_AND_LILY_ORACLE_ID,
}

P2_B5_53_OPS: frozenset[str] = frozenset(
    {
        BISON_WHISTLE_OP,
        CHONG_AND_LILY_OP,
        CHONG_AND_LILY_SAGA_TARGETS_OP,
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


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _resolve_card_db(host_or_query: Any) -> Any | None:
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            found = db.by_oracle_id(oracle_id)
            if found is not None:
                return found
        except Exception:
            pass
    name = str(getattr(card, "printed_name", "") or "")
    if name and hasattr(db, "lookup"):
        try:
            found = db.lookup(name)
            if found is not None:
                return found
        except Exception:
            pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = copied.get("type_line")
            if isinstance(ctl, str) and ctl:
                return ctl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_bison(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "bison" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(st).lower() == "bison" for st in subtypes):
                return True
    return False


def _is_saga(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "saga" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(st).lower() == "saga" for st in subtypes):
                return True
    return False


def _is_bard(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "bard" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(st).lower() == "bard" for st in subtypes):
                return True
    return False


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card(
    sink: Any,
    card: Any,
    destination_zone: str,
    *,
    controller: str,
) -> bool:
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id or not controller:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, destination_zone, controller=controller)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, card_owner)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    dst_pstate = players.get(controller)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.setdefault(destination_zone, [])
            if isinstance(dst_list, list) and object_id not in dst_list:
                dst_list.append(object_id)

    card.zone = destination_zone
    card.controller = controller
    if destination_zone != "battlefield":
        card.tapped = False
    return True


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def bison_whistle_top_card(host_or_query: Any, seat: str) -> Any | None:
    """Return the top card of ``seat``'s library (index ``-1``), or ``None``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return None
    top_id = str(library[-1])
    return _card_by_object_id_or_ref(state, top_id)


def bison_whistle_legal_destinations(
    host_or_query: Any,
    card: Any | None,
) -> tuple[str, ...]:
    """Return the legal destinations for ``card`` looked at by Bison Whistle.

    - Bison creature: ``("battlefield", "hand", "decline")``
    - Bison non-creature: ``("battlefield", "graveyard", "decline")``
    - Non-Bison creature: ``("hand", "decline")``
    - Non-Bison non-creature: ``("graveyard", "decline")``
    - Empty library (``None``): ``()``
    """
    if card is None:
        return ()
    is_bison = _is_bison(host_or_query, card)
    is_creature = _is_creature(host_or_query, card)
    options: list[str] = []
    if is_bison:
        options.append(BISON_WHISTLE_DEST_BATTLEFIELD)
    if is_creature:
        options.append(BISON_WHISTLE_DEST_HAND)
    else:
        options.append(BISON_WHISTLE_DEST_GRAVEYARD)
    options.append(BISON_WHISTLE_DEST_DECLINE)
    return tuple(options)


def legal_chong_and_lily_sagas(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of Sagas on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_saga(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def total_lore_counters_among_sagas(host_or_query: Any, seat: str) -> int:
    """Return the total number of lore counters on Sagas controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    total = 0
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if not _is_saga(host_or_query, card):
            continue
        counters = getattr(card, "counters", None)
        if isinstance(counters, Mapping):
            total += max(0, int(counters.get("lore", 0) or 0))
    return total


def bards_attacked_this_event(host_or_query: Any, seat: str, attacker_refs: Any = ()) -> bool:
    """Return True if at least one Bard controlled by ``seat`` is in ``attacker_refs``."""
    state = _resolve_state(host_or_query)
    for ref in attacker_refs or ():
        card = _card_by_object_id_or_ref(state, str(ref))
        if card is not None and _on_battlefield(card) and _card_controller(card) == seat:
            if _is_bard(host_or_query, card):
                return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BisonWhistleIntent:
    actor: str
    source_ref: str
    top_card_oid: str
    destination: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ChongAndLilyNomadsLoreIntent:
    actor: str
    source_ref: str
    saga_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ChongAndLilyNomadsPumpIntent:
    actor: str
    source_ref: str
    turn_sequence: int


P2_B5_53_INTENT_TYPES = (
    BisonWhistleIntent,
    ChongAndLilyNomadsLoreIntent,
    ChongAndLilyNomadsPumpIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_53_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_53_OPS:
        return None
    if raw_effect.get("p2_b5_53_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_53_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == BISON_WHISTLE_OP:
            if "destination" not in bound and "destination" in item_ctx:
                bound["destination"] = str(item_ctx.get("destination") or "")
        elif op in {CHONG_AND_LILY_OP, CHONG_AND_LILY_SAGA_TARGETS_OP}:
            for key in ("mode", "saga_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_bison_whistle(
    sink: Any,
    intent: BisonWhistleIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    dest = intent.destination
    top_card = bison_whistle_top_card(state, actor)

    moved = False
    revealed = False
    actual_dest = BISON_WHISTLE_DEST_DECLINE
    public_card_ref = ""

    if top_card is not None and (
        not intent.top_card_oid
        or str(getattr(top_card, "object_id", "")) == intent.top_card_oid
    ):
        legal = bison_whistle_legal_destinations(sink, top_card)
        if dest in legal:
            if dest == BISON_WHISTLE_DEST_BATTLEFIELD and _is_bison(sink, top_card):
                moved = _move_card(sink, top_card, "battlefield", controller=actor)
                if moved:
                    actual_dest = BISON_WHISTLE_DEST_BATTLEFIELD
                    public_card_ref = str(getattr(top_card, "ref", "") or "")
            elif dest == BISON_WHISTLE_DEST_HAND and _is_creature(sink, top_card):
                revealed = True
                moved = _move_card(sink, top_card, "hand", controller=actor)
                if moved:
                    actual_dest = BISON_WHISTLE_DEST_HAND
                    public_card_ref = str(getattr(top_card, "ref", "") or "")
            elif dest == BISON_WHISTLE_DEST_GRAVEYARD and not _is_creature(sink, top_card):
                moved = _move_card(
                    sink, top_card, "graveyard", controller=_card_owner(top_card)
                )
                if moved:
                    actual_dest = BISON_WHISTLE_DEST_GRAVEYARD
                    public_card_ref = str(getattr(top_card, "ref", "") or "")

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "destination": actual_dest,
        "moved": moved,
        "revealed": revealed,
        "turn_sequence": intent.turn_sequence,
    }
    if public_card_ref:
        details["card_ref"] = public_card_ref

    summary = (
        f"{BISON_WHISTLE_NAME}: moved top card to {actual_dest}"
        + (" (revealed)" if revealed else "")
        if moved
        else f"{BISON_WHISTLE_NAME}: left top card on library"
    )
    _log_event(sink, actor, BISON_WHISTLE_EVENT, summary, details)
    return actor, details


def _execute_chong_and_lily_lore(
    sink: Any,
    intent: ChongAndLilyNomadsLoreIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    updated: list[dict[str, Any]] = []

    for ref in intent.saga_refs:
        card = _card_by_object_id_or_ref(state, ref)
        if (
            card is None
            or not _on_battlefield(card)
            or _card_controller(card) != actor
            or not _is_saga(sink, card)
        ):
            continue
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            new_count = int(counters.get("lore", 0) or 0) + 1
            counters["lore"] = new_count
        else:
            new_count = 1
            card.counters = {"lore": new_count}
        canonical_ref = str(getattr(card, "ref", ref))
        entry = {"saga_ref": canonical_ref, "lore_counters": new_count}
        updated.append(entry)
        _log_event(
            sink,
            actor,
            CHONG_AND_LILY_LORE_EVENT,
            f"{CHONG_AND_LILY_NAME}: put a lore counter on {canonical_ref} (now {new_count})",
            {
                "source_ref": intent.source_ref,
                "saga_ref": canonical_ref,
                "lore_counters": new_count,
                "turn_sequence": intent.turn_sequence,
            },
        )

    details = {
        "source_ref": intent.source_ref,
        "mode": CHONG_AND_LILY_MODE_LORE,
        "sagas_updated": updated,
        "lore_counters_added": len(updated),
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{CHONG_AND_LILY_NAME}: added a lore counter to {len(updated)} Saga(s)"
    )
    _log_event(sink, actor, CHONG_AND_LILY_EVENT, summary, details)
    return actor, details


def _execute_chong_and_lily_pump(
    sink: Any,
    intent: ChongAndLilyNomadsPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    power_bonus = total_lore_counters_among_sagas(sink, actor)
    affected_refs: list[str] = []

    if power_bonus > 0:
        cards = getattr(state, "cards", None) or {}
        for card in cards.values():
            if not _on_battlefield(card):
                continue
            if _card_controller(card) != actor:
                continue
            if not _is_creature(sink, card):
                continue
            anns = getattr(card, "annotations", None)
            if not isinstance(anns, dict):
                anns = dict(anns) if isinstance(anns, Mapping) else {}
                card.annotations = anns
            anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + power_bonus
            temp_mods = anns.get("temporary_modifiers")
            if not isinstance(temp_mods, list):
                temp_mods = []
                anns["temporary_modifiers"] = temp_mods
            temp_mods.append(
                {
                    "source_ref": intent.source_ref,
                    "power_delta": power_bonus,
                    "toughness_delta": 0,
                    "duration": "until_end_of_turn",
                    "source_tag": CHONG_AND_LILY_TEMPLATE_ID,
                    "turn_sequence": intent.turn_sequence,
                }
            )
            affected_refs.append(str(getattr(card, "ref", "") or ""))

    affected_refs.sort()
    details = {
        "source_ref": intent.source_ref,
        "mode": CHONG_AND_LILY_MODE_PUMP,
        "power_bonus": power_bonus,
        "affected_refs": affected_refs,
        "duration": "until_end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{CHONG_AND_LILY_NAME}: {len(affected_refs)} creature(s) got +{power_bonus}/+0 until end of turn"
    )
    _log_event(sink, actor, CHONG_AND_LILY_EVENT, summary, details)
    return actor, details


def execute_p2_b5_53_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BisonWhistleIntent):
        return _execute_bison_whistle(sink, intent)
    if isinstance(intent, ChongAndLilyNomadsLoreIntent):
        return _execute_chong_and_lily_lore(sink, intent)
    if isinstance(intent, ChongAndLilyNomadsPumpIntent):
        return _execute_chong_and_lily_pump(sink, intent)
    raise TypeError(f"Unsupported p2_b5_53 intent type: {type(intent).__name__}")
