"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-241`` (``p2-b6-01``).

Cards covered:
1. Slimy Piper (``be0c9947-3e7c-4b53-b87c-ff16ffd668ea``)
   - ``Whenever this creature attacks, it gets +1/+1 until end of turn. If you
     control four or more creatures, it gets +2/+2 and gains indestructible
     until end of turn instead.``

2. Battlefield Scavenger (``f88b0634-144a-4a33-a369-62df8edf05fe``)
   - ``You may exert this creature as it attacks.``
   - ``Whenever you exert a creature, you may discard a card. If you do, draw a
     card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SLIMY_PIPER_ORACLE_ID = "be0c9947-3e7c-4b53-b87c-ff16ffd668ea"
SLIMY_PIPER_NAME = "Slimy Piper"
SLIMY_PIPER_CAPABILITY = "trigger.attack.slimy_piper.self_pump_or_bigger_indestructible"
SLIMY_PIPER_TEMPLATE_ID = "p2-b6-01-slimy-piper-v1"
SLIMY_PIPER_OP = "p2_b6_01_slimy_piper"
SLIMY_PIPER_HANDLER_ID = "choice.p2_b6_01.slimy_piper.v1"
SLIMY_PIPER_EVENT = "p2.b6_01.slimy_piper.resolved"
SLIMY_PIPER_CREATURE_THRESHOLD = 4

BATTLEFIELD_SCAVENGER_ORACLE_ID = "f88b0634-144a-4a33-a369-62df8edf05fe"
BATTLEFIELD_SCAVENGER_NAME = "Battlefield Scavenger"
BATTLEFIELD_SCAVENGER_EXERT_CAPABILITY = "combat.attack.exert"
BATTLEFIELD_SCAVENGER_LOOT_CAPABILITY = "trigger.battlefield_scavenger.exert_creature_may_rummage"
BATTLEFIELD_SCAVENGER_EXERT_TEMPLATE_ID = "p2-b6-01-battlefield-scavenger-exert-v1"
BATTLEFIELD_SCAVENGER_LOOT_TEMPLATE_ID = "p2-b6-01-battlefield-scavenger-loot-v1"
BATTLEFIELD_SCAVENGER_EXERT_OP = "p2_b6_01_battlefield_scavenger_exert"
BATTLEFIELD_SCAVENGER_LOOT_OP = "p2_b6_01_battlefield_scavenger_loot"
BATTLEFIELD_SCAVENGER_EXERT_HANDLER_ID = "choice.p2_b6_01.battlefield_scavenger_exert.v1"
BATTLEFIELD_SCAVENGER_LOOT_HANDLER_ID = "choice.p2_b6_01.battlefield_scavenger_loot.v1"
BATTLEFIELD_SCAVENGER_EXERT_EVENT = "p2.b6_01.battlefield_scavenger.exerted"
BATTLEFIELD_SCAVENGER_LOOT_EVENT = "p2.b6_01.battlefield_scavenger.loot_resolved"
BATTLEFIELD_SCAVENGER_EXERT_STATS_KEY = "p2_b6_01_exerted_permanents"
BATTLEFIELD_SCAVENGER_OPTION_DECLINE = "decline"

P2_B6_01_ORACLE_IDS: dict[str, str] = {
    SLIMY_PIPER_NAME: SLIMY_PIPER_ORACLE_ID,
    BATTLEFIELD_SCAVENGER_NAME: BATTLEFIELD_SCAVENGER_ORACLE_ID,
}

P2_B6_01_OPS: frozenset[str] = frozenset(
    {
        SLIMY_PIPER_OP,
        BATTLEFIELD_SCAVENGER_EXERT_OP,
        BATTLEFIELD_SCAVENGER_LOOT_OP,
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
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            c_tl = copied.get("type_line")
            if isinstance(c_tl, str) and c_tl:
                return c_tl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))


def _move_card_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str,
    from_zone: str,
) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if hasattr(sink, "move_card"):
        sink.move_card(oid, destination, controller=owner_seat)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    player = players.get(owner_seat)
    if player is not None:
        zones = getattr(player, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(from_zone)
            if isinstance(src_list, list) and oid in src_list:
                src_list.remove(oid)
            dst_list = zones.setdefault(destination, [])
            if isinstance(dst_list, list) and oid not in dst_list:
                dst_list.append(oid)
    card.zone = destination


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

def count_controlled_creatures(host_or_query: Any, seat: str) -> int:
    """Count creature permanents currently on the battlefield controlled by ``seat``."""
    if not seat:
        return 0
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_creature(host_or_query, card):
            count += 1
    return count


def legal_discard_refs_in_hand(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of cards currently in ``seat``'s hand."""
    if not seat:
        return ()
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    if player is not None:
        hand_ids = list((getattr(player, "zones", None) or {}).get("hand") or ())
        for oid in hand_ids:
            card = cards.get(oid)
            if card is not None and str(getattr(card, "zone", "")).lower() == "hand":
                ref = str(getattr(card, "ref", "") or "")
                if ref:
                    refs.append(ref)
    if not refs:
        for card in cards.values():
            if (
                str(getattr(card, "zone", "")).lower() == "hand"
                and str(getattr(card, "owner", "") or "") == seat
            ):
                ref = str(getattr(card, "ref", "") or "")
                if ref:
                    refs.append(ref)
    return tuple(sorted(dict.fromkeys(refs)))


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_01_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind stack-item context into a ``p2-b6-01`` raw effect mapping."""
    op = raw_effect.get("op")
    if op not in P2_B6_01_OPS:
        return None
    if raw_effect.get("p2_b6_01_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b6_01_version for op {op!r}")

    bound = dict(raw_effect)
    controller = str(getattr(item, "controller", "") or bound.get("player") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    if controller:
        bound["_actor"] = controller

    source_oid = getattr(item, "source_object_id", None)
    if source_oid:
        source_card = _card_by_object_id_or_ref(host, str(source_oid))
        if source_card is not None:
            source_ref = str(getattr(source_card, "ref", "") or "")
            if source_ref:
                bound["_source_ref"] = source_ref
        elif "_source_ref" not in bound:
            bound["_source_ref"] = str(source_oid)

    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in ("exert_decision", "discard_ref", "exerted_ref", "exerted_is_creature"):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SlimyPiperAttackIntent:
    """Resolve Slimy Piper's attack trigger (CR 603.4, 613.1f, 613.4c, 702.12)."""

    actor: str
    source_ref: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class BattlefieldScavengerExertIntent:
    """Optional exert of Battlefield Scavenger as it attacks (CR 508.1g, 701.43)."""

    actor: str
    source_ref: str
    exert: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class BattlefieldScavengerLootIntent:
    """Whenever you exert a creature, optionally discard a card; if you do, draw."""

    actor: str
    source_ref: str
    discard_ref: str | None
    turn_sequence: int


P2_B6_01_INTENT_TYPES: tuple[type, ...] = (
    SlimyPiperAttackIntent,
    BattlefieldScavengerExertIntent,
    BattlefieldScavengerLootIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b6_01_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SlimyPiperAttackIntent):
        return _execute_slimy_piper(sink, intent)
    if isinstance(intent, BattlefieldScavengerExertIntent):
        return _execute_battlefield_scavenger_exert(sink, intent)
    if isinstance(intent, BattlefieldScavengerLootIntent):
        return _execute_battlefield_scavenger_loot(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b6-01 intent: {type(intent).__name__}")


def _execute_slimy_piper(
    sink: Any,
    intent: SlimyPiperAttackIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    source = _card_by_ref(sink, intent.source_ref)
    if source is None or not _on_battlefield(source):
        details = {
            "source_ref": intent.source_ref,
            "applied": False,
            "reason": "source_not_on_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            SLIMY_PIPER_EVENT,
            f"{SLIMY_PIPER_NAME}: trigger fizzled (source no longer on battlefield)",
            details,
        )
        return actor, details

    creature_count = count_controlled_creatures(sink, actor)
    upgraded = creature_count >= SLIMY_PIPER_CREATURE_THRESHOLD
    power_delta = 2 if upgraded else 1
    toughness_delta = 2 if upgraded else 1
    gains_indestructible = upgraded

    anns = getattr(source, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        source.annotations = anns

    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + power_delta
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + toughness_delta

    temp_mods = anns.get("temporary_modifiers")
    if not isinstance(temp_mods, list):
        temp_mods = []
        anns["temporary_modifiers"] = temp_mods
    temp_mods.append(
        {
            "source_ref": intent.source_ref,
            "power_delta": power_delta,
            "toughness_delta": toughness_delta,
            "keywords": ["indestructible"] if gains_indestructible else [],
            "duration": "until_end_of_turn",
            "source_tag": SLIMY_PIPER_TEMPLATE_ID,
            "turn_sequence": intent.turn_sequence,
        }
    )

    if gains_indestructible:
        temp_kws = anns.get("temporary_keywords")
        if not isinstance(temp_kws, list):
            temp_kws = []
            anns["temporary_keywords"] = temp_kws
        if "indestructible" not in temp_kws:
            temp_kws.append("indestructible")

    details = {
        "source_ref": intent.source_ref,
        "applied": True,
        "creature_count": creature_count,
        "power_delta": power_delta,
        "toughness_delta": toughness_delta,
        "gains_indestructible": gains_indestructible,
        "duration": "until_end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    if gains_indestructible:
        summary = (
            f"{SLIMY_PIPER_NAME}: {creature_count} creatures controlled; "
            f"got +2/+2 and indestructible until end of turn"
        )
    else:
        summary = (
            f"{SLIMY_PIPER_NAME}: {creature_count} creatures controlled; "
            f"got +1/+1 until end of turn"
        )
    _log_event(sink, actor, SLIMY_PIPER_EVENT, summary, details)
    return actor, details


def _execute_battlefield_scavenger_exert(
    sink: Any,
    intent: BattlefieldScavengerExertIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.exert:
        details = {
            "source_ref": intent.source_ref,
            "exerted": False,
            "reason": "declined",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            BATTLEFIELD_SCAVENGER_EXERT_EVENT,
            f"{BATTLEFIELD_SCAVENGER_NAME}: declined to exert",
            details,
        )
        return actor, details

    source = _card_by_ref(sink, intent.source_ref)
    if source is None or not _on_battlefield(source):
        details = {
            "source_ref": intent.source_ref,
            "exerted": False,
            "reason": "source_not_on_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            BATTLEFIELD_SCAVENGER_EXERT_EVENT,
            f"{BATTLEFIELD_SCAVENGER_NAME}: cannot exert (source not on battlefield)",
            details,
        )
        return actor, details

    used_native = False
    if hasattr(sink, "state") and hasattr(sink, "_log"):
        try:
            from ..tap_state import exert_permanent

            exert_permanent(
                sink,
                source,
                actor=actor,
                linked_program=None,
                trigger_batch=None,
            )
            used_native = True
        except Exception:
            used_native = False

    if not used_native:
        anns = getattr(source, "annotations", None)
        if not isinstance(anns, dict):
            anns = dict(anns) if isinstance(anns, Mapping) else {}
            source.annotations = anns
        anns["exerted_by"] = actor
        anns["exerted_turn_sequence"] = intent.turn_sequence
        anns["skip_next_untap_of"] = actor

        state = _resolve_state(sink)
        players = getattr(state, "players", None) or {}
        player = players.get(actor)
        if player is not None:
            stats = getattr(player, "stats", None)
            if isinstance(stats, dict):
                exerted_list = stats.get(BATTLEFIELD_SCAVENGER_EXERT_STATS_KEY)
                if not isinstance(exerted_list, list):
                    exerted_list = []
                    stats[BATTLEFIELD_SCAVENGER_EXERT_STATS_KEY] = exerted_list
                exerted_list.append(
                    {
                        "source_ref": intent.source_ref,
                        "object_id": str(getattr(source, "object_id", "") or ""),
                        "turn_sequence": intent.turn_sequence,
                    }
                )

    details = {
        "source_ref": intent.source_ref,
        "exerted": True,
        "used_native_exert": used_native,
        "skip_next_untap_of": actor,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        BATTLEFIELD_SCAVENGER_EXERT_EVENT,
        f"{BATTLEFIELD_SCAVENGER_NAME}: exerted {intent.source_ref}",
        details,
    )
    return actor, details


def _execute_battlefield_scavenger_loot(
    sink: Any,
    intent: BattlefieldScavengerLootIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.discard_ref:
        details = {
            "source_ref": intent.source_ref,
            "discarded": False,
            "discarded_ref": None,
            "drawn": False,
            "drawn_ref": None,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            BATTLEFIELD_SCAVENGER_LOOT_EVENT,
            f"{BATTLEFIELD_SCAVENGER_NAME}: declined to discard",
            details,
        )
        return actor, details

    discard_card = _card_by_ref(sink, intent.discard_ref)
    if (
        discard_card is None
        or str(getattr(discard_card, "zone", "")).lower() != "hand"
        or str(getattr(discard_card, "owner", "") or "") != actor
    ):
        raise SemanticNodeError(
            f"Illegal discard target for {BATTLEFIELD_SCAVENGER_NAME}: {intent.discard_ref!r}"
        )

    _move_card_zone(
        sink,
        discard_card,
        "graveyard",
        owner_seat=actor,
        from_zone="hand",
    )

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    player = players.get(actor)
    drawn = False
    drawn_ref: str | None = None
    if player is not None:
        library = (getattr(player, "zones", None) or {}).get("library")
        if isinstance(library, list) and library:
            top_oid = str(library[0])
            top_card = (getattr(state, "cards", None) or {}).get(top_oid)
            if top_card is not None:
                _move_card_zone(
                    sink,
                    top_card,
                    "hand",
                    owner_seat=actor,
                    from_zone="library",
                )
                drawn = True
                drawn_ref = str(getattr(top_card, "ref", "") or "")

    details = {
        "source_ref": intent.source_ref,
        "discarded": True,
        "discarded_ref": intent.discard_ref,
        "drawn": drawn,
        "drawn_ref": drawn_ref,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{BATTLEFIELD_SCAVENGER_NAME}: discarded {intent.discard_ref}"
        + (f" and drew {drawn_ref}" if drawn else " (library empty)")
    )
    _log_event(sink, actor, BATTLEFIELD_SCAVENGER_LOOT_EVENT, summary, details)
    return actor, details
