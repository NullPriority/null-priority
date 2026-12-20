"""Semantic runtime handlers for greatest-toughness upkeep draw
(Abzan Beastmaster) and creature regrowth with toughness-scaled -X/-X
(Foul Renewal).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_draw_one_card_7018ca30 as _draw_one_card,
)
from .semantic_runtime_helpers_03 import (
    shared_log_event_1bf4bccd as _log_event,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ABZAN_BEASTMASTER_NAME = "Abzan Beastmaster"
ABZAN_BEASTMASTER_ORACLE_ID = "aab463bb-e790-403b-a88d-06ef81c7302b"
ABZAN_BEASTMASTER_TEMPLATE_ID = "abzan-beastmaster-greatest-toughness-upkeep-draw-v1"
ABZAN_BEASTMASTER_OP = "abzan_beastmaster_greatest_toughness_draw"
ABZAN_BEASTMASTER_HANDLER_ID = "choice.greatest_toughness_draw.abzan_beastmaster.v1"
ABZAN_BEASTMASTER_CAPABILITY = "trigger.upkeep.draw_if_control_greatest_toughness"
ABZAN_BEASTMASTER_EVENT = "greatest_toughness_draw.abzan_beastmaster.resolved"
ABZAN_BEASTMASTER_STATS_KEY = "abzan_beastmaster_records"

FOUL_RENEWAL_NAME = "Foul Renewal"
FOUL_RENEWAL_ORACLE_ID = "6beaf310-c623-4ab6-a0d3-f4c8221f255b"
FOUL_RENEWAL_TEMPLATE_ID = "foul-renewal-regrow-creature-shrink-v1"
FOUL_RENEWAL_OP = "foul_renewal_regrow_creature_shrink"
FOUL_RENEWAL_HANDLER_ID = "choice.regrow_shrink.foul_renewal.v1"
FOUL_RENEWAL_CAPABILITY = "spell.graveyard_return.creature_shrink_by_toughness"
FOUL_RENEWAL_EVENT = "regrow_shrink.foul_renewal.resolved"
FOUL_RENEWAL_STATS_KEY = "foul_renewal_records"

TEMPORARY_PT_MODIFIERS_KEY = "temporary_pt_modifiers"

GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_OPS: frozenset[str] = frozenset(
    {
        ABZAN_BEASTMASTER_OP,
        FOUL_RENEWAL_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AbzanBeastmasterUpkeepDrawIntent:
    """Intent for Abzan Beastmaster's upkeep trigger: draw one card if the
    controller controls a creature tied for or holding the greatest toughness
    on the battlefield as the ability resolves.
    """

    controller: str
    source_ref: str = ""


@dataclass(frozen=True)
class FoulRenewalRegrowShrinkIntent:
    """Intent for Foul Renewal: return target creature card from controller's
    graveyard to hand, then give target creature -X/-X until end of turn where
    X is the toughness of the card returned this way.
    """

    controller: str
    source_ref: str = ""
    graveyard_creature_ref: str = ""
    battlefield_creature_ref: str = ""
    had_targets: bool = False
    fizzled: bool = False


GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_INTENT_TYPES: tuple[type[Any], ...] = (
    AbzanBeastmasterUpkeepDrawIntent,
    FoulRenewalRegrowShrinkIntent,
)


# ---------------------------------------------------------------------------
# Shared classification & toughness helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _card_type_line_and_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(x).casefold() for x in supertypes),
            frozenset(str(x).casefold() for x in types),
            frozenset(str(x).casefold() for x in subtypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types_raw = ann.get("types") or ()
        subtypes_raw = ann.get("subtypes") or ()
        supertypes_raw = ann.get("supertypes") or ()
        return (
            frozenset(str(x).casefold() for x in supertypes_raw),
            frozenset(str(x).casefold() for x in types_raw),
            frozenset(str(x).casefold() for x in subtypes_raw),
        )
    return frozenset(), frozenset(), frozenset()


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    _supertypes, types, _subtypes = _card_type_line_and_parts(host_or_query, card)
    return "creature" in types


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    return is_creature_card(host_or_query, card)


def is_graveyard_creature_owned_by(
    host_or_query: Any,
    card: Any,
    owner: str,
) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "graveyard":
        return False
    if _card_owner(card) != owner:
        return False
    return is_creature_card(host_or_query, card)


def legal_battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on the battlefield."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_creature_on_battlefield(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def legal_graveyard_creature_refs(host_or_query: Any, owner: str) -> tuple[str, ...]:
    """Return sorted refs of creature cards in ``owner``'s graveyard."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_graveyard_creature_owned_by(host_or_query, card, owner):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def _parse_int_or_none(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    text = str(raw).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _temporary_toughness_delta(card: Any, *, turn_sequence: int | None = None) -> int:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    mods = ann.get(TEMPORARY_PT_MODIFIERS_KEY)
    if not isinstance(mods, list):
        return 0
    total = 0
    for entry in mods:
        if not isinstance(entry, Mapping):
            continue
        if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
            continue
        parsed = _parse_int_or_none(entry.get("toughness_delta", 0))
        if parsed is not None:
            total += parsed
    return total


def _counter_toughness_delta(card: Any) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    plus = _parse_int_or_none(counters.get("+1/+1", 0)) or 0
    minus = _parse_int_or_none(counters.get("-1/-1", 0)) or 0
    return plus - minus


def creature_toughness(host_or_query: Any, card: Any) -> int:
    """Compute effective toughness for a creature on the battlefield or the
    printed/annotated toughness for a creature card in another zone.
    """
    if card is None:
        return 0
    on_battlefield = str(getattr(card, "zone", "") or "") == "battlefield"

    if on_battlefield:
        eff_fn = getattr(host_or_query, "effective_toughness", None)
        if callable(eff_fn):
            try:
                parsed = _parse_int_or_none(eff_fn(card))
                if parsed is not None:
                    return parsed
            except Exception:
                pass
        eff_pt_fn = getattr(host_or_query, "effective_pt", None)
        if callable(eff_pt_fn):
            try:
                pt = eff_pt_fn(card)
                if isinstance(pt, (tuple, list)) and len(pt) == 2:
                    parsed = _parse_int_or_none(pt[1])
                    if parsed is not None:
                        return parsed
            except Exception:
                pass

    base: int | None = None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("effective_toughness", "toughness", "printed_toughness"):
            if key in ann:
                parsed = _parse_int_or_none(ann.get(key))
                if parsed is not None:
                    base = parsed
                    break

    if base is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            parsed = _parse_int_or_none(getattr(rec, "toughness", None))
            if parsed is not None:
                base = parsed

    if base is None:
        parsed = _parse_int_or_none(getattr(card, "toughness", None))
        if parsed is not None:
            base = parsed

    total = base if base is not None else 0
    if on_battlefield:
        state = _resolve_state(host_or_query)
        turn_seq = _parse_int_or_none(getattr(state, "turn_sequence", None)) if state is not None else None
        total += _counter_toughness_delta(card)
        total += _temporary_toughness_delta(card, turn_sequence=turn_seq)
    return total


def controls_greatest_toughness(
    host_or_query: Any,
    controller: str,
) -> tuple[bool, int | None, tuple[str, ...]]:
    """Evaluate Abzan Beastmaster's condition as it resolves.

    Returns ``(qualifies, max_toughness, tied_controller_refs)``.
    If there are no creatures on the battlefield, returns ``(False, None, ())``.
    """
    creatures: list[tuple[str, str, int]] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        seen.add(ref)
        ctrl = _card_controller(card)
        tough = creature_toughness(host_or_query, card)
        creatures.append((ref, ctrl, tough))

    if not creatures:
        return False, None, ()

    max_tough = max(t for _ref, _ctrl, t in creatures)
    tied_controller_refs = tuple(
        sorted(ref for ref, ctrl, t in creatures if ctrl == controller and t == max_tough)
    )
    return bool(tied_controller_refs), max_tough, tied_controller_refs


# ---------------------------------------------------------------------------
# Zone & P/T mutation helpers
# ---------------------------------------------------------------------------


def _move_card_to_zone(
    state: Any,
    card: Any,
    zone: str,
    *,
    owner_zone: bool = True,
) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if oid:
        _remove_from_all_zones(state, oid)
    card.zone = zone
    if zone == "battlefield":
        ctrl = _card_controller(card)
        pstate = (getattr(state, "players", None) or {}).get(ctrl)
        if pstate is not None:
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict):
                zlist = zones.setdefault("battlefield", [])
                if isinstance(zlist, list) and oid and oid not in zlist:
                    zlist.append(oid)
            zone_list = getattr(pstate, "battlefield", None)
            if isinstance(zone_list, list) and oid and oid not in zone_list:
                zone_list.append(oid)
        bf_list = getattr(state, "battlefield", None)
        if isinstance(bf_list, list) and oid and oid not in bf_list:
            bf_list.append(oid)
    elif owner_zone:
        owner = _card_owner(card)
        pstate = (getattr(state, "players", None) or {}).get(owner)
        if pstate is not None:
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict):
                zlist = zones.setdefault(zone, [])
                if isinstance(zlist, list) and oid and oid not in zlist:
                    zlist.append(oid)
            zone_list = getattr(pstate, zone, None)
            if isinstance(zone_list, list) and oid and oid not in zone_list:
                zone_list.append(oid)
        global_list = getattr(state, zone, None)
        if isinstance(global_list, list) and oid and oid not in global_list:
            global_list.append(oid)
    else:
        global_list = getattr(state, zone, None)
        if isinstance(global_list, list) and oid and oid not in global_list:
            global_list.append(oid)


def _apply_temporary_pt_modifier(
    state: Any,
    card: Any,
    *,
    source_name: str,
    source_ref: str,
    controller: str,
    power_delta: int,
    toughness_delta: int,
) -> dict[str, Any]:
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = dict(annotations) if isinstance(annotations, Mapping) else {}
        card.annotations = annotations
    mods = annotations.get(TEMPORARY_PT_MODIFIERS_KEY)
    if not isinstance(mods, list):
        mods = []
        annotations[TEMPORARY_PT_MODIFIERS_KEY] = mods
    turn_seq = _parse_int_or_none(getattr(state, "turn_sequence", None)) or 0
    entry = {
        "source_name": source_name,
        "source_ref": source_ref,
        "mode": "shrink_by_returned_toughness",
        "power_delta": int(power_delta),
        "toughness_delta": int(toughness_delta),
        "duration": "until_end_of_turn",
        "turn_sequence": int(turn_seq),
        "controller": controller,
    }
    mods.append(entry)
    return entry


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_abzan_beastmaster(
    sink: Any,
    intent: AbzanBeastmasterUpkeepDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    qualifies, max_tough, tied_refs = controls_greatest_toughness(sink, intent.controller)
    drew_card = False
    drawn_object_id: str | None = None
    if qualifies:
        drew_card, drawn_object_id = _draw_one_card(sink, intent.controller)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "qualifies": qualifies,
        "max_toughness": max_tough,
        "tied_controller_refs": list(tied_refs),
        "drew_count": 1 if drew_card else 0,
        "drawn_object_id": drawn_object_id,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ABZAN_BEASTMASTER_STATS_KEY).append(dict(details))
    summary = (
        f"{ABZAN_BEASTMASTER_NAME}: drew 1 card (greatest toughness {max_tough})"
        if drew_card
        else f"{ABZAN_BEASTMASTER_NAME}: did not draw (qualifies={qualifies}, max_toughness={max_tough})"
    )
    _log_event(
        sink,
        intent.controller,
        ABZAN_BEASTMASTER_EVENT,
        summary,
        details,
    )
    return intent.controller, details


def _execute_foul_renewal(
    sink: Any,
    intent: FoulRenewalRegrowShrinkIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    declared_gy = str(intent.graveyard_creature_ref or "")
    declared_bf = str(intent.battlefield_creature_ref or "")
    had_targets = bool(intent.had_targets or declared_gy or declared_bf)

    gy_card = _card_by_ref(sink, declared_gy) if declared_gy else None
    gy_legal = gy_card is not None and is_graveyard_creature_owned_by(
        sink, gy_card, intent.controller
    )
    bf_card = _card_by_ref(sink, declared_bf) if declared_bf else None
    bf_legal = bf_card is not None and is_creature_on_battlefield(sink, bf_card)

    fizzled = bool(intent.fizzled or (had_targets and not gy_legal and not bf_legal))
    returned_ref = ""
    returned_toughness: int | None = None
    shrink_applied = False
    shrink_delta: int | None = None

    if not fizzled and gy_legal and gy_card is not None:
        returned_toughness = creature_toughness(sink, gy_card)
        _move_card_to_zone(state, gy_card, "hand", owner_zone=True)
        returned_ref = str(getattr(gy_card, "ref", "") or declared_gy)
        if bf_legal and bf_card is not None:
            shrink_delta = -int(returned_toughness)
            _apply_temporary_pt_modifier(
                state,
                bf_card,
                source_name=FOUL_RENEWAL_NAME,
                source_ref=intent.source_ref,
                controller=intent.controller,
                power_delta=shrink_delta,
                toughness_delta=shrink_delta,
            )
            shrink_applied = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "graveyard_creature_ref": declared_gy,
        "battlefield_creature_ref": declared_bf,
        "had_targets": had_targets,
        "fizzled": fizzled,
        "returned_ref": returned_ref,
        "returned_toughness": returned_toughness,
        "shrink_applied": shrink_applied,
        "shrink_delta": shrink_delta,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, FOUL_RENEWAL_STATS_KEY).append(dict(details))
    if fizzled:
        summary = f"{FOUL_RENEWAL_NAME}: fizzled (all targets illegal)"
    elif returned_ref and shrink_applied:
        summary = (
            f"{FOUL_RENEWAL_NAME}: returned {returned_ref} (toughness {returned_toughness}) "
            f"and gave {declared_bf} {shrink_delta}/{shrink_delta} until end of turn"
        )
    elif returned_ref:
        summary = (
            f"{FOUL_RENEWAL_NAME}: returned {returned_ref} "
            "(battlefield creature target illegal; no shrink applied)"
        )
    else:
        summary = (
            f"{FOUL_RENEWAL_NAME}: graveyard creature target illegal; "
            "no card returned and battlefield creature unaffected"
        )
    _log_event(
        sink,
        intent.controller,
        FOUL_RENEWAL_EVENT,
        summary,
        details,
    )
    return intent.controller, details


def execute_greatest_toughness_draw_and_regrow_shrink_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AbzanBeastmasterUpkeepDrawIntent):
        return _execute_abzan_beastmaster(sink, intent)
    if isinstance(intent, FoulRenewalRegrowShrinkIntent):
        return _execute_foul_renewal(sink, intent)
    raise TypeError(
        "Unsupported greatest_toughness_draw_and_regrow_shrink intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_greatest_toughness_draw_and_regrow_shrink_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == FOUL_RENEWAL_OP and isinstance(item_ctx, Mapping):
        for key in (
            "graveyard_creature_ref",
            "battlefield_creature_ref",
            "had_targets",
            "targets_explicit",
        ):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "ABZAN_BEASTMASTER_CAPABILITY",
    "ABZAN_BEASTMASTER_EVENT",
    "ABZAN_BEASTMASTER_HANDLER_ID",
    "ABZAN_BEASTMASTER_NAME",
    "ABZAN_BEASTMASTER_OP",
    "ABZAN_BEASTMASTER_ORACLE_ID",
    "ABZAN_BEASTMASTER_STATS_KEY",
    "ABZAN_BEASTMASTER_TEMPLATE_ID",
    "AbzanBeastmasterUpkeepDrawIntent",
    "FOUL_RENEWAL_CAPABILITY",
    "FOUL_RENEWAL_EVENT",
    "FOUL_RENEWAL_HANDLER_ID",
    "FOUL_RENEWAL_NAME",
    "FOUL_RENEWAL_OP",
    "FOUL_RENEWAL_ORACLE_ID",
    "FOUL_RENEWAL_STATS_KEY",
    "FOUL_RENEWAL_TEMPLATE_ID",
    "FoulRenewalRegrowShrinkIntent",
    "GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_INTENT_TYPES",
    "GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_OPS",
    "TEMPORARY_PT_MODIFIERS_KEY",
    "bind_greatest_toughness_draw_and_regrow_shrink_effect",
    "controls_greatest_toughness",
    "creature_toughness",
    "execute_greatest_toughness_draw_and_regrow_shrink_intent",
    "is_creature_card",
    "is_creature_on_battlefield",
    "is_graveyard_creature_owned_by",
    "legal_battlefield_creature_refs",
    "legal_graveyard_creature_refs",
)
