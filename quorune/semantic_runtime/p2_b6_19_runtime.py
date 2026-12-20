"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-259`` (``p2-b6-19``).

Cards covered:
1. Kaervek, the Punisher (``fa9a6083-75ab-41ae-b607-39d21d9a3d3a``)
   - ``Whenever you commit a crime, exile up to one target black card from your
     graveyard and copy it. You may cast the copy. If you do, you lose 2 life.``

2. Laughing Jasper Flint (``bd7c5a8b-cf62-41e1-a664-b16e3e5d142b``)
   - ``Creatures you control but don't own are Mercenaries in addition to their
     other types.``
   - ``At the beginning of your upkeep, exile the top X cards of target
     opponent's library, where X is the number of outlaws you control. Until end
     of turn, you may cast spells from among those cards, and mana of any type
     can be spent to cast those spells.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KAERVEK_ORACLE_ID = "fa9a6083-75ab-41ae-b607-39d21d9a3d3a"
KAERVEK_NAME = "Kaervek, the Punisher"
KAERVEK_TEMPLATE_ID = "p2-b6-19-kaervek-the-punisher-v1"
KAERVEK_OP = "p2_b6_19_kaervek_the_punisher"
KAERVEK_CAST_COPY_OP = "p2_b6_19_kaervek_cast_copy"
KAERVEK_HANDLER_ID = "choice.p2_b6_19.kaervek_the_punisher.v1"
KAERVEK_CAST_COPY_HANDLER_ID = "choice.p2_b6_19.kaervek_cast_copy.v1"
KAERVEK_CAPABILITY = (
    "trigger.kaervek_the_punisher.crime_exile_copy_black_graveyard_cast_lose_life"
)
KAERVEK_EVENT = "p2.b6_19.kaervek_the_punisher.resolved"
KAERVEK_LIFE_LOSS = 2
KAERVEK_DECISION_CAST = "cast"
KAERVEK_DECISION_DECLINE = "decline"

JASPER_ORACLE_ID = "bd7c5a8b-cf62-41e1-a664-b16e3e5d142b"
JASPER_NAME = "Laughing Jasper Flint"
JASPER_STATIC_TEMPLATE_ID = "p2-b6-19-laughing-jasper-flint-static-v1"
JASPER_UPKEEP_TEMPLATE_ID = "p2-b6-19-laughing-jasper-flint-upkeep-v1"
JASPER_STATIC_OP = "p2_b6_19_laughing_jasper_flint_static"
JASPER_OP = "p2_b6_19_laughing_jasper_flint"
JASPER_HANDLER_ID = "choice.p2_b6_19.laughing_jasper_flint.v1"
JASPER_STATIC_CAPABILITY = (
    "static.laughing_jasper_flint.stolen_creatures_are_mercenaries"
)
JASPER_UPKEEP_CAPABILITY = (
    "trigger.laughing_jasper_flint.upkeep_exile_outlaws_cast_any_mana"
)
JASPER_EVENT = "p2.b6_19.laughing_jasper_flint.resolved"
JASPER_PERMISSIONS_STATS_KEY = "p2_b6_19_jasper_exile_permissions"

OUTLAW_SUBTYPES: frozenset[str] = frozenset(
    {"assassin", "mercenary", "pirate", "rogue", "warlock"}
)
PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)

P2_B6_19_ORACLE_IDS: dict[str, str] = {
    KAERVEK_NAME: KAERVEK_ORACLE_ID,
    JASPER_NAME: JASPER_ORACLE_ID,
}

P2_B6_19_OPS: frozenset[str] = frozenset(
    {
        KAERVEK_OP,
        KAERVEK_CAST_COPY_OP,
        JASPER_STATIC_OP,
        JASPER_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ident),
        None,
    )


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        by_oid = getattr(card_db, "by_oracle_id")
        if callable(by_oid):
            try:
                rec = by_oid(oracle_id)
                if rec is not None:
                    return rec
            except Exception:
                pass
        elif isinstance(by_oid, Mapping) and oracle_id in by_oid:
            return by_oid[oracle_id]
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_type_parts_lower(
    host_or_query: Any, card: Any
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(p.lower() for p in supertypes),
    )


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    raw_colors = getattr(card, "colors", None)
    if isinstance(raw_colors, (list, tuple, set, frozenset)) and raw_colors:
        return frozenset(str(c).upper() for c in raw_colors if c)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_colors = ann.get("colors")
        if isinstance(ann_colors, (list, tuple, set, frozenset)) and ann_colors:
            return frozenset(str(c).upper() for c in ann_colors if c)
        mana_cost = ann.get("mana_cost")
        if isinstance(mana_cost, str) and mana_cost:
            found = {
                ch for ch in ("W", "U", "B", "R", "G") if f"{{{ch}" in mana_cost.upper() or f"{ch}}}" in mana_cost.upper()
            }
            if found:
                return frozenset(found)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_colors = getattr(rec, "colors", None)
        if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
            return frozenset(str(c).upper() for c in rec_colors if c)
        rec_mc = getattr(rec, "mana_cost", None)
        if isinstance(rec_mc, str) and rec_mc:
            found = {
                ch for ch in ("W", "U", "B", "R", "G") if f"{{{ch}" in rec_mc.upper() or f"{ch}}}" in rec_mc.upper()
            }
            if found:
                return frozenset(found)
    return frozenset()


def is_black_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is black."""
    return "B" in _card_colors(host_or_query, card)


def is_permanent_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has at least one permanent card type."""
    types, _, _ = _card_type_parts_lower(host_or_query, card)
    return bool(types & PERMANENT_TYPES)


def _is_in_game_player(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _move_card_to_exile(sink: Any, card: Any, exiling_controller: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if isinstance(sink, ZoneTransitionOwner):
            sink.move_card(oid, "exile", exiling_controller=exiling_controller)
            return
    except Exception:
        pass
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            move_fn(oid, "exile", controller=exiling_controller)
            return
        except TypeError:
            pass
    # Lightweight fallback for state-only mocks.
    state = _resolve_state(sink)
    old_zone = getattr(card, "zone", None)
    owner = getattr(card, "owner", None) or exiling_controller
    players = getattr(state, "players", None) or {}
    if old_zone and owner in players:
        zlist = players[owner].zones.get(old_zone)
        if isinstance(zlist, list) and oid in zlist:
            zlist.remove(oid)
    if owner in players:
        exile_zone = players[owner].zones.setdefault("exile", [])
        if oid not in exile_zone:
            exile_zone.append(oid)
    card.zone = "exile"


def _lose_life(sink: Any, seat: str, amount: int) -> None:
    if amount <= 0:
        return
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return
    current_life = getattr(pstate, "life", 40)
    pstate.life = int(current_life) - int(amount)


# ---------------------------------------------------------------------------
# Kaervek, the Punisher query helpers
# ---------------------------------------------------------------------------

def is_crime(
    host_or_query: Any,
    controller: str,
    *,
    target_seat: str = "",
    target_ref: str = "",
) -> bool:
    """CR 700.13: Targeting an opponent, anything they control, or a card in
    their graveyard is committing a crime."""
    state = _resolve_state(host_or_query)
    if target_seat and target_seat != controller and _is_in_game_player(state, target_seat):
        return True
    if target_ref:
        card = _card_by_object_id_or_ref(host_or_query, target_ref)
        if card is not None:
            zone = str(getattr(card, "zone", "") or "")
            if zone == "graveyard":
                owner = str(getattr(card, "owner", "") or "")
                if owner and owner != controller:
                    return True
            elif zone in ("battlefield", "stack"):
                ctrl = str(getattr(card, "controller", "") or "")
                if ctrl and ctrl != controller:
                    return True
        stack = getattr(state, "stack", None) or []
        for si in stack:
            if str(getattr(si, "ref", "") or "") == target_ref:
                ctrl = str(getattr(si, "controller", "") or "")
                if ctrl and ctrl != controller:
                    return True
    return False


def legal_graveyard_black_cards(
    host_or_query: Any, controller: str
) -> tuple[str, ...]:
    """Return sorted refs of black cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        if getattr(card, "owner", None) != controller:
            continue
        if is_black_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


# ---------------------------------------------------------------------------
# Laughing Jasper Flint query helpers
# ---------------------------------------------------------------------------

def legal_opponents(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted seats of in-game opponents of ``controller``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    result: list[str] = []
    for seat, pstate in players.items():
        if seat == controller:
            continue
        if bool(getattr(pstate, "in_game", True)):
            result.append(str(seat))
    return tuple(sorted(result))


def controller_has_jasper_flint(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` controls Laughing Jasper Flint on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if getattr(card, "oracle_id", None) == JASPER_ORACLE_ID or (
            getattr(card, "printed_name", None) == JASPER_NAME
        ):
            return True
    return False


def effective_subtypes_for_jasper(
    host_or_query: Any, card: Any, controller: str
) -> frozenset[str]:
    """Return lowercase subtypes for ``card``, adding ``"mercenary"`` when
    Laughing Jasper Flint's static ability applies."""
    types, subtypes, _ = _card_type_parts_lower(host_or_query, card)
    if (
        getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == controller
        and getattr(card, "owner", None) != controller
        and "creature" in types
        and controller_has_jasper_flint(host_or_query, controller)
    ):
        return subtypes | frozenset({"mercenary"})
    return subtypes


def count_controlled_outlaws(host_or_query: Any, controller: str) -> int:
    """CR 700.12: Count permanents controlled by ``controller`` that are
    Assassins, Mercenaries, Pirates, Rogues, or Warlocks (including stolen
    creatures made Mercenaries by Laughing Jasper Flint)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        subtypes = effective_subtypes_for_jasper(host_or_query, card, controller)
        if subtypes & OUTLAW_SUBTYPES:
            count += 1
    return count


def jasper_exiled_card_castable(
    host_or_query: Any,
    controller: str,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``controller`` currently has permission from Laughing
    Jasper Flint to cast ``card_ref`` from exile."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    entries = stats.get(JASPER_PERMISSIONS_STATS_KEY)
    if not isinstance(entries, list):
        return False
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if int(entry.get("expires_turn", -1)) != cur_turn:
            continue
        exiled_refs = entry.get("exiled_refs") or ()
        if card_ref in exiled_refs:
            return True
    return False


def jasper_any_type_mana_allowed(
    host_or_query: Any,
    controller: str,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if mana of any type may be spent to cast ``card_ref`` under
    Laughing Jasper Flint's permission."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    entries = stats.get(JASPER_PERMISSIONS_STATS_KEY)
    if not isinstance(entries, list):
        return False
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if int(entry.get("expires_turn", -1)) != cur_turn:
            continue
        if entry.get("mana_of_any_type") and card_ref in (entry.get("exiled_refs") or ()):
            return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class KaervekThePunisherIntent:
    controller: str
    source_ref: str
    target_card_ref: str = ""
    cast_copy: bool = False
    capability: str = KAERVEK_CAPABILITY
    event_code: str = KAERVEK_EVENT


@dataclass(frozen=True)
class LaughingJasperFlintIntent:
    controller: str
    source_ref: str
    opponent_seat: str
    outlaw_count: int = 0
    turn_sequence: int = 0
    capability: str = JASPER_UPKEEP_CAPABILITY
    event_code: str = JASPER_EVENT


P2_B6_19_INTENT_TYPES = (
    KaervekThePunisherIntent,
    LaughingJasperFlintIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_kaervek_the_punisher(
    sink: Any, intent: KaervekThePunisherIntent
) -> tuple[str, dict[str, Any]]:
    from ..model import StackItem

    actor = intent.controller
    if not intent.target_card_ref:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_card_ref": "",
            "exiled": False,
            "copied": False,
            "cast_copy": False,
            "life_lost": 0,
        }
        _log_event(
            sink,
            actor,
            KAERVEK_EVENT,
            f"{KAERVEK_NAME}: chose no target card",
            details,
        )
        return actor, details

    card = _card_by_object_id_or_ref(sink, intent.target_card_ref)
    if (
        card is None
        or getattr(card, "zone", None) != "graveyard"
        or getattr(card, "owner", None) != actor
        or not is_black_card(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_card_ref": intent.target_card_ref,
            "exiled": False,
            "copied": False,
            "cast_copy": False,
            "life_lost": 0,
            "reason": "illegal_target",
        }
        _log_event(
            sink,
            actor,
            KAERVEK_EVENT,
            f"{KAERVEK_NAME}: target card no longer legal",
            details,
        )
        return actor, details

    printed_name = str(getattr(card, "printed_name", "") or "Card")
    becomes_token = is_permanent_card(sink, card)
    _move_card_to_exile(sink, card, exiling_controller=actor)

    copy_ref = ""
    life_lost = 0
    if intent.cast_copy:
        state = _resolve_state(sink)
        stack = getattr(state, "stack", None)
        if not isinstance(stack, list):
            stack = []
            setattr(state, "stack", stack)
        copy_index = sum(
            1
            for si in stack
            if str(getattr(si, "stack_id", "") or "").startswith("kaervek_copy_")
        ) + 1
        copy_stack_id = f"kaervek_copy_{copy_index}"
        copy_ref = f"stack:{copy_stack_id}"
        copy_item = StackItem(
            ref=copy_ref,
            stack_id=copy_stack_id,
            label=f"{printed_name} (Copy)",
            kind="spell_copy",
            controller=actor,
            source_object_id=str(getattr(card, "object_id", "") or ""),
            card_object_id=None,
            context={
                "is_copy": True,
                "copied_from_ref": str(getattr(card, "ref", "") or intent.target_card_ref),
                "copied_by_source_ref": intent.source_ref,
                "becomes_token": becomes_token,
                "printed_name": printed_name,
            },
        )
        stack.append(copy_item)
        _lose_life(sink, actor, KAERVEK_LIFE_LOSS)
        life_lost = KAERVEK_LIFE_LOSS

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_card_ref": str(getattr(card, "ref", "") or intent.target_card_ref),
        "printed_name": printed_name,
        "exiled": True,
        "copied": True,
        "cast_copy": bool(intent.cast_copy),
        "copy_ref": copy_ref,
        "becomes_token": becomes_token,
        "life_lost": life_lost,
    }
    _log_event(
        sink,
        actor,
        KAERVEK_EVENT,
        f"{KAERVEK_NAME}: exiled and copied {printed_name} (cast={intent.cast_copy}, life_lost={life_lost})",
        details,
    )
    return actor, details


def _execute_laughing_jasper_flint(
    sink: Any, intent: LaughingJasperFlintIntent
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    opp = intent.opponent_seat
    cur_turn = intent.turn_sequence or _current_turn_sequence(sink)

    if not opp or opp == actor or not _is_in_game_player(state, opp):
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "opponent_seat": opp,
            "outlaw_count": 0,
            "exiled_refs": [],
            "mana_of_any_type": False,
            "reason": "no_legal_opponent",
        }
        _log_event(
            sink,
            actor,
            JASPER_EVENT,
            f"{JASPER_NAME}: no legal target opponent",
            details,
        )
        return actor, details

    outlaw_count = count_controlled_outlaws(sink, actor)
    if outlaw_count <= 0 and intent.outlaw_count > 0:
        outlaw_count = intent.outlaw_count

    players = getattr(state, "players", None) or {}
    opp_state = players.get(opp)
    opp_lib = list((getattr(opp_state, "zones", None) or {}).get("library") or [])
    cards = getattr(state, "cards", None) or {}

    to_exile_oids = opp_lib[: max(0, outlaw_count)]
    exiled_refs: list[str] = []
    exiled_oids: list[str] = []
    for oid in to_exile_oids:
        card = cards.get(oid)
        if card is None:
            continue
        _move_card_to_exile(sink, card, exiling_controller=actor)
        exiled_oids.append(str(oid))
        exiled_refs.append(str(getattr(card, "ref", "") or oid))

    actor_state = players.get(actor)
    if actor_state is not None and exiled_refs:
        perms = _ensure_stats_list(actor_state, JASPER_PERMISSIONS_STATS_KEY)
        perms.append(
            {
                "source_ref": intent.source_ref,
                "controller": actor,
                "owner": opp,
                "exiled_refs": list(exiled_refs),
                "exiled_object_ids": list(exiled_oids),
                "expires_turn": cur_turn,
                "mana_of_any_type": True,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "opponent_seat": opp,
        "outlaw_count": outlaw_count,
        "exiled_count": len(exiled_refs),
        "exiled_refs": exiled_refs,
        "exiled_object_ids": exiled_oids,
        "expires_turn": cur_turn,
        "mana_of_any_type": bool(exiled_refs),
    }
    _log_event(
        sink,
        actor,
        JASPER_EVENT,
        f"{JASPER_NAME}: exiled {len(exiled_refs)} card(s) from {opp} (X={outlaw_count})",
        details,
    )
    return actor, details


def execute_p2_b6_19_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, KaervekThePunisherIntent):
        return _execute_kaervek_the_punisher(sink, intent)
    if isinstance(intent, LaughingJasperFlintIntent):
        return _execute_laughing_jasper_flint(sink, intent)
    raise TypeError(f"Unsupported p2_b6_19 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_19_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_19_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == JASPER_OP:
        bound["outlaw_count"] = count_controlled_outlaws(host, controller)
        bound["turn_sequence"] = _current_turn_sequence(host)
    return bound
