"""Stage B runtime handlers, bindings, intents, and helpers for P2 Batch 2
``p2-sb-60`` (``p2-b2-53`` + ``p2-b2-54``).

Cards covered:
1. Sierra, Nuka's Biggest Fan (``e4fb15b6-02bb-4923-953a-69784ca780b8``, PIP)
   - Node 0: The Nuka-Cola Challenge — Whenever one or more creatures you
     control deal combat damage to a player, put a quest counter on Sierra
     and create a Food token.
   - Node 1: Whenever you sacrifice a Food, target creature you control gets
     +X/+X until end of turn, where X is the number of quest counters on Sierra.
2. Sentry Bot (``d0c78ee6-babb-410d-9d3a-0c1395596e56``, PIP)
   - Node 0: Flash (standard keyword).
   - Node 1: This spell costs {1} less to cast for each creature attacking you.
   - Node 2: When this creature enters, you get {E} for each creature attacking you.
   - Node 3: At the beginning of combat on your turn, you may pay {E}{E}{E}.
     If you do, put a +1/+1 counter on each creature you control.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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


def _find_resolving_stack_item(sink: Any, stack_ref: str) -> Any | None:
    for candidate in reversed(sink.state.stack):
        if candidate.ref == stack_ref:
            return candidate
    return None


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
