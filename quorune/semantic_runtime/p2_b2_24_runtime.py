"""Stage B real runtime handlers, binders, and intents for P2 Batch 2 ``p2-sb-38`` (``p2-b2-24``).

Cards covered (``casting.lifecycle`` Suspend / Foretell / Paradox bundle):
1. Ecstatic Beauty (``724d933c-6e5f-458c-9b39-83b4662693ea``, WHO)
   - Node 0: Exile the top three cards of your library. You may play those cards
     until end of turn. Put four time counters on each of those cards that has
     suspend.
   - Node 1: Suspend 4—{R} (native ``casting.lifecycle.fixed_public``).
2. Impending Flux (``7089512e-f9b6-4d8e-bccc-29e6785cc041``, WHO)
   - Node 0: Paradox — Impending Flux deals X damage to each opponent and each
     creature they control, where X is 1 plus the number of spells you've cast
     from anywhere other than your hand this turn.
   - Node 1: Foretell {1}{R}{R} (native ``casting.lifecycle.fixed_public``).
3. The Foretold Soldier (``02a45719-ee4a-49c4-96ec-a140cd6e1547``, WHO)
   - Node 0/1: Must be blocked if able; can't be blocked by more than one creature
     (native ``combat.declaration.typed_components``).
   - Node 2: Whenever this creature deals damage, exile it face down. It becomes
     foretold.
   - Node 3: Foretell {1}{G} (native ``casting.lifecycle.fixed_public``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
