"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-208`` (``p2-b5-28``).

Cards covered:
1. Grim Reaper, Lethal Legionnaire (``edf429a8-6a4d-4d2a-b0ca-c0c72a0698a3``)
   - ``Whenever Grim Reaper attacks, you may pay {3}{B}. When you do, return
     target creature card from your graveyard to the battlefield tapped and
     attacking with a finality counter on it.``

2. Hulk's Thunderclap (``e377059d-a918-462f-920a-6b062bd5fcfd``)
   - ``As an additional cost to cast this spell, you may behold a Gamma
     creature.``
   - ``Target creature you control deals damage equal to its power to another
     target creature. If this spell's additional cost was paid, destroy target
     noncreature artifact or noncreature enchantment.``

``quorune.rules.behold_additional_cost`` is lazy-imported inside functions to
avoid circular imports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GRIM_REAPER_ORACLE_ID = "edf429a8-6a4d-4d2a-b0ca-c0c72a0698a3"
GRIM_REAPER_NAME = "Grim Reaper, Lethal Legionnaire"
GRIM_REAPER_MANA_COST = "{3}{B}"
GRIM_REAPER_TEMPLATE_ID = "p2-b5-28-grim-reaper-attacks-v1"
GRIM_REAPER_OP = "p2_b5_28_grim_reaper_attacks"
GRIM_REAPER_HANDLER_ID = "choice.p2_b5_28.grim_reaper_attacks.v1"
GRIM_REAPER_CAPABILITY = (
    "trigger.attacks.optional_pay_reanimate_tapped_attacking_finality"
)
GRIM_REAPER_EVENT_DECLINED = "p2.b5_28.grim_reaper.declined"
GRIM_REAPER_EVENT_CANNOT_PAY = "p2.b5_28.grim_reaper.cannot_pay"
GRIM_REAPER_EVENT_RESOLVED = "p2.b5_28.grim_reaper.reanimated"

HULKS_THUNDERCLAP_ORACLE_ID = "e377059d-a918-462f-920a-6b062bd5fcfd"
HULKS_THUNDERCLAP_NAME = "Hulk's Thunderclap"
HULKS_THUNDERCLAP_BEHOLD_SUBTYPE = "Gamma"
HULKS_THUNDERCLAP_BEHOLD_TEMPLATE_ID = "p2-b5-28-hulks-thunderclap-behold-v1"
HULKS_THUNDERCLAP_TEMPLATE_ID = "p2-b5-28-hulks-thunderclap-v1"
HULKS_THUNDERCLAP_BEHOLD_OP = "p2_b5_28_hulks_thunderclap_behold"
HULKS_THUNDERCLAP_OP = "p2_b5_28_hulks_thunderclap"
HULKS_THUNDERCLAP_BEHOLD_HANDLER_ID = "choice.p2_b5_28.hulks_thunderclap_behold.v1"
HULKS_THUNDERCLAP_HANDLER_ID = "choice.p2_b5_28.hulks_thunderclap.v1"
HULKS_THUNDERCLAP_CAPABILITY = (
    "spell.hulks_thunderclap.bite_conditional_destroy_noncreature_art_ench"
)
BEHOLD_COST_CAPABILITY = "casting.additional_cost.fixed_behold"
HULKS_THUNDERCLAP_BEHOLD_STATS_KEY = "p2_b5_28_hulks_thunderclap_behold"
HULKS_THUNDERCLAP_EVENT_BEHOLD = "p2.b5_28.hulks_thunderclap.behold"
HULKS_THUNDERCLAP_EVENT_DAMAGE = "p2.b5_28.hulks_thunderclap.damage"
HULKS_THUNDERCLAP_EVENT_DESTROYED = "p2.b5_28.hulks_thunderclap.destroyed"

P2_B5_28_ORACLE_IDS: dict[str, str] = {
    GRIM_REAPER_NAME: GRIM_REAPER_ORACLE_ID,
    HULKS_THUNDERCLAP_NAME: HULKS_THUNDERCLAP_ORACLE_ID,
}

P2_B5_28_OPS: frozenset[str] = frozenset(
    {
        GRIM_REAPER_OP,
        HULKS_THUNDERCLAP_BEHOLD_OP,
        HULKS_THUNDERCLAP_OP,
    }
)


# ---------------------------------------------------------------------------
# Lazy behold helper
# ---------------------------------------------------------------------------

def build_hulks_thunderclap_behold_cost() -> Any:
    """Construct the canonical FixedBeholdAdditionalCost('gamma') lazily."""
    from ..creature_subtypes import canonical_creature_subtype
    from ..rules.behold_additional_cost import FixedBeholdAdditionalCost

    return FixedBeholdAdditionalCost(
        subtype=canonical_creature_subtype(HULKS_THUNDERCLAP_BEHOLD_SUBTYPE)
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_type_line(card: Any, host_or_query: Any = None) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    db = getattr(host_or_query, "card_db", None)
    if db is None:
        engine = getattr(host_or_query, "engine", None)
        db = getattr(engine, "card_db", None)
    if db is not None:
        oid = getattr(card, "oracle_id", None)
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        rec = None
        if oid and hasattr(db, "get_by_oracle_id"):
            rec = db.get_by_oracle_id(oid)
        if rec is None and name and hasattr(db, "lookup"):
            try:
                rec = db.lookup(name)
            except Exception:
                rec = None
        if rec is not None:
            rec_tl = getattr(rec, "type_line", None)
            if isinstance(rec_tl, str) and rec_tl:
                return rec_tl
    return ""


def _card_parts(card: Any, host_or_query: Any = None) -> tuple[set[str], set[str], set[str]]:
    types, subtypes, supertypes = type_parts(_card_type_line(card, host_or_query))
    return set(types), set(subtypes), set(supertypes)


def is_creature_card(card: Any, host_or_query: Any = None) -> bool:
    types, _subtypes, _supertypes = _card_parts(card, host_or_query)
    return "creature" in types


def is_gamma_creature(card: Any, host_or_query: Any = None) -> bool:
    types, subtypes, _supertypes = _card_parts(card, host_or_query)
    return "creature" in types and "gamma" in subtypes


def is_noncreature_artifact_or_enchantment(card: Any, host_or_query: Any = None) -> bool:
    types, _subtypes, _supertypes = _card_parts(card, host_or_query)
    return ("artifact" in types or "enchantment" in types) and "creature" not in types


def _iter_zone_cards(host_or_query: Any, seat: str, zone: str) -> list[Any]:
    state = _resolve_state(host_or_query)
    player = state.players.get(seat)
    if player is None:
        return []
    oids = list(player.zones.get(zone, ()))
    cards: list[Any] = []
    for oid in oids:
        card = state.cards.get(oid)
        if card is not None:
            cards.append(card)
    return cards


def legal_graveyard_creatures(host_or_query: Any, actor: str) -> tuple[str, ...]:
    return tuple(
        card.ref
        for card in _iter_zone_cards(host_or_query, actor, "graveyard")
        if is_creature_card(card, host_or_query)
    )


def legal_controlled_creatures(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for player in state.players.values():
        for oid in player.zones.get("battlefield", ()):
            card = state.cards.get(oid)
            if card is None:
                continue
            controller = card.controller or card.owner
            if controller == actor and is_creature_card(card, host_or_query):
                refs.append(card.ref)
    return tuple(refs)


def legal_battlefield_creatures(
    host_or_query: Any, *, exclude_ref: str | None = None
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for player in state.players.values():
        for oid in player.zones.get("battlefield", ()):
            card = state.cards.get(oid)
            if card is None or (exclude_ref and card.ref == exclude_ref):
                continue
            if is_creature_card(card, host_or_query):
                refs.append(card.ref)
    return tuple(refs)


def legal_noncreature_art_or_ench(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for player in state.players.values():
        for oid in player.zones.get("battlefield", ()):
            card = state.cards.get(oid)
            if card is None:
                continue
            if is_noncreature_artifact_or_enchantment(card, host_or_query):
                refs.append(card.ref)
    return tuple(refs)


def legal_gamma_behold_candidates(
    host_or_query: Any, actor: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(battlefield_gamma_refs, hand_gamma_refs)`` controlled/owned by ``actor``."""
    state = _resolve_state(host_or_query)
    bf_refs: list[str] = []
    for player in state.players.values():
        for oid in player.zones.get("battlefield", ()):
            card = state.cards.get(oid)
            if card is None:
                continue
            controller = card.controller or card.owner
            if controller == actor and is_gamma_creature(card, host_or_query):
                bf_refs.append(card.ref)
    hand_refs = tuple(
        card.ref
        for card in _iter_zone_cards(host_or_query, actor, "hand")
        if is_gamma_creature(card, host_or_query)
    )
    return tuple(bf_refs), hand_refs


def get_effective_creature_power(host_or_query: Any, card: Any) -> int:
    for holder in (host_or_query, getattr(host_or_query, "engine", None)):
        fn = getattr(holder, "effective_power", None)
        if callable(fn):
            try:
                val = fn(card.object_id, _maximum_layer=None)
                if isinstance(val, int) and not isinstance(val, bool):
                    return val
            except TypeError:
                try:
                    val = fn(card.object_id)
                    if isinstance(val, int) and not isinstance(val, bool):
                        return val
                except Exception:
                    pass
            except Exception:
                pass
    raw = getattr(card, "power", None)
    if raw is None:
        db = getattr(host_or_query, "card_db", None)
        if db is None:
            engine = getattr(host_or_query, "engine", None)
            db = getattr(engine, "card_db", None)
        if db is not None:
            oid = getattr(card, "oracle_id", None)
            name = getattr(card, "printed_name", None) or getattr(card, "name", None)
            rec = None
            if oid and hasattr(db, "get_by_oracle_id"):
                rec = db.get_by_oracle_id(oid)
            if rec is None and name and hasattr(db, "lookup"):
                try:
                    rec = db.lookup(name)
                except Exception:
                    rec = None
            if rec is not None:
                raw = getattr(rec, "power", None)
    base = 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        base = raw
    elif isinstance(raw, str):
        try:
            base = int(raw)
        except ValueError:
            base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _get_behold_rider(host_or_query: Any, actor: str, stack_ref: str) -> dict[str, Any] | None:
    state = _resolve_state(host_or_query)
    player = state.players.get(actor)
    if player is None:
        return None
    stats = getattr(player, "stats", None)
    if not isinstance(stats, Mapping):
        return None
    riders = stats.get(HULKS_THUNDERCLAP_BEHOLD_STATS_KEY)
    if not isinstance(riders, Mapping):
        return None
    entry = riders.get(stack_ref)
    return dict(entry) if isinstance(entry, Mapping) else None


def _store_behold_rider(
    sink: Any, actor: str, stack_ref: str, payload: Mapping[str, Any]
) -> None:
    state = _resolve_state(sink)
    player = state.players.get(actor)
    if player is None:
        return
    riders = player.stats.setdefault(HULKS_THUNDERCLAP_BEHOLD_STATS_KEY, {})
    riders[stack_ref] = dict(payload)


def _clear_behold_rider(sink: Any, actor: str, stack_ref: str) -> None:
    state = _resolve_state(sink)
    player = state.players.get(actor)
    if player is None:
        return
    riders = player.stats.get(HULKS_THUNDERCLAP_BEHOLD_STATS_KEY)
    if isinstance(riders, dict):
        riders.pop(stack_ref, None)


def _pay_mana_cost(sink: Any, actor: str, mana_cost: str) -> bool:
    """Attempt to pay ``{3}{B}`` (or generic+colored) from ``actor``'s mana pool."""
    state = _resolve_state(sink)
    player = state.players.get(actor)
    if player is None:
        return False
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, dict):
        return False

    # Parse simple {3}{B} style symbols
    symbols: list[str] = []
    i = 0
    while i < len(mana_cost):
        if mana_cost[i] == "{":
            end = mana_cost.find("}", i + 1)
            if end == -1:
                return False
            symbols.append(mana_cost[i + 1 : end].upper())
            i = end + 1
        else:
            i += 1

    generic = 0
    colored: list[str] = []
    for sym in symbols:
        if sym.isdigit():
            generic += int(sym)
        else:
            colored.append(sym)

    available = {k.upper(): int(v) for k, v in pool.items() if int(v) > 0}
    for color in colored:
        if available.get(color, 0) < 1:
            return False
        available[color] -= 1

    total_left = sum(available.values())
    if total_left < generic:
        return False

    # Deduct colored first, then colorless 'C', then remaining colors
    remaining = generic
    deduct_order = ["C"] + sorted(k for k in available if k != "C")
    for color in deduct_order:
        if remaining <= 0:
            break
        take = min(available.get(color, 0), remaining)
        available[color] -= take
        remaining -= take

    # Write back preserving original key casing where present
    orig_keys = {k.upper(): k for k in pool}
    for upper_k, new_val in available.items():
        pool[orig_keys.get(upper_k, upper_k)] = new_val
    return True


def _mark_attacking(state: Any, card: Any, defender_seat: str | None) -> None:
    """Attach a reanimated creature to active combat as attacking (CR 508.4)."""
    combat = getattr(state, "combat", None)
    if combat is None:
        return
    attackers = getattr(combat, "attackers", None)
    if isinstance(attackers, list):
        if card.object_id not in attackers:
            attackers.append(card.object_id)
    elif isinstance(attackers, set):
        attackers.add(card.object_id)
    elif isinstance(attackers, dict):
        attackers[card.object_id] = defender_seat

    attacker_defenders = getattr(combat, "attacker_defenders", None)
    if isinstance(attacker_defenders, dict) and defender_seat:
        attacker_defenders[card.object_id] = defender_seat


def _default_defender_seat(state: Any, actor: str) -> str | None:
    combat = getattr(state, "combat", None)
    if combat is not None:
        for attr in ("defending_player", "defender"):
            seat = getattr(combat, attr, None)
            if isinstance(seat, str) and seat and seat != actor:
                return seat
        attacker_defenders = getattr(combat, "attacker_defenders", None)
        if isinstance(attacker_defenders, Mapping):
            for seat in attacker_defenders.values():
                if isinstance(seat, str) and seat and seat != actor:
                    return seat
    for seat in getattr(state, "turn_order", ()):
        if seat != actor:
            return seat
    return None


# ---------------------------------------------------------------------------
# 1. Grim Reaper, Lethal Legionnaire
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GrimReaperReanimateIntent:
    actor: str
    stack_ref: str
    source_ref: str
    card_ref: str | None
    expected_logical_object_id: str | None
    pay_mana: bool = False
    mana_cost: str = GRIM_REAPER_MANA_COST
    counter: str = "finality"
    already_paid: bool = False
    defender_seat: str | None = None
    reason: str = "p2.b5_28.grim_reaper"

    def __post_init__(self) -> None:
        if not self.actor or not self.stack_ref or not self.source_ref:
            raise SemanticNodeError(
                "GrimReaperReanimateIntent requires nonempty actor, stack_ref, and source_ref"
            )
        if self.counter != "finality":
            raise SemanticNodeError("Grim Reaper reanimate counter must be 'finality'")


def execute_grim_reaper_reanimate_intent(
    sink: Any, intent: GrimReaperReanimateIntent
) -> str | None:
    """Optionally pay {3}{B} and return target creature card tapped and attacking with a finality counter."""
    from ..entry_counter_model import EffectEntryCounter
    from .intents import ZoneMoveIntent

    state = _resolve_state(sink)
    if not intent.pay_mana or not intent.card_ref:
        sink._log(
            intent.actor,
            GRIM_REAPER_EVENT_DECLINED,
            "Declined Grim Reaper optional payment.",
            {"stack_ref": intent.stack_ref, "source_ref": intent.source_ref},
        )
        return None

    if not intent.already_paid and not _pay_mana_cost(sink, intent.actor, intent.mana_cost):
        sink._log(
            intent.actor,
            GRIM_REAPER_EVENT_CANNOT_PAY,
            f"Cannot pay {intent.mana_cost} for Grim Reaper.",
            {
                "stack_ref": intent.stack_ref,
                "source_ref": intent.source_ref,
                "mana_cost": intent.mana_cost,
            },
        )
        return None

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"graveyard"})
    if card is None or card.owner != intent.actor:
        return None
    if (
        intent.expected_logical_object_id is not None
        and getattr(card, "logical_object_id", None) != intent.expected_logical_object_id
    ):
        return None
    if not is_creature_card(card, sink):
        return None

    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="tapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
        effect_entry_counters=(
            EffectEntryCounter(intent.counter, 1, intent.actor, intent.stack_ref, "122.6a"),
        ),
    )
    sink.move_object_intent(zone_intent)

    # Ensure tapped + finality counter state if moved via fallback/minimal test harness
    moved = state.cards.get(card.object_id)
    if moved is not None and moved.zone == "battlefield":
        moved.tapped = True
        if int((getattr(moved, "counters", None) or {}).get("finality", 0) or 0) < 1:
            moved.counters["finality"] = 1
        defender = intent.defender_seat or _default_defender_seat(state, intent.actor)
        _mark_attacking(state, moved, defender)
        sink._log(
            intent.actor,
            GRIM_REAPER_EVENT_RESOLVED,
            "Returned creature tapped and attacking with a finality counter.",
            {
                "stack_ref": intent.stack_ref,
                "source_ref": intent.source_ref,
                "card_ref": intent.card_ref,
                "mana_cost": intent.mana_cost,
                "counter": intent.counter,
                "tapped": True,
                "attacking": True,
                "defender_seat": defender,
            },
        )
        return intent.card_ref
    return None


# ---------------------------------------------------------------------------
# 2. Hulk's Thunderclap
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HulksThunderclapBeholdIntent:
    actor: str
    stack_ref: str
    beheld_ref: str | None = None
    beheld_zone: str | None = None
    subtype: str = HULKS_THUNDERCLAP_BEHOLD_SUBTYPE
    reason: str = "p2.b5_28.hulks_thunderclap_behold"

    def __post_init__(self) -> None:
        if not self.actor or not self.stack_ref:
            raise SemanticNodeError(
                "HulksThunderclapBeholdIntent requires nonempty actor and stack_ref"
            )
        if self.beheld_ref is not None and self.beheld_zone not in {"battlefield", "hand"}:
            raise SemanticNodeError(
                "beheld_zone must be 'battlefield' or 'hand' when beheld_ref is provided"
            )


def execute_hulks_thunderclap_behold_intent(
    sink: Any, intent: HulksThunderclapBeholdIntent
) -> dict[str, Any]:
    """Validate and record optional Gamma behold additional cost (CR 701.4)."""
    behold_cost = build_hulks_thunderclap_behold_cost()
    paid = False
    beheld_ref: str | None = None
    beheld_zone: str | None = None

    if intent.beheld_ref and intent.beheld_zone in {"battlefield", "hand"}:
        card = sink._resolve_object(
            intent.actor, intent.beheld_ref, zones={intent.beheld_zone}
        )
        if card is not None and is_gamma_creature(card, sink):
            if intent.beheld_zone == "battlefield":
                owner_ok = (card.controller or card.owner) == intent.actor
            else:
                owner_ok = card.owner == intent.actor
            if owner_ok:
                paid = True
                beheld_ref = intent.beheld_ref
                beheld_zone = intent.beheld_zone

    record = {
        "paid": paid,
        "subtype": behold_cost.subtype,
        "beheld_ref": beheld_ref,
        "beheld_zone": beheld_zone,
        "revealed": bool(paid and beheld_zone == "hand"),
    }
    _store_behold_rider(sink, intent.actor, intent.stack_ref, record)
    sink._log(
        intent.actor,
        HULKS_THUNDERCLAP_EVENT_BEHOLD,
        (
            f"Beheld a {behold_cost.subtype} creature from {beheld_zone}."
            if paid
            else f"Declined to behold a {behold_cost.subtype} creature."
        ),
        {
            "stack_ref": intent.stack_ref,
            **record,
        },
    )
    return record


@dataclass(frozen=True, slots=True)
class HulksThunderclapResolveIntent:
    actor: str
    stack_ref: str
    source_creature_ref: str | None
    target_creature_ref: str | None
    behold_paid: bool = False
    destroy_target_ref: str | None = None
    reason: str = "p2.b5_28.hulks_thunderclap"

    def __post_init__(self) -> None:
        if not self.actor or not self.stack_ref:
            raise SemanticNodeError(
                "HulksThunderclapResolveIntent requires nonempty actor and stack_ref"
            )
        if (
            self.source_creature_ref
            and self.target_creature_ref
            and self.source_creature_ref == self.target_creature_ref
        ):
            raise SemanticNodeError(
                "Hulk's Thunderclap requires two distinct target creatures"
            )


def execute_hulks_thunderclap_resolve_intent(
    sink: Any, intent: HulksThunderclapResolveIntent
) -> dict[str, Any]:
    """Execute bite damage and optional noncreature artifact/enchantment destruction."""
    from .intents import ZoneMoveIntent

    state = _resolve_state(sink)
    rider = _get_behold_rider(sink, intent.actor, intent.stack_ref)
    behold_paid = bool(intent.behold_paid or (rider and rider.get("paid")))

    damage_dealt = 0
    destroyed_ref: str | None = None

    if intent.source_creature_ref and intent.target_creature_ref:
        src = sink._resolve_object(
            intent.actor, intent.source_creature_ref, zones={"battlefield"}
        )
        dst = sink._resolve_object(
            intent.actor, intent.target_creature_ref, zones={"battlefield"}
        )
        src_valid = (
            src is not None
            and (src.controller or src.owner) == intent.actor
            and is_creature_card(src, sink)
        )
        dst_valid = (
            dst is not None
            and src is not None
            and dst.object_id != src.object_id
            and is_creature_card(dst, sink)
        )
        if src_valid and dst_valid:
            power = get_effective_creature_power(sink, src)
            if power > 0:
                damage_dealt = power
                dst.marked_damage = int(getattr(dst, "marked_damage", 0) or 0) + damage_dealt
                sink._log(
                    intent.actor,
                    HULKS_THUNDERCLAP_EVENT_DAMAGE,
                    f"{src.printed_name} deals {damage_dealt} damage to {dst.printed_name}.",
                    {
                        "stack_ref": intent.stack_ref,
                        "source_ref": intent.source_creature_ref,
                        "target_ref": intent.target_creature_ref,
                        "damage": damage_dealt,
                    },
                )

    if behold_paid and intent.destroy_target_ref:
        target = sink._resolve_object(
            intent.actor, intent.destroy_target_ref, zones={"battlefield"}
        )
        if target is not None and is_noncreature_artifact_or_enchantment(target, sink):
            zone_intent = ZoneMoveIntent(
                actor=intent.actor,
                object_ref=intent.destroy_target_ref,
                expected_zones=("battlefield",),
                destination="graveyard",
                reason="destroy",
                optional_if_missing=True,
                expected_zone_change_counter=target.zone_change_counter,
            )
            sink.move_object_intent(zone_intent)
            moved = state.cards.get(target.object_id)
            if moved is not None and moved.zone == "graveyard":
                destroyed_ref = intent.destroy_target_ref
                sink._log(
                    intent.actor,
                    HULKS_THUNDERCLAP_EVENT_DESTROYED,
                    f"Destroyed {target.printed_name}.",
                    {
                        "stack_ref": intent.stack_ref,
                        "destroyed_ref": destroyed_ref,
                    },
                )

    _clear_behold_rider(sink, intent.actor, intent.stack_ref)
    return {
        "damage_dealt": damage_dealt,
        "behold_paid": behold_paid,
        "destroyed_ref": destroyed_ref,
    }


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B5_28_INTENT_TYPES = (
    GrimReaperReanimateIntent,
    HulksThunderclapBeholdIntent,
    HulksThunderclapResolveIntent,
)


def execute_p2_b5_28_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GrimReaperReanimateIntent):
        return intent.actor, execute_grim_reaper_reanimate_intent(sink, intent)
    if isinstance(intent, HulksThunderclapBeholdIntent):
        return intent.actor, execute_hulks_thunderclap_behold_intent(sink, intent)
    if isinstance(intent, HulksThunderclapResolveIntent):
        return intent.actor, execute_hulks_thunderclap_resolve_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b5_28 intent {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_28_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_28_OPS:
        return None
    bound = dict(raw_effect)
    bound.setdefault("player", item.controller)
    bound.setdefault("stack_ref", item.ref)
    if op == GRIM_REAPER_OP:
        bound.setdefault("mana_cost", GRIM_REAPER_MANA_COST)
        bound.setdefault("counter", "finality")
        if getattr(item, "source_object_id", None) is not None:
            state = _resolve_state(host)
            src_card = state.cards.get(item.source_object_id)
            if src_card is not None:
                bound.setdefault("source_ref", src_card.ref)
        return bound
    if op == HULKS_THUNDERCLAP_BEHOLD_OP:
        bound.setdefault("subtype", HULKS_THUNDERCLAP_BEHOLD_SUBTYPE)
        return bound
    if op == HULKS_THUNDERCLAP_OP:
        bound.setdefault("subtype", HULKS_THUNDERCLAP_BEHOLD_SUBTYPE)
        rider = _get_behold_rider(host, item.controller, item.ref)
        if rider is not None:
            bound.setdefault("behold_paid", bool(rider.get("paid")))
        return bound
    return None


__all__ = [
    "BEHOLD_COST_CAPABILITY",
    "GRIM_REAPER_CAPABILITY",
    "GRIM_REAPER_EVENT_CANNOT_PAY",
    "GRIM_REAPER_EVENT_DECLINED",
    "GRIM_REAPER_EVENT_RESOLVED",
    "GRIM_REAPER_HANDLER_ID",
    "GRIM_REAPER_MANA_COST",
    "GRIM_REAPER_NAME",
    "GRIM_REAPER_OP",
    "GRIM_REAPER_ORACLE_ID",
    "GRIM_REAPER_TEMPLATE_ID",
    "GrimReaperReanimateIntent",
    "HULKS_THUNDERCLAP_BEHOLD_HANDLER_ID",
    "HULKS_THUNDERCLAP_BEHOLD_OP",
    "HULKS_THUNDERCLAP_BEHOLD_STATS_KEY",
    "HULKS_THUNDERCLAP_BEHOLD_SUBTYPE",
    "HULKS_THUNDERCLAP_BEHOLD_TEMPLATE_ID",
    "HULKS_THUNDERCLAP_CAPABILITY",
    "HULKS_THUNDERCLAP_EVENT_BEHOLD",
    "HULKS_THUNDERCLAP_EVENT_DAMAGE",
    "HULKS_THUNDERCLAP_EVENT_DESTROYED",
    "HULKS_THUNDERCLAP_HANDLER_ID",
    "HULKS_THUNDERCLAP_NAME",
    "HULKS_THUNDERCLAP_OP",
    "HULKS_THUNDERCLAP_ORACLE_ID",
    "HULKS_THUNDERCLAP_TEMPLATE_ID",
    "HulksThunderclapBeholdIntent",
    "HulksThunderclapResolveIntent",
    "P2_B5_28_INTENT_TYPES",
    "P2_B5_28_OPS",
    "P2_B5_28_ORACLE_IDS",
    "bind_p2_b5_28_effect",
    "build_hulks_thunderclap_behold_cost",
    "execute_grim_reaper_reanimate_intent",
    "execute_hulks_thunderclap_behold_intent",
    "execute_hulks_thunderclap_resolve_intent",
    "execute_p2_b5_28_intent",
    "get_effective_creature_power",
    "is_creature_card",
    "is_gamma_creature",
    "is_noncreature_artifact_or_enchantment",
    "legal_battlefield_creatures",
    "legal_controlled_creatures",
    "legal_gamma_behold_candidates",
    "legal_graveyard_creatures",
    "legal_noncreature_art_or_ench",
]
