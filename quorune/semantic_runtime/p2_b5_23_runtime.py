"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-203`` (``p2-b5-23``).

Cards covered:
1. Restorative Technique (``f7b2606c-42b8-46d6-bcaa-8d4506b348eb``)
   - ``Target player gains 2 life, then searches their library for a basic land
     card, puts it onto the battlefield tapped, then shuffles. Put a +1/+1
     counter on up to one target creature.``

2. Terrific Team-Up (``431c5b04-7387-4724-adfa-d1eb7874e79e``)
   - ``This spell costs {2} less to cast if you control a permanent with mana
     value 4 or greater.``
   - ``One or two target creatures you control each get +1/+0 until end of turn.
     They each deal damage equal to their power to target creature an opponent
     controls.``
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RESTORATIVE_ORACLE_ID = "f7b2606c-42b8-46d6-bcaa-8d4506b348eb"
RESTORATIVE_NAME = "Restorative Technique"
RESTORATIVE_CAPABILITY = (
    "spell.restorative_technique.gain_life_ramp_basic_tapped_counter"
)
RESTORATIVE_TEMPLATE_ID = "p2-b5-23-restorative-technique-v1"
RESTORATIVE_OP = "p2_b5_23_restorative_technique"
RESTORATIVE_HANDLER_ID = "choice.p2_b5_23.restorative_technique.v1"
RESTORATIVE_EVENT = "p2.b5_23.restorative_technique.resolved"

TEAM_UP_ORACLE_ID = "431c5b04-7387-4724-adfa-d1eb7874e79e"
TEAM_UP_NAME = "Terrific Team-Up"
TEAM_UP_CAPABILITY = "spell.terrific_team_up.pump_one_or_two_bite_target"
TEAM_UP_COST_CAPABILITY = "casting.cost.terrific_team_up_mv4_reduction"
TEAM_UP_TEMPLATE_ID = "p2-b5-23-terrific-team-up-v1"
TEAM_UP_COST_TEMPLATE_ID = "p2-b5-23-terrific-team-up-cost-reduction-v1"
TEAM_UP_OP = "p2_b5_23_terrific_team_up"
TEAM_UP_COST_OP = "p2_b5_23_terrific_team_up_cost_reduction"
TEAM_UP_HANDLER_ID = "choice.p2_b5_23.terrific_team_up.v1"
TEAM_UP_EVENT = "p2.b5_23.terrific_team_up.resolved"
TEAM_UP_EOT_STATS_KEY = "p2_b5_23_terrific_team_up_pt_modifiers"
TEAM_UP_SOURCE_TAG = "p2_b5_23_terrific_team_up"

PERMANENT_TYPES: frozenset[str] = frozenset(
    {"creature", "artifact", "enchantment", "planeswalker", "battle", "land"}
)

P2_B5_23_ORACLE_IDS: dict[str, str] = {
    RESTORATIVE_NAME: RESTORATIVE_ORACLE_ID,
    TEAM_UP_NAME: TEAM_UP_ORACLE_ID,
}

P2_B5_23_OPS: frozenset[str] = frozenset(
    {
        RESTORATIVE_OP,
        TEAM_UP_OP,
        TEAM_UP_COST_OP,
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


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _in_library(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "library"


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
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_creature") is True:
            return True
        if ann.get("token_types") and "creature" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def _is_permanent(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if types & PERMANENT_TYPES:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("is_permanent") is True:
        return True
    return False


def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, supertypes = type_parts(tl)
        if "basic" in supertypes and "land" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_basic_land") is True:
            return True
    return False


def _card_mana_value(host_or_query: Any, card: Any) -> float:
    mv = getattr(card, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return float(mv)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_mv = ann.get("mana_value")
        if isinstance(ann_mv, (int, float)) and not isinstance(ann_mv, bool):
            return float(ann_mv)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return float(rec_mv)
    return 0.0


def _card_keywords(host_or_query: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    raw_kws = getattr(card, "keywords", None)
    if raw_kws:
        for k in raw_kws:
            kws.add(str(k).strip().lower())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for field in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(field)
            if isinstance(vals, (list, tuple, set, frozenset)):
                for k in vals:
                    kws.add(str(k).strip().lower())
            elif isinstance(vals, Mapping):
                for k in vals.keys():
                    kws.add(str(k).strip().lower())
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return kws


def _is_targetable_by_green_spell(
    host_or_query: Any,
    card: Any,
    actor: str,
    *,
    spell_type: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = _card_controller(card)
    if controller != actor and "hexproof" in kws:
        return False
    type_plural = "sorceries" if spell_type == "sorcery" else "instants"
    if (
        "protection from green" in kws
        or f"protection from {type_plural}" in kws
        or "protection from everything" in kws
    ):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"green", "g", spell_type, type_plural, "everything"}:
                return False
    return True


def _is_player_targetable_by_green_spell(
    host_or_query: Any,
    seat: str,
    actor: str,
    *,
    spell_type: str,
) -> bool:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return False
    stats = getattr(pstate, "stats", None) or {}
    type_plural = "sorceries" if spell_type == "sorcery" else "instants"
    if isinstance(stats, Mapping):
        if stats.get("shroud") is True:
            return False
        if seat != actor and stats.get("hexproof") is True:
            return False
        prot = stats.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"green", "g", spell_type, type_plural, "everything"}:
                return False
    return True


def _active_players(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    ordered = apnap_order(
        turn_order, actor if actor in turn_order else turn_order[0]
    )
    result: list[str] = []
    for seat in ordered:
        pstate = players.get(seat)
        if pstate is None or not bool(getattr(pstate, "in_game", True)):
            continue
        result.append(seat)
    return tuple(result)


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    return anns


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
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
                event_id=len(events) + 1,
                revision=int(
                    getattr(state, "revision", len(events) + 1)
                    or (len(events) + 1)
                ),
                turn_sequence=_current_turn_sequence(sink),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card_safely(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    tapped: bool | None = None,
) -> bool:
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            kwargs: dict[str, Any] = {}
            if controller is not None:
                kwargs["controller"] = controller
            if tapped is not None:
                kwargs["tapped"] = tapped
            move_fn(object_id, dest, **kwargs)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except Exception:
            pass
    engine = getattr(sink, "engine", None)
    if engine is not None and callable(getattr(engine, "move_card", None)):
        try:
            kwargs = {}
            if controller is not None:
                kwargs["controller"] = controller
            if tapped is not None:
                kwargs["tapped"] = tapped
            engine.move_card(object_id, dest, **kwargs)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except Exception:
            pass
    # Fallback zone list manipulation for lightweight state tests
    players = getattr(state, "players", None) or {}
    card_owner = _card_owner(card)
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            old_list = zones.get(prev_zone)
            if isinstance(old_list, list) and object_id in old_list:
                old_list.remove(object_id)
            dest_list = zones.get(dest.lower())
            if isinstance(dest_list, list) and object_id not in dest_list:
                dest_list.append(object_id)
    card.zone = dest.lower()
    if controller is not None:
        card.controller = controller
    if tapped is not None:
        card.tapped = bool(tapped)
    return True


def _shuffle_library(sink: Any, seat: str) -> bool:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, Mapping):
        return False
    lib = zones.get("library")
    if not isinstance(lib, list):
        return False
    if len(lib) > 1:
        rng = getattr(state, "rng", None)
        if isinstance(rng, random.Random):
            rng.shuffle(lib)
        elif hasattr(sink, "shuffle_library") and callable(
            getattr(sink, "shuffle_library")
        ):
            sink.shuffle_library(seat)
        else:
            seed = int(getattr(state, "seed", 0) or 0) + _current_turn_sequence(sink)
            random.Random(seed).shuffle(lib)
    return True


def _apply_temp_pt_mod(
    card: Any,
    power_delta: int,
    toughness_delta: int,
    source_tag: str,
    turn_seq: int,
) -> dict[str, Any]:
    anns = _ensure_card_annotations_dict(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        mods = list(mods) if isinstance(mods, (tuple, list)) else []
    entry = {
        "power_delta": int(power_delta),
        "toughness_delta": int(toughness_delta),
        "layer": "7c",
        "duration": "until_end_of_turn",
        "source_tag": source_tag,
        "turn_sequence": turn_seq,
    }
    mods.append(entry)
    anns["pt_modifiers"] = mods
    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + int(power_delta)
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + int(
        toughness_delta
    )
    return entry


def _remove_temp_pt_mods_by_tag(card: Any, source_tag: str) -> int:
    anns = _ensure_card_annotations_dict(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        return 0
    removed = [
        m
        for m in mods
        if isinstance(m, Mapping) and m.get("source_tag") == source_tag
    ]
    if not removed:
        return 0
    remaining = [
        m
        for m in mods
        if not (isinstance(m, Mapping) and m.get("source_tag") == source_tag)
    ]
    anns["pt_modifiers"] = remaining
    for m in removed:
        anns["power_mod"] = int(anns.get("power_mod", 0) or 0) - int(
            m.get("power_delta", 0) or 0
        )
        anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) - int(
            m.get("toughness_delta", 0) or 0
        )
    return len(removed)


def _creature_effective_power(host_or_query: Any, card: Any) -> int:
    """Compute a creature's effective power including Layer 7c modifiers."""
    if hasattr(card, "object_id"):
        for owner in (host_or_query, getattr(host_or_query, "engine", None)):
            ep_fn = getattr(owner, "effective_power", None) if owner is not None else None
            if callable(ep_fn):
                try:
                    val = ep_fn(card.object_id, _maximum_layer=None)
                    if isinstance(val, int) and not isinstance(val, bool):
                        return val
                except Exception:
                    pass
    base = 0
    ann = getattr(card, "annotations", None) or {}
    raw_p = getattr(card, "power", None)
    if raw_p is None and isinstance(ann, Mapping):
        raw_p = ann.get("power")
    if isinstance(raw_p, int) and not isinstance(raw_p, bool):
        base = raw_p
    elif isinstance(raw_p, str) and raw_p.strip().lstrip("-").isdigit():
        base = int(raw_p.strip())
    else:
        rec = _lookup_card_record(host_or_query, card)
        rec_p = getattr(rec, "power", None) if rec is not None else None
        if isinstance(rec_p, int) and not isinstance(rec_p, bool):
            base = rec_p
        elif isinstance(rec_p, str) and rec_p.strip().lstrip("-").isdigit():
            base = int(rec_p.strip())
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0) if isinstance(counters, Mapping) else 0
    minus = int(counters.get("-1/-1", 0) or 0) if isinstance(counters, Mapping) else 0
    mod = int(ann.get("power_mod", 0) or 0) if isinstance(ann, Mapping) else 0
    return base + plus - minus + mod


def _gain_life(sink: Any, seat: str, amount: int) -> int:
    if amount <= 0:
        return 0
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return 0
    stats = getattr(pstate, "stats", None) or {}
    if isinstance(stats, Mapping) and stats.get("cant_gain_life") is True:
        return 0
    pstate.life = int(getattr(pstate, "life", 0) or 0) + amount
    return amount


# ---------------------------------------------------------------------------
# Legal query helpers & cost reduction
# ---------------------------------------------------------------------------

def legal_restorative_player_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return active player seats targetable by Restorative Technique."""
    return tuple(
        seat
        for seat in _active_players(host_or_query, actor)
        if _is_player_targetable_by_green_spell(
            host_or_query, seat, actor, spell_type="sorcery"
        )
    )


def legal_restorative_creature_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures targetable by Restorative Technique."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_green_spell(
            host_or_query, card, actor, spell_type="sorcery"
        ):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_restorative_basic_lands_in_library(
    host_or_query: Any,
    target_player: str,
) -> tuple[str, ...]:
    """Return refs of basic land cards in ``target_player``'s library."""
    if not target_player:
        return ()
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if _card_owner(card) != target_player:
            continue
        if not _in_library(card):
            continue
        if not _is_basic_land(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def compute_terrific_team_up_cast_cost(
    host_or_query: Any,
    actor: str,
    *,
    base_generic: int = 3,
    base_colored: str = "{G}",
) -> dict[str, Any]:
    """Compute Terrific Team-Up's cost reduction (CR 601.2f, 202.3).

    Costs {2} less if ``actor`` controls a permanent on the battlefield with
    mana value 4 or greater. Never reduces colored mana or changes mana value 4.
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    qualifying_refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if not _is_permanent(host_or_query, card):
            continue
        if _card_mana_value(host_or_query, card) >= 4.0:
            ref = str(getattr(card, "ref", "") or oid)
            qualifying_refs.append(ref)
    reduction = 2 if qualifying_refs else 0
    effective_generic = max(0, base_generic - reduction)
    effective_cost = (
        f"{{{effective_generic}}}{base_colored}"
        if effective_generic > 0
        else base_colored
    )
    return {
        "generic_reduction": reduction,
        "effective_generic": effective_generic,
        "effective_cost": effective_cost,
        "mana_value": 4,
        "qualifying_refs": tuple(qualifying_refs),
    }


def legal_team_up_attacker_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures ``actor`` controls targetable by Terrific Team-Up."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_green_spell(
            host_or_query, card, actor, spell_type="instant"
        ):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_team_up_defender_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures opponents control targetable by Terrific Team-Up."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) == actor:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_green_spell(
            host_or_query, card, actor, spell_type="instant"
        ):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RestorativeTechniqueIntent:
    actor: str
    source_ref: str = ""
    target_player: str = ""
    target_creature_ref: str = ""
    chosen_land_ref: str = ""
    fail_to_find: bool = False
    turn_sequence: int = 0


@dataclass(frozen=True)
class TerrificTeamUpIntent:
    actor: str
    source_ref: str = ""
    attacker_refs: tuple[str, ...] = ()
    defender_ref: str = ""
    turn_sequence: int = 0


P2_B5_23_INTENT_TYPES = (
    RestorativeTechniqueIntent,
    TerrificTeamUpIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_23_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_23_OPS:
        return None
    if raw_effect.get("p2_b5_23_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_23_version for {op}")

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
    if op == RESTORATIVE_OP and isinstance(item_ctx, Mapping):
        for key in (
            "target_player",
            "target_creature_ref",
            "chosen_land_ref",
            "fail_to_find",
        ):
            if key not in bound and item_ctx.get(key) is not None:
                bound[key] = item_ctx[key]
    elif op == TEAM_UP_OP and isinstance(item_ctx, Mapping):
        if "attacker_refs" not in bound and item_ctx.get("attacker_refs") is not None:
            raw_refs = item_ctx["attacker_refs"]
            if isinstance(raw_refs, (list, tuple)):
                bound["attacker_refs"] = tuple(str(r) for r in raw_refs if r)
        if "defender_ref" not in bound and item_ctx.get("defender_ref") is not None:
            bound["defender_ref"] = str(item_ctx["defender_ref"] or "")

    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_restorative_technique(
    sink: Any,
    intent: RestorativeTechniqueIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = (
        str(getattr(source, "object_id", "") or "") if source is not None else ""
    )
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    target_player = intent.target_player
    player_legal = bool(
        target_player
        and _is_player_targetable_by_green_spell(
            sink, target_player, actor, spell_type="sorcery"
        )
    )

    target_creature_ref = intent.target_creature_ref
    creature_card = (
        _card_by_ref(sink, target_creature_ref) if target_creature_ref else None
    )
    creature_legal = bool(
        creature_card is not None
        and _on_battlefield(creature_card)
        and _is_creature(sink, creature_card)
        and _is_targetable_by_green_spell(
            sink, creature_card, actor, spell_type="sorcery"
        )
    )

    if not player_legal and not creature_legal:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_player": target_player,
            "target_creature_ref": target_creature_ref,
            "resolved": False,
            "reason": "all_targets_illegal",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            RESTORATIVE_EVENT,
            f"{RESTORATIVE_NAME} fizzled (no legal targets)",
            details,
        )
        return RESTORATIVE_EVENT, details

    life_gained = 0
    searched = False
    found_land_ref = ""
    found_land_oid = ""
    shuffled = False
    if player_legal:
        life_gained = _gain_life(sink, target_player, 2)
        searched = True
        if intent.chosen_land_ref and not intent.fail_to_find:
            land_card = _card_by_ref(sink, intent.chosen_land_ref)
            if (
                land_card is not None
                and _card_owner(land_card) == target_player
                and _in_library(land_card)
                and _is_basic_land(sink, land_card)
            ):
                moved = _move_card_safely(
                    sink,
                    str(land_card.object_id),
                    "battlefield",
                    controller=target_player,
                    tapped=True,
                )
                if moved:
                    found_land_ref = str(getattr(land_card, "ref", "") or "")
                    found_land_oid = str(getattr(land_card, "object_id", "") or "")
        shuffled = _shuffle_library(sink, target_player)

    counter_added_ref = ""
    if creature_legal and creature_card is not None:
        counters = getattr(creature_card, "counters", None)
        if not isinstance(counters, dict):
            counters = dict(counters) if isinstance(counters, Mapping) else {}
            creature_card.counters = counters
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
        counter_added_ref = str(getattr(creature_card, "ref", "") or "")

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "target_player": target_player,
        "player_legal": player_legal,
        "life_gained": life_gained,
        "searched": searched,
        "found_land_ref": found_land_ref,
        "found_land_object_id": found_land_oid,
        "fail_to_find": bool(intent.fail_to_find or (searched and not found_land_ref)),
        "shuffled": shuffled,
        "target_creature_ref": target_creature_ref,
        "creature_legal": creature_legal,
        "counter_added_ref": counter_added_ref,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        RESTORATIVE_EVENT,
        f"{RESTORATIVE_NAME} resolved",
        details,
    )
    return RESTORATIVE_EVENT, details


def _execute_terrific_team_up(
    sink: Any,
    intent: TerrificTeamUpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = (
        str(getattr(source, "object_id", "") or "") if source is not None else ""
    )
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    # Deduplicate preserving order
    seen: set[str] = set()
    legal_attackers: list[Any] = []
    for ref in intent.attacker_refs:
        if not ref or ref in seen:
            continue
        seen.add(ref)
        card = _card_by_ref(sink, ref)
        if (
            card is not None
            and _on_battlefield(card)
            and _card_controller(card) == actor
            and _is_creature(sink, card)
            and _is_targetable_by_green_spell(
                sink, card, actor, spell_type="instant"
            )
        ):
            legal_attackers.append(card)

    defender_card = (
        _card_by_ref(sink, intent.defender_ref) if intent.defender_ref else None
    )
    defender_legal = bool(
        defender_card is not None
        and _on_battlefield(defender_card)
        and _card_controller(defender_card) != actor
        and _is_creature(sink, defender_card)
        and _is_targetable_by_green_spell(
            sink, defender_card, actor, spell_type="instant"
        )
    )

    if not legal_attackers and not defender_legal:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "attacker_refs": tuple(intent.attacker_refs),
            "defender_ref": intent.defender_ref,
            "resolved": False,
            "reason": "all_targets_illegal",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            TEAM_UP_EVENT,
            f"{TEAM_UP_NAME} fizzled (no legal targets)",
            details,
        )
        return TEAM_UP_EVENT, details

    pumped_refs: list[str] = []
    damage_dealt: list[dict[str, Any]] = []
    total_damage = 0

    for attacker in legal_attackers:
        _apply_temp_pt_mod(attacker, 1, 0, TEAM_UP_SOURCE_TAG, turn_seq)
        pumped_refs.append(str(getattr(attacker, "ref", "") or ""))
        if actor_pstate is not None:
            riders = _ensure_stats_list(actor_pstate, TEAM_UP_EOT_STATS_KEY)
            riders.append(
                {
                    "object_id": str(getattr(attacker, "object_id", "") or ""),
                    "ref": str(getattr(attacker, "ref", "") or ""),
                    "turn_sequence": turn_seq,
                    "source_tag": TEAM_UP_SOURCE_TAG,
                }
            )

    if defender_legal and defender_card is not None:
        defender_anns = _ensure_card_annotations_dict(defender_card)
        for attacker in legal_attackers:
            dmg = max(0, _creature_effective_power(sink, attacker))
            if dmg <= 0:
                continue
            defender_card.marked_damage = (
                int(getattr(defender_card, "marked_damage", 0) or 0) + dmg
            )
            total_damage += dmg
            kws = _card_keywords(sink, attacker)
            if "deathtouch" in kws:
                defender_anns["deathtouch_damage"] = True
            lifelink_gained = 0
            if "lifelink" in kws:
                lifelink_gained = _gain_life(sink, actor, dmg)
            damage_dealt.append(
                {
                    "source_ref": str(getattr(attacker, "ref", "") or ""),
                    "target_ref": str(getattr(defender_card, "ref", "") or ""),
                    "amount": dmg,
                    "deathtouch": "deathtouch" in kws,
                    "lifelink_gained": lifelink_gained,
                }
            )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "pumped_refs": tuple(pumped_refs),
        "defender_ref": intent.defender_ref,
        "defender_legal": defender_legal,
        "total_damage": total_damage,
        "damage_dealt": tuple(damage_dealt),
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        TEAM_UP_EVENT,
        f"{TEAM_UP_NAME} resolved",
        details,
    )
    return TEAM_UP_EVENT, details


def cleanup_terrific_team_up_eot(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove ``+1/+0 until end of turn`` modifiers applied by Terrific Team-Up."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    removed_count = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(TEAM_UP_EOT_STATS_KEY)
        if not isinstance(riders, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                kept.append(dict(entry))
                continue
            oid = str(entry.get("object_id") or "")
            card = cards.get(oid) if oid else None
            if card is not None:
                removed_count += _remove_temp_pt_mods_by_tag(
                    card, TEAM_UP_SOURCE_TAG
                )
        stats[TEAM_UP_EOT_STATS_KEY] = kept
    return removed_count


def execute_p2_b5_23_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RestorativeTechniqueIntent):
        return _execute_restorative_technique(sink, intent)
    if isinstance(intent, TerrificTeamUpIntent):
        return _execute_terrific_team_up(sink, intent)
    raise SemanticNodeError(
        f"Unsupported p2_b5_23 intent type: {type(intent).__name__}"
    )
