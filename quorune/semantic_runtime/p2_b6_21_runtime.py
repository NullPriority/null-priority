"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-261`` (``p2-b6-21``).

Cards covered:
1. Purphoros's Intervention (``e190f086-ebee-447f-907f-7b37ec8824ac``)
   - ``Choose one —``
   - ``• Create an X/1 red Elemental creature token with trample and haste.
     Sacrifice it at the beginning of the next end step.``
   - ``• Purphoros's Intervention deals twice X damage to target creature or
     planeswalker.``

2. Steer Clear (``2c22af49-c6ef-4de6-bb84-6b3e99879148``)
   - ``Steer Clear deals 2 damage to target attacking or blocking creature.
     Steer Clear deals 4 damage to that creature instead if you controlled a
     Mount as you cast this spell.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PURPHOROS_ORACLE_ID = "e190f086-ebee-447f-907f-7b37ec8824ac"
PURPHOROS_NAME = "Purphoros's Intervention"
PURPHOROS_TEMPLATE_ID = "p2-b6-21-purphoross-intervention-v1"
PURPHOROS_OP = "p2_b6_21_purphoross_intervention"
PURPHOROS_TARGET_OP = "p2_b6_21_purphoross_intervention_target"
PURPHOROS_HANDLER_ID = "choice.p2_b6_21.purphoross_intervention.v1"
PURPHOROS_TARGET_HANDLER_ID = "choice.p2_b6_21.purphoross_intervention_target.v1"
PURPHOROS_CAPABILITY = "spell.purphoross_intervention.modal_x_elemental_or_twice_x_damage"
PURPHOROS_EVENT = "p2.b6_21.purphoross_intervention.resolved"
PURPHOROS_END_STEP_SAC_EVENT = "p2.b6_21.purphoross_intervention.end_step_sacrifice"
PURPHOROS_END_STEP_SAC_STATS_KEY = "p2_b6_21_purphoros_end_step_sacrifices"
PURPHOROS_MODE_TOKEN = "token"
PURPHOROS_MODE_DAMAGE = "damage"
PURPHOROS_TOKEN_NAME = "Elemental"
PURPHOROS_TOKEN_KEYWORDS = ("trample", "haste")

STEER_CLEAR_ORACLE_ID = "2c22af49-c6ef-4de6-bb84-6b3e99879148"
STEER_CLEAR_NAME = "Steer Clear"
STEER_CLEAR_TEMPLATE_ID = "p2-b6-21-steer-clear-v1"
STEER_CLEAR_OP = "p2_b6_21_steer_clear"
STEER_CLEAR_HANDLER_ID = "choice.p2_b6_21.steer_clear.v1"
STEER_CLEAR_CAPABILITY = "spell.steer_clear.combat_creature_damage_mount_bonus"
STEER_CLEAR_EVENT = "p2.b6_21.steer_clear.resolved"
STEER_CLEAR_MOUNT_SNAPSHOT_KEY = "controlled_mount_as_cast"
STEER_CLEAR_BASE_DAMAGE = 2
STEER_CLEAR_MOUNT_DAMAGE = 4

P2_B6_21_ORACLE_IDS: dict[str, str] = {
    PURPHOROS_NAME: PURPHOROS_ORACLE_ID,
    STEER_CLEAR_NAME: STEER_CLEAR_ORACLE_ID,
}

P2_B6_21_OPS: frozenset[str] = frozenset(
    {
        PURPHOROS_OP,
        PURPHOROS_TARGET_OP,
        STEER_CLEAR_OP,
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
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if isinstance(by_oid, Mapping) and oracle_id in by_oid:
            return by_oid[oracle_id]
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[set[str], set[str]]:
    types: set[str] = set()
    subtypes: set[str] = set()

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for raw_t in ann.get("types", ()) or ():
            if isinstance(raw_t, str) and raw_t.strip():
                types.add(raw_t.strip().lower())
        for raw_st in ann.get("subtypes", ()) or ():
            if isinstance(raw_st, str) and raw_st.strip():
                subtypes.add(raw_st.strip().lower())
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            parsed_t, parsed_st, _ = type_parts(tl)
            types.update(parsed_t)
            subtypes.update(parsed_st)

    record = _card_record_for(host_or_query, card)
    if record is not None:
        tl = getattr(record, "type_line", None) or ""
        if tl:
            parsed_t, parsed_st, _ = type_parts(tl)
            types.update(parsed_t)
            subtypes.update(parsed_st)

    return types, subtypes


def _is_creature(host_or_query: Any, card: Any) -> bool:
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _is_planeswalker(host_or_query: Any, card: Any) -> bool:
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "planeswalker" in types


def _is_mount(host_or_query: Any, card: Any) -> bool:
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    return "mount" in subtypes


def _is_attacking_or_blocking(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    idents = {i for i in (oid, ref) if i}

    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            if any(k in idents for k in attackers.keys()):
                return True
        elif isinstance(attackers, (list, tuple, set)):
            for entry in attackers:
                if isinstance(entry, str) and entry in idents:
                    return True
                entry_id = getattr(entry, "object_id", None) or getattr(entry, "ref", None)
                if isinstance(entry_id, str) and entry_id in idents:
                    return True

        blockers = getattr(combat, "blockers", None)
        if isinstance(blockers, Mapping):
            for k, v in blockers.items():
                if isinstance(k, str) and k in idents:
                    return True
                if isinstance(v, str) and v in idents:
                    return True
                if isinstance(v, (list, tuple, set)):
                    for b in v:
                        if isinstance(b, str) and b in idents:
                            return True

        attacking_attr = getattr(combat, "attacking_creatures", None)
        if isinstance(attacking_attr, (list, tuple, set, Mapping)) and any(i in attacking_attr for i in idents):
            return True
        blocking_attr = getattr(combat, "blocking_creatures", None)
        if isinstance(blocking_attr, (list, tuple, set, Mapping)) and any(i in blocking_attr for i in idents):
            return True

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("attacking") is True or ann.get("is_attacking") is True:
            return True
        if ann.get("blocking") is True or ann.get("is_blocking") is True:
            return True
    return False


def _next_synthetic_object_id(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    return f"{prefix}_{idx}"


def _next_synthetic_ref(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    existing_refs = {str(getattr(c, "ref", "") or "") for c in cards.values()}
    idx = 1
    while f"{prefix}:{idx}" in existing_refs:
        idx += 1
    return f"{prefix}:{idx}"


def _log_event(
    host: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = _resolve_state(host)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "main") or "main"),
                step=str(getattr(state, "step", "main") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _normalize_x_value(raw: Any) -> int:
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, int):
        return max(0, raw)
    return 0


def resolve_purphoros_x(item: Any, effect: Mapping[str, Any] | None = None) -> int:
    if isinstance(effect, Mapping):
        for key in ("x_value", "chosen_x", "x"):
            if key in effect and effect[key] is not None:
                return _normalize_x_value(effect[key])
    if item is not None:
        item_x = getattr(item, "x_value", None)
        if item_x is not None:
            return _normalize_x_value(item_x)
        ctx = getattr(item, "context", None)
        if isinstance(ctx, Mapping):
            for key in ("x_value", "chosen_x", "x"):
                if key in ctx and ctx[key] is not None:
                    return _normalize_x_value(ctx[key])
    return 0


def _battlefield_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return [c for c in cards.values() if getattr(c, "zone", None) == "battlefield"]


# ---------------------------------------------------------------------------
# Purphoros's Intervention queries & delayed sacrifice helper
# ---------------------------------------------------------------------------

def legal_purphoros_damage_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of creatures and planeswalkers on the battlefield."""
    refs: list[str] = []
    for card in _battlefield_cards(host_or_query):
        if _is_creature(host_or_query, card) or _is_planeswalker(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_purphoros_modes(host_or_query: Any) -> tuple[str, ...]:
    modes = [PURPHOROS_MODE_TOKEN]
    if legal_purphoros_damage_targets(host_or_query):
        modes.append(PURPHOROS_MODE_DAMAGE)
    return tuple(modes)


def resolve_purphoros_delayed_end_step_sacrifices(
    host: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[str, ...]:
    """Resolve pending Purphoros's Intervention end-step sacrifice riders.

    CR 603.7: The delayed triggered ability sacrifices the Elemental token at
    the beginning of the next end step if it is still on the battlefield.
    """
    state = _resolve_state(host)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    sacrificed_refs: list[str] = []

    for seat, player in players.items():
        stats = getattr(player, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(PURPHOROS_END_STEP_SAC_STATS_KEY)
        if not isinstance(riders, list) or not riders:
            continue

        remaining: list[dict[str, Any]] = []
        for rider in riders:
            if not isinstance(rider, Mapping):
                continue
            token_oid = str(rider.get("token_object_id") or "")
            token_ref = str(rider.get("token_ref") or "")
            controller = str(rider.get("controller") or seat)
            card = cards.get(token_oid) if token_oid else _card_by_ref(host, token_ref)

            if card is None or getattr(card, "zone", None) != "battlefield":
                # Token already left the battlefield (CR 400.7).
                continue

            if turn_sequence is not None:
                sched_turn = rider.get("scheduled_turn_sequence")
                if isinstance(sched_turn, int) and sched_turn > turn_sequence:
                    remaining.append(dict(rider))
                    continue

            old_zone = card.zone
            old_controller = getattr(card, "controller", controller)
            owner = getattr(card, "owner", old_controller)

            move_fn = getattr(host, "move_card", None)
            if callable(move_fn):
                move_fn(card.object_id, "graveyard", controller=owner)
            else:
                src_player = players.get(old_controller)
                if src_player is not None and isinstance(src_player.zones.get(old_zone), list):
                    try:
                        src_player.zones[old_zone].remove(card.object_id)
                    except ValueError:
                        pass
                card.zone = "graveyard"
                card.controller = owner
                dst_player = players.get(owner)
                if dst_player is not None:
                    dst_player.zones.setdefault("graveyard", []).append(card.object_id)

            sacrificed_refs.append(str(getattr(card, "ref", token_ref) or token_ref))
            _log_event(
                host,
                controller,
                PURPHOROS_END_STEP_SAC_EVENT,
                f"Sacrificed {PURPHOROS_TOKEN_NAME} token at the beginning of the end step.",
                {
                    "token_ref": token_ref,
                    "token_object_id": token_oid,
                    "controller": controller,
                    "source_ref": str(rider.get("source_ref") or ""),
                    "turn_sequence": turn_sequence if turn_sequence is not None else _current_turn_sequence(host),
                },
            )

        if remaining:
            stats[PURPHOROS_END_STEP_SAC_STATS_KEY] = remaining
        else:
            stats.pop(PURPHOROS_END_STEP_SAC_STATS_KEY, None)

    return tuple(sacrificed_refs)


# ---------------------------------------------------------------------------
# Steer Clear queries & cast-time snapshot
# ---------------------------------------------------------------------------

def controls_mount(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` controls a Mount permanent on the battlefield."""
    if not controller:
        return False
    for card in _battlefield_cards(host_or_query):
        if getattr(card, "controller", None) == controller and _is_mount(host_or_query, card):
            return True
    return False


def snapshot_steer_clear_cast(host_or_query: Any, controller: str) -> bool:
    """Capture whether ``controller`` controlled a Mount as Steer Clear was cast."""
    return controls_mount(host_or_query, controller)


def legal_steer_clear_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of attacking or blocking creatures on the battlefield."""
    refs: list[str] = []
    for card in _battlefield_cards(host_or_query):
        if _is_creature(host_or_query, card) and _is_attacking_or_blocking(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(set(refs)))


def steer_clear_damage_amount(controlled_mount_as_cast: bool) -> int:
    return STEER_CLEAR_MOUNT_DAMAGE if controlled_mount_as_cast else STEER_CLEAR_BASE_DAMAGE


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PurphorosInterventionTokenIntent:
    controller: str
    source_ref: str
    x_value: int
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class PurphorosInterventionDamageIntent:
    controller: str
    source_ref: str
    target_ref: str
    x_value: int


@dataclass(frozen=True, slots=True)
class SteerClearDamageIntent:
    controller: str
    source_ref: str
    target_ref: str
    controlled_mount_as_cast: bool = False


P2_B6_21_INTENT_TYPES: tuple[type, ...] = (
    PurphorosInterventionTokenIntent,
    PurphorosInterventionDamageIntent,
    SteerClearDamageIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_purphoros_token(
    sink: Any,
    intent: PurphorosInterventionTokenIntent,
) -> tuple[str, dict[str, Any]]:
    from ..model import CardInstance

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        raise SemanticNodeError("Game state cards mapping is unavailable.")
    if intent.controller not in players:
        raise SemanticNodeError(f"Unknown controller seat: {intent.controller}")

    x_val = max(0, int(intent.x_value))
    turn_seq = int(intent.turn_sequence or _current_turn_sequence(sink))

    token_oid = _next_synthetic_object_id(state, "token_elemental")
    token_ref = _next_synthetic_ref(state, "token:elemental")

    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=PURPHOROS_ORACLE_ID,
        printed_name=PURPHOROS_TOKEN_NAME,
        marked_damage=0,
        annotations={
            "is_token": True,
            "power": x_val,
            "toughness": 1,
            "base_power": x_val,
            "base_toughness": 1,
            "colors": ["R"],
            "types": ["Creature"],
            "subtypes": ["Elemental"],
            "keywords": list(PURPHOROS_TOKEN_KEYWORDS),
            "created_by_ref": intent.source_ref,
            "created_turn_sequence": turn_seq,
            "delayed_sacrifice_at_end_step": True,
        },
        zone="battlefield",
        owner=intent.controller,
        controller=intent.controller,
        is_token=True,
    )
    if hasattr(token, "entered_battlefield_turn_sequence"):
        token.entered_battlefield_turn_sequence = turn_seq
    cards[token_oid] = token
    players[intent.controller].zones.setdefault("battlefield", []).append(token_oid)

    player_state = players[intent.controller]
    if not isinstance(getattr(player_state, "stats", None), dict):
        player_state.stats = {}
    riders = player_state.stats.setdefault(PURPHOROS_END_STEP_SAC_STATS_KEY, [])
    riders.append(
        {
            "token_object_id": token_oid,
            "token_ref": token_ref,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "scheduled_turn_sequence": turn_seq,
        }
    )

    result = {
        "mode": PURPHOROS_MODE_TOKEN,
        "x_value": x_val,
        "token_object_id": token_oid,
        "token_ref": token_ref,
        "power": x_val,
        "toughness": 1,
        "colors": ("R",),
        "keywords": PURPHOROS_TOKEN_KEYWORDS,
        "scheduled_end_step_sacrifice": True,
    }
    _log_event(
        sink,
        intent.controller,
        PURPHOROS_EVENT,
        f"{PURPHOROS_NAME} created a {x_val}/1 red Elemental token with trample and haste.",
        result,
    )
    return intent.controller, result


def _execute_purphoros_damage(
    sink: Any,
    intent: PurphorosInterventionDamageIntent,
) -> tuple[str, dict[str, Any]]:
    target = _card_by_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield":
        result = {
            "mode": PURPHOROS_MODE_DAMAGE,
            "x_value": max(0, int(intent.x_value)),
            "damage": max(0, int(intent.x_value)) * 2,
            "target_ref": intent.target_ref,
            "skipped": True,
            "reason": "target_left_battlefield",
        }
        _log_event(
            sink,
            intent.controller,
            PURPHOROS_EVENT,
            f"{PURPHOROS_NAME} damage mode skipped (target no longer on battlefield).",
            result,
        )
        return intent.controller, result

    is_creature = _is_creature(sink, target)
    is_planeswalker = _is_planeswalker(sink, target)
    if not (is_creature or is_planeswalker):
        result = {
            "mode": PURPHOROS_MODE_DAMAGE,
            "x_value": max(0, int(intent.x_value)),
            "damage": max(0, int(intent.x_value)) * 2,
            "target_ref": intent.target_ref,
            "skipped": True,
            "reason": "target_not_creature_or_planeswalker",
        }
        _log_event(
            sink,
            intent.controller,
            PURPHOROS_EVENT,
            f"{PURPHOROS_NAME} damage mode skipped (target illegal).",
            result,
        )
        return intent.controller, result

    x_val = max(0, int(intent.x_value))
    damage = x_val * 2
    applied: dict[str, Any] = {
        "mode": PURPHOROS_MODE_DAMAGE,
        "x_value": x_val,
        "damage": damage,
        "target_ref": intent.target_ref,
        "skipped": False,
    }

    if is_creature and damage > 0:
        before = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = before + damage
        applied["marked_damage"] = int(target.marked_damage)
    elif is_planeswalker and damage > 0:
        counters = getattr(target, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            target.counters = counters
        before = int(counters.get("loyalty", 0) or 0)
        after = max(0, before - damage)
        counters["loyalty"] = after
        applied["loyalty_before"] = before
        applied["loyalty_after"] = after

    _log_event(
        sink,
        intent.controller,
        PURPHOROS_EVENT,
        f"{PURPHOROS_NAME} dealt {damage} damage to {intent.target_ref}.",
        applied,
    )
    return intent.controller, applied


def _execute_steer_clear(
    sink: Any,
    intent: SteerClearDamageIntent,
) -> tuple[str, dict[str, Any]]:
    damage = steer_clear_damage_amount(bool(intent.controlled_mount_as_cast))
    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or not _is_creature(sink, target)
        or not _is_attacking_or_blocking(sink, target)
    ):
        result = {
            "target_ref": intent.target_ref,
            "damage": damage,
            "controlled_mount_as_cast": bool(intent.controlled_mount_as_cast),
            "skipped": True,
            "reason": "illegal_target",
        }
        _log_event(
            sink,
            intent.controller,
            STEER_CLEAR_EVENT,
            f"{STEER_CLEAR_NAME} skipped (target no longer attacking or blocking creature).",
            result,
        )
        return intent.controller, result

    before = int(getattr(target, "marked_damage", 0) or 0)
    target.marked_damage = before + damage
    result = {
        "target_ref": intent.target_ref,
        "damage": damage,
        "controlled_mount_as_cast": bool(intent.controlled_mount_as_cast),
        "marked_damage": int(target.marked_damage),
        "skipped": False,
    }
    _log_event(
        sink,
        intent.controller,
        STEER_CLEAR_EVENT,
        f"{STEER_CLEAR_NAME} dealt {damage} damage to {intent.target_ref}.",
        result,
    )
    return intent.controller, result


def execute_p2_b6_21_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, PurphorosInterventionTokenIntent):
        return _execute_purphoros_token(sink, intent)
    if isinstance(intent, PurphorosInterventionDamageIntent):
        return _execute_purphoros_damage(sink, intent)
    if isinstance(intent, SteerClearDamageIntent):
        return _execute_steer_clear(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_21 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_21_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_21_OPS:
        return None

    controller = str(
        raw_effect.get("controller")
        or raw_effect.get("player")
        or getattr(item, "controller", "")
        or ""
    )
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "ref", "")
        or ""
    )

    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    if op in (PURPHOROS_OP, PURPHOROS_TARGET_OP):
        bound["x_value"] = resolve_purphoros_x(item, raw_effect)
        bound["turn_sequence"] = _current_turn_sequence(host)
        return bound

    if op == STEER_CLEAR_OP:
        # Preserve an existing cast-time snapshot (CR 608.2h).
        if STEER_CLEAR_MOUNT_SNAPSHOT_KEY in raw_effect:
            bound[STEER_CLEAR_MOUNT_SNAPSHOT_KEY] = bool(raw_effect[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])
        else:
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping) and STEER_CLEAR_MOUNT_SNAPSHOT_KEY in item_ctx:
                bound[STEER_CLEAR_MOUNT_SNAPSHOT_KEY] = bool(item_ctx[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])
            else:
                bound[STEER_CLEAR_MOUNT_SNAPSHOT_KEY] = snapshot_steer_clear_cast(host, controller)
        return bound

    return None
