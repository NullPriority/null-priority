"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-146`` (``p2-b4-26``).

Cards covered:
1. Channeled Force (``e12ed186-01c1-4da5-b90f-cfbb77c4e8d0``)
   - ``As an additional cost to cast this spell, discard X cards.``
   - ``Target player draws X cards. Channeled Force deals X damage to up to
     one target creature or planeswalker.``

2. Crystalline Resonance (``93255c68-2ed1-499b-82c6-672823451ce9``)
   - ``Whenever you cycle a card, you may have this enchantment become a copy
     of another target permanent until your next turn, except it has this
     ability.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CHANNELED_FORCE_ORACLE_ID = "e12ed186-01c1-4da5-b90f-cfbb77c4e8d0"
CHANNELED_FORCE_NAME = "Channeled Force"
CHANNELED_FORCE_COST_CAPABILITY = "cost.channeled_force.discard_x_cards"
CHANNELED_FORCE_COST_TEMPLATE_ID = "p2-b4-26-channeled-force-additional-cost-v1"
CHANNELED_FORCE_COST_OP = "p2_b4_26_channeled_force_additional_cost"
CHANNELED_FORCE_COST_HANDLER_ID = "choice.p2_b4_26.channeled_force_additional_cost.v1"
CHANNELED_FORCE_COST_EVENT = "p2.b4_26.channeled_force.additional_cost"

CHANNELED_FORCE_RESOLVE_CAPABILITY = "spell.channeled_force.draw_x_and_deal_x_damage"
CHANNELED_FORCE_RESOLVE_TEMPLATE_ID = "p2-b4-26-channeled-force-resolve-v1"
CHANNELED_FORCE_RESOLVE_OP = "p2_b4_26_channeled_force_resolve"
CHANNELED_FORCE_RESOLVE_HANDLER_ID = "choice.p2_b4_26.channeled_force_resolve.v1"
CHANNELED_FORCE_RESOLVE_EVENT = "p2.b4_26.channeled_force.resolved"
CHANNELED_FORCE_STATS_KEY = "p2_b4_26_channeled_force_x_records"
CHANNELED_FORCE_ANNOTATION = "p2_b4_26_channeled_force"

CRYSTALLINE_RESONANCE_ORACLE_ID = "93255c68-2ed1-499b-82c6-672823451ce9"
CRYSTALLINE_RESONANCE_NAME = "Crystalline Resonance"
CRYSTALLINE_RESONANCE_CAPABILITY = (
    "trigger.crystalline_resonance.cycle_copy_permanent_until_next_turn"
)
CRYSTALLINE_RESONANCE_TEMPLATE_ID = "p2-b4-26-crystalline-resonance-cycle-copy-v1"
CRYSTALLINE_RESONANCE_OP = "p2_b4_26_crystalline_resonance_cycle_copy"
CRYSTALLINE_RESONANCE_HANDLER_ID = "choice.p2_b4_26.crystalline_resonance_cycle_copy.v1"
CRYSTALLINE_RESONANCE_EVENT = "p2.b4_26.crystalline_resonance.copied"
CRYSTALLINE_RESONANCE_DECLINED_EVENT = "p2.b4_26.crystalline_resonance.declined"
CRYSTALLINE_RESONANCE_EXPIRED_EVENT = "p2.b4_26.crystalline_resonance.expired"
CRYSTALLINE_RESONANCE_STATS_KEY = "p2_b4_26_crystalline_resonance_copies"
CRYSTALLINE_RESONANCE_ANNOTATION = "p2_b4_26_crystalline_resonance"
CRYSTALLINE_RESONANCE_COPY_OVERLAY_KEY = "p2_b4_26_copy_overlay"
CRYSTALLINE_RESONANCE_ORIGINAL_SNAPSHOT_KEY = "p2_b4_26_original_snapshot"
CRYSTALLINE_RESONANCE_RETAINED_ABILITY = (
    "Whenever you cycle a card, you may have this enchantment become a copy "
    "of another target permanent until your next turn, except it has this ability."
)

P2_B4_26_ORACLE_IDS: dict[str, str] = {
    CHANNELED_FORCE_NAME: CHANNELED_FORCE_ORACLE_ID,
    CRYSTALLINE_RESONANCE_NAME: CRYSTALLINE_RESONANCE_ORACLE_ID,
}

P2_B4_26_OPS: frozenset[str] = frozenset(
    {
        CHANNELED_FORCE_COST_OP,
        CHANNELED_FORCE_RESOLVE_OP,
        CRYSTALLINE_RESONANCE_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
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


def _card_type_line(host_or_query: Any, card: Any) -> str:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        overlay = ann.get(CRYSTALLINE_RESONANCE_COPY_OVERLAY_KEY)
        if isinstance(overlay, Mapping):
            otl = overlay.get("type_line")
            if isinstance(otl, str) and otl.strip():
                return otl
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _card_name(host_or_query: Any, card: Any) -> str:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        overlay = ann.get(CRYSTALLINE_RESONANCE_COPY_OVERLAY_KEY)
        if isinstance(overlay, Mapping):
            oname = overlay.get("name")
            if isinstance(oname, str) and oname.strip():
                return oname
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            name = data.get("name")
            if isinstance(name, str) and name.strip():
                return name
    printed = getattr(card, "printed_name", None)
    if isinstance(printed, str) and printed.strip():
        return printed
    return str(getattr(card, "name", "") or "")


def _card_data_snapshot(host_or_query: Any, card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    eff_data: Mapping[str, Any] = {}
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        raw = eff(card)
        if isinstance(raw, Mapping):
            eff_data = raw

    overlay: Mapping[str, Any] = {}
    if isinstance(ann, Mapping):
        raw_ov = ann.get(CRYSTALLINE_RESONANCE_COPY_OVERLAY_KEY)
        if isinstance(raw_ov, Mapping):
            overlay = raw_ov

    def _pick(key: str, fallback: Any = None) -> Any:
        if key in overlay and overlay[key] is not None:
            return overlay[key]
        if key in eff_data and eff_data[key] is not None:
            return eff_data[key]
        if isinstance(ann, Mapping) and key in ann and ann[key] is not None:
            return ann[key]
        attr = getattr(card, key, None)
        if attr is not None:
            return attr
        return fallback

    raw_colors = _pick("colors", ())
    colors = list(raw_colors) if isinstance(raw_colors, (list, tuple)) else []
    raw_keywords = _pick("keywords", ())
    keywords = list(raw_keywords) if isinstance(raw_keywords, (list, tuple)) else []

    return {
        "name": str(_pick("name", getattr(card, "printed_name", "")) or ""),
        "mana_cost": _pick("mana_cost", ""),
        "type_line": str(_pick("type_line", "") or ""),
        "oracle_text": str(_pick("oracle_text", "") or ""),
        "power": _pick("power", None),
        "toughness": _pick("toughness", None),
        "loyalty": _pick("loyalty", None),
        "colors": colors,
        "keywords": keywords,
    }


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _is_planeswalker(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "planeswalker" in types


def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    return _is_creature(host_or_query, card) or _is_planeswalker(host_or_query, card)


def _on_battlefield(card: Any) -> bool:
    return getattr(card, "zone", None) == "battlefield"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    new_ann: list[dict[str, Any]] = []
    setattr(state, "annotations", new_ann)
    return new_ann


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(player_state, "stats", stats)
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    entries: list[dict[str, Any]] = []
    stats[key] = entries
    return entries


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    payload = dict(details)
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, payload)
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", len(events) + 1) or len(events) + 1),
                turn_sequence=_current_turn_sequence(sink),
                active_player=getattr(state, "active_player", actor),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=payload,
            )
        )


def _move_card_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
    controller_seat: str | None = None,
) -> None:
    object_id = str(getattr(card, "object_id", ""))
    target_owner = owner_seat or str(getattr(card, "owner", "") or "")
    target_controller = controller_seat or target_owner

    engine = getattr(sink, "engine", None)
    zone_owner_cls = None
    try:
        from ..zone_transitions import ZoneTransitionOwner

        zone_owner_cls = ZoneTransitionOwner
    except Exception:
        zone_owner_cls = None

    if zone_owner_cls is not None and engine is not None:
        try:
            owner = zone_owner_cls(engine)
            owner.move_card(
                object_id,
                destination,
                controller=target_controller,
            )
            return
        except Exception:
            pass

    move_fn = getattr(sink, "move_card", None) or (
        getattr(engine, "move_card", None) if engine is not None else None
    )
    if callable(move_fn):
        try:
            move_fn(object_id, destination, controller=target_controller)
            return
        except TypeError:
            try:
                move_fn(object_id, destination)
                return
            except Exception:
                pass
        except Exception:
            pass

    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", "") or target_owner)
    players = getattr(state, "players", None) or {}
    if old_zone and old_owner in players:
        src_list = players[old_owner].zones.get(old_zone)
        if isinstance(src_list, list) and object_id in src_list:
            src_list.remove(object_id)
    if target_owner in players:
        dst_list = players[target_owner].zones.setdefault(destination, [])
        if isinstance(dst_list, list) and object_id not in dst_list:
            dst_list.append(object_id)
    card.zone = destination
    card.controller = target_controller


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_hand_cards(host_or_query: Any, player_id: str) -> tuple[Any, ...]:
    """Return all cards currently in ``player_id``'s hand in deterministic order."""
    state = _resolve_state(host_or_query)
    if not player_id:
        return ()
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_id)
    if pstate is None:
        return ()
    hand_ids = pstate.zones.get("hand", ())
    result: list[Any] = []
    seen: set[str] = set()
    for oid in hand_ids:
        card = state.cards.get(oid)
        if card is not None and card.zone == "hand" and oid not in seen:
            seen.add(oid)
            result.append(card)
    for oid, card in state.cards.items():
        if (
            oid not in seen
            and getattr(card, "zone", None) == "hand"
            and str(getattr(card, "owner", "")) == player_id
        ):
            seen.add(oid)
            result.append(card)
    return tuple(result)


def legal_creatures_and_planeswalkers(host_or_query: Any) -> tuple[Any, ...]:
    """Return all creatures and planeswalkers currently on the battlefield."""
    state = _resolve_state(host_or_query)
    return tuple(
        card
        for card in state.cards.values()
        if _on_battlefield(card) and _is_creature_or_planeswalker(host_or_query, card)
    )


def legal_other_permanents(host_or_query: Any, source_ref: str) -> tuple[Any, ...]:
    """Return all battlefield permanents other than the card identified by ``source_ref``."""
    state = _resolve_state(host_or_query)
    source_card = _card_by_object_id_or_ref(host_or_query, source_ref)
    source_oid = str(getattr(source_card, "object_id", "")) if source_card is not None else ""
    source_canonical_ref = (
        str(getattr(source_card, "ref", "")) if source_card is not None else str(source_ref)
    )
    out: list[Any] = []
    for card in state.cards.values():
        if not _on_battlefield(card):
            continue
        oid = str(getattr(card, "object_id", ""))
        cref = str(getattr(card, "ref", ""))
        if source_oid and oid == source_oid:
            continue
        if source_canonical_ref and cref == source_canonical_ref:
            continue
        out.append(card)
    return tuple(out)


def should_trigger_crystalline_resonance(
    host_or_query: Any,
    source_card: Any,
    *,
    cycling_player: str,
) -> bool:
    """CR 603.2 / CR 702.29: triggers when controller cycles a card while on battlefield."""
    if source_card is None or not _on_battlefield(source_card):
        return False
    controller = _card_controller(source_card)
    if not controller or not cycling_player:
        return False
    return str(cycling_player) == controller


def current_crystalline_resonance_copy_state(
    host_or_query: Any,
    source_ref: str,
) -> dict[str, Any] | None:
    """Return the latest active CR 400.7-aware copy rider for ``source_ref`` if any."""
    state = _resolve_state(host_or_query)
    source_card = _card_by_object_id_or_ref(host_or_query, source_ref)
    source_oid = str(getattr(source_card, "object_id", "")) if source_card is not None else ""
    canonical_ref = (
        str(getattr(source_card, "ref", "")) if source_card is not None else str(source_ref)
    )
    players = getattr(state, "players", None) or {}
    latest: dict[str, Any] | None = None
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(CRYSTALLINE_RESONANCE_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping) or not entry.get("active", False):
                continue
            if source_oid and entry.get("object_id") == source_oid:
                latest = dict(entry)
            elif canonical_ref and entry.get("source_ref") == canonical_ref:
                latest = dict(entry)
    return latest


def recorded_channeled_force_x(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
) -> int | None:
    """Look up the X value previously paid as additional cost for Channeled Force."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return None
    entries = stats.get(CHANNELED_FORCE_STATS_KEY)
    if not isinstance(entries, list):
        return None
    for entry in reversed(entries):
        if not isinstance(entry, Mapping):
            continue
        if source_ref and entry.get("source_ref") == source_ref:
            val = entry.get("x_value")
            if isinstance(val, int) and not isinstance(val, bool):
                return val
    return None


def expire_crystalline_resonance_copies_for_turn(
    host_or_sink: Any,
    active_player: str,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Expire active copy riders whose duration ends at ``active_player``'s next turn."""
    state = _resolve_state(host_or_sink)
    effective_turn = (
        turn_sequence if turn_sequence is not None else _current_turn_sequence(host_or_sink)
    )
    players = getattr(state, "players", None) or {}
    expired: list[dict[str, Any]] = []
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(CRYSTALLINE_RESONANCE_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or not entry.get("active", False):
                continue
            if str(entry.get("expires_on_turn_of", "")) != str(active_player):
                continue
            created_turn = entry.get("turn_sequence")
            if (
                turn_sequence is not None
                and isinstance(created_turn, int)
                and not isinstance(created_turn, bool)
                and effective_turn <= created_turn
            ):
                continue
            entry["active"] = False
            entry["expired_turn_sequence"] = effective_turn
            source_card = _card_by_object_id_or_ref(
                host_or_sink,
                str(entry.get("object_id") or entry.get("source_ref") or ""),
            )
            if source_card is not None:
                ann = getattr(source_card, "annotations", None)
                if isinstance(ann, dict):
                    ann.pop(CRYSTALLINE_RESONANCE_COPY_OVERLAY_KEY, None)
                    orig = ann.get(CRYSTALLINE_RESONANCE_ORIGINAL_SNAPSHOT_KEY)
                    if isinstance(orig, dict):
                        for k, v in orig.items():
                            if k in ("type_line", "mana_cost", "oracle_text"):
                                ann[k] = v
            _log_event(
                host_or_sink,
                str(entry.get("controller") or active_player),
                CRYSTALLINE_RESONANCE_EXPIRED_EVENT,
                f"{CRYSTALLINE_RESONANCE_NAME}: copy effect expired on {active_player}'s turn",
                {
                    "source_ref": entry.get("source_ref"),
                    "target_ref": entry.get("target_ref"),
                    "expired_on_turn_of": active_player,
                    "turn_sequence": effective_turn,
                },
            )
            expired.append(dict(entry))
    return expired


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChanneledForceAdditionalCostIntent:
    actor: str
    source_ref: str
    x_value: int
    discard_refs: tuple[str, ...]
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class ChanneledForceResolveIntent:
    actor: str
    source_ref: str
    x_value: int
    target_player: str
    damage_target_ref: str | None = None
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class CrystallineResonanceCycleCopyIntent:
    actor: str
    source_ref: str
    target_ref: str | None = None
    should_copy: bool = True
    turn_sequence: int = 0


P2_B4_26_INTENT_TYPES: tuple[type, ...] = (
    ChanneledForceAdditionalCostIntent,
    ChanneledForceResolveIntent,
    CrystallineResonanceCycleCopyIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_26_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_26_OPS:
        return None
    if raw_effect.get("p2_b4_26_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_26_version for {op}")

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
    if op == CHANNELED_FORCE_COST_OP:
        for key in ("x_value", "discard_refs", "card_refs"):
            if key not in bound and key in ctx:
                bound[key] = ctx[key]
    elif op == CHANNELED_FORCE_RESOLVE_OP:
        for key in ("x_value", "target_player", "damage_target_ref", "skip_damage_target"):
            if key not in bound and key in ctx:
                bound[key] = ctx[key]
    elif op == CRYSTALLINE_RESONANCE_OP:
        for key in ("target_ref", "copy_target_ref", "should_copy", "decline", "cycling_player"):
            if key not in bound and key in ctx:
                bound[key] = ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_channeled_force_additional_cost(
    sink: Any,
    intent: ChanneledForceAdditionalCostIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.actor)

    discarded_refs: list[str] = []
    discarded_object_ids: list[str] = []
    for ref in intent.discard_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if card is None:
            continue
        if getattr(card, "zone", None) != "hand":
            continue
        if str(getattr(card, "owner", "")) != intent.actor:
            continue
        _move_card_zone(
            sink,
            card,
            "graveyard",
            owner_seat=intent.actor,
            controller_seat=intent.actor,
        )
        discarded_refs.append(str(card.ref))
        discarded_object_ids.append(str(getattr(card, "object_id", "")))

    actual_x = len(discarded_refs)
    record = {
        "source_ref": intent.source_ref,
        "actor": intent.actor,
        "requested_x": int(intent.x_value),
        "x_value": actual_x,
        "discarded_refs": list(discarded_refs),
        "discarded_object_ids": list(discarded_object_ids),
        "turn_sequence": intent.turn_sequence,
    }
    if pstate is not None:
        entries = _ensure_stats_list(pstate, CHANNELED_FORCE_STATS_KEY)
        entries.append(record)

    annotations = _ensure_annotations_list(state)
    annotations.append(
        {
            "kind": f"{CHANNELED_FORCE_ANNOTATION}_cost",
            **record,
        }
    )

    _log_event(
        sink,
        intent.actor,
        CHANNELED_FORCE_COST_EVENT,
        f"{CHANNELED_FORCE_NAME}: discarded {actual_x} card(s) as additional cost (X={actual_x})",
        record,
    )
    return intent.actor, record


def _draw_one_card(sink: Any, player_id: str) -> str | None:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_id)
    if pstate is None:
        return None
    library = pstate.zones.get("library")
    if not isinstance(library, list) or not library:
        return None
    top_oid = library[-1]
    card = state.cards.get(top_oid)
    if card is None:
        return None
    _move_card_zone(
        sink,
        card,
        "hand",
        owner_seat=player_id,
        controller_seat=player_id,
    )
    return str(card.ref)


def _execute_channeled_force_resolve(
    sink: Any,
    intent: ChanneledForceResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    target_pstate = players.get(intent.target_player)
    target_in_game = bool(target_pstate is not None and getattr(target_pstate, "in_game", True))

    x_value = max(0, int(intent.x_value))
    drawn_refs: list[str] = []
    if target_in_game:
        for _ in range(x_value):
            ref = _draw_one_card(sink, intent.target_player)
            if ref is None:
                break
            drawn_refs.append(ref)

    damage_dealt = 0
    damage_target_ref: str | None = intent.damage_target_ref
    target_is_planeswalker = False
    target_was_legal = False

    if damage_target_ref:
        target_card = _card_by_object_id_or_ref(sink, damage_target_ref)
        if (
            target_card is not None
            and _on_battlefield(target_card)
            and _is_creature_or_planeswalker(sink, target_card)
        ):
            target_was_legal = True
            damage_target_ref = str(target_card.ref)
            if _is_planeswalker(sink, target_card):
                target_is_planeswalker = True
                counters = getattr(target_card, "counters", None)
                if not isinstance(counters, dict):
                    counters = {}
                    setattr(target_card, "counters", counters)
                current_loyalty = int(counters.get("loyalty", 0) or 0)
                if x_value > 0:
                    removed = min(current_loyalty, x_value)
                    counters["loyalty"] = current_loyalty - removed
                    damage_dealt = x_value
            elif _is_creature(sink, target_card):
                if x_value > 0:
                    current_dmg = int(getattr(target_card, "marked_damage", 0) or 0)
                    target_card.marked_damage = current_dmg + x_value
                    damage_dealt = x_value

    details = {
        "source_ref": intent.source_ref,
        "actor": intent.actor,
        "x_value": x_value,
        "target_player": intent.target_player,
        "target_in_game": target_in_game,
        "drawn_count": len(drawn_refs),
        "drawn_refs": drawn_refs,
        "damage_target_ref": damage_target_ref,
        "target_was_legal": target_was_legal,
        "target_is_planeswalker": target_is_planeswalker,
        "damage_dealt": damage_dealt,
        "turn_sequence": intent.turn_sequence,
    }
    annotations = _ensure_annotations_list(state)
    annotations.append(
        {
            "kind": f"{CHANNELED_FORCE_ANNOTATION}_resolve",
            **details,
        }
    )
    _log_event(
        sink,
        intent.actor,
        CHANNELED_FORCE_RESOLVE_EVENT,
        (
            f"{CHANNELED_FORCE_NAME}: {intent.target_player} drew {len(drawn_refs)} card(s); "
            f"dealt {damage_dealt} damage"
        ),
        details,
    )
    return intent.actor, details


def _execute_crystalline_resonance_copy(
    sink: Any,
    intent: CrystallineResonanceCycleCopyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)

    if source_card is None or not _on_battlefield(source_card):
        details = {
            "source_ref": intent.source_ref,
            "actor": intent.actor,
            "target_ref": intent.target_ref,
            "copied": False,
            "reason": "source_left_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            intent.actor,
            CRYSTALLINE_RESONANCE_DECLINED_EVENT,
            f"{CRYSTALLINE_RESONANCE_NAME}: left battlefield before copy resolution",
            details,
        )
        return intent.actor, details

    if not intent.should_copy or not intent.target_ref:
        details = {
            "source_ref": str(source_card.ref),
            "actor": intent.actor,
            "target_ref": intent.target_ref,
            "copied": False,
            "reason": "declined",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            intent.actor,
            CRYSTALLINE_RESONANCE_DECLINED_EVENT,
            f"{CRYSTALLINE_RESONANCE_NAME}: controller declined copy",
            details,
        )
        return intent.actor, details

    target_card = _card_by_object_id_or_ref(sink, intent.target_ref)
    if (
        target_card is None
        or not _on_battlefield(target_card)
        or str(getattr(target_card, "object_id", "")) == str(getattr(source_card, "object_id", ""))
    ):
        details = {
            "source_ref": str(source_card.ref),
            "actor": intent.actor,
            "target_ref": intent.target_ref,
            "copied": False,
            "reason": "invalid_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            intent.actor,
            CRYSTALLINE_RESONANCE_DECLINED_EVENT,
            f"{CRYSTALLINE_RESONANCE_NAME}: target permanent no longer legal",
            details,
        )
        return intent.actor, details

    copied_snapshot = _card_data_snapshot(sink, target_card)
    oracle_text = copied_snapshot["oracle_text"]
    if CRYSTALLINE_RESONANCE_RETAINED_ABILITY not in oracle_text:
        oracle_text = (
            f"{oracle_text}\n{CRYSTALLINE_RESONANCE_RETAINED_ABILITY}".strip()
            if oracle_text
            else CRYSTALLINE_RESONANCE_RETAINED_ABILITY
        )
    copied_snapshot["oracle_text"] = oracle_text
    copied_snapshot["retained_ability"] = CRYSTALLINE_RESONANCE_RETAINED_ABILITY

    ann = getattr(source_card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(source_card, "annotations", ann)
    if CRYSTALLINE_RESONANCE_ORIGINAL_SNAPSHOT_KEY not in ann:
        ann[CRYSTALLINE_RESONANCE_ORIGINAL_SNAPSHOT_KEY] = _card_data_snapshot(
            sink,
            source_card,
        )
    ann[CRYSTALLINE_RESONANCE_COPY_OVERLAY_KEY] = dict(copied_snapshot)
    ann["type_line"] = copied_snapshot["type_line"]
    ann["mana_cost"] = copied_snapshot["mana_cost"]
    ann["oracle_text"] = copied_snapshot["oracle_text"]

    # Best-effort Layer 1 continuous effect registration for full-engine hosts.
    if hasattr(state, "continuous_effects"):
        try:
            from ..continuous_effect_creation import create_resolution_continuous_effect

            duration = getattr(
                ContinuousEffectDuration,
                "UNTIL_YOUR_NEXT_TURN",
                ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
            create_resolution_continuous_effect(
                sink,
                source=source_card,
                targets=(source_card,),
                layer=Layer.COPY,
                sublayer="1a",
                operations=(
                    ContinuousOperation(
                        op="copy_values",
                        value={
                            "source_ref": str(target_card.ref),
                            "name": copied_snapshot["name"],
                            "type_line": copied_snapshot["type_line"],
                            "mana_cost": copied_snapshot["mana_cost"],
                            "oracle_text": copied_snapshot["oracle_text"],
                            "power": copied_snapshot["power"],
                            "toughness": copied_snapshot["toughness"],
                            "loyalty": copied_snapshot["loyalty"],
                            "retained_ability": CRYSTALLINE_RESONANCE_RETAINED_ABILITY,
                        },
                    ),
                ),
                duration=duration,
            )
        except Exception:
            pass

    controller = _card_controller(source_card) or intent.actor
    rider = {
        "source_ref": str(source_card.ref),
        "object_id": str(getattr(source_card, "object_id", "")),
        "controller": controller,
        "target_ref": str(target_card.ref),
        "target_object_id": str(getattr(target_card, "object_id", "")),
        "target_name": copied_snapshot["name"],
        "copied_name": copied_snapshot["name"],
        "copied_type_line": copied_snapshot["type_line"],
        "copied_mana_cost": copied_snapshot["mana_cost"],
        "copied_power": copied_snapshot["power"],
        "copied_toughness": copied_snapshot["toughness"],
        "copied_loyalty": copied_snapshot["loyalty"],
        "copied_oracle_text": copied_snapshot["oracle_text"],
        "retained_ability": CRYSTALLINE_RESONANCE_RETAINED_ABILITY,
        "active": True,
        "copied": True,
        "turn_sequence": intent.turn_sequence,
        "expires_on_turn_of": controller,
    }
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller) or players.get(intent.actor)
    if pstate is not None:
        entries = _ensure_stats_list(pstate, CRYSTALLINE_RESONANCE_STATS_KEY)
        entries.append(rider)

    annotations = _ensure_annotations_list(state)
    annotations.append(
        {
            "kind": CRYSTALLINE_RESONANCE_ANNOTATION,
            **rider,
        }
    )

    _log_event(
        sink,
        intent.actor,
        CRYSTALLINE_RESONANCE_EVENT,
        (
            f"{CRYSTALLINE_RESONANCE_NAME}: became a copy of {copied_snapshot['name']} "
            f"until {controller}'s next turn"
        ),
        rider,
    )
    return intent.actor, rider


def execute_p2_b4_26_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ChanneledForceAdditionalCostIntent):
        return _execute_channeled_force_additional_cost(sink, intent)
    if isinstance(intent, ChanneledForceResolveIntent):
        return _execute_channeled_force_resolve(sink, intent)
    if isinstance(intent, CrystallineResonanceCycleCopyIntent):
        return _execute_crystalline_resonance_copy(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_26 intent: {type(intent).__name__}")
