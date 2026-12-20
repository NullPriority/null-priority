"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-191`` (``p2-b5-11``).

Cards covered:
1. Shadow of the Enemy (``4f0c72ff-cd93-46a6-8649-2cd9ce8b8625``)
   - ``Exile all creature cards from target player's graveyard. You may cast
     spells from among those cards for as long as they remain exiled, and mana
     of any type can be spent to cast them.``

2. Galion, Elvenking's Butler (``9efb3aa4-0023-4e0e-8bd4-f4dff1b3be66``)
   - ``Whenever Galion attacks, choose up to one other target creature you
     control. Its base power and toughness become equal to Galion's power and
     toughness until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SHADOW_OF_THE_ENEMY_ORACLE_ID = "4f0c72ff-cd93-46a6-8649-2cd9ce8b8625"
SHADOW_OF_THE_ENEMY_NAME = "Shadow of the Enemy"
SHADOW_OF_THE_ENEMY_CAPABILITY = (
    "spell.shadow_of_the_enemy.exile_gy_creatures_cast_any_mana"
)
SHADOW_OF_THE_ENEMY_TEMPLATE_ID = "p2-b5-11-shadow-of-the-enemy-v1"
SHADOW_OF_THE_ENEMY_OP = "p2_b5_11_shadow_of_the_enemy"
SHADOW_OF_THE_ENEMY_HANDLER_ID = "choice.p2_b5_11.shadow_of_the_enemy.v1"
SHADOW_OF_THE_ENEMY_EVENT = "p2.b5_11.shadow_of_the_enemy.resolved"
SHADOW_OF_THE_ENEMY_CAST_EVENT = "p2.b5_11.shadow_of_the_enemy.cast"
SHADOW_OF_THE_ENEMY_STATS_KEY = "p2_b5_11_shadow_of_the_enemy_exiled"
SHADOW_OF_THE_ENEMY_ANNOTATION = "p2_b5_11_shadow_of_the_enemy"

GALION_ORACLE_ID = "9efb3aa4-0023-4e0e-8bd4-f4dff1b3be66"
GALION_NAME = "Galion, Elvenking's Butler"
GALION_CAPABILITY = "trigger.attacks.galion_set_other_creature_base_pt"
GALION_TEMPLATE_ID = "p2-b5-11-galion-attacks-v1"
GALION_OP = "p2_b5_11_galion_elvenkings_butler"
GALION_HANDLER_ID = "choice.p2_b5_11.galion_elvenkings_butler.v1"
GALION_EVENT = "p2.b5_11.galion_elvenkings_butler.resolved"
GALION_STATS_KEY = "p2_b5_11_galion_base_pt_riders"
GALION_ANNOTATION = "p2_b5_11_galion_base_pt"

P2_B5_11_ORACLE_IDS: dict[str, str] = {
    SHADOW_OF_THE_ENEMY_NAME: SHADOW_OF_THE_ENEMY_ORACLE_ID,
    GALION_NAME: GALION_ORACLE_ID,
}

P2_B5_11_OPS: frozenset[str] = frozenset(
    {
        SHADOW_OF_THE_ENEMY_OP,
        GALION_OP,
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


def _in_graveyard(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "graveyard"


def _in_exile(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "exile"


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


def _player_in_game(pstate: Any) -> bool:
    return bool(getattr(pstate, "in_game", True))


def _active_players(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    ordered = apnap_order(
        turn_order,
        actor if actor in turn_order else turn_order[0],
    )
    return tuple(
        seat
        for seat in ordered
        if seat in players and _player_in_game(players[seat])
    )


def _is_player_targetable_by_shadow(
    host_or_query: Any,
    seat: str,
    actor: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection from black/sorceries."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not _player_in_game(pstate):
        return False
    stats = getattr(pstate, "stats", None) or {}
    if isinstance(stats, Mapping):
        if stats.get("shroud") is True:
            return False
        if seat != actor and stats.get("hexproof") is True:
            return False
        prot = stats.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"black", "b", "sorcery", "sorceries", "everything"}:
                return False
    return True


def _is_targetable_by_galion(
    host_or_query: Any,
    card: Any,
) -> bool:
    """Galion targets another creature you control (hexproof doesn't block own ability)."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    if (
        "protection from green" in kws
        or "protection from creatures" in kws
        or "protection from everything" in kws
    ):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"green", "g", "creature", "creatures", "everything"}:
                return False
    return True


def _ensure_list_stat(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _append_card_annotation(card: Any, key: str, value: Any) -> None:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        setattr(card, "annotations", ann)
    ann[key] = value


def _parse_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        text = val.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
    return None


def _card_effective_pt(
    host_or_query: Any,
    card: Any,
) -> tuple[int, int]:
    """Read a creature's current effective (power, toughness) including Layer 7c."""
    state = _resolve_state(host_or_query)
    db = _resolve_card_db(host_or_query)
    p: int | None = None
    t: int | None = None
    if hasattr(card, "effective_power") and hasattr(card, "effective_toughness"):
        try:
            ep = card.effective_power() if callable(card.effective_power) else card.effective_power
            et = card.effective_toughness() if callable(card.effective_toughness) else card.effective_toughness
            p = _parse_int(ep)
            t = _parse_int(et)
        except Exception:
            p = None
            t = None

    ann = getattr(card, "annotations", None)
    if p is None or t is None:
        base_p: int | None = None
        base_t: int | None = None
        if isinstance(ann, Mapping):
            # Check for Galion or other base P/T riders first
            galion_rider = ann.get(GALION_ANNOTATION)
            if isinstance(galion_rider, Mapping) and galion_rider.get("active", False):
                base_p = _parse_int(galion_rider.get("base_power"))
                base_t = _parse_int(galion_rider.get("base_toughness"))
            if base_p is None:
                base_p = _parse_int(ann.get("base_power"))
            if base_t is None:
                base_t = _parse_int(ann.get("base_toughness"))
        rec = _lookup_card_record(host_or_query, card)
        if base_p is None:
            base_p = _parse_int(getattr(card, "power", None))
        if base_p is None and rec is not None:
            base_p = _parse_int(getattr(rec, "power", None))
        if base_t is None:
            base_t = _parse_int(getattr(card, "toughness", None))
        if base_t is None and rec is not None:
            base_t = _parse_int(getattr(rec, "toughness", None))
        base_p = 0 if base_p is None else base_p
        base_t = 0 if base_t is None else base_t

        counters = getattr(card, "counters", None) or {}
        plus_one = int(counters.get("+1/+1", 0) or 0) if isinstance(counters, Mapping) else 0
        minus_one = int(counters.get("-1/-1", 0) or 0) if isinstance(counters, Mapping) else 0
        mod_p = 0
        mod_t = 0
        if isinstance(ann, Mapping):
            mod_p = int(_parse_int(ann.get("power_mod")) or 0)
            mod_t = int(_parse_int(ann.get("toughness_mod")) or 0)
        if p is None:
            p = base_p + plus_one - minus_one + mod_p
        if t is None:
            t = base_t + plus_one - minus_one + mod_t

    return int(p), int(t)


# ---------------------------------------------------------------------------
# 1. Shadow of the Enemy
# ---------------------------------------------------------------------------

def legal_shadow_of_the_enemy_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return active player seats legally targetable by Shadow of the Enemy."""
    return tuple(
        seat
        for seat in _active_players(host_or_query, actor)
        if _is_player_targetable_by_shadow(host_or_query, seat, actor)
    )


def _graveyard_creature_cards(
    host_or_query: Any,
    target_player: str,
) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    out: list[Any] = []
    for card in cards.values():
        if _in_graveyard(card) and _card_owner(card) == target_player:
            if _is_creature(host_or_query, card):
                out.append(card)
    out.sort(key=lambda c: str(getattr(c, "object_id", "") or ""))
    return out


@dataclass(frozen=True, slots=True)
class ShadowOfTheEnemyIntent:
    actor: str
    source_ref: str
    target_player: str
    turn_sequence: int


def bind_p2_b5_11_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_11_OPS:
        return None
    if raw_effect.get("p2_b5_11_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_11_version for {op}")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    source_card = _card_by_object_id_or_ref(host, source_oid) if source_oid else None
    source_ref = (
        str(getattr(source_card, "ref", "") or "")
        if source_card is not None
        else str(raw_effect.get("_source_ref") or "")
    )
    bound = dict(raw_effect)
    bound["_actor"] = str(getattr(item, "controller", "") or "")
    bound["_source_ref"] = source_ref
    if op == SHADOW_OF_THE_ENEMY_OP:
        bound.setdefault("player", "$controller")
    return bound


def _exile_cards_for_shadow(
    sink: Any,
    card_oids: list[str],
    actor: str,
) -> None:
    if not card_oids:
        return
    from ..zone_transitions import ZoneTransitionOwner

    zto = ZoneTransitionOwner(sink)
    if len(card_oids) > 1 and hasattr(zto, "move_cards_simultaneously"):
        zto.move_cards_simultaneously(
            [(oid, "exile") for oid in card_oids],
            reason="shadow_of_the_enemy_exile",
            destination_controllers={oid: actor for oid in card_oids},
        )
    else:
        for oid in card_oids:
            zto.move_card(
                oid,
                "exile",
                exiling_controller=actor,
            )


def _execute_shadow_of_the_enemy(
    sink: Any,
    intent: ShadowOfTheEnemyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    target_player = intent.target_player

    if not target_player or not _is_player_targetable_by_shadow(sink, target_player, actor):
        details: dict[str, Any] = {
            "card_name": SHADOW_OF_THE_ENEMY_NAME,
            "actor": actor,
            "source_ref": intent.source_ref,
            "target_player": target_player,
            "exiled_object_ids": [],
            "exiled_refs": [],
            "exiled_count": 0,
            "mana_of_any_type": True,
            "reason": "illegal_or_no_target",
            "turn_sequence": intent.turn_sequence,
        }
        sink._log(
            actor,
            SHADOW_OF_THE_ENEMY_EVENT,
            f"{SHADOW_OF_THE_ENEMY_NAME} resolved with no legal target",
            details,
        )
        return SHADOW_OF_THE_ENEMY_EVENT, details

    creatures = _graveyard_creature_cards(sink, target_player)
    exiled_oids = [str(getattr(c, "object_id", "") or "") for c in creatures]
    exiled_refs = [str(getattr(c, "ref", "") or "") for c in creatures]
    exiled_names = [str(getattr(c, "printed_name", "") or "") for c in creatures]

    # Record pre-move zone generation so CR 400.7 re-exile invalidates old riders.
    _exile_cards_for_shadow(sink, exiled_oids, actor)

    actor_state = players.get(actor)
    riders = _ensure_list_stat(actor_state, SHADOW_OF_THE_ENEMY_STATS_KEY) if actor_state is not None else None
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source_card, "object_id", "") or "") if source_card is not None else ""

    for card in creatures:
        oid = str(getattr(card, "object_id", "") or "")
        ref = str(getattr(card, "ref", "") or "")
        name = str(getattr(card, "printed_name", "") or "")
        rider_id = f"{SHADOW_OF_THE_ENEMY_STATS_KEY}:{intent.turn_sequence}:{oid}"
        rider = {
            "rider_id": rider_id,
            "card_name": SHADOW_OF_THE_ENEMY_NAME,
            "caster": actor,
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "target_player": target_player,
            "object_id": oid,
            "ref": ref,
            "exiled_card_name": name,
            "turn_sequence": intent.turn_sequence,
            "mana_of_any_type": True,
            "active": True,
            "cast": False,
        }
        if riders is not None:
            riders.append(rider)
        _append_card_annotation(
            card,
            SHADOW_OF_THE_ENEMY_ANNOTATION,
            {
                "rider_id": rider_id,
                "caster": actor,
                "source_ref": intent.source_ref,
                "mana_of_any_type": True,
                "active": True,
            },
        )

    details = {
        "card_name": SHADOW_OF_THE_ENEMY_NAME,
        "actor": actor,
        "source_ref": intent.source_ref,
        "target_player": target_player,
        "exiled_object_ids": exiled_oids,
        "exiled_refs": exiled_refs,
        "exiled_names": exiled_names,
        "exiled_count": len(exiled_oids),
        "mana_of_any_type": True,
        "turn_sequence": intent.turn_sequence,
    }
    sink._log(
        actor,
        SHADOW_OF_THE_ENEMY_EVENT,
        f"{SHADOW_OF_THE_ENEMY_NAME} exiled {len(exiled_oids)} creature card(s) from {target_player}'s graveyard",
        details,
    )
    return SHADOW_OF_THE_ENEMY_EVENT, details


def shadow_of_the_enemy_castable_cards(
    host_or_query: Any,
    caster: str,
) -> tuple[str, ...]:
    """Return refs of exiled cards ``caster`` may currently cast via Shadow of the Enemy."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(caster)
    if pstate is None or not _player_in_game(pstate):
        return ()
    stats = getattr(pstate, "stats", None) or {}
    riders = stats.get(SHADOW_OF_THE_ENEMY_STATS_KEY) or []
    result: list[str] = []
    seen: set[str] = set()
    for rider in riders:
        if not isinstance(rider, dict) or not rider.get("active", False):
            continue
        if rider.get("cast", False):
            continue
        oid = str(rider.get("object_id") or "")
        card = _card_by_object_id_or_ref(host_or_query, oid)
        if card is None or not _in_exile(card):
            rider["active"] = False
            continue
        ann = getattr(card, "annotations", None) or {}
        marker = ann.get(SHADOW_OF_THE_ENEMY_ANNOTATION) if isinstance(ann, Mapping) else None
        if not isinstance(marker, Mapping) or marker.get("rider_id") != rider.get("rider_id"):
            # CR 400.7: card left exile and returned as a new object.
            rider["active"] = False
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in seen:
            seen.add(ref)
            result.append(ref)
    return tuple(result)


def can_cast_with_shadow_of_the_enemy(
    host_or_query: Any,
    caster: str,
    card_ref_or_oid: str,
) -> bool:
    """Return True if ``caster`` may cast ``card_ref_or_oid`` via Shadow of the Enemy."""
    card = _card_by_object_id_or_ref(host_or_query, card_ref_or_oid)
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or "")
    return ref in shadow_of_the_enemy_castable_cards(host_or_query, caster)


def mark_shadow_of_the_enemy_card_cast(
    sink: Any,
    caster: str,
    card_ref_or_oid: str,
) -> dict[str, Any] | None:
    """Consume the Shadow of the Enemy cast permission when casting an exiled card."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(caster)
    if pstate is None:
        return None
    card = _card_by_object_id_or_ref(sink, card_ref_or_oid)
    if card is None or not _in_exile(card):
        return None
    oid = str(getattr(card, "object_id", "") or "")
    stats = getattr(pstate, "stats", None) or {}
    riders = stats.get(SHADOW_OF_THE_ENEMY_STATS_KEY) or []
    for rider in riders:
        if not isinstance(rider, dict) or not rider.get("active", False):
            continue
        if rider.get("object_id") != oid or rider.get("cast", False):
            continue
        ann = getattr(card, "annotations", None) or {}
        marker = ann.get(SHADOW_OF_THE_ENEMY_ANNOTATION) if isinstance(ann, Mapping) else None
        if not isinstance(marker, Mapping) or marker.get("rider_id") != rider.get("rider_id"):
            rider["active"] = False
            continue
        rider["active"] = False
        rider["cast"] = True
        details = {
            "card_name": SHADOW_OF_THE_ENEMY_NAME,
            "caster": caster,
            "object_id": oid,
            "ref": str(getattr(card, "ref", "") or ""),
            "mana_of_any_type": True,
        }
        sink._log(
            caster,
            SHADOW_OF_THE_ENEMY_CAST_EVENT,
            f"{caster} cast {getattr(card, 'printed_name', oid)} via {SHADOW_OF_THE_ENEMY_NAME} (mana of any type)",
            details,
        )
        return details
    return None


# ---------------------------------------------------------------------------
# 2. Galion, Elvenking's Butler
# ---------------------------------------------------------------------------

def legal_galion_targets(
    host_or_query: Any,
    actor: str,
    source_ref_or_oid: str = "",
) -> tuple[str, ...]:
    """Return refs of other creatures controlled by ``actor`` legally targetable by Galion."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    source_card = (
        _card_by_object_id_or_ref(host_or_query, source_ref_or_oid)
        if source_ref_or_oid
        else None
    )
    source_oid = (
        str(getattr(source_card, "object_id", "") or "")
        if source_card is not None
        else ""
    )
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        oid = str(getattr(card, "object_id", "") or "")
        if source_oid and oid == source_oid:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_galion(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    refs.sort()
    return tuple(refs)


@dataclass(frozen=True, slots=True)
class GalionElvenkingsButlerIntent:
    actor: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    locked_power: int | None = None
    locked_toughness: int | None = None


def _execute_galion_elvenkings_butler(
    sink: Any,
    intent: GalionElvenkingsButlerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    target_ref = intent.target_ref

    if not target_ref:
        details: dict[str, Any] = {
            "card_name": GALION_NAME,
            "actor": actor,
            "source_ref": intent.source_ref,
            "target_ref": "",
            "applied": False,
            "reason": "no_target_chosen",
            "turn_sequence": intent.turn_sequence,
        }
        sink._log(
            actor,
            GALION_EVENT,
            f"{GALION_NAME} attack trigger resolved with no target chosen",
            details,
        )
        return GALION_EVENT, details

    legal_refs = legal_galion_targets(sink, actor, intent.source_ref)
    target_card = _card_by_ref(sink, target_ref)
    if target_card is None or target_ref not in legal_refs:
        details = {
            "card_name": GALION_NAME,
            "actor": actor,
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "applied": False,
            "reason": "target_no_longer_legal",
            "turn_sequence": intent.turn_sequence,
        }
        sink._log(
            actor,
            GALION_EVENT,
            f"{GALION_NAME} attack trigger fizzled (target illegal on resolution)",
            details,
        )
        return GALION_EVENT, details

    # Lock in Galion's power and toughness at resolution (CR 608.2h).
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    if intent.locked_power is not None and intent.locked_toughness is not None:
        new_p = int(intent.locked_power)
        new_t = int(intent.locked_toughness)
    elif source_card is not None:
        new_p, new_t = _card_effective_pt(sink, source_card)
    else:
        # Printed fallback for LKI if source object is completely unavailable.
        new_p, new_t = 4, 4

    target_oid = str(getattr(target_card, "object_id", "") or "")
    source_oid = (
        str(getattr(source_card, "object_id", "") or "")
        if source_card is not None
        else ""
    )

    ann = getattr(target_card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        setattr(target_card, "annotations", ann)
    previous_base_power = ann.get("base_power")
    previous_base_toughness = ann.get("base_toughness")

    ann["base_power"] = new_p
    ann["base_toughness"] = new_t
    ann[GALION_ANNOTATION] = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "base_power": new_p,
        "base_toughness": new_t,
        "previous_base_power": previous_base_power,
        "previous_base_toughness": previous_base_toughness,
        "layer": "7b",
        "duration": "until_end_of_turn",
        "turn_sequence": intent.turn_sequence,
        "active": True,
    }

    actor_state = players.get(actor)
    if actor_state is not None:
        riders = _ensure_list_stat(actor_state, GALION_STATS_KEY)
        riders.append(
            {
                "card_name": GALION_NAME,
                "source_ref": intent.source_ref,
                "source_object_id": source_oid,
                "target_ref": target_ref,
                "target_object_id": target_oid,
                "base_power": new_p,
                "base_toughness": new_t,
                "previous_base_power": previous_base_power,
                "previous_base_toughness": previous_base_toughness,
                "layer": "7b",
                "duration": "until_end_of_turn",
                "turn_sequence": intent.turn_sequence,
                "active": True,
            }
        )

    details = {
        "card_name": GALION_NAME,
        "actor": actor,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_object_id": target_oid,
        "base_power": new_p,
        "base_toughness": new_t,
        "layer": "7b",
        "duration": "until_end_of_turn",
        "applied": True,
        "turn_sequence": intent.turn_sequence,
    }
    sink._log(
        actor,
        GALION_EVENT,
        f"{GALION_NAME} set {getattr(target_card, 'printed_name', target_ref)}'s base P/T to {new_p}/{new_t} until end of turn",
        details,
    )
    return GALION_EVENT, details


def effective_galion_target_pt(
    host_or_query: Any,
    target_ref_or_oid: str,
) -> tuple[int, int]:
    """Compute effective (power, toughness) of a creature honoring Galion's Layer 7b base P/T."""
    card = _card_by_object_id_or_ref(host_or_query, target_ref_or_oid)
    if card is None:
        raise SemanticNodeError(f"Unknown card: {target_ref_or_oid}")
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        rider = ann.get(GALION_ANNOTATION)
        if isinstance(rider, Mapping) and rider.get("active", False):
            base_p = int(rider["base_power"])
            base_t = int(rider["base_toughness"])
            counters = getattr(card, "counters", None) or {}
            plus_one = int(counters.get("+1/+1", 0) or 0) if isinstance(counters, Mapping) else 0
            minus_one = int(counters.get("-1/-1", 0) or 0) if isinstance(counters, Mapping) else 0
            mod_p = int(_parse_int(ann.get("power_mod")) or 0)
            mod_t = int(_parse_int(ann.get("toughness_mod")) or 0)
            return base_p + plus_one - minus_one + mod_p, base_t + plus_one - minus_one + mod_t
    return _card_effective_pt(host_or_query, card)


def clear_galion_base_pt_effects(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Cleanup Galion's until-end-of-turn Layer 7b base P/T effects (CR 514.2)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cleared = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(GALION_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active", False):
                continue
            if turn_sequence is not None and rider.get("turn_sequence") != turn_sequence:
                continue
            rider["active"] = False
            rider["ended_reason"] = "cleanup_end_of_turn"
            cleared += 1
            target_card = _card_by_object_id_or_ref(sink, str(rider.get("target_object_id") or ""))
            if target_card is None:
                continue
            ann = getattr(target_card, "annotations", None)
            if isinstance(ann, dict):
                prev_p = rider.get("previous_base_power")
                prev_t = rider.get("previous_base_toughness")
                if prev_p is None:
                    ann.pop("base_power", None)
                else:
                    ann["base_power"] = prev_p
                if prev_t is None:
                    ann.pop("base_toughness", None)
                else:
                    ann["base_toughness"] = prev_t
                cur = ann.get(GALION_ANNOTATION)
                if isinstance(cur, dict):
                    cur["active"] = False
                    cur["ended_reason"] = "cleanup_end_of_turn"
    return cleared


def execute_p2_b5_11_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ShadowOfTheEnemyIntent):
        return _execute_shadow_of_the_enemy(sink, intent)
    if isinstance(intent, GalionElvenkingsButlerIntent):
        return _execute_galion_elvenkings_butler(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_11 intent: {type(intent).__name__}")


P2_B5_11_INTENT_TYPES = (
    ShadowOfTheEnemyIntent,
    GalionElvenkingsButlerIntent,
)
