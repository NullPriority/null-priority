"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-175`` (``p2-b4-55``).

Cards covered:
1. Sudden Demise (``b34b5b3f-7f17-4292-814e-634408a5d7a5``)
   - ``Choose a color. Sudden Demise deals X damage to each creature of the
     chosen color.``

2. Tempt with Immortality (``06e1c0fa-767c-4204-972f-d98f770d85f3``)
   - ``Tempting offer — Return a creature card from your graveyard to the
     battlefield. Each opponent may return a creature card from their graveyard
     to the battlefield. For each opponent who does, return a creature card
     from your graveyard to the battlefield.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..rules.p2_common import apnap_order
from .context import SemanticNodeError, shared_resolve_state_cards

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SUDDEN_DEMISE_ORACLE_ID = "b34b5b3f-7f17-4292-814e-634408a5d7a5"
SUDDEN_DEMISE_NAME = "Sudden Demise"
SUDDEN_DEMISE_CAPABILITY = "spell.sudden_demise.choose_color_deal_x_damage"
SUDDEN_DEMISE_TEMPLATE_ID = "p2-b4-55-sudden-demise-v1"
SUDDEN_DEMISE_OP = "p2_b4_55_sudden_demise"
SUDDEN_DEMISE_HANDLER_ID = "choice.p2_b4_55.sudden_demise.v1"
SUDDEN_DEMISE_RESOLVED_EVENT = "p2.b4_55.sudden_demise.resolved"
SUDDEN_DEMISE_STATS_KEY = "p2_b4_55_sudden_demise_resolutions"

TEMPT_WITH_IMMORTALITY_ORACLE_ID = "06e1c0fa-767c-4204-972f-d98f770d85f3"
TEMPT_WITH_IMMORTALITY_NAME = "Tempt with Immortality"
TEMPT_WITH_IMMORTALITY_CAPABILITY = "spell.tempt_with_immortality.tempting_offer_reanimate"
TEMPT_WITH_IMMORTALITY_TEMPLATE_ID = "p2-b4-55-tempt-with-immortality-v1"
TEMPT_WITH_IMMORTALITY_OP = "p2_b4_55_tempt_with_immortality"
TEMPT_WITH_IMMORTALITY_HANDLER_ID = "choice.p2_b4_55.tempt_with_immortality.v1"
TEMPT_WITH_IMMORTALITY_REANIMATED_EVENT = "p2.b4_55.tempt_with_immortality.reanimated"
TEMPT_WITH_IMMORTALITY_OPPONENTS_RESOLVED_EVENT = (
    "p2.b4_55.tempt_with_immortality.opponents_resolved"
)
TEMPT_WITH_IMMORTALITY_STATS_KEY = "p2_b4_55_tempt_with_immortality_resolutions"

COLOR_CHOICES: tuple[str, ...] = ("white", "blue", "black", "red", "green")
_COLOR_NAME_TO_LETTER: dict[str, str] = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
    "w": "W",
    "u": "U",
    "b": "B",
    "r": "R",
    "g": "G",
}
_COLOR_LETTER_TO_NAME: dict[str, str] = {
    "W": "white",
    "U": "blue",
    "B": "black",
    "R": "red",
    "G": "green",
}

P2_B4_55_ORACLE_IDS: dict[str, str] = {
    SUDDEN_DEMISE_NAME: SUDDEN_DEMISE_ORACLE_ID,
    TEMPT_WITH_IMMORTALITY_NAME: TEMPT_WITH_IMMORTALITY_ORACLE_ID,
}

P2_B4_55_OPS: frozenset[str] = frozenset(
    {
        SUDDEN_DEMISE_OP,
        TEMPT_WITH_IMMORTALITY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield


from .semantic_runtime_helpers_02 import shared_in_graveyard_4c762151 as _in_graveyard


from .semantic_runtime_helpers_02 import shared_card_owner_fb9a405c as _card_owner


def _player_in_game(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    return bool(getattr(pstate, "in_game", True))


from .semantic_runtime_helpers_01 import shared_lookup_card_record_21d55f0a as _lookup_card_record


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list


def _emit_event(sink: Any, code: str, summary: str, details: Mapping[str, Any]) -> None:
    emit_coded_event(sink, code, summary, details, turn_sequence_fn=_current_turn_sequence)


from .semantic_runtime_helpers_02 import shared_bind_effect_player_and_source


from .semantic_runtime_helpers_02 import shared_card_type_line_1c3f39db
from ..characteristic_evaluation import type_parts

def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = shared_card_type_line_1c3f39db(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("is_creature") is True:
        return True
    return False

from .zone_move_intent import ZoneMoveRequest, _is_zone_transition_host, dispatch_zone_move
from .event_logging import emit_coded_event


def _card_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    """Return normalized uppercase color letters (W/U/B/R/G) for ``card``."""
    def _norm_item(c: Any) -> str:
        s = str(c).strip()
        return _COLOR_NAME_TO_LETTER.get(s.lower(), s.upper())

    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("colors") is not None:
            return tuple(_norm_item(c) for c in copied["colors"] if str(c).strip())
        if anns.get("colors") is not None:
            raw = anns["colors"]
            if isinstance(raw, (list, tuple, set, frozenset)):
                return tuple(_norm_item(c) for c in raw if str(c).strip())
            if isinstance(raw, str) and raw.strip():
                return tuple(ch for ch in raw.upper() if ch in "WUBRG")
    raw_colors = getattr(card, "colors", None)
    if raw_colors is not None:
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return tuple(_norm_item(c) for c in raw_colors if str(c).strip())
        if isinstance(raw_colors, str) and raw_colors.strip():
            return tuple(ch for ch in raw_colors.upper() if ch in "WUBRG")
    mana_cost = str(getattr(card, "mana_cost", "") or "")
    if not mana_cost and isinstance(anns, Mapping):
        mana_cost = str(anns.get("mana_cost") or "")
    if not mana_cost:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            rec_colors = getattr(rec, "colors", None)
            if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
                return tuple(_norm_item(c) for c in rec_colors if str(c).strip())
            mana_cost = str(getattr(rec, "mana_cost", "") or "")
    found: list[str] = []
    for ch in mana_cost.upper():
        if ch in "WUBRG" and ch not in found:
            found.append(ch)
    return tuple(found)


def normalize_color(value: Any) -> tuple[str, str] | None:
    """Return ``(lowercase_color_name, uppercase_letter)`` or ``None``."""
    if not isinstance(value, str):
        return None
    key = value.strip().lower()
    letter = _COLOR_NAME_TO_LETTER.get(key)
    if letter is None:
        return None
    return (_COLOR_LETTER_TO_NAME[letter], letter)


def _has_protection_from_color(card: Any, color_name: str, color_letter: str) -> bool:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, Mapping):
        return False
    prot = anns.get("protection_from")
    if isinstance(prot, (list, tuple, set, frozenset)):
        for entry in prot:
            s = str(entry).strip().lower()
            if s in (color_name, color_letter.lower()):
                return True
    return False


def _move_card_to_battlefield(sink: Any, object_id: str, controller: str, reason: str) -> bool:
    if not object_id:
        return False
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    engine = getattr(sink, "engine", None)
    engine_zto = getattr(engine, "zone_transition_owner", None) if engine is not None else None
    target = (
        engine
        if (
            engine is not None
            and (
                _is_zone_transition_host(engine)
                or callable(getattr(engine, "move_card", None))
                or callable(getattr(engine_zto, "move_card", None))
            )
        )
        else sink
    )
    return dispatch_zone_move(
        target,
        card,
        ZoneMoveRequest(
            object_id,
            "battlefield",
            controller=controller or None,
            reason=str(reason or ""),
        ),
    ).moved


def _move_cards_simultaneously_to_battlefield(
    sink: Any,
    entries: list[tuple[str, str]],
    reason: str,
) -> list[str]:
    """Return ``[(object_id, controller), ...]`` from graveyard to battlefield simultaneously."""
    if not entries:
        return []
    state, cards = shared_resolve_state_cards(sink, _resolve_state)
    valid: list[tuple[str, str]] = []
    for oid, controller in entries:
        card = cards.get(oid)
        if card is not None and _in_graveyard(card):
            valid.append((oid, controller))
    if not valid:
        return []
    changes = [(oid, "battlefield") for oid, _ in valid]
    dest_controllers = {oid: controller for oid, controller in valid}
    engine = getattr(sink, "engine", None)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        target_host = engine if engine is not None else sink
        zt = getattr(target_host, "zone_transitions", None)
        if zt is None and hasattr(target_host, "state"):
            zt = ZoneTransitionOwner(target_host)
        if zt is not None and hasattr(zt, "move_cards_simultaneously"):
            zt.move_cards_simultaneously(
                changes,
                reason=reason,
                destination_controllers=dest_controllers,
            )
            return [oid for oid, _ in valid if _on_battlefield(cards.get(oid))]
    except Exception:
        pass
    moved: list[str] = []
    for oid, controller in valid:
        if _move_card_to_battlefield(sink, oid, controller, reason=reason):
            moved.append(oid)
    return moved


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_graveyard_creatures(host_or_query: Any, player: str) -> tuple[str, ...]:
    """Return refs of creature cards in ``player``'s graveyard."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != player:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def opponents_in_turn_order(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return in-game opponents in APNAP turn order starting on controller's left."""
    state = _resolve_state(host_or_query)
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    if not turn_order:
        players = getattr(state, "players", None) or {}
        turn_order = tuple(players.keys())
    ordered = apnap_order(turn_order, controller)
    return tuple(
        seat
        for seat in ordered
        if seat != controller and _player_in_game(state, seat)
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SuddenDemiseIntent:
    controller: str
    source_ref: str
    source_object_id: str
    chosen_color: str
    x_value: int = 0
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class TemptWithImmortalityReanimateIntent:
    controller: str
    target_player: str
    source_ref: str
    source_object_id: str
    chosen_ref: str
    phase: str = "controller_first"
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class TemptWithImmortalityFinalizeOpponentsIntent:
    controller: str
    source_ref: str
    source_object_id: str
    # Tuple of (opponent_seat, chosen_ref) pairs for opponents who accepted.
    accepted_entries: tuple[tuple[str, str], ...] = ()
    # Tuple of (opponent_seat, accepted_bool, chosen_ref_or_none) for full record.
    decisions: tuple[tuple[str, bool, str | None], ...] = ()
    turn_sequence: int = 0


P2_B4_55_INTENT_TYPES = (
    SuddenDemiseIntent,
    TemptWithImmortalityReanimateIntent,
    TemptWithImmortalityFinalizeOpponentsIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_sudden_demise(sink: Any, intent: SuddenDemiseIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    normalized = normalize_color(intent.chosen_color)
    if normalized is None:
        raise SemanticNodeError(f"Invalid color for {SUDDEN_DEMISE_NAME}: {intent.chosen_color!r}")
    color_name, color_letter = normalized
    x = max(0, int(intent.x_value))

    cards = getattr(state, "cards", None) or {}
    damaged_refs: list[str] = []
    damaged_object_ids: list[str] = []
    prevented_refs: list[str] = []

    for oid, card in cards.items():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(sink, card):
            continue
        if color_letter not in _card_colors(sink, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if _has_protection_from_color(card, color_name, color_letter):
            prevented_refs.append(ref)
            continue
        if x > 0:
            prev_damage = int(getattr(card, "marked_damage", 0) or 0)
            setattr(card, "marked_damage", prev_damage + x)
            damaged_refs.append(ref)
            damaged_object_ids.append(str(oid))

    record = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "chosen_color": color_name,
        "color_letter": color_letter,
        "x_value": x,
        "damaged_refs": list(damaged_refs),
        "damaged_object_ids": list(damaged_object_ids),
        "prevented_refs": list(prevented_refs),
        "turn_sequence": turn_seq,
    }

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, SUDDEN_DEMISE_STATS_KEY).append(record)

    _emit_event(
        sink,
        SUDDEN_DEMISE_RESOLVED_EVENT,
        f"{SUDDEN_DEMISE_NAME} deals {x} damage to each {color_name} creature.",
        record,
    )
    return {"status": "resolved", **record}


def _execute_tempt_reanimate(
    sink: Any,
    intent: TemptWithImmortalityReanimateIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    card = _card_by_ref(state, intent.chosen_ref)
    if card is None or not _in_graveyard(card) or _card_owner(card) != intent.target_player:
        return {
            "status": "missing_or_moved",
            "reanimated": False,
            "target_player": intent.target_player,
            "chosen_ref": intent.chosen_ref,
            "phase": intent.phase,
        }
    oid = str(getattr(card, "object_id", "") or "")
    moved = _move_card_to_battlefield(
        sink,
        oid,
        intent.target_player,
        reason="tempt_with_immortality",
    )
    details = {
        "controller": intent.controller,
        "target_player": intent.target_player,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "card_object_id": oid,
        "card_ref": intent.chosen_ref,
        "phase": intent.phase,
        "reanimated": moved,
        "turn_sequence": turn_seq,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, TEMPT_WITH_IMMORTALITY_STATS_KEY).append(details)
    _emit_event(
        sink,
        TEMPT_WITH_IMMORTALITY_REANIMATED_EVENT,
        f"{intent.target_player} returns a creature card from their graveyard to the battlefield ({intent.phase}).",
        details,
    )
    return {"status": "reanimated" if moved else "failed", **details}


def _execute_tempt_finalize_opponents(
    sink: Any,
    intent: TemptWithImmortalityFinalizeOpponentsIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    move_entries: list[tuple[str, str]] = []
    moved_refs: list[str] = []
    for opp_seat, chosen_ref in intent.accepted_entries:
        card = _card_by_ref(state, chosen_ref)
        if card is None or not _in_graveyard(card) or _card_owner(card) != opp_seat:
            continue
        oid = str(getattr(card, "object_id", "") or "")
        if oid:
            move_entries.append((oid, opp_seat))
            moved_refs.append(chosen_ref)

    moved_oids = _move_cards_simultaneously_to_battlefield(
        sink,
        move_entries,
        reason="tempt_with_immortality_opponents",
    )
    details = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "accepted_count": len(intent.accepted_entries),
        "moved_object_ids": moved_oids,
        "moved_refs": moved_refs,
        "decisions": [
            {"player": seat, "accepted": accepted, "chosen_ref": cref}
            for seat, accepted, cref in intent.decisions
        ],
        "turn_sequence": turn_seq,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, TEMPT_WITH_IMMORTALITY_STATS_KEY).append(details)
    _emit_event(
        sink,
        TEMPT_WITH_IMMORTALITY_OPPONENTS_RESOLVED_EVENT,
        f"{TEMPT_WITH_IMMORTALITY_NAME}: {len(moved_oids)} opponent(s) returned a creature simultaneously.",
        details,
    )
    return {"status": "opponents_resolved", **details}


def execute_p2_b4_55_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, SuddenDemiseIntent):
        return _execute_sudden_demise(sink, intent)
    if isinstance(intent, TemptWithImmortalityReanimateIntent):
        return _execute_tempt_reanimate(sink, intent)
    if isinstance(intent, TemptWithImmortalityFinalizeOpponentsIntent):
        return _execute_tempt_finalize_opponents(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_55 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_55_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_55_OPS:
        return None
    _controller, _source_oid, _source_ref, bound = shared_bind_effect_player_and_source(
        host, item, raw_effect, card_by_oid_or_ref_fn=_card_by_object_id_or_ref
    )
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in (
            "chosen_color",
            "x_value",
            "controller_first_ref",
            "opponent_choices",
            "controller_bonus_refs",
            "phase",
        ):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


__all__ = [
    "COLOR_CHOICES",
    "P2_B4_55_INTENT_TYPES",
    "P2_B4_55_OPS",
    "P2_B4_55_ORACLE_IDS",
    "SUDDEN_DEMISE_CAPABILITY",
    "SUDDEN_DEMISE_HANDLER_ID",
    "SUDDEN_DEMISE_NAME",
    "SUDDEN_DEMISE_OP",
    "SUDDEN_DEMISE_ORACLE_ID",
    "SUDDEN_DEMISE_RESOLVED_EVENT",
    "SUDDEN_DEMISE_STATS_KEY",
    "SUDDEN_DEMISE_TEMPLATE_ID",
    "TEMPT_WITH_IMMORTALITY_CAPABILITY",
    "TEMPT_WITH_IMMORTALITY_HANDLER_ID",
    "TEMPT_WITH_IMMORTALITY_NAME",
    "TEMPT_WITH_IMMORTALITY_OP",
    "TEMPT_WITH_IMMORTALITY_OPPONENTS_RESOLVED_EVENT",
    "TEMPT_WITH_IMMORTALITY_ORACLE_ID",
    "TEMPT_WITH_IMMORTALITY_REANIMATED_EVENT",
    "TEMPT_WITH_IMMORTALITY_STATS_KEY",
    "TEMPT_WITH_IMMORTALITY_TEMPLATE_ID",
    "SuddenDemiseIntent",
    "TemptWithImmortalityFinalizeOpponentsIntent",
    "TemptWithImmortalityReanimateIntent",
    "bind_p2_b4_55_effect",
    "execute_p2_b4_55_intent",
    "legal_graveyard_creatures",
    "normalize_color",
    "opponents_in_turn_order",
]
