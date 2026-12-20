"""Consolidated P2 Stage B runtime module: bounce_exile_01_runtime.

Bundles: p2_b2_14_runtime, p2_b7_20_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from typing import Any, Mapping, Sequence

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392 as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_types_and_subtypes_4639e64a as _card_types_and_subtypes
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event


# === p2_b2_14_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

LAST_NIGHT_NAME = "Last Night Together"
LAST_NIGHT_ORACLE_ID = "0ad48edf-49e2-4f3a-b50e-11231a616752"
LAST_NIGHT_TEMPLATE_ID = "p2-b2-14-last-night-together-v1"
LAST_NIGHT_CAPABILITY = "spell.extra_combat.two_chosen_creatures_only"
LAST_NIGHT_OP = "p2_b2_14_last_night_together"
LAST_NIGHT_HANDLER_ID = "p2.b2_14.last-night-together.v1"
LAST_NIGHT_GRANT_PREFIX = "last-night-together:"
LAST_NIGHT_EFFECT_PREFIX = "last-night-together-combat:"
LAST_NIGHT_RUNTIME_DEPS: tuple[str, ...] = (
    "permanent.tap_state.fixed_set",
    "counter.producer.fixed_effect",
    "turn.phase.extra_combat_after_current",
)

MEMORY_WORM_NAME = "Memory Worm"
MEMORY_WORM_ORACLE_ID = "8fb39f48-10a1-4d9c-870a-eeda070bf12b"
MEMORY_WORM_TEMPLATE_ID = "p2-b2-14-memory-worm-paradox-v1"
MEMORY_WORM_CAPABILITY = "trigger.paradox.nonhand_cast_damage_loot_counter"
MEMORY_WORM_DAMAGE_OP = "p2_b2_14_memory_worm_damage"
MEMORY_WORM_DAMAGE_HANDLER_ID = "p2.b2_14.memory-worm-damage.v1"
MEMORY_WORM_DISCARD_OP = "p2_b2_14_memory_worm_discard_draw_counter"
MEMORY_WORM_DISCARD_HANDLER_ID = "choice.p2_b2_14.memory-worm-discard-draw-counter.v1"
MEMORY_WORM_RUNTIME_DEPS: tuple[str, ...] = (
    "damage.amount.positive",
    "damage.result.player_life",
    "zone.draw.library_to_hand",
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)

MISSY_NAME = "Missy"
MISSY_ORACLE_ID = "905610cd-1461-4f5a-b9c8-19b193b9d513"
MISSY_RETURN_TEMPLATE_ID = "p2-b2-14-missy-dies-cyberman-return-v1"
MISSY_RETURN_CAPABILITY = "trigger.dies.nonartifact_creature_return_face_down_tapped_cyberman"
MISSY_RETURN_OP = "p2_b2_14_missy_cyberman_return"
MISSY_RETURN_HANDLER_ID = "p2.b2_14.missy-cyberman-return.v1"
MISSY_RETURN_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

MISSY_END_STEP_TEMPLATE_ID = "p2-b2-14-missy-end-step-villainous-v1"
MISSY_END_STEP_CAPABILITY = "trigger.end_step.villainous_choice_artifact_damage_or_draw_chaos"
MISSY_END_STEP_OP = "p2_b2_14_missy_end_step_villainous"
MISSY_END_STEP_HANDLER_ID = "choice.p2_b2_14.missy-end-step-villainous.v1"
MISSY_APPLY_OP = "p2_b2_14_missy_villainous_apply"
MISSY_APPLY_HANDLER_ID = "p2.b2_14.missy-villainous-apply.v1"
MISSY_END_STEP_RUNTIME_DEPS: tuple[str, ...] = (
    "damage.amount.positive",
    "damage.result.player_life",
    "zone.draw.library_to_hand",
    "trigger.placement.apnap",
)

P2_B2_14_OPS = frozenset({
    LAST_NIGHT_OP,
    MEMORY_WORM_DAMAGE_OP,
    MEMORY_WORM_DISCARD_OP,
    MISSY_RETURN_OP,
    MISSY_END_STEP_OP,
    MISSY_APPLY_OP,
})

P2_B2_14_CAPABILITIES: tuple[str, ...] = (
    LAST_NIGHT_CAPABILITY,
    MEMORY_WORM_CAPABILITY,
    MISSY_RETURN_CAPABILITY,
    MISSY_END_STEP_CAPABILITY,
)

P2_B2_14_ORACLE_IDS: dict[str, str] = {
    LAST_NIGHT_NAME: LAST_NIGHT_ORACLE_ID,
    MEMORY_WORM_NAME: MEMORY_WORM_ORACLE_ID,
    MISSY_NAME: MISSY_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _require_resolving_item(sink: Any, stack_ref: str, actor: str, *, label: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


def _opponents_in_turn_order(host: Any, controller: str) -> tuple[str, ...]:
    """Return active opponents of ``controller`` in turn order starting after ``controller``."""
    active = set(host.active_seats)
    turn_order = tuple(host.state.turn_order) if getattr(host.state, "turn_order", None) else tuple(host.seats)
    if controller in turn_order:
        idx = turn_order.index(controller)
        ordered = turn_order[idx + 1 :] + turn_order[:idx]
    else:
        ordered = turn_order
    return tuple(seat for seat in ordered if seat != controller and seat in active)


def _source_ref_and_identities(host: Any, item: Any) -> tuple[str | None, str | None, str | None]:
    """Resolve (card_ref, object_id, logical_object_id) for a resolving stack item's source."""
    source_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    source_logical = item.context.get("source_logical_object_id")
    card = host.state.cards.get(source_oid) if isinstance(source_oid, str) and source_oid else None
    if card is not None:
        return card.ref, card.object_id, card.logical_object_id
    source_ref = getattr(item, "source_ref", None) or item.context.get("source_ref")
    return (
        source_ref if isinstance(source_ref, str) and source_ref else None,
        source_oid if isinstance(source_oid, str) and source_oid else None,
        source_logical if isinstance(source_logical, str) and source_logical else None,
    )


def _resolve_creature_card(host: Any, ref: str) -> Any | None:
    for card in host.state.cards.values():
        if card.ref != ref or card.zone != "battlefield" or card.phased_out:
            continue
        type_line = str(host._effective_card_data(card).get("type_line") or "")
        card_types, _, _ = host._type_parts(type_line)
        if "creature" in card_types:
            return card
    return None


def _is_controlled_artifact_creature(host: Any, card: Any, controller: str) -> bool:
    if card.zone != "battlefield" or card.phased_out or card.controller != controller:
        return False
    type_line = str(host._effective_card_data(card).get("type_line") or "")
    card_types, _, _ = host._type_parts(type_line)
    return "artifact" in card_types and "creature" in card_types


# ---------------------------------------------------------------------------
# 1. Last Night Together — extra combat restricted to chosen creatures
# ---------------------------------------------------------------------------


def last_night_together_attack_prohibits(state: Any, card: Any) -> bool:
    """Return True if an active Last Night Together extra combat forbids ``card`` from attacking."""
    queue = getattr(state, "main_phase_extra_combats", None)
    if queue is None:
        return False
    grant = getattr(queue, "combat_grant", None)
    if not isinstance(grant, str) or not grant.startswith(LAST_NIGHT_GRANT_PREFIX):
        return False
    target_effect_id = f"{LAST_NIGHT_EFFECT_PREFIX}{grant}"
    from ..continuous_effect_model import ContinuousObjectIdentity

    for effect in getattr(state, "continuous_effects", ()):
        if getattr(effect, "effect_id", None) == target_effect_id:
            identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
            return identity not in effect.locked_objects
    return False


@dataclass(frozen=True, slots=True)
class LastNightTogetherIntent:
    actor: str
    stack_ref: str
    target_refs: tuple[str, ...]
    counters: int
    keywords: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Last Night Together intent requires nonempty identities")
        if type(self.counters) is not int or self.counters < 1:
            raise SemanticNodeError("Last Night Together counters must be a positive integer")
        if not self.keywords or any(type(k) is not str or not k for k in self.keywords):
            raise SemanticNodeError("Last Night Together keywords must be nonempty strings")
        if any(type(r) is not str or not r for r in self.target_refs):
            raise SemanticNodeError("Last Night Together targets must be nonempty refs")


@dataclass(frozen=True, slots=True)
class LastNightTogetherHandler:
    operation: str = LAST_NIGHT_OP
    handler_id: str = LAST_NIGHT_HANDLER_ID
    schema_version: int = 1
    family: str = "turn.extra_combat"
    rule_references: tuple[str, ...] = ("500.8", "608.2b", "613.1f")
    capability_dependencies: tuple[str, ...] = LAST_NIGHT_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Last Night Together requires a resolving stack spell")
        actor = context.query.require_active_seat(context.actor)
        raw_targets = effect.get("_target_refs", ())
        if not isinstance(raw_targets, (list, tuple)):
            raise SemanticNodeError("Last Night Together targets must be a sequence")
        counters = effect.get("counters", 2)
        if type(counters) is not int or counters < 1:
            raise SemanticNodeError("Last Night Together counters must be a positive integer")
        raw_keywords = effect.get("keywords", ("Vigilance", "Indestructible", "Haste"))
        keywords = tuple(str(k) for k in raw_keywords)
        intent = LastNightTogetherIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            target_refs=tuple(str(r) for r in raw_targets),
            counters=counters,
            keywords=keywords,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_last_night_together_intent(sink: Any, intent: LastNightTogetherIntent) -> tuple[str, ...]:
    """Resolve Last Night Together on its legal chosen creatures and queue the extra combat."""
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..counter_state import CounterChange, commit_counter_changes, plan_counter_changes
    from ..extra_combat_model import own_main_phase_for_combat
    from ..object_predicate import ObjectQuerySpec
    from ..tap_state import set_permanent_tapped

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, label="Last Night Together")

    resolved_cards: list[Any] = []
    seen_oids: set[str] = set()
    for ref in intent.target_refs:
        card = _resolve_creature_card(sink, ref)
        if card is None or card.object_id in seen_oids:
            continue
        seen_oids.add(card.object_id)
        resolved_cards.append(card)

    if not resolved_cards:
        return ()

    # Untap them and put two +1/+1 counters on each of them.
    counter_changes: list[CounterChange] = []
    for card in resolved_cards:
        set_permanent_tapped(
            sink,
            card.ref,
            actor=intent.actor,
            tapped=False,
            reason=intent.reason,
            logical_object_id=card.logical_object_id,
        )
        counter_changes.append(
            CounterChange(
                "permanent",
                card.object_id,
                "+1/+1",
                intent.counters,
                expected_zone="battlefield",
                expected_logical_object_id=card.logical_object_id,
            )
        )
    commit_counter_changes(sink, plan_counter_changes(sink, counter_changes))

    # Grant vigilance, indestructible, and haste until end of turn AND lock
    # the exact chosen (object_id, logical_object_id) identities for the extra combat.
    grant_id = f"{LAST_NIGHT_GRANT_PREFIX}{item.ref}"
    locked = tuple(ContinuousObjectIdentity(c.object_id, c.logical_object_id) for c in resolved_cards)
    effect = ContinuousEffect(
        effect_id=f"{LAST_NIGHT_EFFECT_PREFIX}{grant_id}",
        source_id=item.source_object_id or item.card_object_id or item.ref,
        layer=Layer.ABILITY,
        sublayer="6",
        timestamp=sink._next_zone_timestamp(),
        operations=tuple(ContinuousOperation("add_ability", kw) for kw in intent.keywords),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=locked,
    )
    commit_continuous_effect(sink.state, effect)

    # "After this main phase, there is an additional combat phase."
    if own_main_phase_for_combat(sink.state, intent.actor):
        sink.turn_steps.schedule_main_phase_combat(
            intent.actor,
            source=getattr(item, "source_ref", None) or item.context.get("source_ref") or item.ref,
            grant=grant_id,
            follow_with_main=False,
        )

    return tuple(c.ref for c in resolved_cards)


# ---------------------------------------------------------------------------
# 2. Memory Worm — Paradox damage, discard, draw, +1/+1 counter
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MemoryWormDamageIntent:
    actor: str
    stack_ref: str
    source_ref: str | None
    source_object_id: str | None
    source_logical_object_id: str | None
    target_player: str
    amount: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.target_player, self.reason)):
            raise SemanticNodeError("Memory Worm damage intent requires nonempty identities")
        if type(self.amount) is not int or self.amount < 1:
            raise SemanticNodeError("Memory Worm damage amount must be a positive integer")


@dataclass(frozen=True, slots=True)
class MemoryWormDamageHandler:
    operation: str = MEMORY_WORM_DAMAGE_OP
    handler_id: str = MEMORY_WORM_DAMAGE_HANDLER_ID
    schema_version: int = 1
    family: str = "damage.noncombat"
    rule_references: tuple[str, ...] = ("120.3a", "603.2", "608.2h")
    capability_dependencies: tuple[str, ...] = MEMORY_WORM_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Memory Worm damage requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        target_player = effect.get("_target_player")
        if type(target_player) is not str or not target_player:
            raise SemanticNodeError("Memory Worm damage requires a target player")
        amount = effect.get("amount", 2)
        if type(amount) is not int or amount < 1:
            raise SemanticNodeError("Memory Worm damage amount must be a positive integer")
        source_ref = effect.get("_source_ref")
        source_oid = effect.get("_source_object_id")
        source_logical = effect.get("_source_logical_object_id")
        intent = MemoryWormDamageIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref if isinstance(source_ref, str) and source_ref else context.source.card_ref,
            source_object_id=source_oid if isinstance(source_oid, str) and source_oid else context.source.object_id,
            source_logical_object_id=(
                source_logical if isinstance(source_logical, str) and source_logical else context.source.logical_object_id
            ),
            target_player=target_player,
            amount=amount,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_memory_worm_damage_intent(sink: Any, intent: MemoryWormDamageIntent) -> int:
    """Deal Memory Worm's 2 noncombat damage to the target player (LKI-safe)."""
    from ..damage import damage_proposal, resolve_damage_batch

    _require_resolving_item(sink, intent.stack_ref, intent.actor, label="Memory Worm")
    if intent.target_player not in sink.active_seats:
        return 0
    source_ref = intent.source_ref
    if source_ref is None and intent.source_object_id:
        src = sink.state.cards.get(intent.source_object_id)
        source_ref = src.ref if src is not None else None
    proposal = damage_proposal(
        sink,
        proposal_id=f"{intent.stack_ref}:memory-worm-damage",
        actor=intent.actor,
        source_ref=source_ref,
        target=intent.target_player,
        amount=intent.amount,
        combat=False,
        reason=intent.reason,
    )
    resolve_damage_batch(sink, [proposal])
    return intent.amount


@dataclass(frozen=True, slots=True)
class MemoryWormDiscardDrawCounterIntent:
    actor: str
    stack_ref: str
    target_player: str
    discard_ref: str | None
    discard_expected_logical_object_id: str | None
    source_object_id: str | None
    source_logical_object_id: str | None
    counter: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.target_player, self.counter, self.reason)
        ):
            raise SemanticNodeError("Memory Worm loot intent requires nonempty identities")
        if self.discard_ref is not None and (type(self.discard_ref) is not str or not self.discard_ref):
            raise SemanticNodeError("Memory Worm discard_ref must be a nonempty string or None")


def execute_memory_worm_discard_draw_counter_intent(
    sink: Any,
    intent: MemoryWormDiscardDrawCounterIntent,
) -> dict[str, Any]:
    """Discard the chosen card (if any), then draw a card, then add +1/+1 counter to Memory Worm."""
    from ..counter_state import CounterChange, commit_counter_changes, plan_counter_changes
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    _require_resolving_item(sink, intent.stack_ref, intent.actor, label="Memory Worm")

    discarded_ref: str | None = None
    if intent.target_player in sink.active_seats:
        if intent.discard_ref is not None:
            card = next(
                (
                    c
                    for c in sink.state.cards.values()
                    if c.ref == intent.discard_ref
                    and c.zone == "hand"
                    and c.owner == intent.target_player
                    and (
                        intent.discard_expected_logical_object_id is None
                        or c.logical_object_id == intent.discard_expected_logical_object_id
                    )
                ),
                None,
            )
            if card is not None:
                ZoneTransitionOwner(sink).move_card(
                    card.object_id,
                    "graveyard",
                    reason=f"{intent.reason} discard",
                    semantic_events=True,
                    transition_kind=ZoneTransitionKind.DISCARD,
                )
                discarded_ref = card.ref

        sink.apply_effect(
            {"op": "draw", "player": intent.target_player, "count": 1, "private": True},
            actor=intent.actor,
        )

    counter_added = False
    if intent.source_object_id and intent.source_logical_object_id:
        worm = sink.state.cards.get(intent.source_object_id)
        if (
            worm is not None
            and worm.zone == "battlefield"
            and not worm.phased_out
            and worm.logical_object_id == intent.source_logical_object_id
        ):
            commit_counter_changes(
                sink,
                plan_counter_changes(
                    sink,
                    [
                        CounterChange(
                            "permanent",
                            worm.object_id,
                            intent.counter,
                            1,
                            expected_zone="battlefield",
                            expected_logical_object_id=worm.logical_object_id,
                        )
                    ],
                ),
            )
            counter_added = True

    return {
        "discarded": discarded_ref,
        "drew": intent.target_player in sink.active_seats,
        "counter_added": counter_added,
    }


# ---------------------------------------------------------------------------
# 3. Missy — face-down tapped Cyberman return + end-step villainous choice
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MissyCybermanReturnIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    expected_zone_change_counter: int | None
    was_token: bool
    tapped: bool
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.card_ref, self.expected_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("Missy return intent requires nonempty identities")
        if type(self.was_token) is not bool or type(self.tapped) is not bool:
            raise SemanticNodeError("Missy return flags must be booleans")


@dataclass(frozen=True, slots=True)
class MissyCybermanReturnHandler:
    operation: str = MISSY_RETURN_OP
    handler_id: str = MISSY_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.face_down_entry"
    rule_references: tuple[str, ...] = ("603.6c", "608.2h", "708.2a", "708.9")
    capability_dependencies: tuple[str, ...] = MISSY_RETURN_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Missy return requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        card_ref = effect.get("_dying_card_ref")
        expected_logical = effect.get("_dying_logical_object_id")
        if type(card_ref) is not str or not card_ref or type(expected_logical) is not str or not expected_logical:
            raise SemanticNodeError("Missy return requires dying creature identity")
        raw_zcc = effect.get("_dying_zone_change_counter")
        expected_zcc = raw_zcc if type(raw_zcc) is int else None
        was_token = bool(effect.get("_dying_token", False))
        tapped = bool(effect.get("tapped", True))
        intent = MissyCybermanReturnIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            card_ref=card_ref,
            expected_logical_object_id=expected_logical,
            expected_zone_change_counter=expected_zcc,
            was_token=was_token,
            tapped=tapped,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_missy_cyberman_return_intent(sink: Any, intent: MissyCybermanReturnIntent) -> str | None:
    """Return the dead nonartifact creature from graveyard face down and tapped as a 2/2 Cyberman."""
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..manifest import MANIFEST_MARKER
    from ..object_predicate import ObjectQuerySpec
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind
    from .bounce_exile_03_runtime import CYBERSHIP_EFFECT_PREFIX

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, label="Missy")

    # Tokens cease to exist in graveyard and can never return (CR 111.7).
    if intent.was_token:
        return None

    card = next(
        (
            c
            for c in sink.state.cards.values()
            if c.ref == intent.card_ref
            and c.zone == "graveyard"
            and c.logical_object_id == intent.expected_logical_object_id
            and (
                intent.expected_zone_change_counter is None
                or c.zone_change_counter == intent.expected_zone_change_counter
            )
        ),
        None,
    )
    if card is None or card.is_token:
        return None

    moved = ZoneTransitionOwner(sink).move_card(
        card.object_id,
        "battlefield",
        controller=intent.actor,
        tapped=intent.tapped,
        effect_face_down=True,
        reason=intent.reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.ORDINARY,
    )
    if moved is None or moved.zone != "battlefield":
        return None

    # Missy's face-down creatures are NOT manifested (Scryfall 2023-10-13):
    # only morph/disguise etc. allows turning them face up, and only the
    # controller may look at them.
    moved.annotations.pop(MANIFEST_MARKER, None)

    # Reuse Cybership's Layer 4 prefix so expire_cybership_cyberman_effect clears
    # Artifact + Cyberman automatically if the creature is ever turned face up.
    effect = ContinuousEffect(
        effect_id=f"{CYBERSHIP_EFFECT_PREFIX}{moved.logical_object_id}",
        source_id=item.source_object_id or intent.stack_ref,
        layer=Layer.TYPE,
        sublayer="4",
        timestamp=sink._next_zone_timestamp(),
        operations=(
            ContinuousOperation("add_types", ("Artifact",), field="card_types"),
            ContinuousOperation("add_types", ("Cyberman",), field="subtypes"),
        ),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=(ContinuousObjectIdentity(moved.object_id, moved.logical_object_id),),
    )
    commit_continuous_effect(sink.state, effect)
    return moved.ref


@dataclass(frozen=True, slots=True)
class MissyVillainousApplyIntent:
    actor: str
    stack_ref: str
    opponent: str
    branch: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.opponent, self.reason)):
            raise SemanticNodeError("Missy villainous apply intent requires nonempty identities")
        if self.branch not in ("damage", "draw_chaos"):
            raise SemanticNodeError(f"Invalid Missy villainous choice branch {self.branch!r}")


@dataclass(frozen=True, slots=True)
class MissyVillainousApplyHandler:
    operation: str = MISSY_APPLY_OP
    handler_id: str = MISSY_APPLY_HANDLER_ID
    schema_version: int = 1
    family: str = "villainous_choice.apply"
    rule_references: tuple[str, ...] = ("311.7", "603.2", "701.55")
    capability_dependencies: tuple[str, ...] = MISSY_END_STEP_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Missy villainous apply requires a resolving stack trigger")
        controller = effect.get("_controller")
        actor = controller if isinstance(controller, str) and controller else context.actor
        actor = context.query.require_active_seat(actor)
        opponent = effect.get("opponent")
        branch = effect.get("branch")
        if type(opponent) is not str or not opponent or branch not in ("damage", "draw_chaos"):
            raise SemanticNodeError("Missy villainous apply effect is malformed")
        intent = MissyVillainousApplyIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            opponent=opponent,
            branch=branch,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_missy_villainous_apply_intent(sink: Any, intent: MissyVillainousApplyIntent) -> dict[str, Any]:
    """Perform one opponent's chosen Missy villainous option immediately (CR 701.55)."""
    from ..damage import damage_proposal, resolve_damage_batch

    _require_resolving_item(sink, intent.stack_ref, intent.actor, label="Missy")

    if intent.branch == "damage":
        if intent.opponent not in sink.active_seats:
            return {"branch": "damage", "sources": 0, "total_damage": 0}
        artifact_creatures = sorted(
            (c for c in sink.state.cards.values() if _is_controlled_artifact_creature(sink, c, intent.actor)),
            key=lambda c: (c.ref, c.object_id),
        )
        proposals = [
            damage_proposal(
                sink,
                proposal_id=f"{intent.stack_ref}:missy-dmg:{intent.opponent}:{card.object_id}",
                actor=intent.actor,
                source_ref=card.ref,
                target=intent.opponent,
                amount=1,
                combat=False,
                reason=intent.reason,
            )
            for card in artifact_creatures
        ]
        if proposals:
            resolve_damage_batch(sink, proposals)
        return {
            "branch": "damage",
            "sources": len(proposals),
            "total_damage": len(proposals),
        }

    # branch == "draw_chaos": controller draws a card and chaos ensues (CR 311.7).
    sink.apply_effect(
        {"op": "draw", "player": intent.actor, "count": 1, "private": True},
        actor=intent.actor,
    )
    chaos_sources = 0
    planar = getattr(sink.state, "planar", None)
    if planar is not None and hasattr(planar, "chaos_triggers"):
        from ..rules.planes import Chaos

        chaos_sources = len(planar.chaos_triggers(Chaos.CHAOS_ENSUES))
    sink._log(
        intent.actor,
        "chaos.ensues",
        "Chaos ensues.",
        {
            "source": intent.stack_ref,
            "opponent": intent.opponent,
            "chaos_sources": chaos_sources,
        },
        importance=2,
        changed_players=[intent.actor],
    )
    return {"branch": "draw_chaos", "drew": 1, "chaos_ensued": True, "chaos_sources": chaos_sources}


# ---------------------------------------------------------------------------
# Stack effect binders
# ---------------------------------------------------------------------------


def bind_p2_b2_14_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == LAST_NIGHT_OP:
        return {
            **dict(raw_effect),
            "_target_refs": list(item.targets),
        }
    if op == MEMORY_WORM_DAMAGE_OP:
        target_player = item.targets[0] if item.targets else None
        source_ref, source_oid, source_logical = _source_ref_and_identities(host, item)
        return {
            **dict(raw_effect),
            "_target_player": target_player,
            "_source_ref": source_ref,
            "_source_object_id": source_oid,
            "_source_logical_object_id": source_logical,
        }
    if op == MEMORY_WORM_DISCARD_OP:
        target_player = item.targets[0] if item.targets else None
        source_ref, source_oid, source_logical = _source_ref_and_identities(host, item)
        return {
            **dict(raw_effect),
            "player": target_player,
            "_controller": item.controller,
            "_target_player": target_player,
            "_source_ref": source_ref,
            "_source_object_id": source_oid,
            "_source_logical_object_id": source_logical,
        }
    if op == MISSY_RETURN_OP:
        return {
            **dict(raw_effect),
            "_dying_card_ref": item.context.get("card"),
            "_dying_logical_object_id": item.context.get("card_object_identity"),
            "_dying_zone_change_counter": item.context.get("card_zone_change_counter"),
            "_dying_token": bool(item.context.get("token", False)),
        }
    if op == MISSY_END_STEP_OP:
        if "_controller" in raw_effect:
            return dict(raw_effect)
        opponents = _opponents_in_turn_order(host, item.controller)
        return {
            **dict(raw_effect),
            "player": opponents[0] if opponents else item.controller,
            "_controller": item.controller,
            "_remaining_opponents": list(opponents[1:]) if opponents else [],
            "_has_opponents": bool(opponents),
        }
    if op == MISSY_APPLY_OP:
        return {
            **dict(raw_effect),
            "_controller": raw_effect.get("_controller") or item.controller,
        }
    return None


# ---------------------------------------------------------------------------
# Registries & dispatcher
# ---------------------------------------------------------------------------

P2_B2_14_HANDLERS = (
    LastNightTogetherHandler(),
    MemoryWormDamageHandler(),
    MissyCybermanReturnHandler(),
    MissyVillainousApplyHandler(),
)

P2_B2_14_INTENT_TYPES = (
    LastNightTogetherIntent,
    MemoryWormDamageIntent,
    MemoryWormDiscardDrawCounterIntent,
    MissyCybermanReturnIntent,
    MissyVillainousApplyIntent,
)


def execute_p2_b2_14_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, LastNightTogetherIntent):
        return intent.actor, execute_last_night_together_intent(sink, intent)
    if isinstance(intent, MemoryWormDamageIntent):
        return intent.actor, execute_memory_worm_damage_intent(sink, intent)
    if isinstance(intent, MemoryWormDiscardDrawCounterIntent):
        return intent.actor, execute_memory_worm_discard_draw_counter_intent(sink, intent)
    if isinstance(intent, MissyCybermanReturnIntent):
        return intent.actor, execute_missy_cyberman_return_intent(sink, intent)
    if isinstance(intent, MissyVillainousApplyIntent):
        return intent.actor, execute_missy_villainous_apply_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_14 intent {type(intent).__name__}")


# === p2_b7_20_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SERPENT_NAME = "Serpent of Yawning Depths"
SERPENT_TEMPLATE_ID = "p2-b7-20-serpent-of-yawning-depths-v1"
SERPENT_OP = "p2_b7_20_serpent_of_yawning_depths"
SERPENT_HANDLER_ID = "choice.p2_b7_20.serpent_of_yawning_depths.v1"
SERPENT_CAPABILITY = "static.serpent_of_yawning_depths.sea_monster_evasion"
SERPENT_EVENT = "p2.b7_20.serpent_of_yawning_depths.evaluated"
SERPENT_STATS_KEY = "p2_b7_20_serpent_of_yawning_depths_records"
SEA_MONSTER_SUBTYPES: frozenset[str] = frozenset(
    {"kraken", "leviathan", "octopus", "serpent"}
)

AGONIZING_REMORSE_NAME = "Agonizing Remorse"
AGONIZING_REMORSE_TEMPLATE_ID = "p2-b7-20-agonizing-remorse-v1"
AGONIZING_REMORSE_OP = "p2_b7_20_agonizing_remorse"
AGONIZING_REMORSE_HANDLER_ID = "choice.p2_b7_20.agonizing_remorse.v1"
AGONIZING_REMORSE_CAPABILITY = (
    "spell.agonizing_remorse.reveal_hand_or_graveyard_exile_lose_life"
)
AGONIZING_REMORSE_EVENT = "p2.b7_20.agonizing_remorse.resolved"
AGONIZING_REMORSE_STATS_KEY = "p2_b7_20_agonizing_remorse_records"
AGONIZING_REMORSE_LIFE_LOSS = 1

P2_B7_20_OPS: frozenset[str] = frozenset(
    {
        SERPENT_OP,
        AGONIZING_REMORSE_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

















def _resolve_default_opponent(host_or_query: Any, controller: str) -> str:
    state = _resolve_state(host_or_query)
    turn_order = list(getattr(state, "turn_order", ()) or ())
    players = getattr(state, "players", None) or {}
    for seat in turn_order:
        if seat != controller and seat in players:
            pstate = players[seat]
            if getattr(pstate, "in_game", True):
                return str(seat)
    for seat, pstate in players.items():
        if seat != controller and getattr(pstate, "in_game", True):
            return str(seat)
    return ""


# ---------------------------------------------------------------------------
# Serpent of Yawning Depths helpers
# ---------------------------------------------------------------------------

def is_sea_monster_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` has subtype Kraken, Leviathan, Octopus, or Serpent."""
    if card is None:
        return False
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    return bool(subtypes & SEA_MONSTER_SUBTYPES)


def controller_has_serpent_of_yawning_depths(
    host_or_query: Any,
    controller: str,
) -> bool:
    """Return True iff ``controller`` controls a Serpent of Yawning Depths on the battlefield."""
    if not controller:
        return False
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        name = str(getattr(card, "printed_name", None) or getattr(card, "name", None) or "")
        if name == SERPENT_NAME:
            return True
    return False


def serpent_of_yawning_depths_applies(
    host_or_query: Any,
    attacker_card: Any,
    *,
    controller: str | None = None,
) -> bool:
    """Return True iff Serpent of Yawning Depths restricts blockers for ``attacker_card``."""
    if attacker_card is None:
        return False
    attacker_ctrl = (
        str(controller)
        if controller is not None
        else str(getattr(attacker_card, "controller", "") or "")
    )
    if not attacker_ctrl:
        return False
    if not controller_has_serpent_of_yawning_depths(host_or_query, attacker_ctrl):
        return False
    return is_sea_monster_card(host_or_query, attacker_card)


def can_block_under_serpent_of_yawning_depths(
    host_or_query: Any,
    attacker_card: Any,
    blocker_card: Any,
) -> bool:
    """CR 509.1b: Return False iff Serpent of Yawning Depths forbids ``blocker_card`` from blocking ``attacker_card``."""
    if not serpent_of_yawning_depths_applies(host_or_query, attacker_card):
        return True
    return is_sea_monster_card(host_or_query, blocker_card)


def filter_legal_blockers_for_serpent(
    host_or_query: Any,
    attacker_card: Any,
    candidate_blocker_cards: Sequence[Any],
) -> tuple[Any, ...]:
    """Filter ``candidate_blocker_cards`` to those allowed to block under Serpent of Yawning Depths."""
    if not serpent_of_yawning_depths_applies(host_or_query, attacker_card):
        return tuple(candidate_blocker_cards)
    return tuple(
        blocker
        for blocker in candidate_blocker_cards
        if is_sea_monster_card(host_or_query, blocker)
    )


# ---------------------------------------------------------------------------
# Agonizing Remorse helpers
# ---------------------------------------------------------------------------

def is_nonland_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` is not a land card."""
    if card is None:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "land" not in types


def agonizing_remorse_candidates(
    host_or_query: Any,
    target_opponent: str,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Return ``(revealed_hand_refs, hand_nonland_refs, graveyard_refs, all_legal_refs)``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(target_opponent)
    if pstate is None:
        return (), (), (), ()
    cards = getattr(state, "cards", None) or {}
    hand_oids = list(pstate.zones.get("hand") or ())
    gy_oids = list(pstate.zones.get("graveyard") or ())

    revealed_hand_refs: list[str] = []
    hand_nonland_refs: list[str] = []
    for oid in hand_oids:
        card = cards.get(oid)
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        revealed_hand_refs.append(ref)
        if is_nonland_card(host_or_query, card):
            hand_nonland_refs.append(ref)

    graveyard_refs: list[str] = []
    for oid in gy_oids:
        card = cards.get(oid)
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        graveyard_refs.append(ref)

    all_legal_refs = tuple(hand_nonland_refs) + tuple(graveyard_refs)
    return (
        tuple(revealed_hand_refs),
        tuple(hand_nonland_refs),
        tuple(graveyard_refs),
        all_legal_refs,
    )


def _find_card_zone_for_remorse(
    host_or_query: Any,
    target_opponent: str,
    ref: str,
) -> tuple[str | None, str | None]:
    """Return ``(object_id, zone)`` for ``ref`` in ``target_opponent``'s hand or graveyard."""
    if not ref:
        return None, None
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(target_opponent)
    if pstate is None:
        return None, None
    cards = getattr(state, "cards", None) or {}
    for zone in ("hand", "graveyard"):
        for oid in list(pstate.zones.get(zone) or ()):
            card = cards.get(oid)
            if card is not None and str(getattr(card, "ref", "") or "") == ref:
                return str(oid), zone
    return None, None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SerpentOfYawningDepthsStaticIntent:
    controller: str
    source_ref: str
    capability: str = SERPENT_CAPABILITY


@dataclass(frozen=True)
class AgonizingRemorseIntent:
    controller: str
    source_ref: str
    target_opponent: str
    chosen_ref: str | None = None
    chosen_zone: str | None = None
    revealed_hand_refs: tuple[str, ...] = ()
    life_loss: int = AGONIZING_REMORSE_LIFE_LOSS
    capability: str = AGONIZING_REMORSE_CAPABILITY


P2_B7_20_INTENT_TYPES = (
    SerpentOfYawningDepthsStaticIntent,
    AgonizingRemorseIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_serpent(
    sink: Any,
    intent: SerpentOfYawningDepthsStaticIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    active = controller_has_serpent_of_yawning_depths(sink, intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "active": active,
        "subtypes": sorted(SEA_MONSTER_SUBTYPES),
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, SERPENT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SERPENT_EVENT,
        f"{SERPENT_NAME}: static blocking restriction active={active}",
        details,
    )
    return intent.controller, details


def _execute_agonizing_remorse(
    sink: Any,
    intent: AgonizingRemorseIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    ctrl_state = players.get(intent.controller)
    opp_state = players.get(intent.target_opponent)

    exiled_oid: str | None = None
    exiled_ref: str | None = None
    exiled_from_zone: str | None = None
    reason = "no_legal_card"

    if intent.chosen_ref and opp_state is not None:
        oid, zone = _find_card_zone_for_remorse(
            sink, intent.target_opponent, intent.chosen_ref
        )
        if oid is not None and zone is not None:
            card = cards.get(oid)
            if zone == "hand" and not is_nonland_card(sink, card):
                reason = "chosen_hand_card_is_land"
            else:
                if callable(getattr(sink, "active_seats", None)):
                    from ..zone_transitions import ZoneTransitionOwner

                    ZoneTransitionOwner(sink).move_card(
                        oid,
                        "exile",
                        exiling_controller=intent.controller,
                    )
                else:
                    src_zone = opp_state.zones.get(zone)
                    if isinstance(src_zone, list) and oid in src_zone:
                        src_zone.remove(oid)
                    owner_seat = str(
                        getattr(card, "owner", None) or intent.target_opponent
                    )
                    owner_state = players.get(owner_seat) or opp_state
                    exile_zone = owner_state.zones.setdefault("exile", [])
                    exile_zone.append(oid)
                    if card is not None:
                        card.zone = "exile"
                        card.controller = intent.controller
                exiled_oid = oid
                exiled_ref = intent.chosen_ref
                exiled_from_zone = zone
                reason = f"exiled_from_{zone}"

    life_lost = int(intent.life_loss)
    if ctrl_state is not None and life_lost > 0:
        ctrl_state.life = int(getattr(ctrl_state, "life", 0)) - life_lost

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_opponent": intent.target_opponent,
        "revealed_hand_refs": list(intent.revealed_hand_refs),
        "chosen_ref": intent.chosen_ref,
        "exiled_ref": exiled_ref,
        "exiled_oid": exiled_oid,
        "exiled_from_zone": exiled_from_zone,
        "life_lost": life_lost,
        "reason": reason,
    }
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, AGONIZING_REMORSE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        AGONIZING_REMORSE_EVENT,
        f"{AGONIZING_REMORSE_NAME}: {reason}, lost {life_lost} life",
        details,
    )
    return intent.controller, details


def execute_p2_b7_20_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SerpentOfYawningDepthsStaticIntent):
        return _execute_serpent(sink, intent)
    if isinstance(intent, AgonizingRemorseIntent):
        return _execute_agonizing_remorse(sink, intent)
    raise TypeError(f"Unsupported p2_b7_20 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_20_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_20_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == AGONIZING_REMORSE_OP:
        target_opp = str(
            bound.get("target_opponent")
            or (item_ctx.get("target_opponent") if isinstance(item_ctx, Mapping) else "")
            or _resolve_default_opponent(host, controller)
        )
        if target_opp:
            bound["target_opponent"] = target_opp
        if isinstance(item_ctx, Mapping) and "chosen_ref" not in bound and "chosen_ref" in item_ctx:
            bound["chosen_ref"] = item_ctx["chosen_ref"]

    return bound


__all__ = [
    "LAST_NIGHT_CAPABILITY",
    "LAST_NIGHT_EFFECT_PREFIX",
    "LAST_NIGHT_GRANT_PREFIX",
    "LAST_NIGHT_HANDLER_ID",
    "LAST_NIGHT_NAME",
    "LAST_NIGHT_OP",
    "LAST_NIGHT_ORACLE_ID",
    "LAST_NIGHT_RUNTIME_DEPS",
    "LAST_NIGHT_TEMPLATE_ID",
    "LastNightTogetherHandler",
    "LastNightTogetherIntent",
    "MEMORY_WORM_CAPABILITY",
    "MEMORY_WORM_DAMAGE_HANDLER_ID",
    "MEMORY_WORM_DAMAGE_OP",
    "MEMORY_WORM_DISCARD_HANDLER_ID",
    "MEMORY_WORM_DISCARD_OP",
    "MEMORY_WORM_NAME",
    "MEMORY_WORM_ORACLE_ID",
    "MEMORY_WORM_RUNTIME_DEPS",
    "MEMORY_WORM_TEMPLATE_ID",
    "MISSY_APPLY_HANDLER_ID",
    "MISSY_APPLY_OP",
    "MISSY_END_STEP_CAPABILITY",
    "MISSY_END_STEP_HANDLER_ID",
    "MISSY_END_STEP_OP",
    "MISSY_END_STEP_RUNTIME_DEPS",
    "MISSY_END_STEP_TEMPLATE_ID",
    "MISSY_NAME",
    "MISSY_ORACLE_ID",
    "MISSY_RETURN_CAPABILITY",
    "MISSY_RETURN_HANDLER_ID",
    "MISSY_RETURN_OP",
    "MISSY_RETURN_RUNTIME_DEPS",
    "MISSY_RETURN_TEMPLATE_ID",
    "MemoryWormDamageHandler",
    "MemoryWormDamageIntent",
    "MemoryWormDiscardDrawCounterIntent",
    "MissyCybermanReturnHandler",
    "MissyCybermanReturnIntent",
    "MissyVillainousApplyHandler",
    "MissyVillainousApplyIntent",
    "P2_B2_14_CAPABILITIES",
    "P2_B2_14_HANDLERS",
    "P2_B2_14_INTENT_TYPES",
    "P2_B2_14_OPS",
    "P2_B2_14_ORACLE_IDS",
    "bind_p2_b2_14_effect",
    "execute_last_night_together_intent",
    "execute_memory_worm_damage_intent",
    "execute_memory_worm_discard_draw_counter_intent",
    "execute_missy_cyberman_return_intent",
    "execute_missy_villainous_apply_intent",
    "execute_p2_b2_14_intent",
    "last_night_together_attack_prohibits",
]
