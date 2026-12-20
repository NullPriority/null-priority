"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-277`` (``p2-b6-37``).

Cards covered:
1. Axgard Artisan (``ce8ec966-ecff-425e-944c-36dc8d4aef23``)
   - ``Whenever one or more +1/+1 counters are put on this creature for the first
     time each turn, create a Treasure token.``

2. Oracle of Tragedy (``f88e1616-a7c7-4122-b626-bfa799cccaa4``)
   - ``When this creature enters or dies, choose one —
     • Draw a card, then discard a card.
     • Shuffle up to four target cards with mana value 3 or greater from your
       graveyard into your library.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

AXGARD_ARTISAN_ORACLE_ID = "ce8ec966-ecff-425e-944c-36dc8d4aef23"
AXGARD_ARTISAN_NAME = "Axgard Artisan"
AXGARD_ARTISAN_TEMPLATE_ID = "p2-b6-37-axgard-artisan-v1"
AXGARD_ARTISAN_OP = "p2_b6_37_axgard_artisan"
AXGARD_ARTISAN_HANDLER_ID = "choice.p2_b6_37.axgard_artisan.v1"
AXGARD_ARTISAN_CAPABILITY = (
    "trigger.axgard_artisan.first_plus_one_counter_create_treasure"
)
AXGARD_ARTISAN_EVENT = "p2.b6_37.axgard_artisan.resolved"
AXGARD_ARTISAN_STATS_KEY = "p2_b6_37_axgard_artisan_triggered_turns"
TREASURE_TOKEN_ORACLE_ID = "1728ad2d-c8a6-49e4-85bb-29934fa26208"
TREASURE_TOKEN_ORACLE_TEXT = "{T}, Sacrifice this token: Add one mana of any color."

ORACLE_OF_TRAGEDY_ORACLE_ID = "f88e1616-a7c7-4122-b626-bfa799cccaa4"
ORACLE_OF_TRAGEDY_NAME = "Oracle of Tragedy"
ORACLE_OF_TRAGEDY_TEMPLATE_ID = "p2-b6-37-oracle-of-tragedy-v1"
ORACLE_OF_TRAGEDY_OP = "p2_b6_37_oracle_of_tragedy"
ORACLE_OF_TRAGEDY_DISCARD_OP = "p2_b6_37_oracle_of_tragedy_discard"
ORACLE_OF_TRAGEDY_SHUFFLE_OP = "p2_b6_37_oracle_of_tragedy_shuffle"
ORACLE_OF_TRAGEDY_HANDLER_ID = "choice.p2_b6_37.oracle_of_tragedy.v1"
ORACLE_OF_TRAGEDY_DISCARD_HANDLER_ID = "choice.p2_b6_37.oracle_of_tragedy_discard.v1"
ORACLE_OF_TRAGEDY_SHUFFLE_HANDLER_ID = "choice.p2_b6_37.oracle_of_tragedy_shuffle.v1"
ORACLE_OF_TRAGEDY_CAPABILITY = (
    "trigger.oracle_of_tragedy.etb_or_dies_loot_or_shuffle_mv3"
)
ORACLE_OF_TRAGEDY_EVENT = "p2.b6_37.oracle_of_tragedy.resolved"
ORACLE_MODE_LOOT = "draw_then_discard"
ORACLE_MODE_SHUFFLE_GY = "shuffle_mv3_from_graveyard"
ORACLE_LEGAL_MODES: tuple[str, ...] = (ORACLE_MODE_LOOT, ORACLE_MODE_SHUFFLE_GY)
ORACLE_MAX_SHUFFLE_TARGETS = 4
ORACLE_MIN_MANA_VALUE = 3.0

P2_B6_37_ORACLE_IDS: dict[str, str] = {
    AXGARD_ARTISAN_NAME: AXGARD_ARTISAN_ORACLE_ID,
    ORACLE_OF_TRAGEDY_NAME: ORACLE_OF_TRAGEDY_ORACLE_ID,
}

P2_B6_37_OPS: frozenset[str] = frozenset(
    {
        AXGARD_ARTISAN_OP,
        ORACLE_OF_TRAGEDY_OP,
        ORACLE_OF_TRAGEDY_DISCARD_OP,
        ORACLE_OF_TRAGEDY_SHUFFLE_OP,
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


def _ensure_stats_dict(player_state: Any, key: str) -> dict[str, Any]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[key] = bucket
    return bucket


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
    if oracle_id and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name and callable(getattr(card_db, "lookup", None)):
        try:
            return card_db.lookup(name)
        except Exception:
            pass
    return None


def _card_mana_value(host_or_query: Any, card: Any) -> float | None:
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = ann.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    return None


def _move_card_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    dest_controller: str,
) -> None:
    """Move ``card`` to ``dest_zone`` under ``dest_controller``."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or dest_controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=dest_controller)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src = players[old_controller].zones.get(old_zone, [])
        if oid in src:
            src.remove(oid)
    elif old_zone:
        for p in players.values():
            src = p.zones.get(old_zone, [])
            if oid in src:
                src.remove(oid)
                break
    dest_player = players.get(dest_controller)
    if dest_player is not None:
        bucket = dest_player.zones.setdefault(dest_zone, [])
        if oid not in bucket:
            bucket.append(oid)
    card.zone = dest_zone
    card.controller = dest_controller
    card.tapped = False


def _deterministic_shuffle(state: Any, library: list[str], actor: str) -> None:
    """Shuffle ``library`` deterministically using the state's seed & revision."""
    if len(library) <= 1:
        return
    config = getattr(state, "config", None)
    base_seed = getattr(config, "seed", 0)
    if not isinstance(base_seed, int):
        base_seed = 0
    revision = getattr(state, "revision", 0)
    if not isinstance(revision, int):
        revision = 0
    rng = random.Random(f"{base_seed}:{revision}:{actor}:{len(library)}")
    rng.shuffle(library)


def _create_treasure_token(sink: Any, controller: str, source_ref: str) -> str:
    """Create a single Treasure artifact token under ``controller``."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if cards is None:
        cards = {}
        setattr(state, "cards", cards)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)

    next_index = 1
    while f"tok_treasure_{controller}_{next_index}" in cards:
        next_index += 1
    token_oid = f"tok_treasure_{controller}_{next_index}"
    token_ref = f"treasure:{controller}:{next_index}"
    turn_seq = _current_turn_sequence(sink)

    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=TREASURE_TOKEN_ORACLE_ID,
        printed_name="Treasure",
        zone="battlefield",
        owner=controller,
        controller=controller,
        marked_damage=0,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
        annotations={
            "type_line": "Token Artifact \u2014 Treasure",
            "oracle_text": TREASURE_TOKEN_ORACLE_TEXT,
            "source_ref": source_ref,
            "token_name": "Treasure",
        },
    )
    cards[token_oid] = token
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if token_oid not in bf:
            bf.append(token_oid)
    return token_ref


# ---------------------------------------------------------------------------
# Public legality & trigger-condition helpers
# ---------------------------------------------------------------------------


def axgard_artisan_already_triggered_this_turn(
    host_or_query: Any,
    controller: str,
    source_object_id: str,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if this Axgard Artisan object already triggered this turn (CR 400.7)."""
    if not source_object_id:
        return False
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    record = stats.get(AXGARD_ARTISAN_STATS_KEY)
    if not isinstance(record, Mapping):
        return False
    cur_turn = (
        turn_sequence
        if isinstance(turn_sequence, int) and not isinstance(turn_sequence, bool)
        else _current_turn_sequence(host_or_query)
    )
    return record.get(source_object_id) == cur_turn


def should_trigger_axgard_artisan(
    host_or_query: Any,
    controller: str,
    source_object_id: str,
    counter_kind: str,
    amount: int,
    turn_sequence: int | None = None,
) -> bool:
    """Check whether adding ``amount`` counters of ``counter_kind`` triggers Axgard Artisan."""
    if counter_kind != "+1/+1":
        return False
    if not isinstance(amount, int) or isinstance(amount, bool) or amount < 1:
        return False
    card = _card_by_object_id_or_ref(host_or_query, source_object_id)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "controller", None) != controller:
        return False
    return not axgard_artisan_already_triggered_this_turn(
        host_or_query, controller, str(card.object_id), turn_sequence
    )


def legal_hand_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of cards currently in ``controller``'s hand."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "zone", None) == "hand"
        and getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


def legal_graveyard_mv3_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of cards in ``controller``'s graveyard with mana value >= 3."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        owner = getattr(card, "owner", None) or getattr(card, "controller", None)
        if owner != controller:
            continue
        ref = getattr(card, "ref", None)
        if not ref:
            continue
        mv = _card_mana_value(host_or_query, card)
        if mv is not None and mv >= ORACLE_MIN_MANA_VALUE:
            refs.append(str(ref))
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AxgardArtisanCreateTreasureIntent:
    controller: str
    source_object_id: str
    source_ref: str
    turn_sequence: int
    counter_kind: str = "+1/+1"
    counter_amount: int = 1
    capability: str = AXGARD_ARTISAN_CAPABILITY


@dataclass(frozen=True)
class OracleOfTragedyDrawIntent:
    controller: str
    source_ref: str
    amount: int = 1
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY


@dataclass(frozen=True)
class OracleOfTragedyDiscardIntent:
    controller: str
    source_ref: str
    card_ref: str
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY


@dataclass(frozen=True)
class OracleOfTragedyShuffleIntent:
    controller: str
    source_ref: str
    card_refs: tuple[str, ...]
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY


P2_B6_37_INTENT_TYPES = (
    AxgardArtisanCreateTreasureIntent,
    OracleOfTragedyDrawIntent,
    OracleOfTragedyDiscardIntent,
    OracleOfTragedyShuffleIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_axgard_artisan(
    sink: Any,
    intent: AxgardArtisanCreateTreasureIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    if intent.counter_kind != "+1/+1" or intent.counter_amount < 1:
        details = {
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "controller": actor,
            "turn_sequence": intent.turn_sequence,
            "created": False,
            "reason": "not_plus_one_counter",
        }
        _log_event(
            sink,
            actor,
            AXGARD_ARTISAN_EVENT,
            f"{AXGARD_ARTISAN_NAME}: ignored non-+1/+1 counter event",
            details,
        )
        return actor, details

    if axgard_artisan_already_triggered_this_turn(
        sink, actor, intent.source_object_id, intent.turn_sequence
    ):
        details = {
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "controller": actor,
            "turn_sequence": intent.turn_sequence,
            "created": False,
            "reason": "already_triggered_this_turn",
        }
        _log_event(
            sink,
            actor,
            AXGARD_ARTISAN_EVENT,
            f"{AXGARD_ARTISAN_NAME}: already triggered on turn {intent.turn_sequence}",
            details,
        )
        return actor, details

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None and intent.source_object_id:
        record = _ensure_stats_dict(pstate, AXGARD_ARTISAN_STATS_KEY)
        record[intent.source_object_id] = intent.turn_sequence

    token_ref = _create_treasure_token(sink, actor, intent.source_ref)
    details = {
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "controller": actor,
        "turn_sequence": intent.turn_sequence,
        "created": True,
        "token_ref": token_ref,
    }
    _log_event(
        sink,
        actor,
        AXGARD_ARTISAN_EVENT,
        f"{AXGARD_ARTISAN_NAME}: created Treasure token {token_ref}",
        details,
    )
    return actor, details


def _execute_oracle_draw(
    sink: Any,
    intent: OracleOfTragedyDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    drawn_refs: list[str] = []
    if pstate is not None:
        library = pstate.zones.get("library", [])
        cards = getattr(state, "cards", None) or {}
        for _ in range(max(0, int(intent.amount))):
            if not library:
                break
            top_oid = library[0]
            top_card = cards.get(top_oid)
            if top_card is None:
                library.pop(0)
                continue
            _move_card_zone(sink, top_card, "hand", actor)
            drawn_refs.append(str(getattr(top_card, "ref", top_oid)))
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": ORACLE_MODE_LOOT,
        "step": "draw",
        "drawn_refs": drawn_refs,
        "empty_library": len(drawn_refs) < max(0, int(intent.amount)),
    }
    _log_event(
        sink,
        actor,
        ORACLE_OF_TRAGEDY_EVENT,
        f"{ORACLE_OF_TRAGEDY_NAME}: drew {len(drawn_refs)} card(s)",
        details,
    )
    return actor, details


def _execute_oracle_discard(
    sink: Any,
    intent: OracleOfTragedyDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": ORACLE_MODE_LOOT,
            "step": "discard",
            "discarded_ref": "",
            "skipped": True,
        }
        _log_event(
            sink,
            actor,
            ORACLE_OF_TRAGEDY_EVENT,
            f"{ORACLE_OF_TRAGEDY_NAME}: no card to discard",
            details,
        )
        return actor, details

    card = _card_by_object_id_or_ref(sink, intent.card_ref)
    if (
        card is None
        or getattr(card, "zone", None) != "hand"
        or getattr(card, "controller", None) != actor
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": ORACLE_MODE_LOOT,
            "step": "discard",
            "discarded_ref": intent.card_ref,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            ORACLE_OF_TRAGEDY_EVENT,
            f"{ORACLE_OF_TRAGEDY_NAME}: discard fizzled for {intent.card_ref}",
            details,
        )
        return actor, details

    owner = str(getattr(card, "owner", None) or actor)
    _move_card_zone(sink, card, "graveyard", owner)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": ORACLE_MODE_LOOT,
        "step": "discard",
        "discarded_ref": str(getattr(card, "ref", intent.card_ref)),
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        ORACLE_OF_TRAGEDY_EVENT,
        f"{ORACLE_OF_TRAGEDY_NAME}: discarded {details['discarded_ref']}",
        details,
    )
    return actor, details


def _execute_oracle_shuffle(
    sink: Any,
    intent: OracleOfTragedyShuffleIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    legal = set(legal_graveyard_mv3_cards(sink, actor))
    moved_refs: list[str] = []
    for ref in intent.card_refs[:ORACLE_MAX_SHUFFLE_TARGETS]:
        if ref not in legal:
            continue
        card = _card_by_object_id_or_ref(sink, ref)
        if card is None:
            continue
        owner = str(getattr(card, "owner", None) or actor)
        _move_card_zone(sink, card, "library", owner)
        moved_refs.append(str(getattr(card, "ref", ref)))

    pstate = (getattr(state, "players", None) or {}).get(actor)
    shuffled = False
    if pstate is not None:
        library = pstate.zones.setdefault("library", [])
        if moved_refs or len(library) > 1:
            _deterministic_shuffle(state, library, actor)
            shuffled = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": ORACLE_MODE_SHUFFLE_GY,
        "moved_refs": moved_refs,
        "shuffled": shuffled,
    }
    _log_event(
        sink,
        actor,
        ORACLE_OF_TRAGEDY_EVENT,
        f"{ORACLE_OF_TRAGEDY_NAME}: shuffled {len(moved_refs)} card(s) into library",
        details,
    )
    return actor, details


def execute_p2_b6_37_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AxgardArtisanCreateTreasureIntent):
        return _execute_axgard_artisan(sink, intent)
    if isinstance(intent, OracleOfTragedyDrawIntent):
        return _execute_oracle_draw(sink, intent)
    if isinstance(intent, OracleOfTragedyDiscardIntent):
        return _execute_oracle_discard(sink, intent)
    if isinstance(intent, OracleOfTragedyShuffleIntent):
        return _execute_oracle_shuffle(sink, intent)
    raise TypeError(f"Unsupported p2_b6_37 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b6_37_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_37_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return bound
