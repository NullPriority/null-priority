"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-254`` (``p2-b6-14``).

Cards covered:
1. Tenacious Underdog (Creature — Human Warrior)
   - ``Blitz—{2}{B}{B}, Pay 2 life.``
   - ``You may cast this card from your graveyard using its blitz ability.``

2. Brazen Blademaster (Creature — Orc Pirate)
   - ``Whenever this creature attacks while you control two or more artifacts,
     it gets +2/+1 until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TENACIOUS_UNDERDOG_NAME = "Tenacious Underdog"
TENACIOUS_UNDERDOG_BLITZ_TEMPLATE_ID = "p2-b6-14-tenacious-underdog-blitz-v1"
TENACIOUS_UNDERDOG_GY_BLITZ_TEMPLATE_ID = "p2-b6-14-tenacious-underdog-gy-blitz-v1"
TENACIOUS_UNDERDOG_BLITZ_OP = "p2_b6_14_tenacious_underdog_blitz"
TENACIOUS_UNDERDOG_GY_BLITZ_OP = "p2_b6_14_tenacious_underdog_graveyard_blitz"
TENACIOUS_UNDERDOG_BLITZ_DIE_OP = "p2_b6_14_tenacious_underdog_blitz_die"
TENACIOUS_UNDERDOG_BLITZ_SAC_OP = "p2_b6_14_tenacious_underdog_blitz_sac"
TENACIOUS_UNDERDOG_BLITZ_HANDLER_ID = "choice.p2_b6_14.tenacious_underdog_blitz.v1"
TENACIOUS_UNDERDOG_GY_BLITZ_HANDLER_ID = "choice.p2_b6_14.tenacious_underdog_gy_blitz.v1"
TENACIOUS_UNDERDOG_BLITZ_DIE_HANDLER_ID = "choice.p2_b6_14.tenacious_underdog_blitz_die.v1"
TENACIOUS_UNDERDOG_BLITZ_SAC_HANDLER_ID = "choice.p2_b6_14.tenacious_underdog_blitz_sac.v1"
TENACIOUS_UNDERDOG_BLITZ_CAPABILITY = "cast.tenacious_underdog.blitz_life_cost"
TENACIOUS_UNDERDOG_GY_BLITZ_CAPABILITY = "cast.tenacious_underdog.graveyard_blitz"
TENACIOUS_UNDERDOG_BLITZ_CAST_EVENT = "p2.b6_14.tenacious_underdog.blitz_cast"
TENACIOUS_UNDERDOG_BLITZ_DIE_EVENT = "p2.b6_14.tenacious_underdog.blitz_die_draw"
TENACIOUS_UNDERDOG_BLITZ_SAC_EVENT = "p2.b6_14.tenacious_underdog.blitz_end_step_sac"
TENACIOUS_UNDERDOG_STATS_KEY = "p2_b6_14_tenacious_underdog_blitz_riders"
TENACIOUS_UNDERDOG_BLITZ_LIFE_COST = 2
TENACIOUS_UNDERDOG_BLITZ_MANA_COST = "{2}{B}{B}"
TENACIOUS_UNDERDOG_CHOICE_CAST = "cast_blitz"
TENACIOUS_UNDERDOG_CHOICE_DECLINE = "decline"

BRAZEN_BLADEMASTER_NAME = "Brazen Blademaster"
BRAZEN_BLADEMASTER_TEMPLATE_ID = "p2-b6-14-brazen-blademaster-v1"
BRAZEN_BLADEMASTER_OP = "p2_b6_14_brazen_blademaster_attack"
BRAZEN_BLADEMASTER_HANDLER_ID = "choice.p2_b6_14.brazen_blademaster.v1"
BRAZEN_BLADEMASTER_CAPABILITY = "trigger.brazen_blademaster.attack_two_artifacts_pump"
BRAZEN_BLADEMASTER_EVENT = "p2.b6_14.brazen_blademaster.attack_resolved"
BRAZEN_BLADEMASTER_PUMP_ANNOTATION = "p2_b6_14_brazen_blademaster_pump"
BRAZEN_BLADEMASTER_STATS_KEY = "p2_b6_14_brazen_blademaster_riders"
BRAZEN_BLADEMASTER_CHOICE_RESOLVE = "resolve"

P2_B6_14_OPS: frozenset[str] = frozenset(
    {
        TENACIOUS_UNDERDOG_BLITZ_OP,
        TENACIOUS_UNDERDOG_GY_BLITZ_OP,
        TENACIOUS_UNDERDOG_BLITZ_DIE_OP,
        TENACIOUS_UNDERDOG_BLITZ_SAC_OP,
        BRAZEN_BLADEMASTER_OP,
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


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.setdefault("p2_b6_14_riders", [])
        if not isinstance(bucket, list):
            bucket = []
            ann["p2_b6_14_riders"] = bucket
        return bucket
    return []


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


def _move_card_zone(sink: Any, card: Any, destination: str, *, controller: str | None = None) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    old_zone = getattr(card, "zone", None)
    old_controller = getattr(card, "controller", None)
    owner = getattr(card, "owner", None) or old_controller
    dest_owner = owner if destination in ("graveyard", "hand", "library", "exile") else (controller or old_controller)

    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        kwargs: dict[str, Any] = {}
        if destination == "battlefield" and dest_owner is not None:
            kwargs["controller"] = dest_owner
        move_fn(oid, destination, **kwargs)
        return

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    if old_zone and old_controller in players:
        old_list = players[old_controller].zones.get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    elif old_zone and owner in players:
        old_list = players[owner].zones.get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    card.zone = destination
    if destination == "battlefield" and dest_owner is not None:
        card.controller = dest_owner
    if dest_owner in players:
        dest_list = players[dest_owner].zones.setdefault(destination, [])
        if oid not in dest_list:
            dest_list.append(oid)


def _draw_one_card(sink: Any, seat: str) -> tuple[bool, str | None]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return False, None
    library = player.zones.setdefault("library", [])
    if not library:
        return False, None
    oid = library.pop()
    cards = getattr(state, "cards", None) or {}
    card = cards.get(oid)
    hand = player.zones.setdefault("hand", [])
    if oid not in hand:
        hand.append(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
        return True, str(getattr(card, "ref", oid))
    return True, str(oid)


def _effective_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including Layer 7c deltas on annotations."""
    base: int | None = None
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                base = val
        except Exception:
            base = None
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get(stat)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, stat, None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    delta = plus - minus
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        delta_key = f"{stat}_delta"
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            d = entry.get(delta_key)
            if isinstance(d, int) and not isinstance(d, bool):
                delta += d
    return base + delta


# ---------------------------------------------------------------------------
# Mana payment helper for Blitz {2}{B}{B}
# ---------------------------------------------------------------------------

def _can_pay_blitz_mana(player_state: Any) -> bool:
    pool = getattr(player_state, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return False
    black = int(pool.get("B", 0) or 0)
    if black < 2:
        return False
    total = sum(int(v or 0) for v in pool.values())
    return total >= 4


def _pay_blitz_mana(player_state: Any) -> bool:
    pool = getattr(player_state, "mana_pool", None)
    if not isinstance(pool, dict) or not _can_pay_blitz_mana(player_state):
        return False
    pool["B"] = int(pool.get("B", 0) or 0) - 2
    remaining = 2
    # Prefer paying generic with colorless "C" first, then other colors, then remaining "B".
    for color in ("C", "W", "U", "R", "G", "B"):
        if remaining <= 0:
            break
        avail = int(pool.get(color, 0) or 0)
        if avail > 0:
            take = min(avail, remaining)
            pool[color] = avail - take
            remaining -= take
    return remaining == 0


# ---------------------------------------------------------------------------
# Legality & query helpers
# ---------------------------------------------------------------------------

def can_cast_tenacious_underdog_with_blitz(
    host_or_query: Any,
    card: Any,
    seat: str,
    *,
    from_graveyard: bool = False,
    check_mana: bool = False,
) -> bool:
    """Return True if ``seat`` may cast ``Tenacious Underdog`` for its blitz cost."""
    if card is None or not seat:
        return False
    expected_zone = "graveyard" if from_graveyard else "hand"
    if getattr(card, "zone", None) != expected_zone:
        return False
    owner = getattr(card, "owner", None) or getattr(card, "controller", None)
    if owner != seat:
        return False
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return False
    if int(getattr(player, "life", 0) or 0) < TENACIOUS_UNDERDOG_BLITZ_LIFE_COST:
        return False
    if check_mana and not _can_pay_blitz_mana(player):
        return False
    return True


def count_controlled_artifacts(host_or_query: Any, controller: str) -> int:
    """Count artifacts on the battlefield controlled by ``controller``."""
    if not controller:
        return 0
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if "artifact" in _card_types(host_or_query, card):
            count += 1
    return count


def brazen_blademaster_condition_met(host_or_query: Any, controller: str) -> bool:
    """CR 603.4 intervening-if check: controller controls two or more artifacts."""
    return count_controlled_artifacts(host_or_query, controller) >= 2


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TenaciousUnderdogBlitzCastIntent:
    controller: str
    source_ref: str
    from_graveyard: bool = False
    life_cost: int = TENACIOUS_UNDERDOG_BLITZ_LIFE_COST
    pay_mana: bool = False


@dataclass(frozen=True, slots=True)
class TenaciousUnderdogBlitzDieIntent:
    controller: str
    source_ref: str
    blitz_turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class TenaciousUnderdogBlitzSacIntent:
    controller: str
    source_ref: str
    blitz_turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class BrazenBlademasterAttackIntent:
    controller: str
    source_ref: str


P2_B6_14_INTENT_TYPES: tuple[type, ...] = (
    TenaciousUnderdogBlitzCastIntent,
    TenaciousUnderdogBlitzDieIntent,
    TenaciousUnderdogBlitzSacIntent,
    BrazenBlademasterAttackIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_tenacious_underdog_blitz_cast(
    sink: Any,
    intent: TenaciousUnderdogBlitzCastIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(actor)
    card = _card_by_object_id_or_ref(sink, intent.source_ref)

    if player is None or not can_cast_tenacious_underdog_with_blitz(
        sink,
        card,
        actor,
        from_graveyard=intent.from_graveyard,
        check_mana=intent.pay_mana,
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "from_graveyard": bool(intent.from_graveyard),
            "blitzed": False,
            "reason": "illegal_blitz_cast",
        }
        _log_event(
            sink,
            actor,
            TENACIOUS_UNDERDOG_BLITZ_CAST_EVENT,
            f"{TENACIOUS_UNDERDOG_NAME}: blitz cast rejected for {intent.source_ref}",
            details,
        )
        return actor, details

    life_cost = int(intent.life_cost)
    if life_cost > 0:
        player.life = int(getattr(player, "life", 0) or 0) - life_cost

    mana_paid = False
    if intent.pay_mana:
        mana_paid = _pay_blitz_mana(player)

    cur_turn = _current_turn_sequence(sink)
    _move_card_zone(sink, card, "battlefield", controller=actor)
    card.entered_battlefield_turn_sequence = cur_turn

    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        card.annotations = ann
    ann["p2_b6_14_blitzed"] = True
    ann["p2_b6_14_blitz_turn_sequence"] = cur_turn
    ann["p2_b6_14_blitz_controller"] = actor
    keywords = list(ann.get("keywords") or [])
    if "haste" not in {str(k).lower() for k in keywords}:
        keywords.append("haste")
    ann["keywords"] = keywords

    state_ann = _ensure_annotations_list(state)
    state_ann.append(
        {
            "source_ref": str(card.ref),
            "target_ref": str(card.ref),
            "controller": actor,
            "granted_keywords": ["haste"],
            "expires": "permanent_incarnation",
            "turn_sequence": cur_turn,
            "kind": "p2_b6_14_blitz_haste",
        }
    )

    rider = {
        "source_ref": str(card.ref),
        "object_id": str(card.object_id),
        "controller": actor,
        "from_graveyard": bool(intent.from_graveyard),
        "blitz_turn_sequence": cur_turn,
        "life_paid": life_cost,
        "mana_paid": mana_paid,
        "draw_on_death": True,
        "sacrifice_at_end_step": True,
        "sacrificed": False,
    }
    _ensure_stats_list(player, TENACIOUS_UNDERDOG_STATS_KEY).append(rider)

    details = {
        "source_ref": str(card.ref),
        "controller": actor,
        "from_graveyard": bool(intent.from_graveyard),
        "blitzed": True,
        "life_paid": life_cost,
        "mana_paid": mana_paid,
        "haste_granted": True,
        "blitz_turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        TENACIOUS_UNDERDOG_BLITZ_CAST_EVENT,
        f"{TENACIOUS_UNDERDOG_NAME}: cast with blitz from {'graveyard' if intent.from_graveyard else 'hand'} (paid {life_cost} life)",
        details,
    )
    return actor, details


def _execute_tenacious_underdog_blitz_die(
    sink: Any,
    intent: TenaciousUnderdogBlitzDieIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(actor)
    if player is None:
        return actor, {"source_ref": intent.source_ref, "controller": actor, "drew_card": False}

    riders = _ensure_stats_list(player, TENACIOUS_UNDERDOG_STATS_KEY)
    matching = next(
        (
            r
            for r in riders
            if r.get("source_ref") == intent.source_ref
            and r.get("draw_on_death")
            and not r.get("death_draw_triggered")
            and (
                not intent.blitz_turn_sequence
                or r.get("blitz_turn_sequence") == intent.blitz_turn_sequence
            )
        ),
        None,
    )
    if matching is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "drew_card": False,
            "reason": "no_matching_blitz_incarnation",
        }
        _log_event(
            sink,
            actor,
            TENACIOUS_UNDERDOG_BLITZ_DIE_EVENT,
            f"{TENACIOUS_UNDERDOG_NAME}: blitz death draw skipped (no matching incarnation)",
            details,
        )
        return actor, details

    matching["death_draw_triggered"] = True
    drew, drawn_ref = _draw_one_card(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "drew_card": drew,
        "drawn_ref": drawn_ref,
        "empty_library": not drew,
    }
    _log_event(
        sink,
        actor,
        TENACIOUS_UNDERDOG_BLITZ_DIE_EVENT,
        f"{TENACIOUS_UNDERDOG_NAME}: blitz death trigger drew={drew}",
        details,
    )
    return actor, details


def _execute_tenacious_underdog_blitz_sac(
    sink: Any,
    intent: TenaciousUnderdogBlitzSacIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(actor)
    card = _card_by_object_id_or_ref(sink, intent.source_ref)

    if player is None or card is None or getattr(card, "zone", None) != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "sacrificed": False,
            "reason": "not_on_battlefield",
        }
        _log_event(
            sink,
            actor,
            TENACIOUS_UNDERDOG_BLITZ_SAC_EVENT,
            f"{TENACIOUS_UNDERDOG_NAME}: end-step blitz sacrifice skipped (not on battlefield)",
            details,
        )
        return actor, details

    ann = getattr(card, "annotations", None) or {}
    if not ann.get("p2_b6_14_blitzed"):
        details = {
            "source_ref": str(card.ref),
            "controller": actor,
            "sacrificed": False,
            "reason": "not_blitzed_incarnation",
        }
        _log_event(
            sink,
            actor,
            TENACIOUS_UNDERDOG_BLITZ_SAC_EVENT,
            f"{TENACIOUS_UNDERDOG_NAME}: end-step blitz sacrifice skipped (not blitzed incarnation)",
            details,
        )
        return actor, details

    blitz_seq = int(ann.get("p2_b6_14_blitz_turn_sequence", 0) or 0)
    if intent.blitz_turn_sequence and blitz_seq != intent.blitz_turn_sequence:
        details = {
            "source_ref": str(card.ref),
            "controller": actor,
            "sacrificed": False,
            "reason": "incarnation_mismatch",
        }
        _log_event(
            sink,
            actor,
            TENACIOUS_UNDERDOG_BLITZ_SAC_EVENT,
            f"{TENACIOUS_UNDERDOG_NAME}: end-step blitz sacrifice skipped (incarnation mismatch)",
            details,
        )
        return actor, details

    # Clear blitz marker before moving to graveyard (CR 400.7).
    ann["p2_b6_14_blitzed"] = False
    _move_card_zone(sink, card, "graveyard")

    riders = _ensure_stats_list(player, TENACIOUS_UNDERDOG_STATS_KEY)
    for r in riders:
        if r.get("source_ref") == str(card.ref) and not r.get("sacrificed"):
            r["sacrificed"] = True
            break

    details = {
        "source_ref": str(card.ref),
        "controller": actor,
        "sacrificed": True,
    }
    _log_event(
        sink,
        actor,
        TENACIOUS_UNDERDOG_BLITZ_SAC_EVENT,
        f"{TENACIOUS_UNDERDOG_NAME}: sacrificed at end step due to blitz",
        details,
    )
    return actor, details


def _execute_brazen_blademaster_attack(
    sink: Any,
    intent: BrazenBlademasterAttackIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(sink, intent.source_ref)

    artifact_count = count_controlled_artifacts(sink, actor)
    if artifact_count < 2:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_count": artifact_count,
            "pumped": False,
            "reason": "condition_not_met_on_resolution",
        }
        _log_event(
            sink,
            actor,
            BRAZEN_BLADEMASTER_EVENT,
            f"{BRAZEN_BLADEMASTER_NAME}: fizzled on resolution (artifacts={artifact_count} < 2)",
            details,
        )
        return actor, details

    if card is None or getattr(card, "zone", None) != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_count": artifact_count,
            "pumped": False,
            "reason": "source_left_battlefield",
        }
        _log_event(
            sink,
            actor,
            BRAZEN_BLADEMASTER_EVENT,
            f"{BRAZEN_BLADEMASTER_NAME}: source left battlefield before pump resolved",
            details,
        )
        return actor, details

    cur_turn = _current_turn_sequence(sink)
    state_ann = _ensure_annotations_list(state)
    state_ann.append(
        {
            "source_ref": str(card.ref),
            "target_ref": str(card.ref),
            "controller": actor,
            "power_delta": 2,
            "toughness_delta": 1,
            "expires": "end_of_turn",
            "turn_sequence": cur_turn,
            "kind": BRAZEN_BLADEMASTER_PUMP_ANNOTATION,
        }
    )

    player = (getattr(state, "players", None) or {}).get(actor)
    if player is not None:
        _ensure_stats_list(player, BRAZEN_BLADEMASTER_STATS_KEY).append(
            {
                "source_ref": str(card.ref),
                "controller": actor,
                "power_delta": 2,
                "toughness_delta": 1,
                "artifact_count": artifact_count,
                "turn_sequence": cur_turn,
            }
        )

    details = {
        "source_ref": str(card.ref),
        "controller": actor,
        "artifact_count": artifact_count,
        "power_delta": 2,
        "toughness_delta": 1,
        "pumped": True,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        BRAZEN_BLADEMASTER_EVENT,
        f"{BRAZEN_BLADEMASTER_NAME}: gets +2/+1 until end of turn (artifacts={artifact_count})",
        details,
    )
    return actor, details


def execute_p2_b6_14_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TenaciousUnderdogBlitzCastIntent):
        return _execute_tenacious_underdog_blitz_cast(sink, intent)
    if isinstance(intent, TenaciousUnderdogBlitzDieIntent):
        return _execute_tenacious_underdog_blitz_die(sink, intent)
    if isinstance(intent, TenaciousUnderdogBlitzSacIntent):
        return _execute_tenacious_underdog_blitz_sac(sink, intent)
    if isinstance(intent, BrazenBlademasterAttackIntent):
        return _execute_brazen_blademaster_attack(sink, intent)
    raise TypeError(f"Unsupported p2_b6_14 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_14_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_14_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == TENACIOUS_UNDERDOG_GY_BLITZ_OP:
        bound["from_graveyard"] = True
    elif op == TENACIOUS_UNDERDOG_BLITZ_OP:
        bound.setdefault("from_graveyard", False)
    return bound
