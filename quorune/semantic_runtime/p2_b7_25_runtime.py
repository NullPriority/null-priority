"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-325`` (``p2-b7-25``).

Cards covered:
1. Flames of the Raze-Boar (Instant, {5}{R})
   - ``Flames of the Raze-Boar deals 4 damage to target creature an opponent
     controls. Then Flames of the Raze-Boar deals 2 damage to each other
     creature that player controls if you control a creature with power 4 or
     greater.``

2. Homing Lightning (Instant, {2}{R}{R})
   - ``Homing Lightning deals 4 damage to target creature and each other creature
     with the same name as that creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FLAMES_OF_THE_RAZE_BOAR_NAME = "Flames of the Raze-Boar"
FLAMES_OF_THE_RAZE_BOAR_TEMPLATE_ID = "p2-b7-25-flames-of-the-raze-boar-v1"
FLAMES_OF_THE_RAZE_BOAR_OP = "p2_b7_25_flames_of_the_raze_boar"
FLAMES_OF_THE_RAZE_BOAR_HANDLER_ID = "choice.p2_b7_25.flames_of_the_raze_boar.v1"
FLAMES_OF_THE_RAZE_BOAR_CAPABILITY = (
    "spell.flames_of_the_raze_boar.damage_target_and_ferocious_sweeper"
)
FLAMES_OF_THE_RAZE_BOAR_EVENT = "p2.b7_25.flames_of_the_raze_boar.resolved"
FLAMES_OF_THE_RAZE_BOAR_STATS_KEY = "p2_b7_25_flames_of_the_raze_boar_records"
FLAMES_PRIMARY_DAMAGE = 4
FLAMES_SECONDARY_DAMAGE = 2
FLAMES_FEROCIOUS_POWER_THRESHOLD = 4

HOMING_LIGHTNING_NAME = "Homing Lightning"
HOMING_LIGHTNING_TEMPLATE_ID = "p2-b7-25-homing-lightning-v1"
HOMING_LIGHTNING_OP = "p2_b7_25_homing_lightning"
HOMING_LIGHTNING_HANDLER_ID = "choice.p2_b7_25.homing_lightning.v1"
HOMING_LIGHTNING_CAPABILITY = (
    "spell.homing_lightning.damage_target_and_same_name_creatures"
)
HOMING_LIGHTNING_EVENT = "p2.b7_25.homing_lightning.resolved"
HOMING_LIGHTNING_STATS_KEY = "p2_b7_25_homing_lightning_records"
HOMING_LIGHTNING_DAMAGE = 4

P2_B7_25_OPS: frozenset[str] = frozenset(
    {
        FLAMES_OF_THE_RAZE_BOAR_OP,
        HOMING_LIGHTNING_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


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


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                tl = getattr(entry, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _card_name(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        if annotations.get("face_down") is True:
            return ""
        ann_name = annotations.get("name")
        if isinstance(ann_name, str):
            return ann_name.strip()
    printed = getattr(card, "printed_name", None)
    if isinstance(printed, str) and printed.strip():
        return printed.strip()
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                db_name = getattr(entry, "name", None)
                if isinstance(db_name, str) and db_name.strip():
                    return db_name.strip()
            except Exception:
                pass
    return ""


def _normalized_card_name(host_or_query: Any, card: Any) -> str:
    return _card_name(host_or_query, card).strip().lower()


def _parse_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return int(stripped)
        except ValueError:
            return None
    return None


def _creature_power(host_or_query: Any, card: Any) -> int | None:
    if card is None:
        return None
    base_power: int | None = None
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        base_power = _parse_int(annotations.get("power"))
    if base_power is None:
        oracle_id = getattr(card, "oracle_id", None)
        card_db = getattr(host_or_query, "card_db", None)
        if oracle_id and card_db is not None:
            by_oid = getattr(card_db, "by_oracle_id", None)
            if callable(by_oid):
                try:
                    entry = by_oid(oracle_id)
                    base_power = _parse_int(getattr(entry, "power", None))
                except Exception:
                    pass
    if base_power is None:
        return None
    total = base_power
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        plus = _parse_int(counters.get("+1/+1")) or 0
        minus = _parse_int(counters.get("-1/-1")) or 0
        total += plus - minus
    if isinstance(annotations, Mapping):
        mod = _parse_int(annotations.get("power_modifier")) or 0
        total += mod
    return total


def _controller_has_ferocious(host_or_query: Any, controller: str) -> bool:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if not _is_creature(host_or_query, card):
            continue
        power = _creature_power(host_or_query, card)
        if power is not None and power >= FLAMES_FEROCIOUS_POWER_THRESHOLD:
            return True
    return False


def _is_targetable_by(card: Any, caster: str) -> bool:
    annotations = getattr(card, "annotations", None) or {}
    if not isinstance(annotations, Mapping):
        return True
    if annotations.get("has_shroud") is True:
        return False
    if annotations.get("has_hexproof") is True and getattr(card, "controller", None) != caster:
        return False
    keywords = annotations.get("keywords") or ()
    kw_lower = {str(kw).strip().lower() for kw in keywords}
    if "shroud" in kw_lower:
        return False
    if "hexproof" in kw_lower and getattr(card, "controller", None) != caster:
        return False
    return True


def _legal_opponent_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) == controller:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by(card, controller):
            continue
        refs.append(str(getattr(card, "ref", getattr(card, "object_id", ""))))
    return tuple(refs)


def _legal_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by(card, controller):
            continue
        refs.append(str(getattr(card, "ref", getattr(card, "object_id", ""))))
    return tuple(refs)


def _deal_damage(card: Any, amount: int) -> int:
    if card is None or amount <= 0:
        return 0
    current = getattr(card, "marked_damage", 0)
    if not isinstance(current, int) or isinstance(current, bool):
        current = 0
    card.marked_damage = current + amount
    return amount


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FlamesOfTheRazeBoarResolveIntent:
    controller: str
    source_ref: str
    target_ref: str


@dataclass(frozen=True, slots=True)
class HomingLightningResolveIntent:
    controller: str
    source_ref: str
    target_ref: str


P2_B7_25_INTENT_TYPES: tuple[type, ...] = (
    FlamesOfTheRazeBoarResolveIntent,
    HomingLightningResolveIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_flames_of_the_raze_boar(
    sink: Any,
    intent: FlamesOfTheRazeBoarResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {FLAMES_OF_THE_RAZE_BOAR_NAME}: {intent.controller!r}"
        )

    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    damaged: list[dict[str, Any]] = []
    ferocious_active = _controller_has_ferocious(sink, intent.controller)
    target_player: str | None = None

    if target_card is not None and getattr(target_card, "zone", None) == "battlefield":
        if getattr(target_card, "controller", None) != intent.controller and _is_creature(sink, target_card):
            target_player = str(getattr(target_card, "controller", ""))
            dealt = _deal_damage(target_card, FLAMES_PRIMARY_DAMAGE)
            damaged.append(
                {
                    "object_id": str(getattr(target_card, "object_id", "")),
                    "ref": str(getattr(target_card, "ref", "")),
                    "controller": target_player,
                    "amount": dealt,
                    "primary": True,
                }
            )
            if ferocious_active and target_player:
                cards = getattr(state, "cards", None) or {}
                for other in cards.values():
                    if getattr(other, "object_id", None) == getattr(target_card, "object_id", None):
                        continue
                    if getattr(other, "zone", None) != "battlefield":
                        continue
                    if getattr(other, "controller", None) != target_player:
                        continue
                    if not _is_creature(sink, other):
                        continue
                    other_dealt = _deal_damage(other, FLAMES_SECONDARY_DAMAGE)
                    damaged.append(
                        {
                            "object_id": str(getattr(other, "object_id", "")),
                            "ref": str(getattr(other, "ref", "")),
                            "controller": target_player,
                            "amount": other_dealt,
                            "primary": False,
                        }
                    )

    details: dict[str, Any] = {
        "card_name": FLAMES_OF_THE_RAZE_BOAR_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_player": target_player,
        "ferocious_active": ferocious_active,
        "damaged": damaged,
        "total_damage_dealt": sum(item["amount"] for item in damaged),
    }
    _ensure_stats_list(pstate, FLAMES_OF_THE_RAZE_BOAR_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        FLAMES_OF_THE_RAZE_BOAR_EVENT,
        f"{FLAMES_OF_THE_RAZE_BOAR_NAME}: damaged {len(damaged)} creature(s) "
        f"(ferocious={ferocious_active}, total={details['total_damage_dealt']})",
        details,
    )
    return intent.controller, details


def _execute_homing_lightning(
    sink: Any,
    intent: HomingLightningResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {HOMING_LIGHTNING_NAME}: {intent.controller!r}"
        )

    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    damaged: list[dict[str, Any]] = []
    matched_name = ""

    if target_card is not None and getattr(target_card, "zone", None) == "battlefield":
        if _is_creature(sink, target_card):
            matched_name = _card_name(sink, target_card)
            norm_name = matched_name.strip().lower()
            dealt = _deal_damage(target_card, HOMING_LIGHTNING_DAMAGE)
            damaged.append(
                {
                    "object_id": str(getattr(target_card, "object_id", "")),
                    "ref": str(getattr(target_card, "ref", "")),
                    "controller": str(getattr(target_card, "controller", "")),
                    "name": matched_name,
                    "amount": dealt,
                    "primary": True,
                }
            )
            # CR 201.2a: an object with no name cannot have the same name as another object.
            if norm_name:
                cards = getattr(state, "cards", None) or {}
                for other in cards.values():
                    if getattr(other, "object_id", None) == getattr(target_card, "object_id", None):
                        continue
                    if getattr(other, "zone", None) != "battlefield":
                        continue
                    if not _is_creature(sink, other):
                        continue
                    if _normalized_card_name(sink, other) != norm_name:
                        continue
                    other_dealt = _deal_damage(other, HOMING_LIGHTNING_DAMAGE)
                    damaged.append(
                        {
                            "object_id": str(getattr(other, "object_id", "")),
                            "ref": str(getattr(other, "ref", "")),
                            "controller": str(getattr(other, "controller", "")),
                            "name": _card_name(sink, other),
                            "amount": other_dealt,
                            "primary": False,
                        }
                    )

    details: dict[str, Any] = {
        "card_name": HOMING_LIGHTNING_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "matched_name": matched_name,
        "damaged": damaged,
        "total_damage_dealt": sum(item["amount"] for item in damaged),
    }
    _ensure_stats_list(pstate, HOMING_LIGHTNING_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        HOMING_LIGHTNING_EVENT,
        f"{HOMING_LIGHTNING_NAME}: damaged {len(damaged)} creature(s) "
        f"(name={matched_name!r}, total={details['total_damage_dealt']})",
        details,
    )
    return intent.controller, details


def execute_p2_b7_25_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FlamesOfTheRazeBoarResolveIntent):
        return _execute_flames_of_the_raze_boar(sink, intent)
    if isinstance(intent, HomingLightningResolveIntent):
        return _execute_homing_lightning(sink, intent)
    raise TypeError(f"Unsupported p2_b7_25 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_25_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_25_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    target_ref = raw_effect.get("target_ref")
    if not target_ref:
        context = getattr(item, "context", None)
        if isinstance(context, Mapping):
            target_ref = context.get("target_ref")
    if isinstance(target_ref, str) and target_ref:
        bound["target_ref"] = target_ref
    return bound
