"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-252`` (``p2-b6-12``).

Cards covered:
1. Alania, Divergent Storm (``63d50d5e-56de-44c4-b906-b2a21a56e3f3``)
   - ``Whenever you cast a spell, if it's the first instant spell, the first
     sorcery spell, or the first Otter spell other than Alania you've cast
     this turn, you may have target opponent draw a card. If you do, copy that
     spell. You may choose new targets for the copy.``

2. Black Sun's Twilight (``af105cda-1f7c-4868-9407-a97c46bd762d``)
   - ``Up to one target creature gets -X/-X until end of turn. If X is 5 or
     more, return a creature card with mana value X or less from your
     graveyard to the battlefield tapped.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ALANIA_ORACLE_ID = "63d50d5e-56de-44c4-b906-b2a21a56e3f3"
ALANIA_NAME = "Alania, Divergent Storm"
ALANIA_TEMPLATE_ID = "p2-b6-12-alania-divergent-storm-v1"
ALANIA_OP = "p2_b6_12_alania_divergent_storm"
ALANIA_NEW_TARGETS_OP = "p2_b6_12_alania_new_targets"
ALANIA_HANDLER_ID = "choice.p2_b6_12.alania_divergent_storm.v1"
ALANIA_NEW_TARGETS_HANDLER_ID = "choice.p2_b6_12.alania_new_targets.v1"
ALANIA_CAPABILITY = (
    "triggered.alania_divergent_storm.first_instant_sorcery_or_otter_gift_draw_copy"
)
ALANIA_EVENT = "p2.b6_12.alania_divergent_storm.resolved"
ALANIA_CAST_STATS_KEY = "p2_b6_12_alania_cast_history"
ALANIA_OPTION_DECLINE = "decline"
ALANIA_OPTION_KEEP = "keep"

BLACK_SUNS_TWILIGHT_ORACLE_ID = "af105cda-1f7c-4868-9407-a97c46bd762d"
BLACK_SUNS_TWILIGHT_NAME = "Black Sun's Twilight"
BLACK_SUNS_TWILIGHT_TEMPLATE_ID = "p2-b6-12-black-suns-twilight-v1"
BLACK_SUNS_TWILIGHT_OP = "p2_b6_12_black_suns_twilight"
BLACK_SUNS_TWILIGHT_REANIMATE_OP = "p2_b6_12_black_suns_twilight_reanimate"
BLACK_SUNS_TWILIGHT_HANDLER_ID = "choice.p2_b6_12.black_suns_twilight.v1"
BLACK_SUNS_TWILIGHT_REANIMATE_HANDLER_ID = (
    "choice.p2_b6_12.black_suns_twilight_reanimate.v1"
)
BLACK_SUNS_TWILIGHT_CAPABILITY = (
    "spell.black_suns_twilight.minus_x_and_reanimate_tapped"
)
BLACK_SUNS_TWILIGHT_EVENT = "p2.b6_12.black_suns_twilight.resolved"
BLACK_SUNS_TWILIGHT_MOD_ANNOTATION = "p2_b6_12_black_suns_twilight_mod"
BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X = 5

P2_B6_12_ORACLE_IDS: dict[str, str] = {
    ALANIA_NAME: ALANIA_ORACLE_ID,
    BLACK_SUNS_TWILIGHT_NAME: BLACK_SUNS_TWILIGHT_ORACLE_ID,
}

P2_B6_12_OPS: frozenset[str] = frozenset(
    {
        ALANIA_OP,
        ALANIA_NEW_TARGETS_OP,
        BLACK_SUNS_TWILIGHT_OP,
        BLACK_SUNS_TWILIGHT_REANIMATE_OP,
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


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    raw = getattr(card, "mana_value", None)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return int(raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_mv = ann.get("mana_value")
        if isinstance(ann_mv, (int, float)) and not isinstance(ann_mv, bool):
            return int(ann_mv)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return int(rec_mv)
    return 0


def _ensure_stats_dict(player_state: Any, key: str) -> dict[str, Any]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[key] = bucket
    return bucket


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


def resolve_x_value(
    item: Any = None, effect: Mapping[str, Any] | None = None
) -> int:
    """Extract non-negative X value from effect or stack item context."""
    sources: list[Mapping[str, Any]] = []
    if isinstance(effect, Mapping):
        sources.append(effect)
    ctx = getattr(item, "context", None) if item is not None else None
    if isinstance(ctx, Mapping):
        sources.append(ctx)
    for src in sources:
        for key in ("x_value", "chosen_x", "x", "X"):
            raw = src.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
            if isinstance(raw, str) and raw.lstrip("-").isdigit():
                return max(0, int(raw))
    return 0


# ---------------------------------------------------------------------------
# Query helpers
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


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of battlefield creature permanents."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        types, _, _ = _card_type_parts_lower(host_or_query, card)
        if "creature" in types:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


def legal_graveyard_reanimate_candidates(
    host_or_query: Any,
    controller: str,
    max_mana_value: int,
) -> tuple[str, ...]:
    """Return sorted refs of creature cards in ``controller``'s graveyard with MV <= ``max_mana_value``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        if getattr(card, "owner", None) != controller:
            continue
        types, _, _ = _card_type_parts_lower(host_or_query, card)
        if "creature" not in types:
            continue
        if _card_mana_value(host_or_query, card) <= max_mana_value:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


def classify_alania_spell_categories(
    host_or_query: Any,
    spell_card_or_name: Any,
    *,
    source_ref: str = "",
    type_line: str = "",
    printed_name: str = "",
) -> tuple[str, ...]:
    """Return the Alania-tracked categories matching a cast spell.

    Categories: ``"instant"``, ``"sorcery"``, ``"otter_other"``.
    A spell named ``Alania, Divergent Storm`` (or matching ``source_ref``) is
    excluded from ``"otter_other"`` per CR 201.5 ("other than Alania").
    """
    if isinstance(spell_card_or_name, str):
        name = printed_name or spell_card_or_name
        tl = type_line
        ref = ""
    elif spell_card_or_name is not None:
        name = printed_name or str(
            getattr(spell_card_or_name, "printed_name", None)
            or getattr(spell_card_or_name, "name", None)
            or ""
        )
        tl = type_line or _card_type_line(host_or_query, spell_card_or_name)
        ref = str(getattr(spell_card_or_name, "ref", "") or "")
    else:
        name = printed_name
        tl = type_line
        ref = ""

    if not tl:
        return ()
    types, subtypes, _ = type_parts(tl)
    types_l = {t.lower() for t in types}
    subtypes_l = {s.lower() for s in subtypes}

    cats: list[str] = []
    if "instant" in types_l:
        cats.append("instant")
    if "sorcery" in types_l:
        cats.append("sorcery")
    is_alania_self = (name == ALANIA_NAME) or (
        bool(source_ref) and bool(ref) and ref == source_ref
    )
    if "otter" in subtypes_l and not is_alania_self:
        cats.append("otter_other")
    return tuple(cats)


def record_spell_cast_for_alania(
    host_or_query: Any,
    controller: str,
    spell_card_or_name: Any,
    *,
    source_ref: str = "",
    type_line: str = "",
    printed_name: str = "",
    spell_ref: str = "",
    turn_sequence: int | None = None,
) -> tuple[bool, tuple[str, ...]]:
    """Record a cast spell for ``controller`` and return whether Alania triggers.

    Returns ``(triggers, newly_first_categories)``.
    """
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return (False, ())
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    cats = classify_alania_spell_categories(
        host_or_query,
        spell_card_or_name,
        source_ref=source_ref,
        type_line=type_line,
        printed_name=printed_name,
    )
    if not cats:
        return (False, ())

    history = _ensure_stats_dict(pstate, ALANIA_CAST_STATS_KEY)
    turn_key = str(cur_turn)
    seen = history.get(turn_key)
    if not isinstance(seen, dict):
        seen = {}
        history[turn_key] = seen

    token = spell_ref or (
        str(getattr(spell_card_or_name, "ref", "") or "")
        if not isinstance(spell_card_or_name, str)
        else spell_card_or_name
    )
    first_cats: list[str] = []
    for cat in cats:
        bucket = seen.get(cat)
        if not isinstance(bucket, list):
            bucket = []
            seen[cat] = bucket
        if len(bucket) == 0:
            first_cats.append(cat)
        bucket.append(token or f"cast_{len(bucket) + 1}")
    return (bool(first_cats), tuple(first_cats))


def effective_black_suns_twilight_delta(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return total active ``-X/-X`` modifier delta from Black Sun's Twilight."""
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    mods = ann.get(BLACK_SUNS_TWILIGHT_MOD_ANNOTATION)
    if not isinstance(mods, list):
        return 0
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    total = 0
    for entry in mods:
        if not isinstance(entry, Mapping):
            continue
        if int(entry.get("turn_sequence", -1)) == cur_turn:
            total += int(entry.get("power_delta", 0) or 0)
    return total


def _draw_one_card_for_player(sink: Any, seat: str) -> str | None:
    """Draw one card for ``seat`` using engine APIs or direct zone move."""
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            state = _resolve_state(sink)
            before = len(list(getattr(state.players[seat].zones, "hand", []) or [])) if hasattr(state.players[seat].zones, "hand") else len(list(state.players[seat].zones.get("hand", [])))
            draw_fn(seat, 1)
            after_zone = getattr(state.players[seat].zones, "hand", None)
            if after_zone is None and isinstance(state.players[seat].zones, Mapping):
                after_zone = state.players[seat].zones.get("hand", [])
            after_list = list(after_zone or [])
            if len(after_list) > before:
                return str(after_list[-1])
            return None
        except Exception:
            pass

    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, Mapping):
        lib = zones.get("library")
        if not lib:
            return None
        oid = str(lib[0])
    else:
        return None

    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(oid, "hand", controller=seat)
        return oid

    # Direct fallback for lightweight mock sinks in unit tests.
    lib.pop(0)
    hand = zones.setdefault("hand", [])
    hand.append(oid)
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = seat
    return oid


def _copy_spell_on_stack(
    sink: Any,
    *,
    controller: str,
    source_ref: str,
    original_spell_ref: str,
    original_spell_label: str,
    new_target_ref: str = "",
) -> dict[str, Any]:
    """Push a copy of the targeted spell onto ``state.stack``."""
    from ..model import StackItem

    state = _resolve_state(sink)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        stack = []
        setattr(state, "stack", stack)

    orig_item = next(
        (
            si
            for si in stack
            if str(getattr(si, "ref", "") or "") == original_spell_ref
        ),
        None,
    )
    copy_index = sum(
        1
        for si in stack
        if str(getattr(si, "stack_id", "") or "").startswith("alania_copy_")
    ) + 1
    copy_stack_id = f"alania_copy_{copy_index}"
    copy_ref = f"stack:{copy_stack_id}"
    label = (
        str(getattr(orig_item, "label", "") or original_spell_label)
        if orig_item is not None
        else (original_spell_label or "Spell Copy")
    )
    orig_ctx = (
        dict(getattr(orig_item, "context", None) or {})
        if orig_item is not None
        else {}
    )
    copy_ctx: dict[str, Any] = dict(orig_ctx)
    copy_ctx["is_copy"] = True
    copy_ctx["copied_from_ref"] = original_spell_ref
    copy_ctx["copied_by_source_ref"] = source_ref
    if new_target_ref:
        copy_ctx["target_ref"] = new_target_ref
        copy_ctx["target_refs"] = [new_target_ref]
        copy_ctx["retargeted"] = True

    copy_item = StackItem(
        ref=copy_ref,
        stack_id=copy_stack_id,
        label=f"{label} (Copy)",
        kind="spell_copy",
        controller=controller,
        source_object_id=(
            getattr(orig_item, "source_object_id", None)
            if orig_item is not None
            else None
        ),
        card_object_id=None,
        context=copy_ctx,
    )
    stack.append(copy_item)
    return {
        "copy_ref": copy_ref,
        "copy_stack_id": copy_stack_id,
        "label": copy_item.label,
        "retargeted": bool(new_target_ref),
        "new_target_ref": new_target_ref,
    }


def _move_card_to_battlefield_tapped(sink: Any, card: Any, controller: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if isinstance(sink, ZoneTransitionOwner):
            sink.move_card(oid, "battlefield", controller=controller, tapped=True)
            return
    except Exception:
        pass
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(oid, "battlefield", controller=controller, tapped=True)
        return
    # Lightweight fallback for state-only mocks.
    state = _resolve_state(sink)
    old_zone = getattr(card, "zone", None)
    owner = getattr(card, "owner", None) or controller
    players = getattr(state, "players", None) or {}
    if old_zone and owner in players:
        zlist = players[owner].zones.get(old_zone)
        if isinstance(zlist, list) and oid in zlist:
            zlist.remove(oid)
    if controller in players:
        bf = players[controller].zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    card.zone = "battlefield"
    card.controller = controller
    card.tapped = True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AlaniaDivergentStormIntent:
    controller: str
    source_ref: str
    opponent_seat: str
    original_spell_ref: str
    original_spell_label: str = ""
    new_target_ref: str = ""
    capability: str = ALANIA_CAPABILITY
    event_code: str = ALANIA_EVENT


@dataclass(frozen=True)
class BlackSunsTwilightIntent:
    controller: str
    source_ref: str
    x_value: int
    target_creature_ref: str = ""
    reanimate_card_ref: str = ""
    turn_sequence: int = 0
    capability: str = BLACK_SUNS_TWILIGHT_CAPABILITY
    event_code: str = BLACK_SUNS_TWILIGHT_EVENT


P2_B6_12_INTENT_TYPES = (
    AlaniaDivergentStormIntent,
    BlackSunsTwilightIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_alania_divergent_storm(
    sink: Any,
    intent: AlaniaDivergentStormIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    opp = intent.opponent_seat
    if not opp or opp == ALANIA_OPTION_DECLINE or not _is_in_game_player(state, opp):
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "opponent_seat": opp,
            "declined": True,
            "drew_card": False,
            "copied": False,
        }
        _log_event(
            sink,
            actor,
            ALANIA_EVENT,
            f"{ALANIA_NAME}: declined gift draw (no copy)",
            details,
        )
        return actor, details

    drawn_oid = _draw_one_card_for_player(sink, opp)
    copy_info = _copy_spell_on_stack(
        sink,
        controller=actor,
        source_ref=intent.source_ref,
        original_spell_ref=intent.original_spell_ref,
        original_spell_label=intent.original_spell_label,
        new_target_ref=intent.new_target_ref,
    )
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "opponent_seat": opp,
        "declined": False,
        "drew_card": drawn_oid is not None,
        "drawn_object_id": drawn_oid,
        "copied": True,
        "original_spell_ref": intent.original_spell_ref,
        **copy_info,
    }
    _log_event(
        sink,
        actor,
        ALANIA_EVENT,
        f"{ALANIA_NAME}: {opp} drew card, copied {intent.original_spell_ref}",
        details,
    )
    return actor, details


def _execute_black_suns_twilight(
    sink: Any,
    intent: BlackSunsTwilightIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    x_val = max(0, int(intent.x_value))
    cur_turn = intent.turn_sequence or _current_turn_sequence(sink)

    debuffed_ref = ""
    if intent.target_creature_ref and x_val >= 0:
        target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)
        if target is not None and getattr(target, "zone", None) == "battlefield":
            types, _, _ = _card_type_parts_lower(sink, target)
            if "creature" in types:
                ann = getattr(target, "annotations", None)
                if not isinstance(ann, dict):
                    ann = {}
                    setattr(target, "annotations", ann)
                mods = ann.get(BLACK_SUNS_TWILIGHT_MOD_ANNOTATION)
                if not isinstance(mods, list):
                    mods = []
                    ann[BLACK_SUNS_TWILIGHT_MOD_ANNOTATION] = mods
                mods.append(
                    {
                        "source_ref": intent.source_ref,
                        "power_delta": -x_val,
                        "toughness_delta": -x_val,
                        "turn_sequence": cur_turn,
                        "expires": "end_of_turn",
                    }
                )
                debuffed_ref = str(getattr(target, "ref", "") or "")

    reanimated_ref = ""
    if x_val >= BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X and intent.reanimate_card_ref:
        gy_card = _card_by_object_id_or_ref(sink, intent.reanimate_card_ref)
        if (
            gy_card is not None
            and getattr(gy_card, "zone", None) == "graveyard"
            and getattr(gy_card, "owner", None) == actor
        ):
            types, _, _ = _card_type_parts_lower(sink, gy_card)
            if "creature" in types and _card_mana_value(sink, gy_card) <= x_val:
                _move_card_to_battlefield_tapped(sink, gy_card, actor)
                reanimated_ref = str(getattr(gy_card, "ref", "") or "")

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "x_value": x_val,
        "target_creature_ref": debuffed_ref,
        "power_delta": -x_val if debuffed_ref else 0,
        "toughness_delta": -x_val if debuffed_ref else 0,
        "reanimated_card_ref": reanimated_ref,
        "reanimated_tapped": bool(reanimated_ref),
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        BLACK_SUNS_TWILIGHT_EVENT,
        f"{BLACK_SUNS_TWILIGHT_NAME}: X={x_val}, debuffed={debuffed_ref or 'none'}, reanimated={reanimated_ref or 'none'}",
        details,
    )
    return actor, details


def execute_p2_b6_12_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AlaniaDivergentStormIntent):
        return _execute_alania_divergent_storm(sink, intent)
    if isinstance(intent, BlackSunsTwilightIntent):
        return _execute_black_suns_twilight(sink, intent)
    raise TypeError(f"Unsupported p2_b6_12 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_12_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_12_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op in (BLACK_SUNS_TWILIGHT_OP, BLACK_SUNS_TWILIGHT_REANIMATE_OP):
        bound["x_value"] = resolve_x_value(item, raw_effect)
    return bound
