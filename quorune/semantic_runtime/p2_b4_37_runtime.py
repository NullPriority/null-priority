"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-157`` (``p2-b4-37``).

Cards covered:
1. Predict (``72a7faa0-cb0c-4841-84f3-e340b19fe045``)
   - ``Choose a card name, then target player mills a card. If a card with the
     chosen name was milled this way, you draw two cards. Otherwise, you draw a
     card.``

2. Arahbo, Roar of the World (``66944a11-40a1-4f3a-9f83-52324e0edfef``)
   - ``Eminence — At the beginning of combat on your turn, if Arahbo is in the
     command zone or on the battlefield, another target Cat you control gets
     +3/+3 until end of turn.``
   - ``Whenever another Cat you control attacks, you may pay {1}{G}{W}. If you
     do, it gains trample and gets +X/+X until end of turn, where X is its
     power.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PREDICT_ORACLE_ID = "72a7faa0-cb0c-4841-84f3-e340b19fe045"
PREDICT_NAME = "Predict"
PREDICT_CAPABILITY = "spell.predict.choose_name_mill_conditional_draw"
PREDICT_TEMPLATE_ID = "p2-b4-37-predict-v1"
PREDICT_OP = "p2_b4_37_predict"
PREDICT_HANDLER_ID = "choice.p2_b4_37.predict.v1"
PREDICT_EVENT = "p2.b4_37.predict.resolved"
PREDICT_STATS_KEY = "p2_b4_37_predict_records"

ARAHBO_ORACLE_ID = "66944a11-40a1-4f3a-9f83-52324e0edfef"
ARAHBO_NAME = "Arahbo, Roar of the World"

ARAHBO_EMINENCE_CAPABILITY = "trigger.eminence.arahbo_begin_combat_cat_pump"
ARAHBO_EMINENCE_TEMPLATE_ID = "p2-b4-37-arahbo-eminence-v1"
ARAHBO_EMINENCE_OP = "p2_b4_37_arahbo_eminence"
ARAHBO_EMINENCE_HANDLER_ID = "choice.p2_b4_37.arahbo_eminence.v1"
ARAHBO_EMINENCE_EVENT = "p2.b4_37.arahbo.eminence_pumped"
ARAHBO_EMINENCE_ANNOTATION = "p2_b4_37_arahbo_eminence_pump"

ARAHBO_ATTACK_CAPABILITY = "trigger.attacks.arahbo_cat_pay_double_power_trample"
ARAHBO_ATTACK_TEMPLATE_ID = "p2-b4-37-arahbo-attack-v1"
ARAHBO_ATTACK_OP = "p2_b4_37_arahbo_attack"
ARAHBO_ATTACK_HANDLER_ID = "choice.p2_b4_37.arahbo_attack.v1"
ARAHBO_ATTACK_EVENT = "p2.b4_37.arahbo.attack_pumped"
ARAHBO_ATTACK_DECLINED_EVENT = "p2.b4_37.arahbo.attack_declined"
ARAHBO_ATTACK_ANNOTATION = "p2_b4_37_arahbo_attack_pump"

ARAHBO_PUMPS_STATS_KEY = "p2_b4_37_arahbo_pumps"

P2_B4_37_ORACLE_IDS: dict[str, str] = {
    PREDICT_NAME: PREDICT_ORACLE_ID,
    ARAHBO_NAME: ARAHBO_ORACLE_ID,
}

P2_B4_37_OPS: frozenset[str] = frozenset(
    {
        PREDICT_OP,
        ARAHBO_EMINENCE_OP,
        ARAHBO_ATTACK_OP,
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


def _normalize_card_name(name: str) -> str:
    return " ".join(str(name or "").strip().lower().split())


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


def _in_command_or_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() in {"command", "battlefield"}


def _player_in_game(host_or_query: Any, seat: str) -> bool:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    return bool(getattr(pstate, "in_game", True))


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


def _is_cat_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_creature_card(host_or_query, card):
        return False
    tl = _card_type_line(host_or_query, card)
    if tl and "cat" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "cat" for s in subtypes):
                return True
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = str(copied.get("type_line") or "")
            if ctl and "cat" in type_parts(ctl)[1]:
                return True
    return False


def _card_printed_power(host_or_query: Any, card: Any) -> int:
    raw = getattr(card, "power", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("power")
    if raw is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "power", None)
    if raw is None:
        return 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return 0


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    created: list[dict[str, Any]] = []
    stats[key] = created
    return created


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
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _move_card_safe(sink: Any, card: Any, destination: str) -> bool:
    """Move ``card`` to ``destination`` via ZoneTransitionOwner with fallback."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, destination)
        return True
    except Exception:
        pass
    old_zone = str(getattr(card, "zone", "") or "").lower()
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
            dst_zone = zones.get(destination)
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = destination
    if destination != "battlefield":
        card.tapped = False
    return True


def _draw_cards_safe(sink: Any, seat: str, count: int) -> list[str]:
    """Draw ``count`` cards from ``seat``'s library to hand."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or count <= 0:
        return []
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list):
        return []
    drawn_refs: list[str] = []
    for _ in range(count):
        if not library:
            break
        top_id = library[-1]
        card = _card_by_object_id_or_ref(state, str(top_id))
        if card is None:
            library.pop()
            continue
        _move_card_safe(sink, card, "hand")
        drawn_refs.append(str(getattr(card, "ref", "") or getattr(card, "object_id", "")))
    return drawn_refs


def arahbo_eot_bonus(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[int, int, tuple[str, ...]]:
    """Return ``(power_delta, toughness_delta, keywords)`` from active Arahbo
    end-of-turn pumps on ``card_or_ref`` (CR 400.7-aware).
    """
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return (0, 0, ())
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    p_delta = 0
    t_delta = 0
    keywords: list[str] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        pumps = stats.get(ARAHBO_PUMPS_STATS_KEY)
        if not isinstance(pumps, list):
            continue
        for entry in pumps:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            entry_oid = str(entry.get("target_object_id") or "")
            entry_ref = str(entry.get("target_ref") or "")
            if entry_oid:
                if entry_oid != target_oid:
                    continue
            elif not target_ref or entry_ref != target_ref:
                continue
            p_delta += int(entry.get("power_delta", 0) or 0)
            t_delta += int(entry.get("toughness_delta", 0) or 0)
            for kw in entry.get("keywords") or ():
                kw_l = str(kw).lower()
                if kw_l and kw_l not in keywords:
                    keywords.append(kw_l)
    return (p_delta, t_delta, tuple(keywords))


def _card_effective_power(host_or_query: Any, card: Any) -> int:
    """Compute a creature's current effective power (including +1/+1 counters
    and active Arahbo EOT pumps).
    """
    state = _resolve_state(host_or_query)
    if _on_battlefield(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    # Add Arahbo EOT pumps if the native query layer didn't track them.
                    p_bonus, _, _ = arahbo_eot_bonus(state, card)
                    return int(eff_p) + p_bonus
            except Exception:
                pass
    base = _card_printed_power(host_or_query, card)
    counters = getattr(card, "counters", None)
    plus = 0
    minus = 0
    if isinstance(counters, Mapping):
        plus = int(counters.get("+1/+1", 0) or 0)
        minus = int(counters.get("-1/-1", 0) or 0)
    p_bonus, _, _ = arahbo_eot_bonus(state, card)
    return base + plus - minus + p_bonus


def cleanup_arahbo_eot_effects(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove Arahbo end-of-turn pumps (all or matching ``turn_sequence``)."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        pumps = stats.get(ARAHBO_PUMPS_STATS_KEY)
        if not isinstance(pumps, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in pumps:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            if turn_sequence is None or entry.get("turn_sequence") == turn_sequence:
                removed += 1
            else:
                kept.append(dict(entry))
        stats[ARAHBO_PUMPS_STATS_KEY] = kept
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        kept_anns = []
        for ann in anns:
            if (
                isinstance(ann, Mapping)
                and ann.get("kind") in (ARAHBO_EMINENCE_ANNOTATION, ARAHBO_ATTACK_ANNOTATION)
                and (turn_sequence is None or ann.get("turn_sequence") == turn_sequence)
            ):
                continue
            kept_anns.append(ann)
        state.annotations = kept_anns
    return removed


def can_pay_1gw(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat``'s mana pool can pay ``{1}{G}{W}``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return False
    g = int(pool.get("G", 0) or 0)
    w = int(pool.get("W", 0) or 0)
    if g < 1 or w < 1:
        return False
    total = sum(max(0, int(v or 0)) for v in pool.values())
    return total >= 3


def _pay_1gw(host_or_query: Any, seat: str) -> bool:
    """Deduct ``{1}{G}{W}`` from ``seat``'s mana pool if affordable."""
    if not can_pay_1gw(host_or_query, seat):
        return False
    state = _resolve_state(host_or_query)
    pool = getattr(state.players[seat], "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    pool["G"] = int(pool.get("G", 0) or 0) - 1
    pool["W"] = int(pool.get("W", 0) or 0) - 1
    # Pay the {1} generic cost from colorless first, then any available color.
    for color in ("C", "G", "W", "U", "B", "R"):
        if int(pool.get(color, 0) or 0) > 0:
            pool[color] = int(pool[color]) - 1
            return True
    for color in list(pool.keys()):
        if int(pool.get(color, 0) or 0) > 0:
            pool[color] = int(pool[color]) - 1
            return True
    return False


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_players_for_predict(host_or_query: Any) -> tuple[str, ...]:
    """Return seats of all players currently in the game."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    return tuple(
        str(seat) for seat, pstate in players.items() if bool(getattr(pstate, "in_game", True))
    )


def legal_cats_for_arahbo_eminence(
    host_or_query: Any,
    controller: str,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of other Cat creatures on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref == source_ref:
            continue
        if _is_cat_creature(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def arahbo_eminence_condition_met(
    host_or_query: Any,
    source_ref: str,
) -> bool:
    """CR 603.4 / CR 903.3 intervening-if: Arahbo is in command zone or on battlefield."""
    card = _card_by_ref(host_or_query, source_ref)
    if card is None:
        return False
    return _in_command_or_battlefield(card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PredictIntent:
    actor: str
    source_ref: str
    target_player: str
    chosen_name: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ArahboEminenceIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ArahboAttackIntent:
    actor: str
    source_ref: str
    attacker_ref: str
    pay_mana: bool
    mana_already_paid: bool
    turn_sequence: int


P2_B4_37_INTENT_TYPES = (
    PredictIntent,
    ArahboEminenceIntent,
    ArahboAttackIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_37_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_37_OPS:
        return None
    if raw_effect.get("p2_b4_37_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_37_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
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
        if op == PREDICT_OP:
            if "target_player" not in bound and item_ctx.get("target_player"):
                bound["target_player"] = str(item_ctx["target_player"])
            if "chosen_name" not in bound and item_ctx.get("chosen_name"):
                bound["chosen_name"] = str(item_ctx["chosen_name"])
        elif op == ARAHBO_EMINENCE_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == ARAHBO_ATTACK_OP:
            if "attacker_ref" not in bound and item_ctx.get("attacker_ref"):
                bound["attacker_ref"] = str(item_ctx["attacker_ref"])
            if "pay_mana" not in bound and "pay_mana" in item_ctx:
                bound["pay_mana"] = bool(item_ctx["pay_mana"])
            if "mana_already_paid" not in bound and item_ctx.get("mana_already_paid"):
                bound["mana_already_paid"] = bool(item_ctx["mana_already_paid"])

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if op == PREDICT_OP and "target_player" not in bound and isinstance(first_target, str):
            bound["target_player"] = first_target
        elif op == ARAHBO_EMINENCE_OP and "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_predict(sink: Any, intent: PredictIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_player = intent.target_player
    chosen_name = str(intent.chosen_name or "").strip()
    norm_chosen = _normalize_card_name(chosen_name)

    if not _player_in_game(state, target_player):
        details = {
            "source_ref": intent.source_ref,
            "target_player": target_player,
            "chosen_name": chosen_name,
            "fizzled": True,
            "reason": "target_player_not_in_game",
            "milled_ref": None,
            "milled_name": None,
            "matched": False,
            "cards_drawn": 0,
            "drawn_refs": [],
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            PREDICT_EVENT,
            f"{PREDICT_NAME}: target player {target_player} is no longer in the game",
            details,
        )
        return actor, details

    # Mill 1 card from target_player's library (CR 701.13).
    p_target = state.players[target_player]
    library = (getattr(p_target, "zones", None) or {}).get("library")
    milled_ref: str | None = None
    milled_name: str | None = None
    matched = False
    if isinstance(library, list) and library:
        top_id = str(library[-1])
        milled_card = _card_by_object_id_or_ref(state, top_id)
        if milled_card is not None:
            _move_card_safe(sink, milled_card, "graveyard")
            milled_ref = str(getattr(milled_card, "ref", "") or top_id)
            milled_name = str(getattr(milled_card, "printed_name", "") or "")
            if norm_chosen and _normalize_card_name(milled_name) == norm_chosen:
                matched = True

    draw_count = 2 if matched else 1
    drawn_refs = _draw_cards_safe(sink, actor, draw_count)

    details = {
        "source_ref": intent.source_ref,
        "target_player": target_player,
        "chosen_name": chosen_name,
        "fizzled": False,
        "milled_ref": milled_ref,
        "milled_name": milled_name,
        "matched": matched,
        "cards_drawn": len(drawn_refs),
        "requested_draws": draw_count,
        "drawn_refs": drawn_refs,
        "turn_sequence": intent.turn_sequence,
    }
    p_actor = getattr(state, "players", {}).get(actor)
    if p_actor is not None:
        _ensure_stats_list(p_actor, PREDICT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        PREDICT_EVENT,
        (
            f"{PREDICT_NAME}: {target_player} milled {milled_name or 'nothing'} "
            f"(named {chosen_name!r}, match={matched}); {actor} drew {len(drawn_refs)}"
        ),
        details,
    )
    return actor, details


def _execute_arahbo_eminence(
    sink: Any,
    intent: ArahboEminenceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not arahbo_eminence_condition_met(sink, intent.source_ref):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "pumped": False,
            "reason": "arahbo_not_in_command_or_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "pumped": False,
            "reason": "no_legal_cat_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or _card_controller(target) != actor
        or target.ref == intent.source_ref
        or not _is_cat_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "pumped": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    rider = {
        "kind": ARAHBO_EMINENCE_ANNOTATION,
        "source_ref": intent.source_ref,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "controller": actor,
        "power_delta": 3,
        "toughness_delta": 3,
        "keywords": [],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ARAHBO_PUMPS_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "pumped": True,
    }
    _log_event(
        sink,
        actor,
        ARAHBO_EMINENCE_EVENT,
        f"{ARAHBO_NAME} (Eminence): {target.ref} gets +3/+3 until end of turn",
        details,
    )
    return actor, details


def _execute_arahbo_attack(
    sink: Any,
    intent: ArahboAttackIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.pay_mana:
        details = {
            "source_ref": intent.source_ref,
            "attacker_ref": intent.attacker_ref,
            "paid": False,
            "pumped": False,
            "reason": "declined",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            ARAHBO_ATTACK_DECLINED_EVENT,
            f"{ARAHBO_NAME}: declined to pay {{1}}{{G}}{{W}} for {intent.attacker_ref}",
            details,
        )
        return actor, details

    if not intent.mana_already_paid and not _pay_1gw(sink, actor):
        details = {
            "source_ref": intent.source_ref,
            "attacker_ref": intent.attacker_ref,
            "paid": False,
            "pumped": False,
            "reason": "insufficient_mana",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            ARAHBO_ATTACK_DECLINED_EVENT,
            f"{ARAHBO_NAME}: insufficient mana to pay {{1}}{{G}}{{W}} for {intent.attacker_ref}",
            details,
        )
        return actor, details

    attacker = _card_by_ref(sink, intent.attacker_ref)
    if (
        attacker is None
        or not _on_battlefield(attacker)
        or _card_controller(attacker) != actor
        or attacker.ref == intent.source_ref
        or not _is_cat_creature(sink, attacker)
    ):
        details = {
            "source_ref": intent.source_ref,
            "attacker_ref": intent.attacker_ref,
            "paid": True,
            "pumped": False,
            "reason": "attacker_no_longer_valid",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    x_power = max(0, _card_effective_power(sink, attacker))
    rider = {
        "kind": ARAHBO_ATTACK_ANNOTATION,
        "source_ref": intent.source_ref,
        "target_object_id": str(getattr(attacker, "object_id", "") or ""),
        "target_ref": str(attacker.ref),
        "controller": actor,
        "power_delta": x_power,
        "toughness_delta": x_power,
        "keywords": ["trample"],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ARAHBO_PUMPS_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "paid": True,
        "pumped": True,
        "x_power": x_power,
    }
    _log_event(
        sink,
        actor,
        ARAHBO_ATTACK_EVENT,
        f"{ARAHBO_NAME}: {attacker.ref} gains trample and +{x_power}/+{x_power} until end of turn",
        details,
    )
    return actor, details


def execute_p2_b4_37_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PredictIntent):
        return _execute_predict(sink, intent)
    if isinstance(intent, ArahboEminenceIntent):
        return _execute_arahbo_eminence(sink, intent)
    if isinstance(intent, ArahboAttackIntent):
        return _execute_arahbo_attack(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_37 intent: {type(intent).__name__}")
