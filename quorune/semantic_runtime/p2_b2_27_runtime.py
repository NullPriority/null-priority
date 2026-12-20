"""Stage B real runtime handlers, bindings, intents, and shared helpers for P2
Batch 2 ``p2-sb-40`` (``p2-b2-27``).

Cards covered (``casting.additional_cost`` bundle):
1. Me, the Immortal (``26ad696e-9f17-4110-9c59-b9211e662900``, WHO)
   - Node 0: At the beginning of combat on your turn, put your choice of a
     +1/+1, first strike, vigilance, or menace counter on Me.
   - Node 1: Counters remain on Me as it moves to any zone other than a
     player's hand or library.
   - Node 2: Already exact & trusted (``self-graveyard-fixed-discard-v1``).
2. Run for Your Life (``c95bedcc-911f-4c0f-a148-1cf5787e82bd``, WHO)
   - Node 0: One or two target creatures each gain haste until end of turn.
     They can't be blocked this turn except by creatures with haste.
   - Node 1: Already exact & trusted (``fixed-public-cast-lifecycle-v1``, Escape).
3. Start the TARDIS (``31b72bcc-2f45-4ff8-8e4b-27c020ff0e32``, WHO)
   - Node 0: Surveil 2, then draw a card. You may planeswalk.
   - Node 1: Already exact & trusted (``fixed-public-cast-lifecycle-v1``, Jump-start).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..rules.p2_haste_combat import (
    SKULLBRIAR_NON_RETAINING_ZONES,
    SkullbriarZoneMoveResult,
    resolve_skullbriar_zone_change_counters,
    skullbriar_effective_pt,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

ME_IMMORTAL_NAME = "Me, the Immortal"
ME_IMMORTAL_ORACLE_ID = "26ad696e-9f17-4110-9c59-b9211e662900"
ME_IMMORTAL_COMBAT_TEMPLATE_ID = "p2-b2-27-me-immortal-combat-counter-v1"
ME_IMMORTAL_COMBAT_CAPABILITY = "trigger.beginning_combat.me_immortal_counter_choice"
ME_IMMORTAL_COMBAT_OP = "p2_b2_27_me_immortal_combat_counter"
ME_IMMORTAL_COMBAT_HANDLER_ID = "choice.p2_b2_27.me_immortal_combat_counter.v1"
ME_IMMORTAL_COMBAT_CHOICES: tuple[str, ...] = (
    "+1/+1",
    "first strike",
    "vigilance",
    "menace",
)
ME_IMMORTAL_COMBAT_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
    "trigger.placement.apnap",
)

ME_IMMORTAL_REMAIN_TEMPLATE_ID = "p2-b2-27-me-immortal-counters-remain-v1"
ME_IMMORTAL_REMAIN_CAPABILITY = "static.zone_change.me_immortal_counters_remain"
ME_IMMORTAL_REMAIN_OP = "p2_b2_27_me_immortal_counters_remain"
ME_IMMORTAL_REMAIN_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "zone.change.destination_replacement",
    "trigger.event.normalized_zone_change",
)
ME_IMMORTAL_NON_RETAINING_ZONES: frozenset[str] = SKULLBRIAR_NON_RETAINING_ZONES

RUN_FOR_YOUR_LIFE_NAME = "Run for Your Life"
RUN_FOR_YOUR_LIFE_ORACLE_ID = "c95bedcc-911f-4c0f-a148-1cf5787e82bd"
RUN_FOR_YOUR_LIFE_TEMPLATE_ID = "p2-b2-27-run-for-your-life-resolve-v1"
RUN_FOR_YOUR_LIFE_CAPABILITY = "spell.run_for_your_life_haste_and_haste_only_block"
RUN_FOR_YOUR_LIFE_OP = "p2_b2_27_run_for_your_life_resolve"
RUN_FOR_YOUR_LIFE_HANDLER_ID = "p2.b2_27.run_for_your_life_resolve.v1"
RUN_FOR_YOUR_LIFE_DEPS: tuple[str, ...] = (
    "combat.attack.haste",
    "combat.declaration.temporary_blocker_predicate",
    "continuous.resolution.fixed_keyword_zone_object",
)

START_TARDIS_NAME = "Start the TARDIS"
START_TARDIS_ORACLE_ID = "31b72bcc-2f45-4ff8-8e4b-27c020ff0e32"
START_TARDIS_TEMPLATE_ID = "p2-b2-27-start-the-tardis-resolve-v1"
START_TARDIS_CAPABILITY = "spell.start_the_tardis_surveil_draw_optional_planeswalk"
START_TARDIS_PLANESWALK_OP = "p2_b2_27_optional_planeswalk"
START_TARDIS_PLANESWALK_HANDLER_ID = "choice.p2_b2_27.optional_planeswalk.v1"
START_TARDIS_DEPS: tuple[str, ...] = (
    "library.surveil.fixed_controller",
    "zone.draw.library_to_hand",
    "casting.additional_cost.zone_change.fixed_discard",
)

P2_B2_27_CAPABILITIES: tuple[str, ...] = (
    ME_IMMORTAL_COMBAT_CAPABILITY,
    ME_IMMORTAL_REMAIN_CAPABILITY,
    RUN_FOR_YOUR_LIFE_CAPABILITY,
    START_TARDIS_CAPABILITY,
)

P2_B2_27_ORACLE_IDS: dict[str, str] = {
    ME_IMMORTAL_NAME: ME_IMMORTAL_ORACLE_ID,
    RUN_FOR_YOUR_LIFE_NAME: RUN_FOR_YOUR_LIFE_ORACLE_ID,
    START_TARDIS_NAME: START_TARDIS_ORACLE_ID,
}

P2_B2_27_OPS: frozenset[str] = frozenset({
    ME_IMMORTAL_COMBAT_OP,
    ME_IMMORTAL_REMAIN_OP,
    RUN_FOR_YOUR_LIFE_OP,
    START_TARDIS_PLANESWALK_OP,
})


def _find_resolving_stack_item(sink: Any, stack_ref: str) -> Any | None:
    """Locate the resolving stack item by ref, scanning top-down."""
    for candidate in reversed(sink.state.stack):
        if candidate.ref == stack_ref:
            return candidate
    return None


# ---------------------------------------------------------------------------
# 1. Me, the Immortal — beginning-of-combat counter choice + counter retention
# ---------------------------------------------------------------------------


def bind_me_immortal_combat_counter(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Me, the Immortal's beginning-of-combat trigger to its source incarnation."""
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Me, the Immortal combat counter trigger requires a resolving triggered ability")
    source_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    source_logical = (
        item.context.get("source_logical_object_id")
        or (source_card.logical_object_id if source_card is not None else None)
    )
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["_stack_ref"] = item.ref
    bound["_source_object_id"] = item.source_object_id
    bound["_source_ref"] = source_card.ref if source_card is not None else ""
    bound["_expected_logical_object_id"] = str(source_logical or "")
    return bound


@dataclass(frozen=True, slots=True)
class MeImmortalCombatCounterIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    expected_logical_object_id: str
    counter_name: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.source_object_id, self.reason)
        ):
            raise SemanticNodeError("Me, the Immortal counter intent requires nonempty identities")
        if self.counter_name not in ME_IMMORTAL_COMBAT_CHOICES:
            raise SemanticNodeError(
                f"Counter {self.counter_name!r} is not legal for Me, the Immortal"
            )


def execute_me_immortal_combat_counter_intent(
    sink: Any,
    intent: MeImmortalCombatCounterIntent,
) -> str | None:
    """Place the chosen counter on Me, the Immortal if it is still the same battlefield object."""
    from ..counter_placement import (
        CounterPlacementError,
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..errors import GameRuleError

    item = _find_resolving_stack_item(sink, intent.stack_ref)
    if (
        item is None
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Me, the Immortal counter requires its resolving trigger")
    card = sink.state.cards.get(intent.source_object_id)
    # CR 400.7: if Me left the battlefield before resolution, do nothing.
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or (
            intent.expected_logical_object_id
            and card.logical_object_id != intent.expected_logical_object_id
        )
    ):
        return None
    event_id = f"counter.place:{item.ref}:{card.ref}:{intent.counter_name}"
    try:
        prepared = prepare_counter_placements(
            sink,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=card.object_id,
                    counter_name=intent.counter_name,
                    amount=1,
                    placing_player=intent.actor,
                    source_ref=card.ref,
                    effect_generated=True,
                ),
            ),
            selections=(),
            event_ids=(event_id,),
        )
        commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    return card.ref


def apply_me_immortal_zone_change_counters(
    *,
    origin_zone: str,
    destination_zone: str,
    counters: Mapping[str, int],
    has_ability_in_origin_zone: bool = True,
    is_copy: bool = False,
) -> SkullbriarZoneMoveResult:
    """Evaluate Me, the Immortal's counter retention across a zone change.

    Reuses ``resolve_skullbriar_zone_change_counters`` (identical CR semantics):
    - Retains ALL counter types moving to any zone other than hand or library
      (ruling 12276).
    - Requires Me to have the ability in the origin zone (ruling 12273:
      Yixlid Jailer vs Humility).
    - Retained counters are not "placed" (ruling 12271: Doubling Season ignored).
    - A copy retains counters leaving the battlefield, then loses retention
      for future zone changes (ruling 12272).
    """
    return resolve_skullbriar_zone_change_counters(
        origin_zone=origin_zone,
        destination_zone=destination_zone,
        counters=counters,
        has_ability_in_origin_zone=has_ability_in_origin_zone,
        is_copy=is_copy,
    )


def me_immortal_effective_pt(
    counters: Mapping[str, int],
    *,
    base_power: int = 3,
    base_toughness: int = 3,
) -> tuple[int, int]:
    """Compute Me, the Immortal's P/T in any zone (ruling 12277)."""
    return skullbriar_effective_pt(base_power, base_toughness, counters)


# ---------------------------------------------------------------------------
# 2. Run for Your Life — haste + can't be blocked except by haste (EOT)
# ---------------------------------------------------------------------------


def bind_run_for_your_life(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Run for Your Life's legal resolving target creatures (CR 608.2b)."""
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise ValueError("Run for Your Life requires a resolving spell or spell copy")
    by_ref = {card.ref: card for card in host.state.cards.values()}
    bound_targets: list[dict[str, str]] = []
    for raw_ref in (item.targets or ()):
        ref = str(raw_ref)
        card = by_ref.get(ref)
        if card is not None and card.zone == "battlefield" and not card.phased_out:
            bound_targets.append({
                "ref": card.ref,
                "object_id": card.object_id,
                "logical_object_id": card.logical_object_id,
            })
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["_stack_ref"] = item.ref
    bound["_targets"] = bound_targets
    return bound


@dataclass(frozen=True, slots=True)
class RunForYourLifeIntent:
    actor: str
    stack_ref: str
    target_entries: tuple[tuple[str, str, str], ...]  # (ref, object_id, logical_object_id)
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Run for Your Life intent requires nonempty identities")
        if len(self.target_entries) > 2:
            raise SemanticNodeError("Run for Your Life targets at most two creatures")


@dataclass(frozen=True, slots=True)
class RunForYourLifeHandler:
    operation: str = RUN_FOR_YOUR_LIFE_OP
    handler_id: str = RUN_FOR_YOUR_LIFE_HANDLER_ID
    schema_version: int = 1
    family: str = "combat.evasion_and_haste"
    rule_references: tuple[str, ...] = ("509.1", "509.1b", "608.2b", "613.1f", "702.10")
    capability_dependencies: tuple[str, ...] = RUN_FOR_YOUR_LIFE_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Run for Your Life requires a resolving stack spell")
        actor = context.query.require_active_seat(context.actor)
        raw_targets = effect.get("_targets", ())
        entries: list[tuple[str, str, str]] = []
        for entry in raw_targets:
            if isinstance(entry, Mapping):
                ref = str(entry.get("ref") or "")
                oid = str(entry.get("object_id") or "")
                lid = str(entry.get("logical_object_id") or "")
                if ref and oid:
                    entries.append((ref, oid, lid))
        intent = RunForYourLifeIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or context.source.stack_ref),
            target_entries=tuple(entries),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_run_for_your_life_intent(
    sink: Any,
    intent: RunForYourLifeIntent,
) -> tuple[str, ...]:
    """Grant haste and haste-only-blocker restriction until EOT to legal target creatures."""
    from ..continuous_effects import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionEffectSource,
        create_resolution_continuous_effect,
    )
    from ..fixed_blocker_restrictions import FixedBlockerRestrictionSpec
    from ..rules.temporary_declaration_restrictions import (
        commit_temporary_declaration_restriction,
    )

    item = _find_resolving_stack_item(sink, intent.stack_ref)
    if (
        item is None
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Run for Your Life requires its resolving stack spell")

    legal_targets = []
    for _ref, oid, lid in intent.target_entries:
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "battlefield" or card.phased_out:
            continue
        if lid and card.logical_object_id != lid:
            continue
        data = sink._effective_card_data(card)
        types, _, _ = sink._type_parts(str(data.get("type_line") or ""))
        if "creature" not in types:
            continue
        legal_targets.append(card)

    if not legal_targets:
        return ()

    source_oid = item.card_object_id or item.source_object_id
    source_card = sink.state.cards.get(source_oid) if source_oid else None
    source_lid = (
        source_card.logical_object_id
        if source_card is not None
        else item.context.get("source_logical_object_id")
    )
    source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=source_oid if source_lid is not None else None,
        logical_object_id=str(source_lid) if source_lid is not None else None,
        card_ref=source_card.ref if source_card is not None else None,
    )
    blocker_spec = FixedBlockerRestrictionSpec(
        schema_version=2,
        kind="keyword",
        quality="haste",
        except_matching=True,
    ).to_dict()

    with sink.transaction():
        # Layer 6: each legal target creature gains haste until end of turn.
        create_resolution_continuous_effect(
            sink,
            source=source,
            targets=tuple(legal_targets),
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation("add_ability", "Haste"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        # CR 509.1b: can't be blocked this turn except by creatures with haste.
        for target in legal_targets:
            commit_temporary_declaration_restriction(
                sink,
                card=target,
                source=source,
                kind=blocker_spec,
            )

    return tuple(card.ref for card in legal_targets)


# ---------------------------------------------------------------------------
# 3. Start the TARDIS — optional planeswalk (no-op outside Planechase)
# ---------------------------------------------------------------------------


def bind_optional_planeswalk(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Start the TARDIS's optional planeswalk step."""
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise ValueError("Start the TARDIS optional planeswalk requires a resolving spell or spell copy")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["_stack_ref"] = item.ref
    bound["_has_planar_table"] = getattr(host.state, "planar_table", None) is not None
    return bound


@dataclass(frozen=True, slots=True)
class OptionalPlaneswalkIntent:
    actor: str
    stack_ref: str
    planeswalk: bool
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Optional planeswalk intent requires nonempty identities")
        if type(self.planeswalk) is not bool:
            raise SemanticNodeError("Optional planeswalk flag must be a boolean")


def execute_optional_planeswalk_intent(
    sink: Any,
    intent: OptionalPlaneswalkIntent,
) -> bool:
    """Planeswalk if accepted and playing Planechase; otherwise no-op (ruling 15740)."""
    if not intent.planeswalk:
        return False
    planar_table = getattr(sink.state, "planar_table", None)
    if planar_table is None:
        return False
    item = _find_resolving_stack_item(sink, intent.stack_ref)
    if (
        item is None
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Optional planeswalk requires its resolving stack spell")
    planar_table.commit_walk(sink, item)
    return True


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_27_HANDLERS: tuple[Any, ...] = (
    RunForYourLifeHandler(),
)

P2_B2_27_INTENT_TYPES = (
    MeImmortalCombatCounterIntent,
    RunForYourLifeIntent,
    OptionalPlaneswalkIntent,
)


def execute_p2_b2_27_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, MeImmortalCombatCounterIntent):
        return intent.actor, execute_me_immortal_combat_counter_intent(sink, intent)
    if isinstance(intent, RunForYourLifeIntent):
        return intent.actor, execute_run_for_your_life_intent(sink, intent)
    if isinstance(intent, OptionalPlaneswalkIntent):
        return intent.actor, execute_optional_planeswalk_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_27 intent {type(intent).__name__}")


def bind_p2_b2_27_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == ME_IMMORTAL_COMBAT_OP:
        return bind_me_immortal_combat_counter(host, item, raw_effect)
    if op == RUN_FOR_YOUR_LIFE_OP:
        return bind_run_for_your_life(host, item, raw_effect)
    if op == START_TARDIS_PLANESWALK_OP:
        return bind_optional_planeswalk(host, item, raw_effect)
    return None


__all__ = [
    "ME_IMMORTAL_COMBAT_CAPABILITY",
    "ME_IMMORTAL_COMBAT_CHOICES",
    "ME_IMMORTAL_COMBAT_DEPS",
    "ME_IMMORTAL_COMBAT_HANDLER_ID",
    "ME_IMMORTAL_COMBAT_OP",
    "ME_IMMORTAL_COMBAT_TEMPLATE_ID",
    "ME_IMMORTAL_NAME",
    "ME_IMMORTAL_NON_RETAINING_ZONES",
    "ME_IMMORTAL_ORACLE_ID",
    "ME_IMMORTAL_REMAIN_CAPABILITY",
    "ME_IMMORTAL_REMAIN_DEPS",
    "ME_IMMORTAL_REMAIN_OP",
    "ME_IMMORTAL_REMAIN_TEMPLATE_ID",
    "MeImmortalCombatCounterIntent",
    "OptionalPlaneswalkIntent",
    "P2_B2_27_CAPABILITIES",
    "P2_B2_27_HANDLERS",
    "P2_B2_27_INTENT_TYPES",
    "P2_B2_27_OPS",
    "P2_B2_27_ORACLE_IDS",
    "RUN_FOR_YOUR_LIFE_CAPABILITY",
    "RUN_FOR_YOUR_LIFE_DEPS",
    "RUN_FOR_YOUR_LIFE_HANDLER_ID",
    "RUN_FOR_YOUR_LIFE_NAME",
    "RUN_FOR_YOUR_LIFE_OP",
    "RUN_FOR_YOUR_LIFE_ORACLE_ID",
    "RUN_FOR_YOUR_LIFE_TEMPLATE_ID",
    "RunForYourLifeHandler",
    "RunForYourLifeIntent",
    "START_TARDIS_CAPABILITY",
    "START_TARDIS_DEPS",
    "START_TARDIS_NAME",
    "START_TARDIS_ORACLE_ID",
    "START_TARDIS_PLANESWALK_HANDLER_ID",
    "START_TARDIS_PLANESWALK_OP",
    "START_TARDIS_TEMPLATE_ID",
    "apply_me_immortal_zone_change_counters",
    "bind_me_immortal_combat_counter",
    "bind_optional_planeswalk",
    "bind_p2_b2_27_effect",
    "bind_run_for_your_life",
    "execute_me_immortal_combat_counter_intent",
    "execute_optional_planeswalk_intent",
    "execute_p2_b2_27_intent",
    "execute_run_for_your_life_intent",
    "me_immortal_effective_pt",
]
