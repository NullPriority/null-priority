"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-152`` (``p2-b4-32``).

Cards covered:
1. Bounty of the Luxa (``e6b20c30-88c2-4cb0-a5e4-46f1df924a7c``)
   - ``At the beginning of your first main phase, remove all flood counters from
     this enchantment. If no counters were removed this way, put a flood counter
     on this enchantment and draw a card. Otherwise, add {C}{G}{U}.``

2. From Under the Floorboards (``a1fc4269-f3e4-4a59-849d-aa1727eef23a``)
   - ``Madness {X}{B}{B}``
   - ``Create three tapped 2/2 black Zombie creature tokens and you gain 3 life.
     If this spell's madness cost was paid, instead create X of those tokens and
     you gain X life.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BOUNTY_OF_THE_LUXA_ORACLE_ID = "e6b20c30-88c2-4cb0-a5e4-46f1df924a7c"
BOUNTY_OF_THE_LUXA_NAME = "Bounty of the Luxa"
BOUNTY_OF_THE_LUXA_CAPABILITY = (
    "trigger.bounty_of_the_luxa.first_main_phase_flood_toggle"
)
BOUNTY_OF_THE_LUXA_TEMPLATE_ID = "p2-b4-32-bounty-of-the-luxa-trigger-v1"
BOUNTY_OF_THE_LUXA_OP = "p2_b4_32_bounty_of_the_luxa_trigger"
BOUNTY_OF_THE_LUXA_HANDLER_ID = "choice.p2_b4_32.bounty_of_the_luxa_trigger.v1"
BOUNTY_OF_THE_LUXA_EVENT = "p2.b4_32.bounty_of_the_luxa.trigger_resolved"
BOUNTY_OF_THE_LUXA_STATS_KEY = "p2_b4_32_bounty_of_the_luxa_resolutions"
BOUNTY_FLOOD_COUNTER = "flood"

FLOORBOARDS_ORACLE_ID = "a1fc4269-f3e4-4a59-849d-aa1727eef23a"
FLOORBOARDS_NAME = "From Under the Floorboards"
FLOORBOARDS_MADNESS_CAPABILITY = (
    "keyword.from_under_the_floorboards.madness_xbb"
)
FLOORBOARDS_MADNESS_TEMPLATE_ID = "p2-b4-32-from-under-the-floorboards-madness-v1"
FLOORBOARDS_MADNESS_OP = "p2_b4_32_from_under_the_floorboards_madness"
FLOORBOARDS_MADNESS_HANDLER_ID = (
    "choice.p2_b4_32.from_under_the_floorboards_madness.v1"
)
FLOORBOARDS_MADNESS_CAST_EVENT = (
    "p2.b4_32.from_under_the_floorboards.madness_cast"
)
FLOORBOARDS_MADNESS_DECLINED_EVENT = (
    "p2.b4_32.from_under_the_floorboards.madness_declined"
)
FLOORBOARDS_MADNESS_STATS_KEY = "p2_b4_32_floorboards_madness_riders"

FLOORBOARDS_RESOLVE_CAPABILITY = (
    "spell.from_under_the_floorboards.zombies_and_life_madness_x"
)
FLOORBOARDS_RESOLVE_TEMPLATE_ID = "p2-b4-32-from-under-the-floorboards-resolve-v1"
FLOORBOARDS_RESOLVE_OP = "p2_b4_32_from_under_the_floorboards_resolve"
FLOORBOARDS_RESOLVE_HANDLER_ID = (
    "choice.p2_b4_32.from_under_the_floorboards_resolve.v1"
)
FLOORBOARDS_RESOLVED_EVENT = "p2.b4_32.from_under_the_floorboards.resolved"
FLOORBOARDS_RESOLVED_STATS_KEY = "p2_b4_32_floorboards_resolutions"

P2_B4_32_ORACLE_IDS: dict[str, str] = {
    BOUNTY_OF_THE_LUXA_NAME: BOUNTY_OF_THE_LUXA_ORACLE_ID,
    FLOORBOARDS_NAME: FLOORBOARDS_ORACLE_ID,
}

P2_B4_32_OPS: frozenset[str] = frozenset(
    {
        BOUNTY_OF_THE_LUXA_OP,
        FLOORBOARDS_MADNESS_OP,
        FLOORBOARDS_RESOLVE_OP,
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
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    card = state.cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..events import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    entries = stats.get(key)
    if not isinstance(entries, list):
        entries = list(entries or ())
        stats[key] = entries
    return entries


def _draw_one_card(sink: Any, controller: str) -> str | None:
    draw_fn = getattr(sink, "draw_card", None)
    if callable(draw_fn):
        drawn = draw_fn(controller)
        if drawn is None:
            return None
        return str(getattr(drawn, "ref", drawn))
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return None
    zones = getattr(player, "zones", None) or {}
    library = zones.get("library")
    if not library:
        return None
    card_id = library[0]
    card = state.cards.get(card_id) or _card_by_ref(state, card_id)
    if card is None:
        return None
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "hand", controller=controller)
    else:
        library.pop(0)
        hand = zones.setdefault("hand", [])
        hand.append(card.object_id)
        card.zone = "hand"
    return str(card.ref)


def _add_mana(player_state: Any, additions: Mapping[str, int]) -> dict[str, int]:
    pool = getattr(player_state, "mana_pool", None)
    if not isinstance(pool, dict):
        pool = {}
        player_state.mana_pool = pool
    for sym, amount in additions.items():
        if amount <= 0:
            continue
        pool[sym] = int(pool.get(sym, 0)) + int(amount)
    return dict(pool)


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
) -> bool:
    if card is None:
        return False
    target_controller = controller or str(
        getattr(card, "owner", None) or getattr(card, "controller", None) or ""
    )
    if destination == "exile" and exiling_controller is not None:
        zto = getattr(sink, "zone_transition_owner", None)
        if zto is not None and callable(getattr(zto, "move_card", None)):
            zto.move_card(
                card.object_id,
                destination,
                controller=target_controller,
                exiling_controller=exiling_controller,
            )
            return True
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, destination, controller=target_controller)
        return True
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", "") or "")
    players = getattr(state, "players", None) or {}
    old_owner = players.get(getattr(card, "controller", None)) or players.get(
        getattr(card, "owner", None)
    )
    if old_owner is not None and old_zone:
        old_list = (getattr(old_owner, "zones", None) or {}).get(old_zone)
        if isinstance(old_list, list):
            for ident in (card.object_id, card.ref):
                if ident in old_list:
                    old_list.remove(ident)
                    break
    dest_owner = players.get(target_controller)
    if dest_owner is not None:
        dest_list = getattr(dest_owner, "zones", {}).setdefault(destination, [])
        if card.object_id not in dest_list:
            dest_list.append(card.object_id)
    card.zone = destination
    card.controller = target_controller
    return True


def _next_token_object_id(state: Any, prefix: str, index: int) -> str:
    seq = len(getattr(state, "cards", None) or {}) + index + 1
    candidate = f"{prefix}_{seq}"
    cards = getattr(state, "cards", None) or {}
    while candidate in cards:
        seq += 1
        candidate = f"{prefix}_{seq}"
    return candidate


def _create_zombie_token(
    sink: Any,
    *,
    controller: str,
    source_ref: str,
    index: int,
) -> Any:
    state = _resolve_state(sink)
    from ..model import CardInstance

    obj_id = _next_token_object_id(state, "zombie_tok", index)
    token_ref = f"tok_{obj_id}"
    token = CardInstance(
        object_id=obj_id,
        ref=token_ref,
        oracle_id=ZOMBIE_TOKEN_ORACLE_ID,
        printed_name="Zombie",
        marked_damage=0,
        annotations={
            "type_line": "Token Creature — Zombie",
            "colors": ["B"],
            "power": "2",
            "toughness": "2",
            "is_token": True,
            "tapped": True,
            "created_by": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    if hasattr(token, "tapped"):
        token.tapped = True
    if hasattr(token, "is_token"):
        token.is_token = True
    state.cards[obj_id] = token
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is not None:
        bf = getattr(player, "zones", {}).setdefault("battlefield", [])
        if obj_id not in bf:
            bf.append(obj_id)
    return token


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

def flood_counter_count(host_or_query: Any, card_ref: str) -> int:
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    val = counters.get(BOUNTY_FLOOD_COUNTER, 0)
    return max(0, int(val)) if isinstance(val, int) and not isinstance(val, bool) else 0


def floorboards_madness_rider(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return the active CR 400.7-matched madness rider for ``card_ref`` if
    its madness cost was paid this turn.
    """
    card = _card_by_object_id_or_ref(host_or_query, card_ref)
    state = _resolve_state(host_or_query)
    t_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    target_ref = str(card.ref) if card is not None else str(card_ref)
    target_obj_id = str(getattr(card, "object_id", "") or "") if card is not None else None
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(FLOORBOARDS_MADNESS_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in reversed(entries):
            if not isinstance(entry, Mapping):
                continue
            if entry.get("card_ref") != target_ref:
                continue
            if target_obj_id is not None and entry.get("object_id") != target_obj_id:
                continue
            if entry.get("turn_sequence") != t_seq:
                continue
            if entry.get("madness_paid"):
                return dict(entry)
    return None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BountyOfTheLuxaTriggerIntent:
    actor: str
    source_ref: str


@dataclass(frozen=True, slots=True)
class FromUnderTheFloorboardsMadnessIntent:
    actor: str
    source_ref: str
    decision: str
    x_value: int = 0
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class FromUnderTheFloorboardsResolveIntent:
    actor: str
    source_ref: str
    madness_paid: bool = False
    x_value: int = 0


P2_B4_32_INTENT_TYPES: tuple[type, ...] = (
    BountyOfTheLuxaTriggerIntent,
    FromUnderTheFloorboardsMadnessIntent,
    FromUnderTheFloorboardsResolveIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_32_OPS:
        return None
    if raw_effect.get("p2_b4_32_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_32_version for {op}")

    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref

    ctx = getattr(item, "context", None) or {}
    if op == FLOORBOARDS_MADNESS_OP:
        if "decision" not in bound and "decision" in ctx:
            bound["decision"] = str(ctx["decision"])
        if "x_value" not in bound and "x_value" in ctx:
            bound["x_value"] = max(0, int(ctx["x_value"]))
    elif op == FLOORBOARDS_RESOLVE_OP:
        if "madness_paid" not in bound and "madness_paid" in ctx:
            bound["madness_paid"] = bool(ctx["madness_paid"])
        if "x_value" not in bound and "x_value" in ctx:
            bound["x_value"] = max(0, int(ctx["x_value"]))
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_bounty_of_the_luxa_trigger(
    sink: Any,
    intent: BountyOfTheLuxaTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    source = _card_by_object_id_or_ref(sink, intent.source_ref)
    if source is None or getattr(source, "zone", None) != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "removed_flood_counters": 0,
            "branch": "source_left_battlefield",
            "drawn_ref": None,
            "mana_added": {},
        }
        _log_event(
            sink,
            intent.actor,
            BOUNTY_OF_THE_LUXA_EVENT,
            f"{BOUNTY_OF_THE_LUXA_NAME}: source no longer on battlefield",
            details,
        )
        return intent.actor, details

    counters = getattr(source, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        source.counters = counters

    removed = max(0, int(counters.get(BOUNTY_FLOOD_COUNTER, 0) or 0))
    if BOUNTY_FLOOD_COUNTER in counters:
        counters.pop(BOUNTY_FLOOD_COUNTER, None)

    drawn_ref: str | None = None
    mana_added: dict[str, int] = {}
    if removed == 0:
        counters[BOUNTY_FLOOD_COUNTER] = 1
        drawn_ref = _draw_one_card(sink, intent.actor)
        branch = "put_flood_and_draw"
    else:
        player = (getattr(state, "players", None) or {}).get(intent.actor)
        mana_added = {"C": 1, "G": 1, "U": 1}
        if player is not None:
            _add_mana(player, mana_added)
        branch = "add_cgu"

    details = {
        "source_ref": str(source.ref),
        "removed_flood_counters": removed,
        "final_flood_counters": int(counters.get(BOUNTY_FLOOD_COUNTER, 0) or 0),
        "branch": branch,
        "drawn_ref": drawn_ref,
        "mana_added": mana_added,
        "turn_sequence": _current_turn_sequence(state),
    }
    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        _ensure_stats_list(player, BOUNTY_OF_THE_LUXA_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.actor,
        BOUNTY_OF_THE_LUXA_EVENT,
        f"{BOUNTY_OF_THE_LUXA_NAME}: {branch} (removed={removed})",
        details,
    )
    return intent.actor, details


def _execute_floorboards_madness(
    sink: Any,
    intent: FromUnderTheFloorboardsMadnessIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(sink, intent.source_ref)
    decision = intent.decision if intent.decision in {"cast_madness", "decline"} else "decline"
    x_value = max(0, int(intent.x_value))
    t_seq = intent.turn_sequence or _current_turn_sequence(state)

    if card is not None and getattr(card, "zone", None) != "exile":
        _move_card_to_zone(
            sink,
            card,
            "exile",
            controller=str(getattr(card, "owner", None) or intent.actor),
            exiling_controller=intent.actor,
        )

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if decision == "cast_madness":
        rider = {
            "card_ref": str(card.ref) if card is not None else intent.source_ref,
            "object_id": str(getattr(card, "object_id", "") or "") if card is not None else "",
            "controller": intent.actor,
            "madness_paid": True,
            "x_value": x_value,
            "turn_sequence": t_seq,
        }
        if player is not None:
            _ensure_stats_list(player, FLOORBOARDS_MADNESS_STATS_KEY).append(rider)
        details = {
            "source_ref": rider["card_ref"],
            "decision": "cast_madness",
            "madness_paid": True,
            "x_value": x_value,
            "zone": str(getattr(card, "zone", "exile")) if card is not None else "exile",
            "turn_sequence": t_seq,
        }
        _log_event(
            sink,
            intent.actor,
            FLOORBOARDS_MADNESS_CAST_EVENT,
            f"{FLOORBOARDS_NAME}: madness cast chosen with X={x_value}",
            details,
        )
        return intent.actor, details

    if card is not None:
        _move_card_to_zone(
            sink,
            card,
            "graveyard",
            controller=str(getattr(card, "owner", None) or intent.actor),
        )
    details = {
        "source_ref": str(card.ref) if card is not None else intent.source_ref,
        "decision": "decline",
        "madness_paid": False,
        "x_value": 0,
        "zone": str(getattr(card, "zone", "graveyard")) if card is not None else "graveyard",
        "turn_sequence": t_seq,
    }
    _log_event(
        sink,
        intent.actor,
        FLOORBOARDS_MADNESS_DECLINED_EVENT,
        f"{FLOORBOARDS_NAME}: madness declined, moved to graveyard",
        details,
    )
    return intent.actor, details


def _execute_floorboards_resolve(
    sink: Any,
    intent: FromUnderTheFloorboardsResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    rider = None
    if not intent.madness_paid:
        rider = floorboards_madness_rider(sink, intent.source_ref)

    madness_paid = bool(intent.madness_paid or (rider is not None and rider.get("madness_paid")))
    if madness_paid:
        if intent.madness_paid:
            count = max(0, int(intent.x_value))
        else:
            count = max(0, int((rider or {}).get("x_value", 0)))
    else:
        count = 3

    created_refs: list[str] = []
    if count > 0:
        from ..token_creation import create_tokens

        refs = create_tokens(
            sink,
            intent.actor,
            name="Zombie",
            quantity=count,
            tapped=True,
            characteristics={
                "type_line": "Creature — Zombie",
                "colors": ["B"],
                "power": "2",
                "toughness": "2",
            },
            reason=FLOORBOARDS_NAME,
        )
        created_refs.extend(str(r) for r in refs)

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    life_before = int(getattr(player, "life", 0)) if player is not None else 0
    if player is not None and count > 0:
        player.life = life_before + count
    life_after = int(getattr(player, "life", 0)) if player is not None else 0

    details = {
        "source_ref": intent.source_ref,
        "madness_paid": madness_paid,
        "x_value": max(0, int(intent.x_value)) if not rider else max(0, int(rider.get("x_value", 0))),
        "tokens_created": count,
        "token_refs": tuple(created_refs),
        "life_gained": count,
        "life_before": life_before,
        "life_after": life_after,
        "turn_sequence": _current_turn_sequence(state),
    }
    if player is not None:
        _ensure_stats_list(player, FLOORBOARDS_RESOLVED_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.actor,
        FLOORBOARDS_RESOLVED_EVENT,
        f"{FLOORBOARDS_NAME}: created {count} tapped 2/2 Zombie token(s) and gained {count} life",
        details,
    )
    return intent.actor, details


def execute_p2_b4_32_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BountyOfTheLuxaTriggerIntent):
        return _execute_bounty_of_the_luxa_trigger(sink, intent)
    if isinstance(intent, FromUnderTheFloorboardsMadnessIntent):
        return _execute_floorboards_madness(sink, intent)
    if isinstance(intent, FromUnderTheFloorboardsResolveIntent):
        return _execute_floorboards_resolve(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_32 intent: {type(intent).__name__}")
