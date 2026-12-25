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

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence




from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref




from .semantic_runtime_helpers_02 import shared_require_controller_and_bind_source


from .semantic_runtime_helpers_02 import shared_card_type_line_57c22133
from ..characteristic_evaluation import type_parts

def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = shared_card_type_line_57c22133(host_or_query, card)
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


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_09d7b894 as _ensure_stats_list


from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


def _move_card_zone(sink: Any, card: Any, destination: str, *, controller: str | None = None) -> None:
    if card is None:
        return
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return
    bf_controller = controller if destination == "battlefield" else None
    dispatch_zone_move(
        sink,
        card,
        ZoneMoveRequest(
            object_id=oid,
            destination=destination,
            controller=str(bf_controller) if bf_controller else None,
            tapped=False if destination != "battlefield" else None,
        ),
    )


def _draw_one_card(sink: Any, seat: str) -> tuple[bool, str | None]:
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return (False, None)
    library = player.zones.setdefault("library", [])
    if not library:
        return (False, None)
    hand = player.zones.setdefault("hand", [])
    oid = library.pop()
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
        drawn_ref = str(getattr(card, "ref", oid))
    else:
        drawn_ref = str(oid)
    if oid not in hand:
        hand.append(oid)
    return (True, drawn_ref)


from .semantic_runtime_helpers_01 import shared_card_record_for_371592cf
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090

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
        rec = shared_card_record_for_371592cf(host_or_query, card)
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
    state = shared_resolve_state_87928090(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = shared_current_turn_sequence_3606e6e2(host_or_query)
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

from .zone_move_intent import ZoneMoveRequest, dispatch_zone_move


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
    _controller, _source_ref, bound = shared_require_controller_and_bind_source(
        item, raw_effect, op, error_cls=SemanticNodeError
    )
    if op == TENACIOUS_UNDERDOG_GY_BLITZ_OP:
        bound["from_graveyard"] = True
    elif op == TENACIOUS_UNDERDOG_BLITZ_OP:
        bound.setdefault("from_graveyard", False)
    return bound
