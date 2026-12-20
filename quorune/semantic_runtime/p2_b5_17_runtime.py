"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-197`` (``p2-b5-17``).

Cards covered:
1. Scout the City (``ecb8e283-5cdb-4e6a-bdff-546c1617363c``)
   - ``Choose one —``
   - ``• Look Around — Mill three cards. You may put a permanent card from
     among them into your hand. You gain 3 life.``
   - ``• Bring Down — Destroy target creature with flying.``

2. Trickster's Stratagem (``170ee399-d3cd-40ef-a340-193c0f0f6002``)
   - ``The owner of target creature an opponent controls puts it into their
     library second from the top or on the bottom. Then up to one target
     creature you control connives.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SCOUT_THE_CITY_ORACLE_ID = "ecb8e283-5cdb-4e6a-bdff-546c1617363c"
SCOUT_THE_CITY_NAME = "Scout the City"
SCOUT_THE_CITY_CAPABILITY = "spell.scout_the_city.modal_mill_or_destroy_flying"
SCOUT_THE_CITY_CHOOSE_ONE_OP = "p2_b5_17_scout_the_city_choose_one"
SCOUT_THE_CITY_CHOOSE_ONE_HANDLER_ID = "choice.p2_b5_17.scout_the_city_choose_one.v1"
SCOUT_THE_CITY_LOOK_AROUND_OP = "p2_b5_17_scout_the_city_look_around"
SCOUT_THE_CITY_LOOK_AROUND_HANDLER_ID = "choice.p2_b5_17.scout_the_city_look_around.v1"
SCOUT_THE_CITY_LOOK_AROUND_PICK_OP = "p2_b5_17_scout_the_city_look_around_pick"
SCOUT_THE_CITY_LOOK_AROUND_PICK_HANDLER_ID = "choice.p2_b5_17.scout_the_city_look_around_pick.v1"
SCOUT_THE_CITY_BRING_DOWN_OP = "p2_b5_17_scout_the_city_bring_down"
SCOUT_THE_CITY_BRING_DOWN_HANDLER_ID = "choice.p2_b5_17.scout_the_city_bring_down.v1"

SCOUT_THE_CITY_MODE_EVENT = "p2.b5_17.scout_the_city.mode_chosen"
SCOUT_THE_CITY_LOOK_AROUND_EVENT = "p2.b5_17.scout_the_city.look_around_milled"
SCOUT_THE_CITY_LOOK_AROUND_PICK_EVENT = "p2.b5_17.scout_the_city.look_around_picked"
SCOUT_THE_CITY_BRING_DOWN_EVENT = "p2.b5_17.scout_the_city.bring_down_resolved"
SCOUT_THE_CITY_MILL_COUNT = 3
SCOUT_THE_CITY_LIFE_GAIN = 3
SCOUT_THE_CITY_LAST_MILLED_STAT_KEY = "p2_b5_17_scout_the_city_last_milled"

SCOUT_THE_CITY_MODES: tuple[str, ...] = ("look_around", "bring_down")

TRICKSTERS_STRATAGEM_ORACLE_ID = "170ee399-d3cd-40ef-a340-193c0f0f6002"
TRICKSTERS_STRATAGEM_NAME = "Trickster's Stratagem"
TRICKSTERS_STRATAGEM_CAPABILITY = "spell.tricksters_stratagem.tuck_and_connive"
TRICKSTERS_STRATAGEM_OP = "p2_b5_17_tricksters_stratagem"
TRICKSTERS_STRATAGEM_HANDLER_ID = "choice.p2_b5_17.tricksters_stratagem.v1"
TRICKSTERS_STRATAGEM_TUCK_OP = "p2_b5_17_tricksters_stratagem_tuck"
TRICKSTERS_STRATAGEM_TUCK_HANDLER_ID = "choice.p2_b5_17.tricksters_stratagem_tuck.v1"
TRICKSTERS_STRATAGEM_CONNIVE_OP = "p2_b5_17_tricksters_stratagem_connive"
TRICKSTERS_STRATAGEM_CONNIVE_HANDLER_ID = "choice.p2_b5_17.tricksters_stratagem_connive.v1"
TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP = "p2_b5_17_tricksters_stratagem_connive_discard"
TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_HANDLER_ID = (
    "choice.p2_b5_17.tricksters_stratagem_connive_discard.v1"
)

TRICKSTERS_STRATAGEM_TARGET_EVENT = "p2.b5_17.tricksters_stratagem.targeted"
TRICKSTERS_STRATAGEM_TUCK_EVENT = "p2.b5_17.tricksters_stratagem.tucked"
TRICKSTERS_STRATAGEM_CONNIVE_DRAW_EVENT = "p2.b5_17.tricksters_stratagem.connive_drew"
TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_EVENT = "p2.b5_17.tricksters_stratagem.connive_discarded"

TRICKSTERS_STRATAGEM_POSITIONS: tuple[str, ...] = ("second_from_top", "bottom")

_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker", "kindred"}
)

P2_B5_17_ORACLE_IDS: dict[str, str] = {
    SCOUT_THE_CITY_NAME: SCOUT_THE_CITY_ORACLE_ID,
    TRICKSTERS_STRATAGEM_NAME: TRICKSTERS_STRATAGEM_ORACLE_ID,
}

P2_B5_17_OPS: frozenset[str] = frozenset(
    {
        SCOUT_THE_CITY_CHOOSE_ONE_OP,
        SCOUT_THE_CITY_LOOK_AROUND_OP,
        SCOUT_THE_CITY_LOOK_AROUND_PICK_OP,
        SCOUT_THE_CITY_BRING_DOWN_OP,
        TRICKSTERS_STRATAGEM_OP,
        TRICKSTERS_STRATAGEM_TUCK_OP,
        TRICKSTERS_STRATAGEM_CONNIVE_OP,
        TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP,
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


def _in_hand(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "hand"


def _in_graveyard(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "graveyard"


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


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_permanent_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if any(t in _PERMANENT_TYPES for t in types):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if any(
            annotations.get(flag) is True
            for flag in (
                "is_artifact",
                "is_battle",
                "is_creature",
                "is_enchantment",
                "is_land",
                "is_planeswalker",
                "is_permanent",
            )
        ):
            return True
    return False


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
        return True
    return False


def _has_keyword(host_or_query: Any, card: Any, keyword: str) -> bool:
    kw_lower = keyword.lower()
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get(kw_lower) is True or annotations.get(f"has_{kw_lower}") is True:
            return True
        ann_kws = annotations.get("keywords")
        if isinstance(ann_kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in ann_kws):
                return True
        granted = annotations.get("granted_keywords")
        if isinstance(granted, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in granted):
                return True
    card_kws = getattr(card, "keywords", None)
    if isinstance(card_kws, (list, tuple, set, frozenset)):
        if any(str(k).lower() == kw_lower for k in card_kws):
            return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if isinstance(rec_kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in rec_kws):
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
    destination: str,
    *,
    controller: str | None = None,
    tapped: bool = False,
) -> bool:
    """Move ``card`` to ``destination`` (using ``ZoneTransitionOwner`` when available)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    dest_controller = controller if controller is not None else _card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, destination, controller=dest_controller, tapped=tapped)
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

    target_seat = dest_controller if destination == "battlefield" else card_owner
    dst_pstate = players.get(target_seat) or players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list) and object_id not in dst_list:
                dst_list.append(object_id)

    card.zone = destination
    if destination == "battlefield":
        card.controller = dest_controller
        card.tapped = tapped
    else:
        card.controller = card_owner
        card.tapped = False
    return True


def _draw_one_card(sink: Any, seat: str) -> str | None:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    top_oid = str(lib[-1])
    card = _card_by_object_id_or_ref(state, top_oid)
    if card is None:
        lib.pop()
        return None
    _move_card(sink, card, "hand", controller=seat, tapped=False)
    return str(getattr(card, "ref", "") or top_oid)


def _player_stats(state: Any, seat: str) -> dict[str, Any] | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        return None
    return stats


def _add_plus_one_counter(card: Any, amount: int = 1) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        setattr(card, "counters", counters)
    new_val = int(counters.get("+1/+1", 0) or 0) + amount
    counters["+1/+1"] = new_val
    return new_val


def _place_in_library_position(sink: Any, card: Any, owner_seat: str, position: str) -> int:
    """Move ``card`` from its current zone into ``owner_seat``'s library.

    Library convention: ``lib[-1]`` is the top card, ``lib[0]`` is the bottom card.
    Returns the final index in ``lib``.
    """
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    _move_card(sink, card, "library", controller=owner_seat, tapped=False)

    players = getattr(state, "players", None) or {}
    pstate = players.get(owner_seat)
    if pstate is None:
        return -1
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return -1
    lib = zones.get("library")
    if not isinstance(lib, list):
        return -1

    # Remove from whatever position _move_card placed it in, then insert at target index.
    lib[:] = [x for x in lib if x != object_id and x != card_ref]
    if position == "second_from_top":
        insert_idx = max(0, len(lib) - 1) if lib else 0
    else:
        insert_idx = 0
    lib.insert(insert_idx, object_id)
    return insert_idx


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def last_milled_refs_for_scout(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return permanent card refs in ``seat``'s graveyard from the most recent
    Scout the City mill stored on ``PlayerState.stats``.
    """
    state = _resolve_state(host_or_query)
    stats = _player_stats(state, seat)
    if not stats:
        return ()
    raw = stats.get(SCOUT_THE_CITY_LAST_MILLED_STAT_KEY)
    if not isinstance(raw, (list, tuple)):
        return ()
    refs: list[str] = []
    for item in raw:
        card = _card_by_object_id_or_ref(state, str(item))
        if card is None:
            continue
        if not _in_graveyard(card) or _card_owner(card) != seat:
            continue
        if _is_permanent_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_flying_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield with flying."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        if _has_keyword(host_or_query, card, "flying"):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield controlled by an opponent."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) == controller:
            continue
        if _is_creature_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_own_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if _is_creature_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_hand_cards(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of cards currently in ``seat``'s hand."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_hand(card):
            continue
        if _card_owner(card) != seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(refs)


def owner_of_card_ref(host_or_query: Any, ref: str) -> str:
    card = _card_by_object_id_or_ref(host_or_query, ref)
    if card is None:
        return ""
    return _card_owner(card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScoutTheCityModeIntent:
    actor: str
    source_ref: str
    mode: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ScoutTheCityLookAroundIntent:
    actor: str
    source_ref: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ScoutTheCityLookAroundPickIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ScoutTheCityBringDownIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TrickstersStratagemTargetIntent:
    actor: str
    source_ref: str
    target_creature_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TrickstersStratagemTuckIntent:
    actor: str
    source_ref: str
    target_creature_ref: str
    position: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TrickstersStratagemConniveDrawIntent:
    actor: str
    source_ref: str
    connive_target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TrickstersStratagemConniveDiscardIntent:
    actor: str
    source_ref: str
    connive_target_ref: str
    discard_card_ref: str | None
    turn_sequence: int


P2_B5_17_INTENT_TYPES = (
    ScoutTheCityModeIntent,
    ScoutTheCityLookAroundIntent,
    ScoutTheCityLookAroundPickIntent,
    ScoutTheCityBringDownIntent,
    TrickstersStratagemTargetIntent,
    TrickstersStratagemTuckIntent,
    TrickstersStratagemConniveDrawIntent,
    TrickstersStratagemConniveDiscardIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_17_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_17_OPS:
        return None
    if raw_effect.get("p2_b5_17_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_17_version for {op}")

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
        if op == SCOUT_THE_CITY_CHOOSE_ONE_OP:
            for key in ("mode", "card_ref", "target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == SCOUT_THE_CITY_LOOK_AROUND_OP:
            if "card_ref" not in bound and "card_ref" in item_ctx:
                bound["card_ref"] = item_ctx["card_ref"]
        elif op == SCOUT_THE_CITY_LOOK_AROUND_PICK_OP:
            if "card_ref" not in bound and "card_ref" in item_ctx:
                bound["card_ref"] = item_ctx["card_ref"]
        elif op == SCOUT_THE_CITY_BRING_DOWN_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == TRICKSTERS_STRATAGEM_OP:
            for key in (
                "target_creature_ref",
                "position",
                "connive_target_ref",
                "discard_card_ref",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == TRICKSTERS_STRATAGEM_TUCK_OP:
            for key in ("target_creature_ref", "position", "controller", "connive_target_ref", "discard_card_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == TRICKSTERS_STRATAGEM_CONNIVE_OP:
            for key in ("connive_target_ref", "discard_card_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP:
            for key in ("connive_target_ref", "discard_card_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_scout_the_city_mode(
    sink: Any,
    intent: ScoutTheCityModeIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        SCOUT_THE_CITY_MODE_EVENT,
        f"{SCOUT_THE_CITY_NAME}: chose mode {intent.mode}",
        details,
    )
    return intent.actor, details


def _execute_scout_the_city_look_around(
    sink: Any,
    intent: ScoutTheCityLookAroundIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    milled_refs: list[str] = []

    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        lib = zones.get("library") if isinstance(zones, dict) else None
        if isinstance(lib, list):
            for _ in range(SCOUT_THE_CITY_MILL_COUNT):
                if not lib:
                    break
                top_oid = str(lib[-1])
                card = _card_by_object_id_or_ref(state, top_oid)
                if card is None:
                    lib.pop()
                    continue
                _move_card(sink, card, "graveyard", controller=_card_owner(card), tapped=False)
                milled_refs.append(str(getattr(card, "ref", "") or top_oid))

        old_life = int(getattr(pstate, "life", 0) or 0)
        pstate.life = old_life + SCOUT_THE_CITY_LIFE_GAIN
        stats = _player_stats(state, actor)
        if stats is not None:
            stats[SCOUT_THE_CITY_LAST_MILLED_STAT_KEY] = list(milled_refs)
    else:
        old_life = 0

    details = {
        "source_ref": intent.source_ref,
        "milled_refs": list(milled_refs),
        "milled_count": len(milled_refs),
        "life_gained": SCOUT_THE_CITY_LIFE_GAIN,
        "old_life": old_life,
        "new_life": old_life + SCOUT_THE_CITY_LIFE_GAIN,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCOUT_THE_CITY_LOOK_AROUND_EVENT,
        f"{SCOUT_THE_CITY_NAME} (Look Around): milled {len(milled_refs)} card(s), gained {SCOUT_THE_CITY_LIFE_GAIN} life",
        details,
    )
    return actor, details


def _execute_scout_the_city_look_around_pick(
    sink: Any,
    intent: ScoutTheCityLookAroundPickIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    chosen_ref = intent.card_ref
    moved = False

    if chosen_ref:
        stats = _player_stats(state, actor)
        last_milled = (
            set(str(x) for x in stats.get(SCOUT_THE_CITY_LAST_MILLED_STAT_KEY, ()))
            if isinstance(stats, Mapping)
            else set()
        )
        card = _card_by_object_id_or_ref(state, chosen_ref)
        if (
            card is not None
            and _in_graveyard(card)
            and _card_owner(card) == actor
            and _is_permanent_card(sink, card)
            and (
                not last_milled
                or str(getattr(card, "ref", "")) in last_milled
                or str(getattr(card, "object_id", "")) in last_milled
            )
        ):
            moved = _move_card(sink, card, "hand", controller=actor, tapped=False)
            chosen_ref = str(getattr(card, "ref", "") or chosen_ref)
        else:
            chosen_ref = None

    stats = _player_stats(state, actor)
    if stats is not None:
        stats.pop(SCOUT_THE_CITY_LAST_MILLED_STAT_KEY, None)

    details = {
        "source_ref": intent.source_ref,
        "card_ref": chosen_ref,
        "returned_to_hand": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCOUT_THE_CITY_LOOK_AROUND_PICK_EVENT,
        (
            f"{SCOUT_THE_CITY_NAME} (Look Around): returned {chosen_ref} to hand"
            if moved
            else f"{SCOUT_THE_CITY_NAME} (Look Around): declined to return a permanent card"
        ),
        details,
    )
    return actor, details


def _execute_scout_the_city_bring_down(
    sink: Any,
    intent: ScoutTheCityBringDownIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "destroyed": False,
            "reason": "no_legal_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_object_id_or_ref(state, target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or not _is_creature_card(sink, target)
        or not _has_keyword(sink, target, "flying")
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "destroyed": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    if _has_keyword(sink, target, "indestructible"):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": str(getattr(target, "ref", "") or target_ref),
            "destroyed": False,
            "reason": "indestructible",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            SCOUT_THE_CITY_BRING_DOWN_EVENT,
            f"{SCOUT_THE_CITY_NAME} (Bring Down): {target_ref} is indestructible",
            details,
        )
        return actor, details

    moved = _move_card(sink, target, "graveyard", controller=_card_owner(target), tapped=False)
    details = {
        "source_ref": intent.source_ref,
        "target_ref": str(getattr(target, "ref", "") or target_ref),
        "destroyed": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCOUT_THE_CITY_BRING_DOWN_EVENT,
        f"{SCOUT_THE_CITY_NAME} (Bring Down): destroyed {target_ref}",
        details,
    )
    return actor, details


def _execute_tricksters_stratagem_target(
    sink: Any,
    intent: TrickstersStratagemTargetIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "target_creature_ref": intent.target_creature_ref,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        TRICKSTERS_STRATAGEM_TARGET_EVENT,
        f"{TRICKSTERS_STRATAGEM_NAME}: targeted {intent.target_creature_ref or 'none'}",
        details,
    )
    return intent.actor, details


def _execute_tricksters_stratagem_tuck(
    sink: Any,
    intent: TrickstersStratagemTuckIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target = _card_by_object_id_or_ref(state, intent.target_creature_ref)
    if target is None or not _on_battlefield(target):
        details = {
            "source_ref": intent.source_ref,
            "target_creature_ref": intent.target_creature_ref,
            "position": intent.position,
            "tucked": False,
            "reason": "target_not_on_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    owner_seat = _card_owner(target)
    position = intent.position if intent.position in TRICKSTERS_STRATAGEM_POSITIONS else "bottom"
    library_index = _place_in_library_position(sink, target, owner_seat, position)
    details = {
        "source_ref": intent.source_ref,
        "target_creature_ref": str(getattr(target, "ref", "") or intent.target_creature_ref),
        "owner": owner_seat,
        "position": position,
        "library_index": library_index,
        "tucked": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TRICKSTERS_STRATAGEM_TUCK_EVENT,
        f"{TRICKSTERS_STRATAGEM_NAME}: {owner_seat} put {intent.target_creature_ref} into library ({position})",
        details,
    )
    return actor, details


def _execute_tricksters_stratagem_connive_draw(
    sink: Any,
    intent: TrickstersStratagemConniveDrawIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.connive_target_ref:
        details = {
            "source_ref": intent.source_ref,
            "connive_target_ref": None,
            "drew_card_ref": None,
            "connived": False,
            "reason": "no_connive_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    drawn_ref = _draw_one_card(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "connive_target_ref": intent.connive_target_ref,
        "drew_card_ref": drawn_ref,
        "empty_library": drawn_ref is None,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TRICKSTERS_STRATAGEM_CONNIVE_DRAW_EVENT,
        f"{TRICKSTERS_STRATAGEM_NAME}: {actor} drew {drawn_ref or 'none'} for connive",
        details,
    )
    return actor, details


def _execute_tricksters_stratagem_connive_discard(
    sink: Any,
    intent: TrickstersStratagemConniveDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    discard_ref = intent.discard_card_ref
    discarded_nonland = False
    discarded_ok = False
    counter_total = None

    if discard_ref:
        card = _card_by_object_id_or_ref(state, discard_ref)
        if card is not None and _in_hand(card) and _card_owner(card) == actor:
            discarded_nonland = not _is_land_card(sink, card)
            discarded_ok = _move_card(
                sink, card, "graveyard", controller=_card_owner(card), tapped=False
            )
            discard_ref = str(getattr(card, "ref", "") or discard_ref)
        else:
            discard_ref = None

    if discarded_ok and discarded_nonland:
        creature = _card_by_object_id_or_ref(state, intent.connive_target_ref)
        if creature is not None and _on_battlefield(creature):
            counter_total = _add_plus_one_counter(creature, 1)

    details = {
        "source_ref": intent.source_ref,
        "connive_target_ref": intent.connive_target_ref,
        "discard_card_ref": discard_ref,
        "discarded": discarded_ok,
        "discarded_nonland": discarded_nonland,
        "counter_added": counter_total is not None,
        "plus_one_counters": counter_total,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_EVENT,
        (
            f"{TRICKSTERS_STRATAGEM_NAME}: discarded {discard_ref or 'none'}"
            + (
                f" (nonland, +1/+1 counter on {intent.connive_target_ref})"
                if counter_total is not None
                else ""
            )
        ),
        details,
    )
    return actor, details


def execute_p2_b5_17_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ScoutTheCityModeIntent):
        return _execute_scout_the_city_mode(sink, intent)
    if isinstance(intent, ScoutTheCityLookAroundIntent):
        return _execute_scout_the_city_look_around(sink, intent)
    if isinstance(intent, ScoutTheCityLookAroundPickIntent):
        return _execute_scout_the_city_look_around_pick(sink, intent)
    if isinstance(intent, ScoutTheCityBringDownIntent):
        return _execute_scout_the_city_bring_down(sink, intent)
    if isinstance(intent, TrickstersStratagemTargetIntent):
        return _execute_tricksters_stratagem_target(sink, intent)
    if isinstance(intent, TrickstersStratagemTuckIntent):
        return _execute_tricksters_stratagem_tuck(sink, intent)
    if isinstance(intent, TrickstersStratagemConniveDrawIntent):
        return _execute_tricksters_stratagem_connive_draw(sink, intent)
    if isinstance(intent, TrickstersStratagemConniveDiscardIntent):
        return _execute_tricksters_stratagem_connive_discard(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_17 intent: {type(intent).__name__}")
