"""Consolidated P2 Stage B runtime module: tokens_counters_12_runtime.

Bundles: p2_b2_53_runtime, p2_b6_29_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
def _find_resolving_stack_item(sink: Any, stack_ref: str) -> Any | None:
    """Locate the resolving stack item by ref, scanning top-down."""
    for candidate in reversed(sink.state.stack):
        if candidate.ref == stack_ref:
            return candidate
    return None
from ..replacement.immutable import FrozenMap
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_232dc343 as _card_record_for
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
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_09d7b894 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event
from .semantic_runtime_helpers_01 import shared_is_in_game_player_22edccac as _is_in_game_player
from .semantic_runtime_helpers_01 import shared_is_battlefield_permanent_dba5647e as _is_battlefield_permanent


# === p2_b2_53_runtime ===
# ---------------------------------------------------------------------------
# Constants: Sierra, Nuka's Biggest Fan (p2-b2-53)
# ---------------------------------------------------------------------------

SIERRA_NAME = "Sierra, Nuka's Biggest Fan"
SIERRA_ORACLE_ID = "e4fb15b6-02bb-4923-953a-69784ca780b8"
SIERRA_ORACLE_TEXT_HASH = "a3cd3d429ceeb786733e773d1c611b240f7507a29ecb5e293b891fe8636d5c07"

SIERRA_COMBAT_TEMPLATE_ID = "p2-b2-53-sierra-combat-damage-v1"
SIERRA_COMBAT_CAPABILITY = "trigger.combat_damage.sierra_quest_food"
SIERRA_COMBAT_OP = "p2_b2_53_sierra_combat_damage"
SIERRA_COMBAT_HANDLER_ID = "p2.b2_53.sierra_combat_damage.v1"
SIERRA_COMBAT_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)

SIERRA_FOOD_SAC_TEMPLATE_ID = "p2-b2-53-sierra-food-sacrifice-pump-v1"
SIERRA_FOOD_SAC_CAPABILITY = "trigger.sacrifice_food.sierra_quest_pump"
SIERRA_FOOD_SAC_OP = "p2_b2_53_sierra_food_sacrifice_pump"
SIERRA_FOOD_SAC_HANDLER_ID = "choice.p2_b2_53.sierra_food_sacrifice_pump.v1"
SIERRA_FOOD_SAC_DEPS: tuple[str, ...] = (
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "target.revalidate_resolution",
    "trigger.placement.apnap",
)

# ---------------------------------------------------------------------------
# Constants: Sentry Bot (p2-b2-54)
# ---------------------------------------------------------------------------

SENTRY_BOT_NAME = "Sentry Bot"
SENTRY_BOT_ORACLE_ID = "d0c78ee6-babb-410d-9d3a-0c1395596e56"
SENTRY_BOT_ORACLE_TEXT_HASH = "d227c42ce2ef19509ecee09b968c1c81163aed026a5e931740404e397f3c719e"

SENTRY_BOT_COST_TEMPLATE_ID = "p2-b2-54-sentry-bot-cost-reduction-v1"
SENTRY_BOT_COST_CAPABILITY = "casting.cost.sentry_bot_attacking_reduction"
SENTRY_BOT_COST_OP = "p2_b2_54_sentry_bot_cost_reduction"
SENTRY_BOT_BASE_GENERIC = 4
SENTRY_BOT_BASE_COLORED: dict[str, int] = {"W": 1}
SENTRY_BOT_MANA_VALUE = 5

SENTRY_BOT_ETB_TEMPLATE_ID = "p2-b2-54-sentry-bot-etb-energy-v1"
SENTRY_BOT_ETB_CAPABILITY = "trigger.etb.sentry_bot_energy_per_attacker"
SENTRY_BOT_ETB_OP = "p2_b2_54_sentry_bot_etb_energy"
SENTRY_BOT_ETB_HANDLER_ID = "p2.b2_54.sentry_bot_etb_energy.v1"
SENTRY_BOT_ETB_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_player_effect",
    "trigger.placement.apnap",
)

SENTRY_BOT_COMBAT_TEMPLATE_ID = "p2-b2-54-sentry-bot-combat-energy-pump-v1"
SENTRY_BOT_COMBAT_CAPABILITY = "trigger.beginning_combat.sentry_bot_pay_energy_team_counters"
SENTRY_BOT_COMBAT_OP = "p2_b2_54_sentry_bot_combat_energy_pump"
SENTRY_BOT_COMBAT_HANDLER_ID = "choice.p2_b2_54.sentry_bot_combat_energy_pump.v1"
SENTRY_BOT_ENERGY_COST = 3
SENTRY_BOT_COMBAT_DEPS: tuple[str, ...] = (
    "cost.energy.fixed_resolution_payment",
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
    "trigger.placement.apnap",
)

P2_B2_53_CAPABILITIES: tuple[str, ...] = (
    SIERRA_COMBAT_CAPABILITY,
    SIERRA_FOOD_SAC_CAPABILITY,
    SENTRY_BOT_COST_CAPABILITY,
    SENTRY_BOT_ETB_CAPABILITY,
    SENTRY_BOT_COMBAT_CAPABILITY,
)

P2_B2_53_ORACLE_IDS: dict[str, str] = {
    SIERRA_NAME: SIERRA_ORACLE_ID,
    SENTRY_BOT_NAME: SENTRY_BOT_ORACLE_ID,
}

P2_B2_53_OPS: frozenset[str] = frozenset({
    SIERRA_COMBAT_OP,
    SIERRA_FOOD_SAC_OP,
    SENTRY_BOT_COST_OP,
    SENTRY_BOT_ETB_OP,
    SENTRY_BOT_COMBAT_OP,
})


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------




def _stack_source_ids(sink: Any, item: Any) -> tuple[str | None, str | None]:
    src_oid = getattr(item, "source_object_id", None)
    if src_oid:
        card = sink.state.cards.get(src_oid)
        lid = (
            item.context.get("source_logical_object_id")
            or (card.logical_object_id if card is not None else None)
        )
        if isinstance(src_oid, str) and src_oid and isinstance(lid, str) and lid:
            return src_oid, lid
    return None, None


def _is_food_artifact(card: Any) -> bool:
    """Return True if *card* is an artifact with the Food subtype (CR 111.10b, ruling 72324).

    Food is an artifact type, never a creature type; token AND nontoken Food
    artifacts both match (ruling 72322).
    """
    init_id = getattr(card, "initial_identity", None)
    raw_type_line = getattr(card, "type_line", None) or (getattr(init_id, "type_line", "") if init_id else "")
    types, subtypes, _ = type_parts(raw_type_line or "")
    extra_subtypes = {s.casefold() for s in (getattr(card, "subtypes", ()) or ()) if isinstance(s, str)}
    extra_types = {t.casefold() for t in (getattr(card, "types", ()) or ()) if isinstance(t, str)}
    all_types = {t.casefold() for t in types} | extra_types
    all_subtypes = {s.casefold() for s in subtypes} | extra_subtypes
    return "artifact" in all_types and "food" in all_subtypes


def count_creatures_attacking_player(state: Any, player_seat: str) -> int:
    """Count live battlefield creatures currently attacking *player_seat*."""
    combat = getattr(state, "combat", None)
    if combat is None or not getattr(combat, "attackers", None):
        return 0
    count = 0
    for attacker_oid, defender in combat.attackers.items():
        if defender != player_seat:
            continue
        card = state.cards.get(attacker_oid)
        if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        count += 1
    return count


def compute_sentry_bot_cast_cost(state: Any, caster_seat: str) -> dict[str, Any]:
    """Compute Sentry Bot's total cast cost under CR 601.2f (rulings 66160, 66162).

    Reduces only the generic portion ``{4}`` by ``{1}`` per creature currently
    attacking *caster_seat*. Never reduces ``{W}`` and never changes mana value (5).
    """
    attacking = count_creatures_attacking_player(state, caster_seat)
    reduction = min(SENTRY_BOT_BASE_GENERIC, max(0, attacking))
    generic_remaining = SENTRY_BOT_BASE_GENERIC - reduction
    return {
        "generic": generic_remaining,
        "colored": dict(SENTRY_BOT_BASE_COLORED),
        "reduction": reduction,
        "mana_value": SENTRY_BOT_MANA_VALUE,
    }


def _sierra_quest_counter_count(sink: Any, source_object_id: str | None, fallback_lki: int) -> int:
    """Return live quest counters on Sierra if on battlefield, else LKI count (CR 608.2h)."""
    if source_object_id:
        card = sink.state.cards.get(source_object_id)
        if card is not None and card.zone == "battlefield" and not getattr(card, "phased_out", False):
            counters = getattr(card, "counters", None) or {}
            return max(0, int(counters.get("quest", 0)))
    return max(0, int(fallback_lki))


# ---------------------------------------------------------------------------
# 1. Sierra, Nuka's Biggest Fan — Combat damage trigger (quest + Food token)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SierraCombatDamageIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.source_object_id, self.reason)
        ):
            raise SemanticNodeError("Sierra combat damage intent requires nonempty identities")


def execute_sierra_combat_damage_intent(
    sink: Any,
    intent: SierraCombatDamageIntent,
) -> dict[str, Any]:
    """Put a quest counter on Sierra (if still same battlefield object) and create a Food token."""
    from ..counter_placement import (
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..fixed_token_production import food_token_effect
    from ..token_creation import create_tokens

    item = _find_resolving_stack_item(sink, intent.stack_ref)
    if (
        item is None
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Sierra combat damage trigger requires its resolving stack item")

    counter_placed = False
    source_card = sink.state.cards.get(intent.source_object_id)
    if (
        source_card is not None
        and source_card.zone == "battlefield"
        and not getattr(source_card, "phased_out", False)
        and (
            not intent.expected_logical_object_id
            or source_card.logical_object_id == intent.expected_logical_object_id
        )
    ):
        event_id = f"counter.place:{intent.stack_ref}:{source_card.ref}:sierra_quest"
        prepared = prepare_counter_placements(
            sink,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=source_card.object_id,
                    counter_name="quest",
                    amount=1,
                    placing_player=intent.actor,
                    source_ref=source_card.ref,
                ),
            ),
            event_ids=(event_id,),
        )
        commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
        counter_placed = True

    # CR 608.2h: Food token is still created even if Sierra left the battlefield.
    food_spec = food_token_effect(1)
    food_refs = tuple(
        create_tokens(
            sink,
            intent.actor,
            name=str(food_spec["name"]),
            quantity=1,
            tapped=False,
            characteristics=dict(food_spec["characteristics"]),
            reason=f"{intent.reason} (create Food token)",
        )
    )
    return {
        "counter_placed": counter_placed,
        "food_tokens_created": food_refs,
    }


def sierra_combat_damage_batch_matches(
    source_card: Any,
    damage_events: list[Mapping[str, Any]],
) -> list[str]:
    """Return distinct damaged opponent/player seats triggering Sierra once per player (CR 603.2c).

    Each player dealt combat damage by one or more creatures controlled by
    ``source_card.controller`` in the same combat damage step produces exactly
    one trigger entry.
    """
    if source_card.zone != "battlefield" or getattr(source_card, "phased_out", False):
        return []
    controller = source_card.controller
    damaged_players: list[str] = []
    seen: set[str] = set()
    for ev in damage_events:
        if not ev.get("is_combat"):
            continue
        if ev.get("target_kind") != "player":
            continue
        if ev.get("source_controller") != controller:
            continue
        if int(ev.get("amount", 0)) <= 0:
            continue
        seat = ev.get("target_id")
        if isinstance(seat, str) and seat and seat not in seen:
            seen.add(seat)
            damaged_players.append(seat)
    return damaged_players


@dataclass(frozen=True, slots=True)
class SierraCombatDamageHandler:
    operation: str = SIERRA_COMBAT_OP
    handler_id: str = SIERRA_COMBAT_HANDLER_ID
    schema_version: int = 1
    family: str = "effect.triggered"
    rule_references: tuple[str, ...] = ("111.10b", "122.1", "510.2", "603.2c", "608.2h")
    capability_dependencies: tuple[str, ...] = SIERRA_COMBAT_DEPS
    supported_modes: tuple[str, ...] = ("triggered_ability",)

    def plan(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        source_object_id = str(effect.get("_source_object_id") or "")
        expected_logical = str(effect.get("_expected_logical_object_id") or "")
        stack_ref = str(effect.get("_stack_ref") or context.stack_ref)
        actor = str(effect.get("player") or context.actor)
        if not source_object_id or not stack_ref or not actor:
            raise SemanticNodeError("Sierra combat damage effect is malformed")
        intent = SierraCombatDamageIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_object_id=source_object_id,
            expected_logical_object_id=expected_logical,
            reason=f"{SIERRA_NAME} — The Nuka-Cola Challenge",
        )
        return IntentPlan(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Sierra, Nuka's Biggest Fan — Food sacrifice trigger (+X/+X until EOT)
# ---------------------------------------------------------------------------


def bind_sierra_food_sacrifice_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Sierra Food sacrifice trigger requires a resolving triggered ability")
    source_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    source_logical = (
        item.context.get("source_logical_object_id")
        or (source_card.logical_object_id if source_card is not None else None)
    )
    lki_quest = int(
        item.context.get("lki_quest_counters")
        or ((source_card.counters or {}).get("quest", 0) if source_card is not None else 0)
    )
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["_stack_ref"] = item.ref
    bound["_source_object_id"] = item.source_object_id or ""
    bound["_source_ref"] = source_card.ref if source_card is not None else ""
    bound["_expected_logical_object_id"] = str(source_logical or "")
    bound["_lki_quest_counters"] = max(0, lki_quest)
    return bound


def sierra_food_sacrifice_matches(source_card: Any, sacrificed_card: Any) -> bool:
    """Return True if sacrificing *sacrificed_card* triggers Sierra (rulings 72322-72324)."""
    if source_card.zone != "battlefield" or getattr(source_card, "phased_out", False):
        return False
    if getattr(sacrificed_card, "controller", None) != source_card.controller:
        return False
    return _is_food_artifact(sacrificed_card)


@dataclass(frozen=True, slots=True)
class SierraFoodSacrificePumpIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    expected_logical_object_id: str
    target_object_id: str
    target_card_ref: str
    target_logical_object_id: str
    lki_quest_counters: int
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_object_id,
                self.target_card_ref,
                self.reason,
            )
        ):
            raise SemanticNodeError("Sierra Food sacrifice pump intent requires nonempty identities")
        if type(self.lki_quest_counters) is not int or self.lki_quest_counters < 0:
            raise SemanticNodeError("Sierra LKI quest counter count must be a non-negative integer")


def execute_sierra_food_sacrifice_pump_intent(
    sink: Any,
    intent: SierraFoodSacrificePumpIntent,
) -> dict[str, Any]:
    """Revalidate target creature you control and apply +X/+X until EOT (CR 608.2b, 608.2h, 613.4c)."""
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

    item = _find_resolving_stack_item(sink, intent.stack_ref)
    if (
        item is None
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Sierra Food sacrifice pump requires its resolving stack item")

    target = sink.state.cards.get(intent.target_object_id)
    if (
        target is None
        or target.zone != "battlefield"
        or getattr(target, "phased_out", False)
        or target.controller != intent.actor
        or target.ref != intent.target_card_ref
        or (
            intent.target_logical_object_id
            and target.logical_object_id != intent.target_logical_object_id
        )
    ):
        return {"resolved": False, "reason": "target_illegal", "bonus": 0}

    t_types, _, _ = sink._effective_type_parts(target)
    if "creature" not in {t.casefold() for t in t_types}:
        return {"resolved": False, "reason": "target_not_creature", "bonus": 0}

    bonus = _sierra_quest_counter_count(
        sink,
        intent.source_object_id or None,
        intent.lki_quest_counters,
    )
    if bonus <= 0:
        return {"resolved": True, "target_ref": target.ref, "bonus": 0}

    src_oid, src_lid = _stack_source_ids(sink, item)
    res_source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=src_oid,
        logical_object_id=src_lid,
    )
    create_resolution_continuous_effect(
        sink,
        source=res_source,
        targets=(target,),
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7c",
        operations=(ContinuousOperation("modify_power_toughness", [bonus, bonus]),),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    sink._log(
        intent.actor,
        "effect.pump",
        f"{target.printed_name} gets +{bonus}/+{bonus} until end of turn ({SIERRA_NAME}).",
        {"object": target.ref, "power": bonus, "toughness": bonus, "reason": intent.reason},
        importance=1,
        changed_objects=[target.object_id],
    )
    return {"resolved": True, "target_ref": target.ref, "bonus": bonus}


# ---------------------------------------------------------------------------
# 3. Sentry Bot — ETB energy trigger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SentryBotEtbEnergyIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Sentry Bot ETB energy intent requires nonempty identities")


def execute_sentry_bot_etb_energy_intent(
    sink: Any,
    intent: SentryBotEtbEnergyIntent,
) -> dict[str, Any]:
    """Grant {E} equal to creatures attacking *intent.actor* on resolution (ruling 66166)."""
    from ..counter_state import CounterChange, commit_counter_changes, plan_counter_changes

    item = _find_resolving_stack_item(sink, intent.stack_ref)
    if (
        item is None
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Sentry Bot ETB trigger requires its resolving stack item")

    amount = count_creatures_attacking_player(sink.state, intent.actor)
    if amount <= 0:
        return {"energy_gained": 0}

    plan = plan_counter_changes(
        sink,
        (CounterChange("player", intent.actor, "energy", amount),),
    )
    commit_counter_changes(sink, plan)
    sink._log(
        intent.actor,
        "energy.gain",
        f"{intent.actor} gets {amount} energy counter(s) ({SENTRY_BOT_NAME}).",
        {"player": intent.actor, "amount": amount, "reason": intent.reason},
        importance=1,
        changed_players=[intent.actor],
    )
    return {"energy_gained": amount}


@dataclass(frozen=True, slots=True)
class SentryBotEtbEnergyHandler:
    operation: str = SENTRY_BOT_ETB_OP
    handler_id: str = SENTRY_BOT_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "effect.triggered"
    rule_references: tuple[str, ...] = ("107.14", "122.1c", "603.2", "608.2h")
    capability_dependencies: tuple[str, ...] = SENTRY_BOT_ETB_DEPS
    supported_modes: tuple[str, ...] = ("triggered_ability",)

    def plan(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        stack_ref = str(effect.get("_stack_ref") or context.stack_ref)
        actor = str(effect.get("player") or context.actor)
        if not stack_ref or not actor:
            raise SemanticNodeError("Sentry Bot ETB energy effect is malformed")
        intent = SentryBotEtbEnergyIntent(
            actor=actor,
            stack_ref=stack_ref,
            reason=f"{SENTRY_BOT_NAME} — ETB energy trigger",
        )
        return IntentPlan(intents=(intent,))


# ---------------------------------------------------------------------------
# 4. Sentry Bot — Beginning of combat optional pay {E}{E}{E} -> +1/+1 counters
# ---------------------------------------------------------------------------


def bind_sentry_bot_combat_energy_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Sentry Bot combat trigger requires a resolving triggered ability")
    source_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    player_state = host.state.players.get(item.controller)
    current_energy = int(getattr(player_state, "energy", 0)) if player_state is not None else 0
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["_stack_ref"] = item.ref
    bound["_source_object_id"] = item.source_object_id or ""
    bound["_source_ref"] = source_card.ref if source_card is not None else ""
    bound["_current_energy"] = max(0, current_energy)
    return bound


@dataclass(frozen=True, slots=True)
class SentryBotCombatEnergyIntent:
    actor: str
    stack_ref: str
    source_ref: str
    pay: bool
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Sentry Bot combat energy intent requires nonempty identities")
        if type(self.pay) is not bool:
            raise SemanticNodeError("Sentry Bot pay choice must be a boolean")


def execute_sentry_bot_combat_energy_intent(
    sink: Any,
    intent: SentryBotCombatEnergyIntent,
) -> dict[str, Any]:
    """Pay {E}{E}{E} (if chosen and payable) and put a +1/+1 counter on each controlled creature.

    No priority window occurs between paying and placing counters (ruling 66163).
    Cannot be paid multiple times (ruling 66167).
    Cannot pay more energy than owned (ruling 66169).
    """
    from ..counter_placement import (
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..counter_state import CounterChange, commit_counter_changes, plan_counter_changes

    item = _find_resolving_stack_item(sink, intent.stack_ref)
    if (
        item is None
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Sentry Bot combat trigger requires its resolving stack item")

    if not intent.pay:
        return {"paid": False, "counters_placed_on": ()}

    player_state = sink.state.players.get(intent.actor)
    if player_state is None or int(getattr(player_state, "energy", 0)) < SENTRY_BOT_ENERGY_COST:
        return {"paid": False, "counters_placed_on": (), "reason": "insufficient_energy"}

    # Atomic cost payment inside resolution.
    pay_plan = plan_counter_changes(
        sink,
        (CounterChange("player", intent.actor, "energy", -SENTRY_BOT_ENERGY_COST),),
    )
    commit_counter_changes(sink, pay_plan)
    sink._log(
        intent.actor,
        "energy.pay",
        f"{intent.actor} paid {SENTRY_BOT_ENERGY_COST} energy ({SENTRY_BOT_NAME}).",
        {"player": intent.actor, "amount": SENTRY_BOT_ENERGY_COST, "reason": intent.reason},
        importance=1,
        changed_players=[intent.actor],
    )

    creatures = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        if card.controller != intent.actor:
            continue
        c_types, _, _ = sink._effective_type_parts(card)
        if "creature" in {t.casefold() for t in c_types}:
            creatures.append(card)
    creatures.sort(key=lambda c: c.ref)
    if not creatures:
        return {"paid": True, "counters_placed_on": ()}

    requests = tuple(
        CounterPlacementRequest(
            subject_kind="permanent",
            subject_id=c.object_id,
            counter_name="+1/+1",
            amount=1,
            placing_player=intent.actor,
            source_ref=intent.source_ref or c.ref,
        )
        for c in creatures
    )
    event_ids = tuple(
        f"counter.place:{intent.stack_ref}:{c.ref}:sentry_bot_plus1"
        for c in creatures
    )
    prepared = prepare_counter_placements(sink, requests, event_ids=event_ids)
    commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
    return {"paid": True, "counters_placed_on": tuple(c.ref for c in creatures)}


# ---------------------------------------------------------------------------
# Public registry exports
# ---------------------------------------------------------------------------


def bind_p2_b2_53_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == SIERRA_FOOD_SAC_OP:
        return bind_sierra_food_sacrifice_effect(host, item, raw_effect)
    if op == SENTRY_BOT_COMBAT_OP:
        return bind_sentry_bot_combat_energy_effect(host, item, raw_effect)
    if op == SIERRA_COMBAT_OP:
        source_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
        source_logical = (
            item.context.get("source_logical_object_id")
            or (source_card.logical_object_id if source_card is not None else None)
        )
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["_stack_ref"] = item.ref
        bound["_source_object_id"] = item.source_object_id or ""
        bound["_expected_logical_object_id"] = str(source_logical or "")
        return bound
    if op == SENTRY_BOT_ETB_OP:
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["_stack_ref"] = item.ref
        return bound
    return None


P2_B2_53_HANDLERS: tuple[Any, ...] = (
    SierraCombatDamageHandler(),
    SentryBotEtbEnergyHandler(),
)

P2_B2_53_INTENT_TYPES: tuple[type, ...] = (
    SierraCombatDamageIntent,
    SierraFoodSacrificePumpIntent,
    SentryBotEtbEnergyIntent,
    SentryBotCombatEnergyIntent,
)


def execute_p2_b2_53_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, SierraCombatDamageIntent):
        return intent.actor, execute_sierra_combat_damage_intent(sink, intent)
    if isinstance(intent, SierraFoodSacrificePumpIntent):
        return intent.actor, execute_sierra_food_sacrifice_pump_intent(sink, intent)
    if isinstance(intent, SentryBotEtbEnergyIntent):
        return intent.actor, execute_sentry_bot_etb_energy_intent(sink, intent)
    if isinstance(intent, SentryBotCombatEnergyIntent):
        return intent.actor, execute_sentry_bot_combat_energy_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b2_53 intent: {type(intent).__name__}")


# === p2_b6_29_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BILL_FERNY_ORACLE_ID = "ebbe5d82-a7a4-4f4b-b038-095021d9a6a8"
BILL_FERNY_NAME = "Bill Ferny, Bree Swindler"
BILL_FERNY_TEMPLATE_ID = "p2-b6-29-bill-ferny-bree-swindler-v1"
BILL_FERNY_OP = "p2_b6_29_bill_ferny"
BILL_FERNY_OPPONENT_OP = "p2_b6_29_bill_ferny_opponent"
BILL_FERNY_HORSE_OP = "p2_b6_29_bill_ferny_horse"
BILL_FERNY_HANDLER_ID = "choice.p2_b6_29.bill_ferny.v1"
BILL_FERNY_OPPONENT_HANDLER_ID = "choice.p2_b6_29.bill_ferny_opponent.v1"
BILL_FERNY_HORSE_HANDLER_ID = "choice.p2_b6_29.bill_ferny_horse.v1"
BILL_FERNY_CAPABILITY = "triggered.bill_ferny.becomes_blocked_treasure_or_donate_horse"
BILL_FERNY_EVENT = "p2.b6_29.bill_ferny.resolved"
BILL_FERNY_MODE_TREASURE = "treasure_1"
BILL_FERNY_MODE_DONATE_HORSE = "donate_horse"
BILL_FERNY_STATS_KEY = "p2_b6_29_bill_ferny_riders"
BILL_FERNY_TREASURE_TOKEN_SPEC: dict[str, Any] = {
    "name": "Treasure",
    "type_line": "Token Artifact — Treasure",
    "subtypes": ("Treasure",),
    "oracle_text": '{T}, Sacrifice this token: Add one mana of any color.',
    "is_token": True,
}

FAIRGROUNDS_TRUMPETER_ORACLE_ID = "3dfc6a52-d58c-4455-96fe-ec193743d67a"
FAIRGROUNDS_TRUMPETER_NAME = "Fairgrounds Trumpeter"
FAIRGROUNDS_TRUMPETER_TEMPLATE_ID = "p2-b6-29-fairgrounds-trumpeter-v1"
FAIRGROUNDS_TRUMPETER_OP = "p2_b6_29_fairgrounds_trumpeter"
FAIRGROUNDS_TRUMPETER_HANDLER_ID = "choice.p2_b6_29.fairgrounds_trumpeter.v1"
FAIRGROUNDS_TRUMPETER_CAPABILITY = "triggered.fairgrounds_trumpeter.end_step_plus_one_counter"
FAIRGROUNDS_TRUMPETER_EVENT = "p2.b6_29.fairgrounds_trumpeter.resolved"
FAIRGROUNDS_TRUMPETER_STATS_KEY = "p2_b6_29_plus_one_counters_placed"

P2_B6_29_ORACLE_IDS: dict[str, str] = {
    BILL_FERNY_NAME: BILL_FERNY_ORACLE_ID,
    FAIRGROUNDS_TRUMPETER_NAME: FAIRGROUNDS_TRUMPETER_ORACLE_ID,
}

P2_B6_29_OPS: frozenset[str] = frozenset(
    {
        BILL_FERNY_OP,
        BILL_FERNY_OPPONENT_OP,
        BILL_FERNY_HORSE_OP,
        FAIRGROUNDS_TRUMPETER_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------













def _card_subtypes_lower(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    subtypes: set[str] = set()
    if tl:
        _, parsed_subtypes, _ = type_parts(tl)
        subtypes.update(s.lower() for s in parsed_subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        extra = ann.get("subtypes")
        if isinstance(extra, (list, tuple, set, frozenset)):
            subtypes.update(str(s).lower() for s in extra)
    return frozenset(subtypes)


def _has_changeling(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "changeling" for k in kws):
                return True
        if ann.get("changeling"):
            return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "changeling" in ot or "is every creature type" in ot:
            return True
        kws = getattr(rec, "keywords", None)
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "changeling" for k in kws):
                return True
    return False


def _is_horse(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    subtypes = _card_subtypes_lower(host_or_query, card)
    if "horse" in subtypes:
        return True
    return _has_changeling(host_or_query, card)










# ---------------------------------------------------------------------------
# Public legality & history helpers
# ---------------------------------------------------------------------------

def legal_bill_ferny_opponents(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted in-game opponent seats."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seats = [
        str(seat)
        for seat, pstate in players.items()
        if str(seat) != controller and bool(getattr(pstate, "in_game", True))
    ]
    return tuple(sorted(set(seats)))


def legal_bill_ferny_horses(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of Horses controlled by ``controller`` on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_horse(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_bill_ferny_modes(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return legal modal options for Bill Ferny's becomes-blocked trigger."""
    modes = [BILL_FERNY_MODE_TREASURE]
    if legal_bill_ferny_opponents(host_or_query, controller) and legal_bill_ferny_horses(
        host_or_query, controller
    ):
        modes.append(BILL_FERNY_MODE_DONATE_HORSE)
    return tuple(modes)


def should_trigger_bill_ferny(
    already_triggered_this_declare: bool,
    blocker_count: int,
) -> bool:
    """CR 509.1h: Bill Ferny triggers once when it becomes blocked, regardless of blocker count."""
    if blocker_count <= 0:
        return False
    return not already_triggered_this_declare


def _next_token_id_and_ref(state: Any, prefix: str = "tok_treasure") -> tuple[str, str]:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    oid = f"{prefix}_{idx}"
    return oid, f"ref:{oid}"


def _create_treasure_tokens(sink: Any, controller: str, count: int) -> list[str]:
    """Create ``count`` Treasure tokens under ``controller`` and return their refs."""
    if count <= 0:
        return []
    state = _resolve_state(sink)
    created_refs: list[str] = []

    create_fn = getattr(sink, "create_token", None)
    if callable(create_fn):
        for _ in range(count):
            try:
                tok = create_fn(
                    controller=controller,
                    name="Treasure",
                    type_line="Token Artifact — Treasure",
                    oracle_text='{T}, Sacrifice this token: Add one mana of any color.',
                    subtypes=("Treasure",),
                )
                ref = getattr(tok, "ref", None) or str(tok)
                created_refs.append(str(ref))
            except TypeError:
                create_fn = None
                break

    if created_refs:
        return created_refs

    from ..entity_models import CardInstance

    cards = getattr(state, "cards", None)
    if cards is None:
        cards = {}
        setattr(state, "cards", cards)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    turn_seq = _current_turn_sequence(sink)
    for _ in range(count):
        oid, ref = _next_token_id_and_ref(state, "tok_treasure")
        token = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=None,
            printed_name="Treasure",
            marked_damage=0,
            annotations={
                "type_line": "Token Artifact — Treasure",
                "subtypes": ["Treasure"],
                "oracle_text": '{T}, Sacrifice this token: Add one mana of any color.',
                "mana_value": 0,
                "is_token": True,
                "token_kind": "Treasure",
            },
            zone="battlefield",
            owner=controller,
            controller=controller,
            is_token=True,
            entered_battlefield_turn_sequence=turn_seq,
        )
        cards[oid] = token
        if pstate is not None:
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict):
                bf = zones.setdefault("battlefield", [])
                if oid not in bf:
                    bf.append(oid)
        created_refs.append(ref)
    return created_refs


def _remove_from_combat(state: Any, card: Any) -> bool:
    """CR 506.4: Remove ``card`` from combat while preserving its tapped state."""
    if card is None:
        return False
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    removed = False

    combat = getattr(state, "combat", None)
    if combat is not None:
        for attr in ("attackers", "blockers"):
            container = getattr(combat, attr, None)
            if isinstance(container, dict):
                for key in (oid, ref):
                    if key and key in container:
                        container.pop(key, None)
                        removed = True
            elif isinstance(container, list):
                for key in (oid, ref):
                    if key and key in container:
                        container.remove(key)
                        removed = True
            elif isinstance(container, set):
                for key in (oid, ref):
                    if key and key in container:
                        container.discard(key)
                        removed = True

        for attr in ("blocked_by", "blocker_assignments", "blocking"):
            mapping = getattr(combat, attr, None)
            if isinstance(mapping, dict):
                for key in (oid, ref):
                    if key and key in mapping:
                        mapping.pop(key, None)
                        removed = True
                for k, v in list(mapping.items()):
                    if isinstance(v, list):
                        for key in (oid, ref):
                            if key and key in v:
                                v.remove(key)
                                removed = True
                    elif isinstance(v, set):
                        for key in (oid, ref):
                            if key and key in v:
                                v.discard(key)
                                removed = True

        removed_set = getattr(combat, "removed_from_combat", None)
        if isinstance(removed_set, set) and ref:
            removed_set.add(ref)
        elif isinstance(removed_set, list) and ref and ref not in removed_set:
            removed_set.append(ref)

    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        if ann.get("attacking") or ann.get("blocking") or ann.get("in_combat"):
            removed = True
        ann["attacking"] = False
        ann["blocking"] = False
        ann["in_combat"] = False
        ann["removed_from_combat"] = True

    return removed


def _transfer_control(sink: Any, card: Any, new_controller: str) -> None:
    """Transfer control of battlefield permanent ``card`` to ``new_controller``."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    old_controller = str(getattr(card, "controller", "") or "")
    if old_controller == new_controller:
        return

    card.controller = new_controller
    turn_count = getattr(state, "turn_sequence", None)
    if isinstance(turn_count, int) and not isinstance(turn_count, bool):
        if hasattr(card, "acquired_control_turn_count"):
            card.acquired_control_turn_count = turn_count

    players = getattr(state, "players", None) or {}
    old_p = players.get(old_controller)
    if old_p is not None and isinstance(getattr(old_p, "zones", None), dict):
        old_bf = old_p.zones.get("battlefield")
        if isinstance(old_bf, list) and oid in old_bf:
            old_bf.remove(oid)
    new_p = players.get(new_controller)
    if new_p is not None and isinstance(getattr(new_p, "zones", None), dict):
        new_bf = new_p.zones.setdefault("battlefield", [])
        if oid and oid not in new_bf:
            new_bf.append(oid)


def record_plus_one_counter_placed(
    host_or_query: Any,
    controller: str,
    permanent_ref: str = "",
    turn_sequence: int | None = None,
    count: int = 1,
) -> dict[str, Any]:
    """Record a CR 400.7 history entry that a +1/+1 counter was placed on a
    permanent under ``controller``'s control on ``turn_sequence``.
    """
    state = _resolve_state(host_or_query)
    tseq = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    entry = {
        "turn_sequence": tseq,
        "controller": controller,
        "permanent_ref": permanent_ref,
        "counter_kind": "+1/+1",
        "count": int(count),
    }
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        _ensure_stats_list(pstate, FAIRGROUNDS_TRUMPETER_STATS_KEY).append(entry)
    return entry


def plus_one_counter_placed_this_turn(
    host_or_query: Any,
    controller: str,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if a +1/+1 counter was placed on any permanent under
    ``controller``'s control during ``turn_sequence`` (even if that permanent
    later left the battlefield, changed controllers, or lost the counter).
    """
    state = _resolve_state(host_or_query)
    tseq = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence

    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        stats = getattr(pstate, "stats", None) or {}
        entries = stats.get(FAIRGROUNDS_TRUMPETER_STATS_KEY, ())
        for entry in entries:
            if (
                isinstance(entry, Mapping)
                and entry.get("turn_sequence") == tseq
                and entry.get("counter_kind") == "+1/+1"
                and int(entry.get("count", 1) or 0) > 0
            ):
                return True

    events = getattr(state, "events", None) or ()
    for ev in events:
        if getattr(ev, "turn_sequence", None) != tseq:
            continue
        code = str(getattr(ev, "code", "") or "").lower()
        if "counter" not in code:
            continue
        details = getattr(ev, "details", None)
        if not isinstance(details, Mapping):
            continue
        if details.get("counter_kind") != "+1/+1" and details.get("kind") != "+1/+1":
            continue
        ev_ctrl = details.get("controller") or getattr(ev, "actor", None)
        if ev_ctrl != controller:
            continue
        amount = details.get("count", details.get("amount", 1))
        if isinstance(amount, int) and amount > 0:
            return True
    return False


def should_trigger_fairgrounds_trumpeter(
    host_or_query: Any,
    source_card: Any,
    controller: str,
    turn_sequence: int | None = None,
) -> bool:
    """CR 603.4 intervening-if check for Fairgrounds Trumpeter at the beginning
    of an end step.
    """
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False
    if getattr(source_card, "controller", None) != controller:
        return False
    return plus_one_counter_placed_this_turn(host_or_query, controller, turn_sequence=turn_sequence)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BillFernyIntent:
    controller: str
    source_ref: str
    mode: str
    opponent_seat: str = ""
    horse_ref: str = ""
    capability: str = BILL_FERNY_CAPABILITY


@dataclass(frozen=True)
class FairgroundsTrumpeterIntent:
    controller: str
    source_ref: str
    turn_sequence: int
    capability: str = FAIRGROUNDS_TRUMPETER_CAPABILITY


P2_B6_29_INTENT_TYPES = (
    BillFernyIntent,
    FairgroundsTrumpeterIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_bill_ferny(
    sink: Any,
    intent: BillFernyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    if intent.mode == BILL_FERNY_MODE_TREASURE:
        created = _create_treasure_tokens(sink, actor, 1)
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": BILL_FERNY_MODE_TREASURE,
            "treasures_created": len(created),
            "created_refs": created,
            "horse_donated": False,
            "removed_from_combat": False,
            "fizzled": False,
        }
        _log_event(
            sink,
            actor,
            BILL_FERNY_EVENT,
            f"{BILL_FERNY_NAME}: created {len(created)} Treasure token",
            details,
        )
        return actor, details

    # Mode 2: Target opponent gains control of target Horse you control.
    # If they do, remove Bill Ferny from combat and create three Treasure tokens.
    opp_valid = (
        bool(intent.opponent_seat)
        and intent.opponent_seat != actor
        and _is_in_game_player(state, intent.opponent_seat)
    )
    horse = _card_by_object_id_or_ref(sink, intent.horse_ref)
    horse_valid = (
        horse is not None
        and getattr(horse, "controller", None) == actor
        and _is_horse(sink, horse)
    )

    if not opp_valid or not horse_valid:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": BILL_FERNY_MODE_DONATE_HORSE,
            "opponent_seat": intent.opponent_seat,
            "horse_ref": intent.horse_ref,
            "treasures_created": 0,
            "created_refs": [],
            "horse_donated": False,
            "removed_from_combat": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            BILL_FERNY_EVENT,
            f"{BILL_FERNY_NAME}: donate Horse mode fizzled (illegal target)",
            details,
        )
        return actor, details

    _transfer_control(sink, horse, intent.opponent_seat)
    bill_ferny = _card_by_object_id_or_ref(sink, intent.source_ref)
    was_tapped = bool(getattr(bill_ferny, "tapped", False)) if bill_ferny is not None else False
    removed = _remove_from_combat(state, bill_ferny)
    created = _create_treasure_tokens(sink, actor, 3)

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, BILL_FERNY_STATS_KEY).append(
            {
                "turn_sequence": _current_turn_sequence(sink),
                "source_ref": intent.source_ref,
                "opponent_seat": intent.opponent_seat,
                "horse_ref": str(getattr(horse, "ref", intent.horse_ref)),
                "removed_from_combat": removed,
                "remained_tapped": was_tapped,
                "treasures_created": len(created),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": BILL_FERNY_MODE_DONATE_HORSE,
        "opponent_seat": intent.opponent_seat,
        "horse_ref": str(getattr(horse, "ref", intent.horse_ref)),
        "horse_donated": True,
        "removed_from_combat": removed,
        "remained_tapped": was_tapped,
        "treasures_created": len(created),
        "created_refs": created,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        BILL_FERNY_EVENT,
        f"{BILL_FERNY_NAME}: gave Horse to {intent.opponent_seat}, removed from combat, created {len(created)} Treasure tokens",
        details,
    )
    return actor, details


def _execute_fairgrounds_trumpeter(
    sink: Any,
    intent: FairgroundsTrumpeterIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source = _card_by_object_id_or_ref(sink, intent.source_ref)

    if not _is_battlefield_permanent(source):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "turn_sequence": intent.turn_sequence,
            "counters_added": 0,
            "fizzled": True,
            "reason": "source_not_on_battlefield",
        }
        _log_event(
            sink,
            actor,
            FAIRGROUNDS_TRUMPETER_EVENT,
            f"{FAIRGROUNDS_TRUMPETER_NAME}: fizzled (no longer on battlefield)",
            details,
        )
        return actor, details

    if not plus_one_counter_placed_this_turn(sink, actor, turn_sequence=intent.turn_sequence):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "turn_sequence": intent.turn_sequence,
            "counters_added": 0,
            "fizzled": True,
            "reason": "intervening_if_false",
        }
        _log_event(
            sink,
            actor,
            FAIRGROUNDS_TRUMPETER_EVENT,
            f"{FAIRGROUNDS_TRUMPETER_NAME}: intervening-if false; no counter added",
            details,
        )
        return actor, details

    counters = getattr(source, "counters", None)
    if counters is None:
        counters = {}
        setattr(source, "counters", counters)
    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "turn_sequence": intent.turn_sequence,
        "counters_added": 1,
        "total_plus_one_counters": counters["+1/+1"],
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        FAIRGROUNDS_TRUMPETER_EVENT,
        f"{FAIRGROUNDS_TRUMPETER_NAME}: put a +1/+1 counter on {source.ref}",
        details,
    )
    return actor, details


def execute_p2_b6_29_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BillFernyIntent):
        return _execute_bill_ferny(sink, intent)
    if isinstance(intent, FairgroundsTrumpeterIntent):
        return _execute_fairgrounds_trumpeter(sink, intent)
    raise TypeError(f"Unsupported p2_b6_29 intent: {type(intent).__name__}")


def bind_p2_b6_29_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> FrozenMap | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B6_29_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["op"] = op
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == FAIRGROUNDS_TRUMPETER_OP and "turn_sequence" not in bound:
        bound["turn_sequence"] = _current_turn_sequence(host)
    return FrozenMap(bound)
