"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-227`` (``p2-b5-47``).

Cards covered:
1. Turtle-Duck (``e93782e3-1b93-459a-a7de-06c3b6591e6f``)
   - ``{3}: Until end of turn, this creature has base power 4 and gains
     trample.``

2. Desperate Plea (``bc1ea0ba-46bf-49b6-af95-51eaf1ab915e``)
   - ``As an additional cost to cast this spell, sacrifice a creature.``
   - ``Choose one or both —
     • Return target creature card from your graveyard to the battlefield if
       its power is less than or equal to the sacrificed creature's power.
     • Destroy target creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TURTLE_DUCK_ORACLE_ID = "e93782e3-1b93-459a-a7de-06c3b6591e6f"
TURTLE_DUCK_NAME = "Turtle-Duck"
TURTLE_DUCK_TEMPLATE_ID = "p2-b5-47-turtle-duck-v1"
TURTLE_DUCK_OP = "p2_b5_47_turtle_duck"
TURTLE_DUCK_HANDLER_ID = "choice.p2_b5_47.turtle_duck.v1"
TURTLE_DUCK_CAPABILITY = "activated.turtle_duck.set_base_power_4_gain_trample_eot"
TURTLE_DUCK_EVENT = "p2.b5_47.turtle_duck.resolved"
TURTLE_DUCK_EFFECTS_KEY = "p2_b5_47_turtle_duck_eot_effects"
TURTLE_DUCK_BASE_POWER = 4
TURTLE_DUCK_KEYWORD = "Trample"

DESPERATE_PLEA_ORACLE_ID = "bc1ea0ba-46bf-49b6-af95-51eaf1ab915e"
DESPERATE_PLEA_NAME = "Desperate Plea"
DESPERATE_PLEA_ADDITIONAL_COST_TEMPLATE_ID = "p2-b5-47-desperate-plea-additional-cost-v1"
DESPERATE_PLEA_TEMPLATE_ID = "p2-b5-47-desperate-plea-v1"
DESPERATE_PLEA_ADDITIONAL_COST_OP = "p2_b5_47_desperate_plea_additional_cost"
DESPERATE_PLEA_OP = "p2_b5_47_desperate_plea"
DESPERATE_PLEA_ADDITIONAL_COST_HANDLER_ID = "choice.p2_b5_47.desperate_plea_additional_cost.v1"
DESPERATE_PLEA_HANDLER_ID = "choice.p2_b5_47.desperate_plea.v1"
DESPERATE_PLEA_ADDITIONAL_COST_CAPABILITY = "casting.additional_cost.sacrifice_creature"
DESPERATE_PLEA_CAPABILITY = "spell.desperate_plea.modal_reanimate_by_sac_power_or_destroy"
DESPERATE_PLEA_ADDITIONAL_COST_EVENT = "p2.b5_47.desperate_plea_additional_cost.resolved"
DESPERATE_PLEA_EVENT = "p2.b5_47.desperate_plea.resolved"
DESPERATE_PLEA_SACRIFICE_KEY = "p2_b5_47_desperate_plea_sacrifices"

DP_MODE_REANIMATE = "reanimate"
DP_MODE_DESTROY = "destroy"
DP_MODE_BOTH = "both"
DESPERATE_PLEA_MODES: tuple[str, ...] = (
    DP_MODE_REANIMATE,
    DP_MODE_DESTROY,
    DP_MODE_BOTH,
)

P2_B5_47_ORACLE_IDS: dict[str, str] = {
    TURTLE_DUCK_NAME: TURTLE_DUCK_ORACLE_ID,
    DESPERATE_PLEA_NAME: DESPERATE_PLEA_ORACLE_ID,
}

P2_B5_47_OPS: frozenset[str] = frozenset(
    {
        TURTLE_DUCK_OP,
        DESPERATE_PLEA_ADDITIONAL_COST_OP,
        DESPERATE_PLEA_OP,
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


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", None) or "")


def _effective_card_data(host_or_query: Any, card: Any) -> dict[str, Any]:
    getter = getattr(host_or_query, "_effective_card_data", None)
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            return dict(data)
    card_db = getattr(host_or_query, "card_db", None)
    name = str(getattr(card, "printed_name", "") or "")
    if card_db is not None and name:
        try:
            rec = card_db.lookup(name)
        except Exception:
            rec = None
        if rec is not None:
            return {
                "name": rec.name,
                "type_line": rec.type_line or "",
                "power": rec.power,
                "toughness": rec.toughness,
                "mana_cost": rec.mana_cost or "",
                "mana_value": rec.mana_value,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    annotations = getattr(card, "annotations", None) or {}
    return {
        "name": name,
        "type_line": str(annotations.get("type_line") or getattr(card, "type_line", "") or ""),
        "power": annotations.get("power", getattr(card, "printed_power", None)),
        "toughness": annotations.get("toughness", getattr(card, "printed_toughness", None)),
        "mana_cost": str(annotations.get("mana_cost") or getattr(card, "mana_cost", "") or ""),
        "mana_value": annotations.get("mana_value", getattr(card, "mana_value", None)),
        "keywords": list(annotations.get("keywords") or getattr(card, "keywords", ()) or ()),
        "colors": list(annotations.get("colors") or getattr(card, "colors", ()) or ()),
    }


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return "creature" in types


def _parse_optional_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return int(raw)
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            return int(stripped)
    return None


def _numeric_power(host_or_query: Any, card: Any) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        try:
            return int(stat_fn(card.object_id, "power"))
        except Exception:
            pass
    data = _effective_card_data(host_or_query, card)
    annotations = getattr(card, "annotations", None) or {}
    base_override = _parse_optional_int(annotations.get("base_power_override"))
    base = base_override if base_override is not None else (_parse_optional_int(data.get("power")) or 0)
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _card_has_indestructible(host_or_query: Any, card: Any) -> bool:
    data = _effective_card_data(host_or_query, card)
    kws = [str(k).strip().lower() for k in (data.get("keywords") or ())]
    if "indestructible" in kws:
        return True
    annotations = getattr(card, "annotations", None) or {}
    ann_kws = [str(k).strip().lower() for k in (annotations.get("keywords") or ())]
    return "indestructible" in ann_kws


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        player_state.stats = stats
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _move_card(sink: Any, card: Any, zone: str, *, controller: str | None = None) -> bool:
    """Move ``card`` to ``zone`` (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    dest_seat = controller or _card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        if zone == "battlefield":
            owner.move_card(object_id, zone, controller=dest_seat)
        else:
            owner.move_card(object_id, zone)
        return True
    except Exception:
        pass
    mover = getattr(sink, "move_card", None)
    if callable(mover):
        try:
            if zone == "battlefield":
                mover(object_id, zone, controller=dest_seat)
            else:
                mover(object_id, zone)
            return True
        except Exception:
            pass
    for player in getattr(state, "players", {}).values():
        for zone_cards in player.zones.values():
            if object_id in zone_cards:
                zone_cards.remove(object_id)
    dest_player = getattr(state, "players", {}).get(dest_seat)
    if dest_player is not None:
        dest_player.zones.setdefault(zone, []).append(object_id)
    card.zone = zone
    if zone == "battlefield":
        card.controller = dest_seat
    return True


# ---------------------------------------------------------------------------
# Turtle-Duck helpers
# ---------------------------------------------------------------------------

def turtle_duck_active_effect(
    host_or_query: Any,
    source_ref: str,
    turn_sequence: int,
) -> dict[str, Any] | None:
    """Return the active EOT Turtle-Duck effect dict for ``source_ref`` on ``turn_sequence``."""
    state = _resolve_state(host_or_query)
    for player in getattr(state, "players", {}).values():
        stats = getattr(player, "stats", None) or {}
        entries = stats.get(TURTLE_DUCK_EFFECTS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in reversed(entries):
            if (
                isinstance(entry, Mapping)
                and entry.get("source_ref") == source_ref
                and entry.get("turn_sequence") == turn_sequence
                and entry.get("duration") == "until_end_of_turn"
            ):
                return dict(entry)
    return None


def clear_turtle_duck_eot_effects(state: Any, turn_sequence: int) -> int:
    """Clear until-end-of-turn Turtle-Duck effects from ``turn_sequence``."""
    removed = 0
    cards = getattr(state, "cards", None) or {}
    for player in getattr(state, "players", {}).values():
        stats = getattr(player, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(TURTLE_DUCK_EFFECTS_KEY)
        if not isinstance(entries, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in entries:
            if isinstance(entry, Mapping) and entry.get("turn_sequence") == turn_sequence:
                removed += 1
                source_ref = str(entry.get("source_ref") or "")
                card = next((c for c in cards.values() if getattr(c, "ref", None) == source_ref), None)
                if card is not None and isinstance(getattr(card, "annotations", None), dict):
                    card.annotations.pop("base_power_override", None)
                    eot_kws = card.annotations.get("eot_granted_keywords")
                    if isinstance(eot_kws, list) and TURTLE_DUCK_KEYWORD in eot_kws:
                        eot_kws.remove(TURTLE_DUCK_KEYWORD)
                        if not eot_kws:
                            card.annotations.pop("eot_granted_keywords", None)
            else:
                kept.append(entry)
        stats[TURTLE_DUCK_EFFECTS_KEY] = kept
    return removed


# ---------------------------------------------------------------------------
# Desperate Plea helpers
# ---------------------------------------------------------------------------

def legal_controlled_creatures(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of creatures controlled by ``seat`` on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if (
                card is not None
                and getattr(card, "controller", None) == seat
                and _card_is_creature(host_or_query, card)
            ):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _card_is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_graveyard_creature_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of creature cards in ``seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("graveyard", ()):
        card = cards.get(oid)
        if card is not None and _card_is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_desperate_plea_modes(
    host_or_query: Any,
    seat: str,
    *,
    graveyard_refs: tuple[str, ...] | None = None,
    battlefield_refs: tuple[str, ...] | None = None,
) -> tuple[str, ...]:
    gy = graveyard_refs if graveyard_refs is not None else legal_graveyard_creature_refs(host_or_query, seat)
    bf = battlefield_refs if battlefield_refs is not None else legal_battlefield_creatures(host_or_query)
    modes: list[str] = []
    if gy:
        modes.append(DP_MODE_REANIMATE)
    if bf:
        modes.append(DP_MODE_DESTROY)
    if gy and bf:
        modes.append(DP_MODE_BOTH)
    return tuple(modes)


def desperate_plea_sacrifice_record(
    host_or_query: Any,
    seat: str,
    source_ref: str,
) -> dict[str, Any] | None:
    """Return the CR 400.7 sacrifice rider stored on ``seat``'s stats for ``source_ref``."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return None
    stats = getattr(player, "stats", None) or {}
    entries = stats.get(DESPERATE_PLEA_SACRIFICE_KEY)
    if not isinstance(entries, list):
        return None
    for entry in reversed(entries):
        if isinstance(entry, Mapping) and (
            not source_ref or entry.get("source_ref") == source_ref
        ):
            return dict(entry)
    return None


def record_desperate_plea_sacrifice(
    state: Any,
    seat: str,
    source_ref: str,
    sacrificed_ref: str,
    sacrificed_power: int,
    turn_sequence: int,
) -> None:
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return
    entries = _ensure_stats_list(player, DESPERATE_PLEA_SACRIFICE_KEY)
    entries.append(
        {
            "source_ref": source_ref,
            "sacrificed_ref": sacrificed_ref,
            "sacrificed_power": int(sacrificed_power),
            "paid": True,
            "turn_sequence": int(turn_sequence),
        }
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TurtleDuckIntent:
    source_ref: str
    controller: str
    base_power: int = TURTLE_DUCK_BASE_POWER
    keyword: str = TURTLE_DUCK_KEYWORD
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class DesperatePleaAdditionalCostIntent:
    source_ref: str
    controller: str
    sacrificed_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class DesperatePleaIntent:
    source_ref: str
    controller: str
    mode: str
    reanimate_target_ref: str = ""
    destroy_target_ref: str = ""
    sacrifice_paid: bool = False
    sacrificed_power: int = 0
    turn_sequence: int = 0


P2_B5_47_INTENT_TYPES = (
    TurtleDuckIntent,
    DesperatePleaAdditionalCostIntent,
    DesperatePleaIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_47_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_47_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == TURTLE_DUCK_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "base_power": int(raw_effect.get("base_power", TURTLE_DUCK_BASE_POWER)),
            "keyword": str(raw_effect.get("keyword") or TURTLE_DUCK_KEYWORD),
            "turn_sequence": turn_seq,
        }

    if op == DESPERATE_PLEA_ADDITIONAL_COST_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_sacrifice_refs": list(legal_controlled_creatures(host, controller)),
            "turn_sequence": turn_seq,
        }

    if op == DESPERATE_PLEA_OP:
        gy_refs = legal_graveyard_creature_refs(host, controller)
        bf_refs = legal_battlefield_creatures(host)
        rider = desperate_plea_sacrifice_record(host, controller, source_ref)
        sacrifice_paid = bool(raw_effect.get("sacrifice_paid", rider.get("paid", False) if rider else False))
        sacrificed_power = int(
            raw_effect.get("sacrificed_power", rider.get("sacrificed_power", 0) if rider else 0)
        )
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "sacrifice_paid": sacrifice_paid,
            "sacrificed_power": sacrificed_power,
            "legal_modes": list(
                legal_desperate_plea_modes(
                    host,
                    controller,
                    graveyard_refs=gy_refs,
                    battlefield_refs=bf_refs,
                )
            ),
            "legal_graveyard_refs": list(gy_refs),
            "legal_battlefield_refs": list(bf_refs),
            "turn_sequence": turn_seq,
        }

    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_turtle_duck(
    sink: Any,
    intent: TurtleDuckIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "resolved": False,
            "reason": "source_left_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            TURTLE_DUCK_EVENT,
            f"{TURTLE_DUCK_NAME}: source left battlefield before resolution",
            details,
        )
        return actor, details

    player = getattr(state, "players", {}).get(actor)
    if player is not None:
        entries = _ensure_stats_list(player, TURTLE_DUCK_EFFECTS_KEY)
        entries.append(
            {
                "source_ref": str(source_card.ref),
                "controller": actor,
                "base_power": int(intent.base_power),
                "keyword": intent.keyword,
                "duration": "until_end_of_turn",
                "turn_sequence": int(intent.turn_sequence),
            }
        )

    annotations = getattr(source_card, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = {}
        source_card.annotations = annotations
    annotations["base_power_override"] = int(intent.base_power)
    eot_kws = annotations.get("eot_granted_keywords")
    if not isinstance(eot_kws, list):
        eot_kws = []
        annotations["eot_granted_keywords"] = eot_kws
    if intent.keyword not in eot_kws:
        eot_kws.append(intent.keyword)

    details = {
        "source_ref": str(source_card.ref),
        "controller": actor,
        "resolved": True,
        "base_power": int(intent.base_power),
        "keyword": intent.keyword,
        "duration": "until_end_of_turn",
        "turn_sequence": int(intent.turn_sequence),
    }
    _log_event(
        sink,
        actor,
        TURTLE_DUCK_EVENT,
        f"{TURTLE_DUCK_NAME}: base power {intent.base_power} and gains {intent.keyword} until end of turn",
        details,
    )
    return actor, details


def _execute_desperate_plea_additional_cost(
    sink: Any,
    intent: DesperatePleaAdditionalCostIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    if not intent.sacrificed_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "paid": False,
            "reason": "no_creature_to_sacrifice",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            DESPERATE_PLEA_ADDITIONAL_COST_EVENT,
            f"{DESPERATE_PLEA_NAME}: no creature sacrificed for additional cost",
            details,
        )
        return actor, details

    card = _card_by_object_id_or_ref(sink, intent.sacrificed_ref)
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or getattr(card, "controller", None) != actor
        or not _card_is_creature(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "sacrificed_ref": intent.sacrificed_ref,
            "paid": False,
            "reason": "illegal_sacrifice_creature",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            DESPERATE_PLEA_ADDITIONAL_COST_EVENT,
            f"{DESPERATE_PLEA_NAME}: illegal sacrifice creature {intent.sacrificed_ref}",
            details,
        )
        return actor, details

    sac_power = _numeric_power(sink, card)
    sac_ref = str(card.ref)
    _move_card(sink, card, "graveyard")
    record_desperate_plea_sacrifice(
        state,
        actor,
        intent.source_ref,
        sac_ref,
        sac_power,
        intent.turn_sequence,
    )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "sacrificed_ref": sac_ref,
        "sacrificed_power": sac_power,
        "paid": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        DESPERATE_PLEA_ADDITIONAL_COST_EVENT,
        f"{DESPERATE_PLEA_NAME}: sacrificed {sac_ref} (power {sac_power})",
        details,
    )
    return actor, details


def _execute_desperate_plea(
    sink: Any,
    intent: DesperatePleaIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    if intent.mode not in DESPERATE_PLEA_MODES:
        raise SemanticNodeError(f"{DESPERATE_PLEA_NAME}: invalid mode {intent.mode!r}")

    rider = desperate_plea_sacrifice_record(sink, actor, intent.source_ref)
    sacrifice_paid = bool(intent.sacrifice_paid or (rider is not None and rider.get("paid")))
    if intent.sacrifice_paid:
        sac_power = int(intent.sacrificed_power)
    elif rider is not None and rider.get("paid"):
        sac_power = int(rider.get("sacrificed_power", 0))
    else:
        sac_power = 0

    reanimated = False
    reanimate_reason = ""
    if intent.mode in (DP_MODE_REANIMATE, DP_MODE_BOTH):
        if not intent.reanimate_target_ref:
            reanimate_reason = "no_reanimate_target"
        elif not sacrifice_paid:
            reanimate_reason = "additional_cost_not_paid"
        else:
            gy_card = _card_by_object_id_or_ref(sink, intent.reanimate_target_ref)
            if (
                gy_card is None
                or getattr(gy_card, "zone", None) != "graveyard"
                or _card_owner(gy_card) != actor
                or not _card_is_creature(sink, gy_card)
            ):
                reanimate_reason = "illegal_reanimate_target"
            else:
                target_power = _numeric_power(sink, gy_card)
                if target_power <= sac_power:
                    reanimated = _move_card(sink, gy_card, "battlefield", controller=actor)
                    reanimate_reason = "reanimated" if reanimated else "move_failed"
                else:
                    reanimate_reason = "power_exceeds_sacrificed_power"

    destroyed = False
    destroy_reason = ""
    if intent.mode in (DP_MODE_DESTROY, DP_MODE_BOTH):
        if not intent.destroy_target_ref:
            destroy_reason = "no_destroy_target"
        else:
            bf_card = _card_by_object_id_or_ref(sink, intent.destroy_target_ref)
            if (
                bf_card is None
                or getattr(bf_card, "zone", None) != "battlefield"
                or not _card_is_creature(sink, bf_card)
            ):
                destroy_reason = "illegal_destroy_target"
            elif _card_has_indestructible(sink, bf_card):
                destroy_reason = "indestructible"
            else:
                destroyed = _move_card(sink, bf_card, "graveyard")
                destroy_reason = "destroyed" if destroyed else "move_failed"

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": intent.mode,
        "sacrifice_paid": sacrifice_paid,
        "sacrificed_power": sac_power,
        "reanimate_target_ref": intent.reanimate_target_ref,
        "reanimated": reanimated,
        "reanimate_reason": reanimate_reason,
        "destroy_target_ref": intent.destroy_target_ref,
        "destroyed": destroyed,
        "destroy_reason": destroy_reason,
        "turn_sequence": int(intent.turn_sequence),
    }
    _log_event(
        sink,
        actor,
        DESPERATE_PLEA_EVENT,
        f"{DESPERATE_PLEA_NAME}: resolved mode={intent.mode} reanimated={reanimated} destroyed={destroyed}",
        details,
    )
    return actor, details


def execute_p2_b5_47_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TurtleDuckIntent):
        return _execute_turtle_duck(sink, intent)
    if isinstance(intent, DesperatePleaAdditionalCostIntent):
        return _execute_desperate_plea_additional_cost(sink, intent)
    if isinstance(intent, DesperatePleaIntent):
        return _execute_desperate_plea(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_47 intent: {type(intent).__name__}")
