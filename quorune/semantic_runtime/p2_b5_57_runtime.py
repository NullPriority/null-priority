"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-237`` (``p2-b5-57``).

Cards covered:
1. Vengeful Villagers (``ad6442c2-7aa2-4c24-8133-f679a3499bde``)
   - ``Whenever this creature attacks, choose target creature an opponent
     controls. Tap it, then you may sacrifice an artifact or creature. If you
     do, put a stun counter on the chosen creature.``

2. Waterbender's Restoration (``285046f6-b3c4-4eb7-8712-9dffebabc762``)
   - ``As an additional cost to cast this spell, waterbend {X}.``
   - ``Exile X target creatures you control. Return those cards to the
     battlefield under their owner's control at the beginning of the next end
     step.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..tap_state import STUN_COUNTER_NAME
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VENGEFUL_VILLAGERS_ORACLE_ID = "ad6442c2-7aa2-4c24-8133-f679a3499bde"
VENGEFUL_VILLAGERS_NAME = "Vengeful Villagers"
VENGEFUL_VILLAGERS_TEMPLATE_ID = "p2-b5-57-vengeful-villagers-v1"
VENGEFUL_VILLAGERS_OP = "p2_b5_57_vengeful_villagers"
VENGEFUL_VILLAGERS_SAC_OP = "p2_b5_57_vengeful_villagers_sac"
VENGEFUL_VILLAGERS_HANDLER_ID = "choice.p2_b5_57.vengeful_villagers.v1"
VENGEFUL_VILLAGERS_SAC_HANDLER_ID = "choice.p2_b5_57.vengeful_villagers_sac.v1"
VENGEFUL_VILLAGERS_CAPABILITY = "trigger.attacks.vengeful_villagers_tap_may_sac_stun"
VENGEFUL_VILLAGERS_TAP_EVENT = "p2.b5_57.vengeful_villagers.tapped"
VENGEFUL_VILLAGERS_SAC_EVENT = "p2.b5_57.vengeful_villagers.sacrifice_resolved"
VILLAGERS_OPTION_DECLINE = "decline"

WATERBENDERS_RESTORATION_ORACLE_ID = "285046f6-b3c4-4eb7-8712-9dffebabc762"
WATERBENDERS_RESTORATION_NAME = "Waterbender's Restoration"
WATERBENDERS_RESTORATION_TEMPLATE_ID = "p2-b5-57-waterbenders-restoration-v1"
WATERBENDERS_RESTORATION_COST_OP = "p2_b5_57_waterbenders_restoration_cost"
WATERBENDERS_RESTORATION_OP = "p2_b5_57_waterbenders_restoration"
WATERBENDERS_RESTORATION_RETURN_OP = "p2_b5_57_waterbenders_restoration_return"
WATERBENDERS_RESTORATION_HANDLER_ID = "choice.p2_b5_57.waterbenders_restoration.v1"
WATERBENDERS_RESTORATION_COST_CAPABILITY = "cost.waterbenders_restoration.waterbend_x"
WATERBENDERS_RESTORATION_CAPABILITY = "spell.waterbenders_restoration.waterbend_x_blink_creatures"
WATERBENDERS_RESTORATION_EXILE_EVENT = "p2.b5_57.waterbenders_restoration.exiled"
WATERBENDERS_RESTORATION_RETURN_EVENT = "p2.b5_57.waterbenders_restoration.returned"
WATERBENDERS_RESTORATION_STATS_KEY = "p2_b5_57_waterbenders_restoration_riders"

P2_B5_57_ORACLE_IDS: dict[str, str] = {
    VENGEFUL_VILLAGERS_NAME: VENGEFUL_VILLAGERS_ORACLE_ID,
    WATERBENDERS_RESTORATION_NAME: WATERBENDERS_RESTORATION_ORACLE_ID,
}

P2_B5_57_OPS: frozenset[str] = frozenset(
    {
        VENGEFUL_VILLAGERS_OP,
        VENGEFUL_VILLAGERS_SAC_OP,
        WATERBENDERS_RESTORATION_COST_OP,
        WATERBENDERS_RESTORATION_OP,
        WATERBENDERS_RESTORATION_RETURN_OP,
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


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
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


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    return "creature" in _card_types(host_or_query, card)


def _is_legal_artifact_or_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types = _card_types(host_or_query, card)
    return "artifact" in types or "creature" in types


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("graveyard", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def _exile_cards_simultaneously(
    sink: Any,
    cards: list[Any],
    exiling_controller: str,
) -> None:
    """Exile ``cards`` simultaneously using ZoneTransitionOwner when available."""
    if not cards:
        return
    state = _resolve_state(sink)
    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        owner_helper = ZoneTransitionOwner(sink)
        oids = tuple(str(getattr(c, "object_id", "")) for c in cards)
        if len(oids) == 1:
            owner_helper.move_card(
                oids[0],
                "exile",
                exiling_controller=exiling_controller,
            )
            return
        try:
            owner_helper.move_cards_simultaneously(
                oids,
                "exile",
                destination_controllers={
                    oid: str(getattr(state.cards[oid], "owner", None) or exiling_controller)
                    for oid in oids
                    if oid in getattr(state, "cards", {})
                },
            )
            return
        except Exception:
            for oid in oids:
                owner_helper.move_card(
                    oid,
                    "exile",
                    exiling_controller=exiling_controller,
                )
            return

    players = getattr(state, "players", {}) or {}
    for card in cards:
        oid = str(getattr(card, "object_id", ""))
        owner = str(getattr(card, "owner", None) or exiling_controller)
        old_zone = str(getattr(card, "zone", "") or "")
        old_controller = str(getattr(card, "controller", None) or owner)
        if old_zone and old_controller in players:
            src_zone = players[old_controller].zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
        dest_player = players.get(owner)
        if dest_player is not None:
            dest_zone = dest_player.zones.setdefault("exile", [])
            if oid not in dest_zone:
                dest_zone.append(oid)
        card.zone = "exile"
        card.controller = owner
        card.tapped = False


def _return_card_to_battlefield_under_owner(sink: Any, card: Any, actor: str) -> None:
    """Return an exiled ``card`` to the battlefield under its owner's control."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "battlefield", controller=owner, tapped=False)
        return

    players = getattr(state, "players", {}) or {}
    for p in players.values():
        src_zone = p.zones.get("exile", [])
        if oid in src_zone:
            src_zone.remove(oid)
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("battlefield", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "battlefield"
    card.controller = owner
    card.tapped = False
    card.marked_damage = 0


# ---------------------------------------------------------------------------
# Public legality & waterbend helpers
# ---------------------------------------------------------------------------

def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) != controller
        and getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_own_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_sac_artifacts_or_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_legal_artifact_or_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_waterbend_tap_candidates(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return untapped artifacts or creatures controlled by ``controller``.

    Per ruling 12911 for waterbend, creatures with summoning sickness may be
    tapped to help pay a waterbend cost.
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and not bool(getattr(card, "tapped", False))
        and _is_legal_artifact_or_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def compute_waterbend_payment(
    host_or_query: Any,
    controller: str,
    x_value: int,
    tapped_refs: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Validate a waterbend ``{X}`` payment plan and compute remaining generic mana.

    Each distinct legal untapped artifact or creature in ``tapped_refs`` pays
    for ``{1}`` of the generic mana in waterbend ``{X}``, up to ``x_value``
    (rulings 12907 / 12909 / 12910 / 12911).
    """
    if x_value < 0:
        raise ValueError(f"Waterbend X must be non-negative, got {x_value}")
    unique_tapped = tuple(dict.fromkeys(tapped_refs))
    if len(unique_tapped) > x_value:
        raise ValueError(
            f"Cannot tap {len(unique_tapped)} permanents to pay waterbend {{{x_value}}}"
        )
    legal = set(legal_waterbend_tap_candidates(host_or_query, controller))
    illegal = [r for r in unique_tapped if r not in legal]
    if illegal:
        raise ValueError(f"Illegal waterbend tap candidate(s): {', '.join(illegal)}")
    return {
        "x_value": x_value,
        "tapped_refs": unique_tapped,
        "tap_reduction": len(unique_tapped),
        "remaining_generic_mana": x_value - len(unique_tapped),
        "colored_mana": "{U}{U}",
    }


def apply_waterbend_tap_cost(
    sink: Any,
    controller: str,
    x_value: int,
    tapped_refs: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Validate and tap the chosen artifacts/creatures to pay waterbend ``{X}``."""
    plan = compute_waterbend_payment(sink, controller, x_value, tapped_refs)
    for ref in plan["tapped_refs"]:
        card = _card_by_object_id_or_ref(sink, ref)
        if card is not None:
            card.tapped = True
    return plan


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VengefulVillagersTapIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = VENGEFUL_VILLAGERS_CAPABILITY


@dataclass(frozen=True)
class VengefulVillagersSacStunIntent:
    controller: str
    source_ref: str
    target_ref: str
    sacrifice_ref: str
    capability: str = VENGEFUL_VILLAGERS_CAPABILITY


@dataclass(frozen=True)
class WaterbendersRestorationExileIntent:
    controller: str
    source_ref: str
    target_refs: tuple[str, ...]
    x_value: int
    turn_sequence: int
    capability: str = WATERBENDERS_RESTORATION_CAPABILITY


@dataclass(frozen=True)
class WaterbendersRestorationReturnIntent:
    controller: str
    source_ref: str
    exiled_refs: tuple[str, ...]
    rider_id: str = ""
    capability: str = WATERBENDERS_RESTORATION_CAPABILITY


P2_B5_57_INTENT_TYPES = (
    VengefulVillagersTapIntent,
    VengefulVillagersSacStunIntent,
    WaterbendersRestorationExileIntent,
    WaterbendersRestorationReturnIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_vengeful_villagers_tap(
    sink: Any,
    intent: VengefulVillagersTapIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    legal = (
        target is not None
        and getattr(target, "controller", None) != actor
        and _is_legal_battlefield_creature(sink, target)
    )
    if not legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "tapped": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            VENGEFUL_VILLAGERS_TAP_EVENT,
            f"{VENGEFUL_VILLAGERS_NAME}: tap fizzled ({intent.target_ref} not a legal opponent creature)",
            details,
        )
        return actor, details

    already_tapped = bool(getattr(target, "tapped", False))
    target.tapped = True
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "tapped": True,
        "already_tapped": already_tapped,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        VENGEFUL_VILLAGERS_TAP_EVENT,
        f"{VENGEFUL_VILLAGERS_NAME}: tapped {target.ref}",
        details,
    )
    return actor, details


def _execute_vengeful_villagers_sac_stun(
    sink: Any,
    intent: VengefulVillagersSacStunIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    if not intent.sacrifice_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "sacrifice_ref": "",
            "sacrificed": False,
            "stun_added": False,
            "declined": True,
        }
        _log_event(
            sink,
            actor,
            VENGEFUL_VILLAGERS_SAC_EVENT,
            f"{VENGEFUL_VILLAGERS_NAME}: declined to sacrifice an artifact or creature",
            details,
        )
        return actor, details

    sac = _card_by_object_id_or_ref(sink, intent.sacrifice_ref)
    sac_legal = (
        sac is not None
        and getattr(sac, "controller", None) == actor
        and _is_legal_artifact_or_creature(sink, sac)
    )
    if not sac_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "sacrifice_ref": intent.sacrifice_ref,
            "sacrificed": False,
            "stun_added": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            VENGEFUL_VILLAGERS_SAC_EVENT,
            f"{VENGEFUL_VILLAGERS_NAME}: sacrifice skipped ({intent.sacrifice_ref} not a legal artifact or creature)",
            details,
        )
        return actor, details

    sac_ref = str(sac.ref)
    _move_card_to_graveyard(sink, sac, actor)

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    stun_added = False
    stun_total = 0
    if _is_battlefield_permanent(target):
        counters = getattr(target, "counters", None)
        if counters is None:
            counters = {}
            setattr(target, "counters", counters)
        stun_total = int(counters.get(STUN_COUNTER_NAME, 0) or 0) + 1
        counters[STUN_COUNTER_NAME] = stun_total
        stun_added = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "sacrifice_ref": sac_ref,
        "sacrificed": True,
        "stun_added": stun_added,
        "stun_counters": stun_total,
        "declined": False,
    }
    _log_event(
        sink,
        actor,
        VENGEFUL_VILLAGERS_SAC_EVENT,
        f"{VENGEFUL_VILLAGERS_NAME}: sacrificed {sac_ref}, stun_added={stun_added}",
        details,
    )
    return actor, details


def _execute_waterbenders_restoration_exile(
    sink: Any,
    intent: WaterbendersRestorationExileIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    to_exile: list[Any] = []
    seen: set[str] = set()
    for raw_ref in intent.target_refs:
        card = _card_by_object_id_or_ref(sink, raw_ref)
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if getattr(card, "controller", None) != actor:
            continue
        if not _is_legal_battlefield_creature(sink, card):
            continue
        seen.add(ref)
        to_exile.append(card)

    if not to_exile:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "x_value": intent.x_value,
            "exiled_refs": [],
            "rider_id": "",
            "fizzled": intent.x_value > 0,
        }
        _log_event(
            sink,
            actor,
            WATERBENDERS_RESTORATION_EXILE_EVENT,
            f"{WATERBENDERS_RESTORATION_NAME}: no creatures exiled (x={intent.x_value})",
            details,
        )
        return actor, details

    exiled_entries = [
        {
            "object_id": str(getattr(c, "object_id", "")),
            "ref": str(getattr(c, "ref", "")),
            "owner": str(getattr(c, "owner", None) or actor),
            "is_token": bool(getattr(c, "is_token", False)),
        }
        for c in to_exile
    ]
    _exile_cards_simultaneously(sink, to_exile, actor)

    rider_id = f"wr:{intent.source_ref}:{intent.turn_sequence}:{len(exiled_entries)}"
    rider = {
        "rider_id": rider_id,
        "source_ref": intent.source_ref,
        "controller": actor,
        "turn_sequence": intent.turn_sequence,
        "entries": exiled_entries,
        "trigger_on": "next_end_step",
        "consumed": False,
    }
    players = getattr(state, "players", {}) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, WATERBENDERS_RESTORATION_STATS_KEY).append(rider)

    exiled_refs = [e["ref"] for e in exiled_entries]
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "x_value": intent.x_value,
        "exiled_refs": exiled_refs,
        "rider_id": rider_id,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        WATERBENDERS_RESTORATION_EXILE_EVENT,
        f"{WATERBENDERS_RESTORATION_NAME}: exiled {len(exiled_refs)} creature(s)",
        details,
    )
    return actor, details


def _execute_waterbenders_restoration_return(
    sink: Any,
    intent: WaterbendersRestorationReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    returned: list[dict[str, str]] = []
    skipped: list[str] = []

    for ref in intent.exiled_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if card is None or getattr(card, "zone", None) != "exile":
            skipped.append(ref)
            continue
        if bool(getattr(card, "is_token", False)):
            skipped.append(ref)
            continue
        owner = str(getattr(card, "owner", None) or actor)
        _return_card_to_battlefield_under_owner(sink, card, actor)
        returned.append({"ref": str(getattr(card, "ref", ref)), "owner": owner})

    if intent.rider_id:
        players = getattr(state, "players", {}) or {}
        pstate = players.get(actor)
        if pstate is not None:
            for rider in (getattr(pstate, "stats", {}) or {}).get(
                WATERBENDERS_RESTORATION_STATS_KEY, ()
            ):
                if isinstance(rider, dict) and rider.get("rider_id") == intent.rider_id:
                    rider["consumed"] = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "rider_id": intent.rider_id,
        "returned": returned,
        "skipped": skipped,
    }
    _log_event(
        sink,
        actor,
        WATERBENDERS_RESTORATION_RETURN_EVENT,
        f"{WATERBENDERS_RESTORATION_NAME}: returned {len(returned)} card(s) under owner's control",
        details,
    )
    return actor, details


def execute_p2_b5_57_end_step_returns(
    sink: Any,
    actor: str | None = None,
) -> list[dict[str, Any]]:
    """Resolve all unconsumed Waterbender's Restoration delayed end-step riders."""
    state = _resolve_state(sink)
    players = getattr(state, "players", {}) or {}
    seats = [actor] if actor is not None else list(players.keys())
    results: list[dict[str, Any]] = []
    for seat in seats:
        pstate = players.get(seat)
        if pstate is None:
            continue
        riders = (getattr(pstate, "stats", {}) or {}).get(
            WATERBENDERS_RESTORATION_STATS_KEY, ()
        )
        for rider in list(riders):
            if not isinstance(rider, dict) or rider.get("consumed"):
                continue
            entries = rider.get("entries") or ()
            exiled_refs = tuple(
                str(e["ref"])
                for e in entries
                if isinstance(e, Mapping) and e.get("ref") and not e.get("is_token")
            )
            intent = WaterbendersRestorationReturnIntent(
                controller=str(rider.get("controller") or seat),
                source_ref=str(rider.get("source_ref") or ""),
                exiled_refs=exiled_refs,
                rider_id=str(rider.get("rider_id") or ""),
            )
            _, details = _execute_waterbenders_restoration_return(sink, intent)
            results.append(details)
    return results


def execute_p2_b5_57_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VengefulVillagersTapIntent):
        return _execute_vengeful_villagers_tap(sink, intent)
    if isinstance(intent, VengefulVillagersSacStunIntent):
        return _execute_vengeful_villagers_sac_stun(sink, intent)
    if isinstance(intent, WaterbendersRestorationExileIntent):
        return _execute_waterbenders_restoration_exile(sink, intent)
    if isinstance(intent, WaterbendersRestorationReturnIntent):
        return _execute_waterbenders_restoration_return(sink, intent)
    raise TypeError(f"Unsupported p2_b5_57 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_57_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_57_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
