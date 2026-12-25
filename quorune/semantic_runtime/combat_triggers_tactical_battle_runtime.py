"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-190`` (``p2-b5-10``).

Cards covered:
1. Tactical Officer (``1397e7d5-4aa4-4c8d-8957-845579b775f7``)
   - ``Whenever you attack while creatures you control have total power 8 or
     greater, put a +1/+1 counter on this creature. Untap it.``

2. Battle-Scarred Goblin (``3e765710-e567-4af0-b5f5-7c182649b757``)
   - ``Whenever this creature becomes blocked, it deals 1 damage to each
     creature blocking it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .context import card_has_semantic_capability, SemanticNodeError, shared_require_version_flag

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TACTICAL_OFFICER_ORACLE_ID = "1397e7d5-4aa4-4c8d-8957-845579b775f7"
TACTICAL_OFFICER_NAME = "Tactical Officer"
TACTICAL_OFFICER_CAPABILITY = (
    "trigger.attacks.tactical_officer_total_power_8_counter_untap"
)
TACTICAL_OFFICER_TEMPLATE_ID = "p2-b5-10-tactical-officer-attack-v1"
TACTICAL_OFFICER_OP = "p2_b5_10_tactical_officer"
TACTICAL_OFFICER_HANDLER_ID = "choice.p2_b5_10.tactical_officer.v1"
TACTICAL_OFFICER_EVENT = "p2.b5_10.tactical_officer.resolved"
TACTICAL_OFFICER_POWER_THRESHOLD = 8

BATTLE_SCARRED_GOBLIN_ORACLE_ID = "3e765710-e567-4af0-b5f5-7c182649b757"
BATTLE_SCARRED_GOBLIN_NAME = "Battle-Scarred Goblin"
BATTLE_SCARRED_GOBLIN_CAPABILITY = (
    "trigger.becomes_blocked.battle_scarred_goblin_damage_blockers"
)
BATTLE_SCARRED_GOBLIN_TEMPLATE_ID = "p2-b5-10-battle-scarred-goblin-blocked-v1"
BATTLE_SCARRED_GOBLIN_OP = "p2_b5_10_battle_scarred_goblin"
BATTLE_SCARRED_GOBLIN_HANDLER_ID = "choice.p2_b5_10.battle_scarred_goblin.v1"
BATTLE_SCARRED_GOBLIN_EVENT = "p2.b5_10.battle_scarred_goblin.resolved"
BATTLE_SCARRED_GOBLIN_DAMAGE = 1

P2_B5_10_ORACLE_IDS: dict[str, str] = {
    TACTICAL_OFFICER_NAME: TACTICAL_OFFICER_ORACLE_ID,
    BATTLE_SCARRED_GOBLIN_NAME: BATTLE_SCARRED_GOBLIN_ORACLE_ID,
}

P2_B5_10_OPS: frozenset[str] = frozenset(
    {
        TACTICAL_OFFICER_OP,
        BATTLE_SCARRED_GOBLIN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield


from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .event_logging import log_event_with_defaults
from ..characteristic_evaluation import type_parts
from ..object_query import ObjectQueryResult
from ..public_characteristic_aggregate_model import CONTROLLED_CREATURES_POWER_QUERY
from ..public_characteristic_aggregates import controlled_creature_power_totals


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    if card is None:
        return None
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    for method_name, arg in (
        ("by_oracle_id", getattr(card, "oracle_id", None)),
        ("lookup", getattr(card, "printed_name", None) or ""),
    ):
        if not arg:
            continue
        fn = getattr(db, method_name, None)
        if not callable(fn):
            continue
        try:
            rec = fn(arg)
            if rec is not None:
                return rec
        except Exception:
            continue
    return None


def _is_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = getattr(card, "type_line", None) or ""
    if tl and "creature" in type_parts(tl)[0]:
        return True
    rec = _card_record(host_or_query, card)
    rec_tl = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    return bool(rec_tl) and "creature" in type_parts(rec_tl)[0]


def _card_power(host_or_query: Any, card: Any) -> int:
    """Return effective power (Layer 7c) with graceful fallback."""
    if card is None:
        return 0
    def _parse_int(val: Any) -> int | None:
        if isinstance(val, bool) or val is None:
            return None
        if isinstance(val, int):
            return val
        if isinstance(val, str) and (s := val.strip()).lstrip("-").isdigit() and s not in ("", "-"):
            return int(s)
        return None
    if host_or_query is not None and callable(fn := getattr(host_or_query, "_public_object_query_result", None)):
        try:
            if (v := _parse_int(getattr(fn(card, _maximum_layer=None), "effective_power", None))) is not None:
                return v
        except Exception:
            pass
    base = _parse_int(getattr(card, "power", None))
    if base is None and (rec := _card_record(host_or_query, card)) is not None:
        base = _parse_int(getattr(rec, "power", None))
    total = 0 if base is None else base
    cmap = getattr(card, "counters", None)
    if isinstance(cmap, Mapping):
        total += (_parse_int(cmap.get("+1/+1")) or 0) - (_parse_int(cmap.get("-1/-1")) or 0)
    return total


def _card_toughness(host_or_query: Any, card: Any) -> int:
    """Return effective toughness (Layer 7c) with graceful fallback."""
    query_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(query_fn):
        try:
            row = query_fn(card, _maximum_layer=None)
            eff_t = getattr(row, "effective_toughness", None)
            if eff_t is not None:
                return int(eff_t)
        except Exception:
            pass
    raw = getattr(card, "toughness", None)
    if raw is None:
        rec = _card_record(host_or_query, card)
        raw = getattr(rec, "toughness", None) if rec is not None else None
    base = 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        base = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if text.lstrip("-").isdigit():
            base = int(text)
    counters = getattr(card, "counters", None) or {}
    if isinstance(counters, Mapping):
        plus = counters.get("+1/+1", 0)
        minus = counters.get("-1/-1", 0)
        p_val = int(plus or 0) if not isinstance(plus, bool) else 0
        m_val = int(minus or 0) if not isinstance(minus, bool) else 0
        base += p_val - m_val
    return base


def _card_keywords(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    out: list[str] = []
    rec = _card_record(host_or_query, card)
    if rec is not None:
        rk = getattr(rec, "keywords", None)
        if rk is not None and not isinstance(rk, (str, bytes)):
            out.extend(str(k).strip().lower() for k in rk if k)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("granted_keywords", "keywords"):
            vals = ann.get(key)
            if isinstance(vals, Iterable) and not isinstance(vals, (str, bytes, Mapping)):
                out.extend(str(k).strip().lower() for k in vals if k)
    return frozenset(out)


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    colors: frozenset[str] = frozenset()
    if card is not None and (rec := _card_record(host_or_query, card)) is not None:
        rc = getattr(rec, "colors", None)
        if isinstance(rc, (list, tuple, set, frozenset)):
            colors = frozenset(n for item in rc if (n := str(item).strip().upper()))
    if not colors and card_has_semantic_capability(card, BATTLE_SCARRED_GOBLIN_CAPABILITY):
        return frozenset({"R"})
    return colors


def _color_label_to_code(label: str) -> str:
    mapping = {
        "WHITE": "W",
        "BLUE": "U",
        "BLACK": "B",
        "RED": "R",
        "GREEN": "G",
        "W": "W",
        "U": "U",
        "B": "B",
        "R": "R",
        "G": "G",
    }
    return mapping.get(label.strip().upper(), label.strip().upper())


def _has_protection_from_source(
    host_or_query: Any,
    target: Any,
    source: Any | None,
) -> bool:
    if source is None:
        return False
    target_kws = _card_keywords(host_or_query, target)
    source_colors = _card_colors(host_or_query, source)
    source_is_creature = _is_creature(host_or_query, source)
    for kw in target_kws:
        if not kw.startswith("protection from "):
            continue
        qual = kw[len("protection from "):].strip().lower()
        if qual in ("everything", "all"):
            return True
        if qual in ("creatures", "creature") and source_is_creature:
            return True
        code = _color_label_to_code(qual)
        if code in source_colors:
            return True
    ann = getattr(target, "annotations", None)
    if isinstance(ann, Mapping):
        prot_colors = {
            _color_label_to_code(str(c)) for c in (ann.get("protection_from") or ())
        }
        if prot_colors & source_colors:
            return True
        if "CREATURE" in prot_colors and source_is_creature:
            return True
        if "EVERYTHING" in prot_colors or "ALL" in prot_colors:
            return True
    return False


def _damage_prevented(target: Any) -> bool:
    ann = getattr(target, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("prevent_all_damage", False)):
            return True
        if bool(ann.get("prevent_noncombat_damage", False)):
            return True
    return False


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_event_with_defaults(sink, actor, code, summary, details, revision_mode="next_id", validate_turn_seq=True, default_phase="combat", default_step="declare_blockers")


def _source_ref_from_item(host: Any, item: Any) -> str:
    source_ref = getattr(item, "source_ref", None)
    if source_ref:
        return str(source_ref)
    source_oid = getattr(item, "source_object_id", None)
    if source_oid:
        card = _card_by_object_id_or_ref(host, str(source_oid))
        if card is not None and getattr(card, "ref", None):
            return str(card.ref)
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and ctx.get("source_ref"):
        return str(ctx["source_ref"])
    return ""


# ---------------------------------------------------------------------------
# 1. Tactical Officer helpers & intent
# ---------------------------------------------------------------------------

def total_controlled_creature_power(host_or_query: Any, controller: str) -> int:
    """Return the total effective power (Layer 7c) of creatures controlled by
    ``controller`` on the battlefield.
    """
    if not controller:
        return 0
    cards = getattr(_resolve_state(host_or_query), "cards", None) or {}
    rows = tuple(
        ObjectQueryResult(
            object_id=str(getattr(c, "object_id", oid) or oid),
            ref=str(getattr(c, "ref", "") or ""),
            printed_name=str(getattr(c, "printed_name", "") or ""),
            owner=str(getattr(c, "owner", "") or ""),
            controller=controller,
            zone="battlefield",
            types=("creature",),
            effective_power=int(_card_power(host_or_query, c)),
        )
        for oid, c in cards.items()
        if _on_battlefield(c) and _card_controller(c) == controller and _is_creature(host_or_query, c)
    )
    totals = controlled_creature_power_totals(rows, CONTROLLED_CREATURES_POWER_QUERY)
    return totals[0] if totals is not None else 0


def should_trigger_tactical_officer(
    host_or_query: Any,
    source_ref_or_oid: str,
    attacking_player: str,
) -> bool:
    """Return True iff Tactical Officer is on the battlefield under
    ``attacking_player``'s control and their creatures have total power >= 8.
    """
    card = _card_by_object_id_or_ref(host_or_query, source_ref_or_oid)
    if card is None or not _on_battlefield(card):
        return False
    if _card_controller(card) != attacking_player:
        return False
    return total_controlled_creature_power(host_or_query, attacking_player) >= (
        TACTICAL_OFFICER_POWER_THRESHOLD
    )


@dataclass(frozen=True, slots=True)
class TacticalOfficerIntent:
    """Put a +1/+1 counter on Tactical Officer and untap it.

    Per rulings (2026-10-07), the total-power-8-or-greater condition is checked
    only when attackers are declared, never re-checked on resolution.
    """

    actor: str
    source_ref: str
    power_at_trigger: int | None = None
    condition_met_at_trigger: bool = True


def _execute_tactical_officer(
    sink: Any,
    intent: TacticalOfficerIntent,
) -> tuple[str, dict[str, Any]]:
    card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    details: dict[str, Any] = {
        "card_name": TACTICAL_OFFICER_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "power_at_trigger": intent.power_at_trigger,
        "condition_met_at_trigger": intent.condition_met_at_trigger,
        "counter_added": False,
        "untapped": False,
        "resolved_no_op": False,
    }
    if not intent.condition_met_at_trigger:
        details["resolved_no_op"] = True
        details["reason"] = "condition_not_met_at_trigger"
        _log_event(
            sink,
            intent.actor,
            TACTICAL_OFFICER_EVENT,
            f"{TACTICAL_OFFICER_NAME} did not meet power {TACTICAL_OFFICER_POWER_THRESHOLD}+ at declare attackers",
            details,
        )
        return TACTICAL_OFFICER_EVENT, details

    if card is None or not _on_battlefield(card):
        details["resolved_no_op"] = True
        details["reason"] = "left_battlefield"
        _log_event(
            sink,
            intent.actor,
            TACTICAL_OFFICER_EVENT,
            f"{TACTICAL_OFFICER_NAME} left the battlefield before its trigger resolved",
            details,
        )
        return TACTICAL_OFFICER_EVENT, details

    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        new_count = int(counters.get("+1/+1", 0) or 0) + 1
        counters["+1/+1"] = new_count
        details["counter_added"] = True
        details["plus_one_counters"] = new_count

    was_tapped = bool(getattr(card, "tapped", False))
    details["was_tapped"] = was_tapped
    if was_tapped:
        card.tapped = False
        details["untapped"] = True

    _log_event(
        sink,
        intent.actor,
        TACTICAL_OFFICER_EVENT,
        f"{TACTICAL_OFFICER_NAME} gained a +1/+1 counter and {'untapped' if was_tapped else 'was already untapped'}",
        details,
    )
    return TACTICAL_OFFICER_EVENT, details


# ---------------------------------------------------------------------------
# 2. Battle-Scarred Goblin helpers & intent
# ---------------------------------------------------------------------------

def collect_blocking_creature_refs(
    host_or_query: Any,
    source_ref_or_oid: str,
    explicit_blockers: Any = None,
) -> tuple[str, ...]:
    """Return deduplicated refs of creatures blocking ``source_ref_or_oid``,
    preserving order.
    """
    raw_items: list[str] = []
    if explicit_blockers:
        if isinstance(explicit_blockers, str):
            raw_items.append(explicit_blockers)
        elif isinstance(explicit_blockers, (list, tuple, set)):
            for entry in explicit_blockers:
                if entry:
                    raw_items.append(str(entry))

    state = _resolve_state(host_or_query)
    if not raw_items:
        source_card = _card_by_object_id_or_ref(host_or_query, source_ref_or_oid)
        source_oid = (
            str(getattr(source_card, "object_id", "") or "")
            if source_card is not None
            else source_ref_or_oid
        )
        source_ref = (
            str(getattr(source_card, "ref", "") or "")
            if source_card is not None
            else source_ref_or_oid
        )
        combat = getattr(state, "combat", None)
        blockers_map = getattr(combat, "blockers", None) if combat is not None else None
        if isinstance(blockers_map, Mapping):
            # Support both attacker_oid -> [blocker_oids] and blocker_oid -> attacker_oid.
            matched = False
            for key in (source_oid, source_ref):
                if key and key in blockers_map:
                    val = blockers_map[key]
                    if isinstance(val, (list, tuple, set)):
                        for b in val:
                            if b:
                                raw_items.append(str(b))
                        matched = True
                    elif isinstance(val, str) and val:
                        raw_items.append(val)
                        matched = True
            if not matched:
                for b_id, att_id in blockers_map.items():
                    if isinstance(att_id, str) and att_id in (source_oid, source_ref):
                        raw_items.append(str(b_id))

    result: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        card = _card_by_object_id_or_ref(host_or_query, item)
        ref = str(getattr(card, "ref", "") or "") if card is not None else item
        if ref and ref not in seen:
            seen.add(ref)
            result.append(ref)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class BattleScarredGoblinIntent:
    """Deal 1 damage from Battle-Scarred Goblin to each creature blocking it.

    Per rulings (2023-06-16):
    - Triggers only once regardless of how many creatures block it.
    - Deals damage before combat damage.
    - Even if all blocking creatures are destroyed, Battle-Scarred Goblin
      remains blocked (does not become unblocked).
    """

    actor: str
    source_ref: str
    blocker_refs: tuple[str, ...] = ()
    damage_amount: int = BATTLE_SCARRED_GOBLIN_DAMAGE


def _execute_battle_scarred_goblin(
    sink: Any,
    intent: BattleScarredGoblinIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_kws = _card_keywords(sink, source) if source is not None else frozenset()
    has_deathtouch = "deathtouch" in source_kws
    has_lifelink = "lifelink" in source_kws
    has_wither = "wither" in source_kws
    has_infect = "infect" in source_kws

    damaged: list[dict[str, Any]] = []
    prevented: list[str] = []
    skipped: list[dict[str, str]] = []
    total_dealt = 0

    for ref in intent.blocker_refs:
        target = _card_by_ref(sink, ref)
        if target is None or not _on_battlefield(target):
            skipped.append({"ref": ref, "reason": "not_on_battlefield"})
            continue
        if not _is_creature(sink, target):
            skipped.append({"ref": ref, "reason": "not_a_creature"})
            continue
        if _has_protection_from_source(sink, target, source):
            prevented.append(ref)
            continue
        if _damage_prevented(target):
            prevented.append(ref)
            continue

        amount = max(0, int(intent.damage_amount))
        if amount == 0:
            continue

        if has_wither or has_infect:
            counters = getattr(target, "counters", None)
            if isinstance(counters, dict):
                counters["-1/-1"] = int(counters.get("-1/-1", 0) or 0) + amount
        else:
            current_marked = int(getattr(target, "marked_damage", 0) or 0)
            target.marked_damage = current_marked + amount

        total_dealt += amount
        toughness = _card_toughness(sink, target)
        lethal = (
            (has_deathtouch and amount > 0)
            or (int(getattr(target, "marked_damage", 0) or 0) >= toughness and toughness > 0)
            or (toughness <= 0 and (has_wither or has_infect))
        )
        damaged.append(
            {
                "ref": ref,
                "name": getattr(target, "printed_name", ref),
                "damage": amount,
                "marked_damage": int(getattr(target, "marked_damage", 0) or 0),
                "deathtouch": has_deathtouch,
                "wither_or_infect": has_wither or has_infect,
                "lethal": lethal,
            }
        )

    if has_lifelink and total_dealt > 0:
        players = getattr(state, "players", None) or {}
        controller_state = players.get(intent.actor)
        if controller_state is not None and hasattr(controller_state, "life"):
            controller_state.life = int(controller_state.life) + total_dealt

    # CR 509.1h: Battle-Scarred Goblin remains blocked even if every blocker
    # takes lethal damage and is destroyed before combat damage.
    details: dict[str, Any] = {
        "card_name": BATTLE_SCARRED_GOBLIN_NAME,
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "blocker_refs": list(intent.blocker_refs),
        "damaged": damaged,
        "prevented": prevented,
        "skipped": skipped,
        "total_damage_dealt": total_dealt,
        "lifelink_gained": total_dealt if has_lifelink else 0,
        "remains_blocked": bool(intent.blocker_refs),
    }
    _log_event(
        sink,
        intent.actor,
        BATTLE_SCARRED_GOBLIN_EVENT,
        f"{BATTLE_SCARRED_GOBLIN_NAME} dealt {total_dealt} damage across {len(damaged)} blocking creature(s)",
        details,
    )
    return BATTLE_SCARRED_GOBLIN_EVENT, details


# ---------------------------------------------------------------------------
# Stack effect binder & intent dispatcher
# ---------------------------------------------------------------------------

def bind_p2_b5_10_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_10_OPS:
        return None
    shared_require_version_flag(raw_effect, "p2_b5_10_version", op, repr_op=True)

    bound = dict(raw_effect)
    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = actor
    source_ref = str(
        raw_effect.get("_source_ref")
        or _source_ref_from_item(host, item)
        or ""
    )
    bound["_source_ref"] = source_ref
    ctx = getattr(item, "context", None) if item is not None else None

    if op == TACTICAL_OFFICER_OP:
        power_at_trigger: int | None = None
        if raw_effect.get("power_at_trigger") is not None:
            power_at_trigger = int(raw_effect["power_at_trigger"])
        elif isinstance(ctx, Mapping) and ctx.get("total_power_at_trigger") is not None:
            power_at_trigger = int(ctx["total_power_at_trigger"])
        elif isinstance(ctx, Mapping) and ctx.get("power_at_trigger") is not None:
            power_at_trigger = int(ctx["power_at_trigger"])
        if power_at_trigger is not None:
            bound["power_at_trigger"] = power_at_trigger
            bound["condition_met_at_trigger"] = (
                power_at_trigger >= TACTICAL_OFFICER_POWER_THRESHOLD
            )
        elif "condition_met_at_trigger" in raw_effect:
            bound["condition_met_at_trigger"] = bool(raw_effect["condition_met_at_trigger"])
        else:
            bound["condition_met_at_trigger"] = True
        return bound

    if op == BATTLE_SCARRED_GOBLIN_OP:
        explicit = (
            raw_effect.get("blocker_refs")
            or (ctx.get("blocker_refs") if isinstance(ctx, Mapping) else None)
            or (ctx.get("blocking_creature_refs") if isinstance(ctx, Mapping) else None)
            or (ctx.get("blockers") if isinstance(ctx, Mapping) else None)
        )
        blocker_refs = collect_blocking_creature_refs(host, source_ref, explicit)
        bound["blocker_refs"] = list(blocker_refs)
        return bound

    return None


P2_B5_10_INTENT_TYPES: tuple[type, ...] = (
    TacticalOfficerIntent,
    BattleScarredGoblinIntent,
)


def execute_p2_b5_10_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TacticalOfficerIntent):
        return _execute_tactical_officer(sink, intent)
    if isinstance(intent, BattleScarredGoblinIntent):
        return _execute_battle_scarred_goblin(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_10 intent: {type(intent).__name__}")
