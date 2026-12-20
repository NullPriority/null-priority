"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-297`` (``p2-b6-57``).

Cards covered:
1. Voltage Surge (``1779af8e-38fc-4043-b5fa-ee16a7ea840c``, Instant, ``{R}``)
   - ``As an additional cost to cast this spell, you may sacrifice an artifact.``
   - ``Voltage Surge deals 2 damage to target creature or planeswalker. If this
     spell's additional cost was paid, Voltage Surge deals 4 damage instead.``

2. Banishing Slash (``2800830c-73c6-4097-be7b-d698c6813c38``, Sorcery, ``{W}{W}``)
   - ``Destroy up to one target artifact, enchantment, or tapped creature. Then
     if you control an artifact and an enchantment, create a 2/2 white Samurai
     creature token with vigilance.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VOLTAGE_SURGE_NAME = "Voltage Surge"
VOLTAGE_SURGE_TEMPLATE_ID = "p2-b6-57-voltage-surge-v1"
VOLTAGE_SURGE_OP = "p2_b6_57_voltage_surge"
VOLTAGE_SURGE_SAC_OP = "p2_b6_57_voltage_surge_sac"
VOLTAGE_SURGE_HANDLER_ID = "choice.p2_b6_57.voltage_surge.v1"
VOLTAGE_SURGE_SAC_HANDLER_ID = "choice.p2_b6_57.voltage_surge_sac.v1"
VOLTAGE_SURGE_CAPABILITY = "spell.voltage_surge.optional_artifact_sac_damage"
VOLTAGE_SURGE_EVENT = "p2.b6_57.voltage_surge.resolved"
VOLTAGE_SURGE_OPTION_DECLINE = "decline"

BANISHING_SLASH_NAME = "Banishing Slash"
BANISHING_SLASH_TEMPLATE_ID = "p2-b6-57-banishing-slash-v1"
BANISHING_SLASH_OP = "p2_b6_57_banishing_slash"
BANISHING_SLASH_HANDLER_ID = "choice.p2_b6_57.banishing_slash.v1"
BANISHING_SLASH_CAPABILITY = "spell.banishing_slash.destroy_and_conditional_samurai"
BANISHING_SLASH_EVENT = "p2.b6_57.banishing_slash.resolved"
BANISHING_SLASH_OPTION_DECLINE = "decline"
BANISHING_SLASH_STATS_KEY = "p2_b6_57_banishing_slash_tokens"

P2_B6_57_OPS: frozenset[str] = frozenset(
    {
        VOLTAGE_SURGE_OP,
        VOLTAGE_SURGE_SAC_OP,
        BANISHING_SLASH_OP,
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
    oid = getattr(card, "oracle_id", None)
    if oid and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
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


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("indestructible"):
            keywords.add("indestructible")
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "indestructible" in ot:
            keywords.add("indestructible")
    return keywords


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)) and callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    if callable(getattr(sink, "move_card", None)):
        sink.move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("graveyard", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def _next_token_object_id(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    return f"{prefix}_{idx}"


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_voltage_surge_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures and planeswalkers."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_battlefield_permanent(card):
            continue
        ref = getattr(card, "ref", None)
        if not ref:
            continue
        types = _card_types(host_or_query, card)
        if "creature" in types or "planeswalker" in types:
            refs.append(str(ref))
    return tuple(sorted(set(refs)))


def legal_controlled_artifacts(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield artifacts controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_battlefield_permanent(card):
            continue
        if getattr(card, "controller", None) != controller:
            continue
        ref = getattr(card, "ref", None)
        if not ref:
            continue
        if "artifact" in _card_types(host_or_query, card):
            refs.append(str(ref))
    return tuple(sorted(set(refs)))


def is_legal_banishing_slash_target(host_or_query: Any, card: Any) -> bool:
    """True if ``card`` is a battlefield artifact, enchantment, or tapped creature."""
    if not _is_battlefield_permanent(card):
        return False
    types = _card_types(host_or_query, card)
    if "artifact" in types or "enchantment" in types:
        return True
    if "creature" in types and bool(getattr(card, "tapped", False)):
        return True
    return False


def legal_banishing_slash_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of legal Banishing Slash destroy targets."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and is_legal_banishing_slash_target(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def controller_has_artifact_and_enchantment(host_or_query: Any, controller: str) -> tuple[bool, bool]:
    """Return ``(has_artifact, has_enchantment)`` for permanents ``controller`` controls."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    has_artifact = False
    has_enchantment = False
    for card in cards.values():
        if not _is_battlefield_permanent(card):
            continue
        if getattr(card, "controller", None) != controller:
            continue
        types = _card_types(host_or_query, card)
        if "artifact" in types:
            has_artifact = True
        if "enchantment" in types:
            has_enchantment = True
        if has_artifact and has_enchantment:
            break
    return has_artifact, has_enchantment


def resolve_additional_cost_flag(effect: Mapping[str, Any], item: Any) -> bool | None:
    """Return explicit True/False if cast-time additional cost status is recorded, else None."""
    for source in (effect, getattr(item, "context", None)):
        if isinstance(source, Mapping) and "additional_cost_paid" in source:
            val = source.get("additional_cost_paid")
            if isinstance(val, bool):
                return val
    return None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VoltageSurgeIntent:
    controller: str
    source_ref: str
    target_ref: str
    additional_cost_paid: bool = False
    sacrificed_artifact_ref: str = ""
    capability: str = VOLTAGE_SURGE_CAPABILITY


@dataclass(frozen=True)
class BanishingSlashIntent:
    controller: str
    source_ref: str
    target_ref: str = ""
    capability: str = BANISHING_SLASH_CAPABILITY


P2_B6_57_INTENT_TYPES = (
    VoltageSurgeIntent,
    BanishingSlashIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_voltage_surge(
    sink: Any,
    intent: VoltageSurgeIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    sacrificed = False
    paid = bool(intent.additional_cost_paid)

    if intent.sacrificed_artifact_ref:
        art = _card_by_object_id_or_ref(sink, intent.sacrificed_artifact_ref)
        if (
            _is_battlefield_permanent(art)
            and getattr(art, "controller", None) == actor
            and "artifact" in _card_types(sink, art)
        ):
            _move_card_to_graveyard(sink, art, actor)
            sacrificed = True
            paid = True

    damage = 4 if paid else 2
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_battlefield_permanent(target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "additional_cost_paid": paid,
            "sacrificed_artifact_ref": intent.sacrificed_artifact_ref,
            "sacrificed": sacrificed,
            "damage_dealt": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            VOLTAGE_SURGE_EVENT,
            f"{VOLTAGE_SURGE_NAME}: fizzled (target {intent.target_ref} not on battlefield)",
            details,
        )
        return actor, details

    types = _card_types(sink, target)
    is_creature = "creature" in types
    is_planeswalker = "planeswalker" in types
    if not (is_creature or is_planeswalker):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": str(target.ref),
            "additional_cost_paid": paid,
            "sacrificed_artifact_ref": intent.sacrificed_artifact_ref,
            "sacrificed": sacrificed,
            "damage_dealt": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            VOLTAGE_SURGE_EVENT,
            f"{VOLTAGE_SURGE_NAME}: fizzled (target {target.ref} is not a creature or planeswalker)",
            details,
        )
        return actor, details

    if is_creature:
        cur_marked = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = cur_marked + damage
    loyalty_after: int | None = None
    if is_planeswalker:
        counters = getattr(target, "counters", None)
        if counters is None:
            counters = {}
            setattr(target, "counters", counters)
        cur_loyalty = int(counters.get("loyalty", 0) or 0)
        loyalty_after = max(0, cur_loyalty - damage)
        counters["loyalty"] = loyalty_after

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_is_creature": is_creature,
        "target_is_planeswalker": is_planeswalker,
        "additional_cost_paid": paid,
        "sacrificed_artifact_ref": intent.sacrificed_artifact_ref,
        "sacrificed": sacrificed,
        "damage_dealt": damage,
        "loyalty_after": loyalty_after,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        VOLTAGE_SURGE_EVENT,
        f"{VOLTAGE_SURGE_NAME}: dealt {damage} damage to {target.ref} (additional_cost_paid={paid})",
        details,
    )
    return actor, details


def _execute_banishing_slash(
    sink: Any,
    intent: BanishingSlashIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    declined = not bool(intent.target_ref)
    destroyed = False
    target_fizzled = False
    indestructible = False

    if not declined:
        target = _card_by_object_id_or_ref(sink, intent.target_ref)
        if not is_legal_banishing_slash_target(sink, target):
            target_fizzled = True
        elif "indestructible" in _card_keywords_lower(sink, target):
            indestructible = True
        else:
            _move_card_to_graveyard(sink, target, actor)
            destroyed = True

    # "Then if you control an artifact and an enchantment, create a 2/2 white
    # Samurai creature token with vigilance." Evaluated AFTER destruction.
    has_artifact, has_enchantment = controller_has_artifact_and_enchantment(sink, actor)
    created_token = False
    token_object_id = ""
    if has_artifact and has_enchantment:
        from ..model import CardInstance

        token_object_id = _next_token_object_id(state, "token_samurai")
        token_ref = f"token:{token_object_id}"
        token = CardInstance(
            object_id=token_object_id,
            ref=token_ref,
            oracle_id=token_object_id,
            printed_name="Samurai",
            marked_damage=0,
            annotations={
                "type_line": "Creature — Samurai",
                "colors": ["W"],
                "power": 2,
                "toughness": 2,
                "keywords": ["vigilance"],
                "source_ref": intent.source_ref,
            },
            zone="battlefield",
            owner=actor,
            controller=actor,
            is_token=True,
            entered_battlefield_turn_sequence=_current_turn_sequence(sink),
        )
        cards = getattr(state, "cards", None)
        if isinstance(cards, dict):
            cards[token_object_id] = token
        players = getattr(state, "players", None) or {}
        pstate = players.get(actor)
        if pstate is not None:
            bf = pstate.zones.setdefault("battlefield", [])
            if token_object_id not in bf:
                bf.append(token_object_id)
            _ensure_stats_list(pstate, BANISHING_SLASH_STATS_KEY).append(
                {
                    "token_object_id": token_object_id,
                    "token_ref": token_ref,
                    "source_ref": intent.source_ref,
                    "power": 2,
                    "toughness": 2,
                    "colors": ["W"],
                    "keywords": ["vigilance"],
                }
            )
        created_token = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "declined": declined,
        "destroyed": destroyed,
        "target_fizzled": target_fizzled,
        "indestructible": indestructible,
        "has_artifact": has_artifact,
        "has_enchantment": has_enchantment,
        "created_token": created_token,
        "token_object_id": token_object_id,
    }
    _log_event(
        sink,
        actor,
        BANISHING_SLASH_EVENT,
        f"{BANISHING_SLASH_NAME}: destroyed={destroyed}, created_token={created_token}",
        details,
    )
    return actor, details


def execute_p2_b6_57_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VoltageSurgeIntent):
        return _execute_voltage_surge(sink, intent)
    if isinstance(intent, BanishingSlashIntent):
        return _execute_banishing_slash(sink, intent)
    raise TypeError(f"Unsupported p2_b6_57 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_57_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_57_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == VOLTAGE_SURGE_OP:
        paid = resolve_additional_cost_flag(raw_effect, item)
        if paid is not None:
            bound["additional_cost_paid"] = paid
    return bound
