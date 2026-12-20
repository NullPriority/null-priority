"""Consolidated P2 Stage B runtime module: mana_casting_05_runtime.

Bundles: p2_b2_24_runtime, p2_b7_09_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from ..entity_models import StackItem
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_6554e55c as _current_turn_sequence
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event
from .semantic_runtime_helpers_01 import shared_card_db_b94565c3 as _card_db
from .semantic_runtime_helpers_02 import shared_card_by_ref_a5850602 as _card_by_ref


# === p2_b2_24_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

ECSTATIC_BEAUTY_NAME = "Ecstatic Beauty"
ECSTATIC_BEAUTY_ORACLE_ID = "724d933c-6e5f-458c-9b39-83b4662693ea"
ECSTATIC_BEAUTY_TEMPLATE_ID = "p2-b2-24-ecstatic-beauty-resolve-v1"
ECSTATIC_BEAUTY_CAPABILITY = "spell.ecstatic_beauty_impulse_three_time_counters_suspend"
ECSTATIC_BEAUTY_OP = "p2_b2_24_ecstatic_beauty"
ECSTATIC_BEAUTY_HANDLER_ID = "p2.b2_24.ecstatic_beauty.v1"
ECSTATIC_BEAUTY_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.impulse_access.fixed",
    "counter.placement.quantity_replacement",
    "zone.change.destination_replacement",
)

IMPENDING_FLUX_NAME = "Impending Flux"
IMPENDING_FLUX_ORACLE_ID = "7089512e-f9b6-4d8e-bccc-29e6785cc041"
IMPENDING_FLUX_TEMPLATE_ID = "p2-b2-24-impending-flux-resolve-v1"
IMPENDING_FLUX_CAPABILITY = "spell.impending_flux_paradox_damage_opponents_creatures"
IMPENDING_FLUX_OP = "p2_b2_24_impending_flux"
IMPENDING_FLUX_HANDLER_ID = "p2.b2_24.impending_flux.v1"
IMPENDING_FLUX_RUNTIME_DEPS: tuple[str, ...] = (
    "damage.amount.positive",
    "damage.result.player_life",
    "damage.batch.fixed_set",
    "condition.history.spell_origin",
)

FORETOLD_SOLDIER_NAME = "The Foretold Soldier"
FORETOLD_SOLDIER_ORACLE_ID = "02a45719-ee4a-49c4-96ec-a140cd6e1547"
FORETOLD_SOLDIER_TEMPLATE_ID = "p2-b2-24-the-foretold-soldier-damage-foretell-v1"
FORETOLD_SOLDIER_CAPABILITY = "trigger.damage_dealt_self.exile_face_down_become_foretold"
FORETOLD_SOLDIER_OP = "p2_b2_24_foretold_soldier_exile_foretold"
FORETOLD_SOLDIER_HANDLER_ID = "p2.b2_24.foretold_soldier_exile_foretold.v1"
FORETOLD_SOLDIER_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "casting.lifecycle.fixed_public",
    "casting.lifecycle.fixed_zone_cast",
    "zone.change.destination_replacement",
)

P2_B2_24_CAPABILITIES: tuple[str, ...] = (
    ECSTATIC_BEAUTY_CAPABILITY,
    IMPENDING_FLUX_CAPABILITY,
    FORETOLD_SOLDIER_CAPABILITY,
)

P2_B2_24_ORACLE_IDS: dict[str, str] = {
    ECSTATIC_BEAUTY_NAME: ECSTATIC_BEAUTY_ORACLE_ID,
    IMPENDING_FLUX_NAME: IMPENDING_FLUX_ORACLE_ID,
    FORETOLD_SOLDIER_NAME: FORETOLD_SOLDIER_ORACLE_ID,
}

P2_B2_24_OPS: frozenset[str] = frozenset({
    ECSTATIC_BEAUTY_OP,
    IMPENDING_FLUX_OP,
    FORETOLD_SOLDIER_OP,
})


def _find_resolving_item(sink: Any, stack_ref: str, actor: str, *, label: str) -> Any:
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if item.controller != actor or item.context.get("currently_resolving") is not True:
                raise SemanticNodeError(f"{label} requires its current resolving stack item")
            return item
    raise SemanticNodeError(f"{label} requires its current resolving stack item")


# ---------------------------------------------------------------------------
# 1. Ecstatic Beauty — exile top 3, play until EOT, 4 time counters if suspend
# ---------------------------------------------------------------------------


def bind_ecstatic_beauty(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Ecstatic Beauty's resolution effect to its resolving spell or spell copy."""
    del host
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise ValueError("Ecstatic Beauty requires a resolving spell or spell copy")
    exile_count = raw_effect.get("exile_count", 3)
    time_counters = raw_effect.get("time_counters", 4)
    if type(exile_count) is not int or exile_count < 1:
        raise ValueError("Ecstatic Beauty exile_count must be a positive integer")
    if type(time_counters) is not int or time_counters < 1:
        raise ValueError("Ecstatic Beauty time_counters must be a positive integer")
    bound = dict(raw_effect)
    bound["exile_count"] = exile_count
    bound["time_counters"] = time_counters
    bound["_stack_ref"] = item.ref
    return bound


@dataclass(frozen=True, slots=True)
class EcstaticBeautyIntent:
    actor: str
    stack_ref: str
    exile_count: int
    time_counters: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Ecstatic Beauty intent requires nonempty identities")
        if type(self.exile_count) is not int or self.exile_count < 1:
            raise SemanticNodeError("Ecstatic Beauty exile_count must be a positive integer")
        if type(self.time_counters) is not int or self.time_counters < 1:
            raise SemanticNodeError("Ecstatic Beauty time_counters must be a positive integer")


@dataclass(frozen=True, slots=True)
class EcstaticBeautyHandler:
    operation: str = ECSTATIC_BEAUTY_OP
    handler_id: str = ECSTATIC_BEAUTY_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.impulse_access"
    rule_references: tuple[str, ...] = ("122.6a", "608.2c", "702.62a", "702.62b")
    capability_dependencies: tuple[str, ...] = ECSTATIC_BEAUTY_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Ecstatic Beauty requires a resolving stack spell")
        actor = context.query.require_active_seat(context.actor)
        exile_count = effect.get("exile_count", 3)
        time_counters = effect.get("time_counters", 4)
        if type(exile_count) is not int or exile_count < 1:
            raise SemanticNodeError("Ecstatic Beauty exile_count must be a positive integer")
        if type(time_counters) is not int or time_counters < 1:
            raise SemanticNodeError("Ecstatic Beauty time_counters must be a positive integer")
        intent = EcstaticBeautyIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or context.source.stack_ref),
            exile_count=exile_count,
            time_counters=time_counters,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_ecstatic_beauty_intent(
    sink: Any,
    intent: EcstaticBeautyIntent,
) -> dict[str, Any]:
    """Exile top N cards with play-until-EOT permission and add time counters to suspend cards."""
    from ..counter_placement import (
        CounterPlacementError,
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..errors import GameRuleError
    from ..impulse_access import (
        ImpulseAccessRequest,
        commit_fixed_impulse_access,
        prepare_fixed_impulse_access,
    )
    from ..impulse_access_model import ImpulseAccessDuration
    from ..suspend import _exile_suspend_spec

    item = _find_resolving_item(sink, intent.stack_ref, intent.actor, label="Ecstatic Beauty")
    request = ImpulseAccessRequest(
        actor=intent.actor,
        player=intent.actor,
        count=intent.exile_count,
        duration=ImpulseAccessDuration.END_OF_TURN,
        reason=intent.reason,
    )
    plan = prepare_fixed_impulse_access(sink, request)
    result = commit_fixed_impulse_access(sink, plan)

    counter_requests: list[CounterPlacementRequest] = []
    event_ids: list[str] = []
    suspend_refs: list[str] = []
    for ref in result.exiled_refs:
        card = next((c for c in sink.state.cards.values() if c.ref == ref), None)
        if (
            card is None
            or card.zone != "exile"
            or card.object_kind != "card"
            or card.face_down
            or _exile_suspend_spec(sink, card) is None
        ):
            continue
        suspend_refs.append(card.ref)
        counter_requests.append(
            CounterPlacementRequest(
                subject_kind="permanent",
                subject_id=card.object_id,
                counter_name="time",
                amount=intent.time_counters,
                placing_player=intent.actor,
                source_ref=item.ref,
                effect_generated=True,
            )
        )
        event_ids.append(f"counter.place:{item.ref}:{card.ref}:ecstatic-beauty-suspend")

    if counter_requests:
        try:
            prepared = prepare_counter_placements(
                sink,
                tuple(counter_requests),
                selections=(),
                event_ids=tuple(event_ids),
            )
            commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc

    return {
        "exiled_refs": result.exiled_refs,
        "suspended_refs": tuple(suspend_refs),
    }


# ---------------------------------------------------------------------------
# 2. Impending Flux — Paradox X damage to each opponent and each creature they control
# ---------------------------------------------------------------------------


def bind_impending_flux(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Impending Flux's Paradox damage effect to its resolving spell or spell copy."""
    del host
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise ValueError("Impending Flux requires a resolving spell or spell copy")
    base_damage = raw_effect.get("base_damage", 1)
    if type(base_damage) is not int or base_damage < 0:
        raise ValueError("Impending Flux base_damage must be a nonnegative integer")
    bound = dict(raw_effect)
    bound["base_damage"] = base_damage
    bound["_stack_ref"] = item.ref
    return bound


@dataclass(frozen=True, slots=True)
class ImpendingFluxIntent:
    actor: str
    stack_ref: str
    base_damage: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Impending Flux intent requires nonempty identities")
        if type(self.base_damage) is not int or self.base_damage < 0:
            raise SemanticNodeError("Impending Flux base_damage must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class ImpendingFluxHandler:
    operation: str = IMPENDING_FLUX_OP
    handler_id: str = IMPENDING_FLUX_HANDLER_ID
    schema_version: int = 1
    family: str = "damage.noncombat"
    rule_references: tuple[str, ...] = ("120.3", "120.3a", "120.3e", "608.2c", "608.2h")
    capability_dependencies: tuple[str, ...] = IMPENDING_FLUX_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Impending Flux requires a resolving stack spell")
        actor = context.query.require_active_seat(context.actor)
        base_damage = effect.get("base_damage", 1)
        if type(base_damage) is not int or base_damage < 0:
            raise SemanticNodeError("Impending Flux base_damage must be a nonnegative integer")
        intent = ImpendingFluxIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or context.source.stack_ref),
            base_damage=base_damage,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def _impending_flux_source_snapshot(host: Any, item: Any) -> Any:
    from ..damage_source import DamageSourceSnapshot

    src_oid = item.card_object_id or item.source_object_id
    src_card = host.state.cards.get(src_oid) if src_oid else None
    if src_card is not None:
        data = host._effective_card_data(src_card)
        card_types, subtypes, supertypes = host._effective_type_parts(src_card)
        return DamageSourceSnapshot(
            ref=src_card.ref,
            object_id=src_card.object_id,
            logical_object_id=src_card.logical_object_id,
            controller=item.controller,
            owner=src_card.owner,
            zone=src_card.zone,
            oracle_id=src_card.oracle_id,
            types=tuple(card_types),
            subtypes=tuple(subtypes),
            supertypes=tuple(supertypes),
            colors=tuple(str(c) for c in (data.get("colors") or ())),
            keywords=tuple(str(k) for k in (data.get("keywords") or ())),
            mana_value=float(data.get("mana_value") or 0),
            name=str(data.get("name") or src_card.printed_name or IMPENDING_FLUX_NAME),
        )
    return DamageSourceSnapshot(
        ref=item.ref,
        object_id=src_oid or item.ref,
        logical_object_id=item.context.get("source_logical_object_id") or item.ref,
        controller=item.controller,
        owner=item.controller,
        zone="stack",
        types=("sorcery",),
        colors=("R",),
        mana_value=3.0,
        name=IMPENDING_FLUX_NAME,
    )


def execute_impending_flux_intent(
    sink: Any,
    intent: ImpendingFluxIntent,
) -> dict[str, Any]:
    """Deal X damage to each opponent and each creature they control simultaneously."""
    from ..damage import damage_proposal, resolve_damage_batch
    from ..public_history_query_model import PublicHistoryQuerySpec, public_history_query_value

    item = _find_resolving_item(sink, intent.stack_ref, intent.actor, label="Impending Flux")
    all_casts = PublicHistoryQuerySpec("spell_cast", relation="controller")
    hand_casts = PublicHistoryQuerySpec(
        "spell_cast", relation="controller", origin="hand", schema_version=2,
    )
    total = public_history_query_value(sink.state, intent.actor, all_casts)
    from_hand = public_history_query_value(sink.state, intent.actor, hand_casts)
    if type(total) is not int or type(from_hand) is not int or total < from_hand:
        raise SemanticNodeError("Impending Flux requires sealed spell-origin turn history")
    nonhand_casts = total - from_hand
    amount = intent.base_damage + nonhand_casts
    if amount <= 0:
        return {"amount": 0, "nonhand_casts": nonhand_casts, "damaged_targets": ()}

    opponents = [seat for seat in sink.active_seats if seat != intent.actor]
    if not opponents:
        return {"amount": amount, "nonhand_casts": nonhand_casts, "damaged_targets": ()}

    opponent_set = set(opponents)
    source_override = _impending_flux_source_snapshot(sink, item)
    proposals = []
    targets: list[str] = []

    for opp in opponents:
        targets.append(opp)
        proposals.append(
            damage_proposal(
                sink,
                proposal_id=f"{intent.stack_ref}:impending-flux:player:{opp}",
                actor=intent.actor,
                source_ref=source_override.ref,
                target=opp,
                amount=amount,
                combat=False,
                reason=intent.reason,
                source_override=source_override,
            )
        )

    opponent_creatures = sorted(
        (
            card
            for card in sink.state.cards.values()
            if (
                card.zone == "battlefield"
                and not card.phased_out
                and card.controller in opponent_set
                and "creature" in sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))[0]
            )
        ),
        key=lambda c: (c.ref, c.object_id),
    )
    for creature in opponent_creatures:
        targets.append(creature.ref)
        proposals.append(
            damage_proposal(
                sink,
                proposal_id=f"{intent.stack_ref}:impending-flux:creature:{creature.object_id}",
                actor=intent.actor,
                source_ref=source_override.ref,
                target=creature.ref,
                amount=amount,
                combat=False,
                reason=intent.reason,
                source_override=source_override,
            )
        )

    resolve_damage_batch(sink, proposals)
    return {
        "amount": amount,
        "nonhand_casts": nonhand_casts,
        "damaged_targets": tuple(targets),
    }


# ---------------------------------------------------------------------------
# 3. The Foretold Soldier — on dealing damage, exile face down; becomes foretold
# ---------------------------------------------------------------------------


def bind_foretold_soldier_exile_foretold(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind The Foretold Soldier's damage trigger to its resolving stack item and source."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("The Foretold Soldier trigger requires a resolving triggered ability")
    bound = dict(raw_effect)
    bound["_stack_ref"] = item.ref
    bound["_source_object_id"] = item.source_object_id
    bound["_source_logical_object_id"] = item.context.get("source_logical_object_id")
    return bound


@dataclass(frozen=True, slots=True)
class ForetoldSoldierExileForetoldIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("The Foretold Soldier intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class ForetoldSoldierExileForetoldHandler:
    operation: str = FORETOLD_SOLDIER_OP
    handler_id: str = FORETOLD_SOLDIER_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.exile_self_foretell"
    rule_references: tuple[str, ...] = ("111.7", "400.7", "406.3a", "603.2", "702.143a", "702.143d")
    capability_dependencies: tuple[str, ...] = FORETOLD_SOLDIER_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Foretold Soldier requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        source_oid = effect.get("_source_object_id")
        if not isinstance(source_oid, str) or not source_oid:
            source_oid = context.source.object_id
        source_logical = effect.get("_source_logical_object_id")
        if not isinstance(source_logical, str) or not source_logical:
            source_logical = context.source.logical_object_id
        intent = ForetoldSoldierExileForetoldIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or context.source.stack_ref),
            source_object_id=source_oid if isinstance(source_oid, str) and source_oid else None,
            source_logical_object_id=(
                source_logical if isinstance(source_logical, str) and source_logical else None
            ),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_foretold_soldier_exile_foretold_intent(
    sink: Any,
    intent: ForetoldSoldierExileForetoldIntent,
) -> str | None:
    """Exile the source permanent face down and mark it foretold (owner-private, CR 702.143d)."""
    from ..zone_object_state import mark_foretold_by_effect
    from .intents import ZoneMoveIntent

    _find_resolving_item(sink, intent.stack_ref, intent.actor, label="The Foretold Soldier")
    if not intent.source_object_id:
        return None
    card = sink.state.cards.get(intent.source_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or (
            intent.source_logical_object_id is not None
            and card.logical_object_id != intent.source_logical_object_id
        )
    ):
        return None

    with sink.transaction():
        zone_intent = ZoneMoveIntent(
            actor=intent.actor,
            object_ref=card.ref,
            expected_zones=("battlefield",),
            destination="exile",
            reason=intent.reason,
            optional_if_missing=True,
            expected_zone_change_counter=card.zone_change_counter,
        )
        sink.move_object_intent(zone_intent)
        moved = sink.state.cards.get(intent.source_object_id)
        if moved is not None and moved.zone == "exile" and moved.object_kind == "card":
            # CR 702.143d & Scryfall 2023-10-13 #823/#825: designate with spec=None
            # so only the owner can view/cast it on a later turn, and only if the
            # underlying card actually has a foretell cost in exile.
            mark_foretold_by_effect(
                moved,
                turn_sequence=sink.state.turn_sequence,
                viewers=[moved.owner],
                spec=None,
            )
            return moved.ref
        if moved is not None and moved.zone == "exile":
            return moved.ref
    return None


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_24_HANDLERS: tuple[Any, ...] = (
    EcstaticBeautyHandler(),
    ImpendingFluxHandler(),
    ForetoldSoldierExileForetoldHandler(),
)

P2_B2_24_INTENT_TYPES = (
    EcstaticBeautyIntent,
    ImpendingFluxIntent,
    ForetoldSoldierExileForetoldIntent,
)


def execute_p2_b2_24_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, EcstaticBeautyIntent):
        return intent.actor, execute_ecstatic_beauty_intent(sink, intent)
    if isinstance(intent, ImpendingFluxIntent):
        return intent.actor, execute_impending_flux_intent(sink, intent)
    if isinstance(intent, ForetoldSoldierExileForetoldIntent):
        return intent.actor, execute_foretold_soldier_exile_foretold_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_24 intent {type(intent).__name__}")


def bind_p2_b2_24_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == ECSTATIC_BEAUTY_OP:
        return bind_ecstatic_beauty(host, item, raw_effect)
    if op == IMPENDING_FLUX_OP:
        return bind_impending_flux(host, item, raw_effect)
    if op == FORETOLD_SOLDIER_OP:
        return bind_foretold_soldier_exile_foretold(host, item, raw_effect)
    return None


# === p2_b7_09_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DEMILICH_NAME = "Demilich"
DEMILICH_BLUE_PIPS = 4

DEMILICH_COST_REDUCTION_TEMPLATE_ID = "p2-b7-09-demilich-cost-reduction-v1"
DEMILICH_COST_REDUCTION_OP = "p2_b7_09_demilich_cost_reduction"
DEMILICH_COST_REDUCTION_HANDLER_ID = "choice.p2_b7_09.demilich_cost_reduction.v1"
DEMILICH_COST_REDUCTION_CAPABILITY = "static.demilich.cost_reduction_per_instant_sorcery_cast"
DEMILICH_COST_REDUCTION_EVENT = "p2.b7_09.demilich.cost_reduction"
DEMILICH_COST_REDUCTION_STATS_KEY = "p2_b7_09_demilich_cost_reduction_records"

DEMILICH_ATTACK_TEMPLATE_ID = "p2-b7-09-demilich-attack-v1"
DEMILICH_ATTACK_OP = "p2_b7_09_demilich_attack"
DEMILICH_ATTACK_HANDLER_ID = "choice.p2_b7_09.demilich_attack.v1"
DEMILICH_ATTACK_CAPABILITY = "trigger.attacks.demilich_exile_graveyard_instant_sorcery_copy_cast"
DEMILICH_ATTACK_EVENT = "p2.b7_09.demilich.attack_resolved"
DEMILICH_ATTACK_STATS_KEY = "p2_b7_09_demilich_attack_records"
DEMILICH_COPY_SEQ_KEY = "p2_b7_09_demilich_copy_seq"

DEMILICH_GRAVEYARD_CAST_TEMPLATE_ID = "p2-b7-09-demilich-graveyard-cast-v1"
DEMILICH_GRAVEYARD_CAST_OP = "p2_b7_09_demilich_graveyard_cast"
DEMILICH_GRAVEYARD_CAST_HANDLER_ID = "choice.p2_b7_09.demilich_graveyard_cast.v1"
DEMILICH_GRAVEYARD_CAST_CAPABILITY = "static.demilich.cast_from_graveyard_exile_four_instant_sorcery"
DEMILICH_GRAVEYARD_CAST_EVENT = "p2.b7_09.demilich.graveyard_cast"
DEMILICH_GRAVEYARD_CAST_STATS_KEY = "p2_b7_09_demilich_graveyard_cast_records"
DEMILICH_GRAVEYARD_EXILE_COUNT = 4

DEVOURING_TENDRILS_NAME = "Devouring Tendrils"
DEVOURING_TENDRILS_TEMPLATE_ID = "p2-b7-09-devouring-tendrils-v1"
DEVOURING_TENDRILS_OP = "p2_b7_09_devouring_tendrils"
DEVOURING_TENDRILS_HANDLER_ID = "choice.p2_b7_09.devouring_tendrils.v1"
DEVOURING_TENDRILS_CAPABILITY = "spell.devouring_tendrils.bite_damage_and_delayed_death_life_gain"
DEVOURING_TENDRILS_EVENT = "p2.b7_09.devouring_tendrils.resolved"
DEVOURING_TENDRILS_DEATH_EVENT = "p2.b7_09.devouring_tendrils.delayed_life_gain"
DEVOURING_TENDRILS_STATS_KEY = "p2_b7_09_devouring_tendrils_records"
DEVOURING_TENDRILS_DELAYED_KEY = "p2_b7_09_devouring_tendrils_delayed_triggers"
DEVOURING_TENDRILS_LIFE_GAIN = 2

P2_B7_09_OPS: frozenset[str] = frozenset({
    DEMILICH_COST_REDUCTION_OP,
    DEMILICH_ATTACK_OP,
    DEMILICH_GRAVEYARD_CAST_OP,
    DEVOURING_TENDRILS_OP,
})


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------











def _card_db_entry(host_or_query: Any, card: Any) -> Any | None:
    db = _card_db(host_or_query)
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and oracle_id:
        lookup = getattr(db, "by_oracle_id", None)
        if callable(lookup):
            return lookup(str(oracle_id))
    return None




def _card_type_line(host_or_query: Any, card: Any) -> str:
    entry = _card_db_entry(host_or_query, card)
    if entry is not None:
        tl = getattr(entry, "type_line", None)
        if not tl and isinstance(entry, Mapping):
            tl = entry.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        tl = annotations.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    return ""


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    return type_parts(_card_type_line(host_or_query, card))


def _is_instant_or_sorcery(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "instant" in types or "sorcery" in types


def _is_creature(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types or "planeswalker" in types


def _card_power(host_or_query: Any, card: Any) -> int:
    base: int | None = None
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        raw = annotations.get("power")
        if isinstance(raw, int) and not isinstance(raw, bool):
            base = raw
        elif isinstance(raw, str):
            try:
                base = int(raw)
            except ValueError:
                base = None
    if base is None:
        entry = _card_db_entry(host_or_query, card)
        if entry is not None:
            raw = getattr(entry, "power", None)
            if raw is None and isinstance(entry, Mapping):
                raw = entry.get("power")
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str):
                try:
                    base = int(raw)
                except ValueError:
                    base = None
    power = base if base is not None else 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        plus = counters.get("+1/+1", 0)
        minus = counters.get("-1/-1", 0)
        if isinstance(plus, int) and not isinstance(plus, bool):
            power += plus
        if isinstance(minus, int) and not isinstance(minus, bool):
            power -= minus
    return max(0, power)


def _move_card_to_exile(sink: Any, card: Any, exiling_controller: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    owner_seat = str(getattr(card, "owner", exiling_controller) or exiling_controller)
    used_owner = False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        try:
            owner = ZoneTransitionOwner(sink)
            owner.move_card(oid, "exile", exiling_controller=exiling_controller)
            used_owner = True
        except Exception:
            used_owner = False
    if not used_owner:
        state = _resolve_state(sink)
        players = getattr(state, "players", None) or {}
        src_zone = str(getattr(card, "zone", "") or "")
        owner_state = players.get(owner_seat)
        if owner_state is not None and isinstance(getattr(owner_state, "zones", None), dict):
            if src_zone and src_zone in owner_state.zones:
                src_list = owner_state.zones[src_zone]
                if oid in src_list:
                    src_list.remove(oid)
            exile_list = owner_state.zones.setdefault("exile", [])
            if oid not in exile_list:
                exile_list.append(oid)
        card.zone = "exile"
        card.controller = owner_seat


def _apply_damage_to_permanent(host_or_query: Any, card: Any, amount: int) -> None:
    if amount <= 0:
        return
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    if "creature" in types:
        current = getattr(card, "marked_damage", 0)
        if not isinstance(current, int) or isinstance(current, bool):
            current = 0
        card.marked_damage = current + amount
    if "planeswalker" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            loyalty = counters.get("loyalty", 0)
            if isinstance(loyalty, int) and not isinstance(loyalty, bool):
                counters["loyalty"] = max(0, loyalty - amount)


# ---------------------------------------------------------------------------
# Demilich helpers
# ---------------------------------------------------------------------------

def count_instant_sorcery_spells_cast_this_turn(
    host_or_query: Any,
    controller: str,
) -> int:
    """Count instant and sorcery spells cast this turn by ``controller``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    count = 0
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            direct = stats.get("instant_sorcery_spells_cast_this_turn")
            if isinstance(direct, int) and not isinstance(direct, bool):
                count = max(count, direct)
            instants = stats.get("instants_cast_this_turn")
            sorceries = stats.get("sorceries_cast_this_turn")
            if (
                isinstance(instants, int) and not isinstance(instants, bool)
                and isinstance(sorceries, int) and not isinstance(sorceries, bool)
            ):
                count = max(count, instants + sorceries)
            turn_seq = _current_turn_sequence(host_or_query)
            cast_log = stats.get("spells_cast_this_turn")
            if isinstance(cast_log, list):
                log_count = 0
                for entry in cast_log:
                    if isinstance(entry, Mapping):
                        entry_turn = entry.get("turn_sequence")
                        if entry_turn is not None and entry_turn != turn_seq:
                            continue
                        tl = str(entry.get("type_line", "") or "")
                        if tl:
                            types, _sub, _sup = type_parts(tl)
                            if "instant" in types or "sorcery" in types:
                                log_count += 1
                count = max(count, log_count)
    return count


def demilich_blue_cost_reduction(
    host_or_query: Any,
    controller: str,
) -> dict[str, Any]:
    """Compute Demilich's {U} cost reduction and remaining blue pips."""
    cast_count = count_instant_sorcery_spells_cast_this_turn(host_or_query, controller)
    reduction = min(DEMILICH_BLUE_PIPS, max(0, cast_count))
    remaining_u = max(0, DEMILICH_BLUE_PIPS - reduction)
    return {
        "controller": controller,
        "instant_sorcery_cast_count": cast_count,
        "blue_reduction": reduction,
        "remaining_blue_pips": remaining_u,
        "remaining_mana_cost": "{U}" * remaining_u if remaining_u else "{0}",
    }


def _legal_graveyard_instant_sorcery_refs(
    host_or_query: Any,
    controller: str,
    *,
    exclude_object_id: str = "",
) -> tuple[str, ...]:
    """Return refs for instant or sorcery cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    graveyard = zones.get("graveyard") or ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in graveyard:
        if exclude_object_id and str(oid) == exclude_object_id:
            continue
        card = cards.get(oid)
        if card is None or getattr(card, "zone", None) != "graveyard":
            continue
        if _is_instant_or_sorcery(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def _next_demilich_copy_seq(pstate: Any) -> int:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    seq = stats.get(DEMILICH_COPY_SEQ_KEY, 0)
    if not isinstance(seq, int) or isinstance(seq, bool):
        seq = 0
    seq += 1
    stats[DEMILICH_COPY_SEQ_KEY] = seq
    return seq


# ---------------------------------------------------------------------------
# Devouring Tendrils helpers
# ---------------------------------------------------------------------------

def _legal_tendrils_source_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs for creatures controlled by ``controller`` on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "")) != controller:
            continue
        if _is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def _legal_tendrils_victim_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs for creatures or planeswalkers NOT controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "")) == controller:
            continue
        if _is_creature_or_planeswalker(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def check_devouring_tendrils_death_trigger(
    sink: Any,
    victim: Any,
) -> list[dict[str, Any]]:
    """Fire any pending Devouring Tendrils CR 603.7 delayed death triggers.

    Checks all players' ``stats[DEVOURING_TENDRILS_DELAYED_KEY]`` riders for
    entries matching ``victim`` (object_id or ref) on the current
    ``turn_sequence`` that have not yet triggered. Grants 2 life to the
    controller of each matching Devouring Tendrils resolution.
    """
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    if isinstance(victim, str):
        victim_oid = victim
        victim_ref = victim
    else:
        victim_oid = str(getattr(victim, "object_id", "") or "")
        victim_ref = str(getattr(victim, "ref", "") or "")

    triggered: list[dict[str, Any]] = []
    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(DEVOURING_TENDRILS_DELAYED_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or rider.get("triggered"):
                continue
            if rider.get("turn_sequence") != turn_seq:
                continue
            match_oid = str(rider.get("victim_object_id", "") or "")
            match_ref = str(rider.get("victim_ref", "") or "")
            if (
                (victim_oid and victim_oid in (match_oid, match_ref))
                or (victim_ref and victim_ref in (match_oid, match_ref))
            ):
                rider["triggered"] = True
                life_gain = int(rider.get("life_gain", DEVOURING_TENDRILS_LIFE_GAIN))
                if hasattr(pstate, "life"):
                    pstate.life += life_gain
                details = {
                    "controller": seat,
                    "source_ref": rider.get("source_ref", ""),
                    "victim_object_id": match_oid,
                    "victim_ref": match_ref,
                    "life_gained": life_gain,
                    "turn_sequence": turn_seq,
                }
                _log_event(
                    sink,
                    seat,
                    DEVOURING_TENDRILS_DEATH_EVENT,
                    f"{DEVOURING_TENDRILS_NAME}: delayed trigger — {seat} gains {life_gain} life",
                    details,
                )
                triggered.append(details)
    return triggered


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DemilichCostReductionIntent:
    controller: str
    source_ref: str
    instant_sorcery_cast_count: int
    blue_reduction: int
    remaining_blue_pips: int


@dataclass(frozen=True)
class DemilichAttackIntent:
    controller: str
    source_ref: str
    target_ref: str = ""
    cast_copy: bool = False


@dataclass(frozen=True)
class DemilichGraveyardCastIntent:
    controller: str
    source_ref: str
    source_object_id: str
    exile_refs: tuple[str, ...]


@dataclass(frozen=True)
class DevouringTendrilsResolveIntent:
    controller: str
    source_ref: str
    attacker_ref: str
    victim_ref: str


P2_B7_09_INTENT_TYPES: tuple[type, ...] = (
    DemilichCostReductionIntent,
    DemilichAttackIntent,
    DemilichGraveyardCastIntent,
    DevouringTendrilsResolveIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_demilich_cost_reduction(
    sink: Any,
    intent: DemilichCostReductionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "instant_sorcery_cast_count": intent.instant_sorcery_cast_count,
        "blue_reduction": intent.blue_reduction,
        "remaining_blue_pips": intent.remaining_blue_pips,
        "remaining_mana_cost": "{U}" * intent.remaining_blue_pips if intent.remaining_blue_pips else "{0}",
    }
    if pstate is not None:
        _ensure_stats_list(pstate, DEMILICH_COST_REDUCTION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DEMILICH_COST_REDUCTION_EVENT,
        f"{DEMILICH_NAME}: cost reduced by {intent.blue_reduction} {{U}} "
        f"(remaining {details['remaining_mana_cost']})",
        details,
    )
    return intent.controller, details


def _execute_demilich_attack(
    sink: Any,
    intent: DemilichAttackIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "exiled_ref": None,
        "copied_name": None,
        "copy_ref": None,
        "cast_copy": False,
        "skipped": False,
    }
    if not intent.target_ref:
        details["skipped"] = True
        if pstate is not None:
            _ensure_stats_list(pstate, DEMILICH_ATTACK_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DEMILICH_ATTACK_EVENT,
            f"{DEMILICH_NAME}: attack trigger skipped (no target chosen)",
            details,
        )
        return intent.controller, details

    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "zone", None) != "graveyard"
        or str(getattr(target, "owner", "")) != intent.controller
        or not _is_instant_or_sorcery(sink, target)
    ):
        details["skipped"] = True
        if pstate is not None:
            _ensure_stats_list(pstate, DEMILICH_ATTACK_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DEMILICH_ATTACK_EVENT,
            f"{DEMILICH_NAME}: target {intent.target_ref} is no longer legal",
            details,
        )
        return intent.controller, details

    _move_card_to_exile(sink, target, intent.controller)
    details["exiled_ref"] = str(getattr(target, "ref", ""))
    copied_name = str(getattr(target, "printed_name", "") or "")
    details["copied_name"] = copied_name

    seq = _next_demilich_copy_seq(pstate) if pstate is not None else 1
    copy_ref = f"copy:demilich:{intent.controller}:{seq}"
    details["copy_ref"] = copy_ref

    if intent.cast_copy:
        stack = getattr(state, "stack", None)
        if isinstance(stack, list):
            copy_item = StackItem(
                ref=copy_ref,
                stack_id=f"sid_demilich_copy_{seq}",
                label=f"{copied_name} (copy)",
                kind="spell",
                controller=intent.controller,
                source_object_id=str(getattr(target, "object_id", "") or ""),
                context={
                    "is_copy": True,
                    "copied_from_ref": str(getattr(target, "ref", "")),
                    "copied_by": DEMILICH_NAME,
                    "type_line": _card_type_line(sink, target),
                    "effects": [],
                },
            )
            stack.append(copy_item)
        if pstate is not None:
            stats = getattr(pstate, "stats", None)
            if not isinstance(stats, dict):
                stats = {}
                pstate.stats = stats
            prev = stats.get("instant_sorcery_spells_cast_this_turn", 0)
            if not isinstance(prev, int) or isinstance(prev, bool):
                prev = 0
            stats["instant_sorcery_spells_cast_this_turn"] = prev + 1
        details["cast_copy"] = True

    if pstate is not None:
        _ensure_stats_list(pstate, DEMILICH_ATTACK_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DEMILICH_ATTACK_EVENT,
        f"{DEMILICH_NAME}: exiled and copied {copied_name or intent.target_ref}"
        + (" (cast)" if details["cast_copy"] else " (not cast)"),
        details,
    )
    return intent.controller, details


def _execute_demilich_graveyard_cast(
    sink: Any,
    intent: DemilichGraveyardCastIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    exiled_refs: list[str] = []
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "controller": intent.controller,
        "exiled_refs": exiled_refs,
        "cast_succeeded": False,
        "cost_reduction": None,
    }

    if len(intent.exile_refs) != DEMILICH_GRAVEYARD_EXILE_COUNT or len(set(intent.exile_refs)) != DEMILICH_GRAVEYARD_EXILE_COUNT:
        if pstate is not None:
            _ensure_stats_list(pstate, DEMILICH_GRAVEYARD_CAST_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DEMILICH_GRAVEYARD_CAST_EVENT,
            f"{DEMILICH_NAME}: graveyard cast requires {DEMILICH_GRAVEYARD_EXILE_COUNT} distinct instant/sorcery cards",
            details,
        )
        return intent.controller, details

    cards_to_exile: list[Any] = []
    for ref in intent.exile_refs:
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or getattr(card, "zone", None) != "graveyard"
            or str(getattr(card, "owner", "")) != intent.controller
            or not _is_instant_or_sorcery(sink, card)
        ):
            if pstate is not None:
                _ensure_stats_list(pstate, DEMILICH_GRAVEYARD_CAST_STATS_KEY).append(dict(details))
            _log_event(
                sink,
                intent.controller,
                DEMILICH_GRAVEYARD_CAST_EVENT,
                f"{DEMILICH_NAME}: illegal graveyard exile cost card {ref}",
                details,
            )
            return intent.controller, details
        cards_to_exile.append(card)

    for card in cards_to_exile:
        _move_card_to_exile(sink, card, intent.controller)
        exiled_refs.append(str(getattr(card, "ref", "")))

    # Move Demilich itself from graveyard to stack if present.
    demilich_card = None
    cards = getattr(state, "cards", None) or {}
    if intent.source_object_id and intent.source_object_id in cards:
        demilich_card = cards[intent.source_object_id]
    elif intent.source_ref:
        demilich_card = _card_by_ref(sink, intent.source_ref)

    if demilich_card is not None and getattr(demilich_card, "zone", None) == "graveyard":
        oid = str(getattr(demilich_card, "object_id", "") or "")
        if pstate is not None and isinstance(getattr(pstate, "zones", None), dict):
            gy = pstate.zones.get("graveyard")
            if isinstance(gy, list) and oid in gy:
                gy.remove(oid)
            stack_zone = pstate.zones.setdefault("stack", [])
            if oid not in stack_zone:
                stack_zone.append(oid)
        demilich_card.zone = "stack"
        demilich_card.controller = intent.controller

    details["cost_reduction"] = demilich_blue_cost_reduction(sink, intent.controller)
    details["cast_succeeded"] = True

    if pstate is not None:
        _ensure_stats_list(pstate, DEMILICH_GRAVEYARD_CAST_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DEMILICH_GRAVEYARD_CAST_EVENT,
        f"{DEMILICH_NAME}: cast from graveyard exiling {len(exiled_refs)} instant/sorcery card(s)",
        details,
    )
    return intent.controller, details


def _execute_devouring_tendrils_resolve(
    sink: Any,
    intent: DevouringTendrilsResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    turn_seq = _current_turn_sequence(sink)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "attacker_ref": intent.attacker_ref,
        "victim_ref": intent.victim_ref,
        "damage_dealt": 0,
        "delayed_trigger_registered": False,
        "turn_sequence": turn_seq,
    }

    attacker = _card_by_ref(sink, intent.attacker_ref)
    victim = _card_by_ref(sink, intent.victim_ref)
    if (
        attacker is None
        or victim is None
        or getattr(attacker, "zone", None) != "battlefield"
        or getattr(victim, "zone", None) != "battlefield"
        or str(getattr(attacker, "controller", "")) != intent.controller
        or str(getattr(victim, "controller", "")) == intent.controller
        or not _is_creature(sink, attacker)
        or not _is_creature_or_planeswalker(sink, victim)
    ):
        if pstate is not None:
            _ensure_stats_list(pstate, DEVOURING_TENDRILS_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DEVOURING_TENDRILS_EVENT,
            f"{DEVOURING_TENDRILS_NAME}: one or more targets are no longer legal",
            details,
        )
        return intent.controller, details

    damage = _card_power(sink, attacker)
    _apply_damage_to_permanent(sink, victim, damage)
    details["damage_dealt"] = damage

    if pstate is not None:
        riders = _ensure_stats_list(pstate, DEVOURING_TENDRILS_DELAYED_KEY)
        riders.append({
            "source_ref": intent.source_ref,
            "victim_object_id": str(getattr(victim, "object_id", "") or ""),
            "victim_ref": str(getattr(victim, "ref", "") or ""),
            "controller": intent.controller,
            "turn_sequence": turn_seq,
            "life_gain": DEVOURING_TENDRILS_LIFE_GAIN,
            "triggered": False,
        })
        details["delayed_trigger_registered"] = True
        _ensure_stats_list(pstate, DEVOURING_TENDRILS_STATS_KEY).append(dict(details))

    _log_event(
        sink,
        intent.controller,
        DEVOURING_TENDRILS_EVENT,
        f"{DEVOURING_TENDRILS_NAME}: {intent.attacker_ref} dealt {damage} damage to {intent.victim_ref}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_09_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DemilichCostReductionIntent):
        return _execute_demilich_cost_reduction(sink, intent)
    if isinstance(intent, DemilichAttackIntent):
        return _execute_demilich_attack(sink, intent)
    if isinstance(intent, DemilichGraveyardCastIntent):
        return _execute_demilich_graveyard_cast(sink, intent)
    if isinstance(intent, DevouringTendrilsResolveIntent):
        return _execute_devouring_tendrils_resolve(sink, intent)
    raise TypeError(f"Unsupported p2_b7_09 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_09_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_09_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return bound


__all__ = [
    "ECSTATIC_BEAUTY_CAPABILITY",
    "ECSTATIC_BEAUTY_HANDLER_ID",
    "ECSTATIC_BEAUTY_NAME",
    "ECSTATIC_BEAUTY_OP",
    "ECSTATIC_BEAUTY_ORACLE_ID",
    "ECSTATIC_BEAUTY_RUNTIME_DEPS",
    "ECSTATIC_BEAUTY_TEMPLATE_ID",
    "EcstaticBeautyHandler",
    "EcstaticBeautyIntent",
    "FORETOLD_SOLDIER_CAPABILITY",
    "FORETOLD_SOLDIER_HANDLER_ID",
    "FORETOLD_SOLDIER_NAME",
    "FORETOLD_SOLDIER_OP",
    "FORETOLD_SOLDIER_ORACLE_ID",
    "FORETOLD_SOLDIER_RUNTIME_DEPS",
    "FORETOLD_SOLDIER_TEMPLATE_ID",
    "ForetoldSoldierExileForetoldHandler",
    "ForetoldSoldierExileForetoldIntent",
    "IMPENDING_FLUX_CAPABILITY",
    "IMPENDING_FLUX_HANDLER_ID",
    "IMPENDING_FLUX_NAME",
    "IMPENDING_FLUX_OP",
    "IMPENDING_FLUX_ORACLE_ID",
    "IMPENDING_FLUX_RUNTIME_DEPS",
    "IMPENDING_FLUX_TEMPLATE_ID",
    "ImpendingFluxHandler",
    "ImpendingFluxIntent",
    "P2_B2_24_CAPABILITIES",
    "P2_B2_24_HANDLERS",
    "P2_B2_24_INTENT_TYPES",
    "P2_B2_24_OPS",
    "P2_B2_24_ORACLE_IDS",
    "bind_ecstatic_beauty",
    "bind_foretold_soldier_exile_foretold",
    "bind_impending_flux",
    "bind_p2_b2_24_effect",
    "execute_ecstatic_beauty_intent",
    "execute_foretold_soldier_exile_foretold_intent",
    "execute_impending_flux_intent",
    "execute_p2_b2_24_intent",
]
