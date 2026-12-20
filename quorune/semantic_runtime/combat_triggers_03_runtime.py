"""Consolidated P2 Stage B runtime module: combat_triggers_03_runtime.

Bundles: p2_b2_27_runtime, p2_b5_17_runtime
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
from .semantic_runtime_helpers_02 import shared_find_resolving_stack_item_350a8a8c as _find_resolving_stack_item
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_in_hand_1a27f09d as _in_hand
from .semantic_runtime_helpers_02 import shared_in_graveyard_4c762151 as _in_graveyard
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_card_ae813483 as _is_creature_card
from .semantic_runtime_helpers_03 import shared_is_land_card_8c729111 as _is_land_card
from .semantic_runtime_helpers_03 import shared_log_event_69e6ee2a as _log_event
from .semantic_runtime_helpers_02 import shared_move_card_276ac44c as _move_card
from .semantic_runtime_helpers_03 import shared_draw_one_card_e484da44 as _draw_one_card


# === p2_b2_27_runtime ===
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


# === p2_b5_17_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SCOUT_THE_CITY_ORACLE_ID = "ecb8e283-5cdb-4e6a-bdff-546c1617363c"
SCOUT_THE_CITY_NAME = "Scout the City"
SCOUT_THE_CITY_CAPABILITY = "spell.scout_the_city.modal_mill_or_destroy_flying"
SCOUT_THE_CITY_CHOOSE_ONE_OP = "p2_b5_17_scout_the_city_choose_one"
SCOUT_THE_CITY_CHOOSE_ONE_HANDLER_ID = "choice.p2_b5_17.scout_the_city_choose_one.v1"
SCOUT_THE_CITY_LOOK_AROUND_OP = "p2_b5_17_scout_the_city_look_around"
SCOUT_THE_CITY_LOOK_AROUND_HANDLER_ID = "choice.p2_b5_17.scout_the_city_look_around.v1"
SCOUT_THE_CITY_LOOK_AROUND_PICK_OP = "p2_b5_17_scout_the_city_look_around_pick"
SCOUT_THE_CITY_LOOK_AROUND_PICK_HANDLER_ID = "choice.p2_b5_17.scout_the_city_look_around_pick.v1"
SCOUT_THE_CITY_BRING_DOWN_OP = "p2_b5_17_scout_the_city_bring_down"
SCOUT_THE_CITY_BRING_DOWN_HANDLER_ID = "choice.p2_b5_17.scout_the_city_bring_down.v1"

SCOUT_THE_CITY_MODE_EVENT = "p2.b5_17.scout_the_city.mode_chosen"
SCOUT_THE_CITY_LOOK_AROUND_EVENT = "p2.b5_17.scout_the_city.look_around_milled"
SCOUT_THE_CITY_LOOK_AROUND_PICK_EVENT = "p2.b5_17.scout_the_city.look_around_picked"
SCOUT_THE_CITY_BRING_DOWN_EVENT = "p2.b5_17.scout_the_city.bring_down_resolved"
SCOUT_THE_CITY_MILL_COUNT = 3
SCOUT_THE_CITY_LIFE_GAIN = 3
SCOUT_THE_CITY_LAST_MILLED_STAT_KEY = "p2_b5_17_scout_the_city_last_milled"

SCOUT_THE_CITY_MODES: tuple[str, ...] = ("look_around", "bring_down")

TRICKSTERS_STRATAGEM_ORACLE_ID = "170ee399-d3cd-40ef-a340-193c0f0f6002"
TRICKSTERS_STRATAGEM_NAME = "Trickster's Stratagem"
TRICKSTERS_STRATAGEM_CAPABILITY = "spell.tricksters_stratagem.tuck_and_connive"
TRICKSTERS_STRATAGEM_OP = "p2_b5_17_tricksters_stratagem"
TRICKSTERS_STRATAGEM_HANDLER_ID = "choice.p2_b5_17.tricksters_stratagem.v1"
TRICKSTERS_STRATAGEM_TUCK_OP = "p2_b5_17_tricksters_stratagem_tuck"
TRICKSTERS_STRATAGEM_TUCK_HANDLER_ID = "choice.p2_b5_17.tricksters_stratagem_tuck.v1"
TRICKSTERS_STRATAGEM_CONNIVE_OP = "p2_b5_17_tricksters_stratagem_connive"
TRICKSTERS_STRATAGEM_CONNIVE_HANDLER_ID = "choice.p2_b5_17.tricksters_stratagem_connive.v1"
TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP = "p2_b5_17_tricksters_stratagem_connive_discard"
TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_HANDLER_ID = (
    "choice.p2_b5_17.tricksters_stratagem_connive_discard.v1"
)

TRICKSTERS_STRATAGEM_TARGET_EVENT = "p2.b5_17.tricksters_stratagem.targeted"
TRICKSTERS_STRATAGEM_TUCK_EVENT = "p2.b5_17.tricksters_stratagem.tucked"
TRICKSTERS_STRATAGEM_CONNIVE_DRAW_EVENT = "p2.b5_17.tricksters_stratagem.connive_drew"
TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_EVENT = "p2.b5_17.tricksters_stratagem.connive_discarded"

TRICKSTERS_STRATAGEM_POSITIONS: tuple[str, ...] = ("second_from_top", "bottom")

_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker", "kindred"}
)

P2_B5_17_ORACLE_IDS: dict[str, str] = {
    SCOUT_THE_CITY_NAME: SCOUT_THE_CITY_ORACLE_ID,
    TRICKSTERS_STRATAGEM_NAME: TRICKSTERS_STRATAGEM_ORACLE_ID,
}

P2_B5_17_OPS: frozenset[str] = frozenset(
    {
        SCOUT_THE_CITY_CHOOSE_ONE_OP,
        SCOUT_THE_CITY_LOOK_AROUND_OP,
        SCOUT_THE_CITY_LOOK_AROUND_PICK_OP,
        SCOUT_THE_CITY_BRING_DOWN_OP,
        TRICKSTERS_STRATAGEM_OP,
        TRICKSTERS_STRATAGEM_TUCK_OP,
        TRICKSTERS_STRATAGEM_CONNIVE_OP,
        TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



























def _is_permanent_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if any(t in _PERMANENT_TYPES for t in types):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if any(
            annotations.get(flag) is True
            for flag in (
                "is_artifact",
                "is_battle",
                "is_creature",
                "is_enchantment",
                "is_land",
                "is_planeswalker",
                "is_permanent",
            )
        ):
            return True
    return False




def _has_keyword(host_or_query: Any, card: Any, keyword: str) -> bool:
    kw_lower = keyword.lower()
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get(kw_lower) is True or annotations.get(f"has_{kw_lower}") is True:
            return True
        ann_kws = annotations.get("keywords")
        if isinstance(ann_kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in ann_kws):
                return True
        granted = annotations.get("granted_keywords")
        if isinstance(granted, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in granted):
                return True
    card_kws = getattr(card, "keywords", None)
    if isinstance(card_kws, (list, tuple, set, frozenset)):
        if any(str(k).lower() == kw_lower for k in card_kws):
            return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if isinstance(rec_kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in rec_kws):
                return True
    return False








def _player_stats(state: Any, seat: str) -> dict[str, Any] | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        return None
    return stats


def _add_plus_one_counter(card: Any, amount: int = 1) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        setattr(card, "counters", counters)
    new_val = int(counters.get("+1/+1", 0) or 0) + amount
    counters["+1/+1"] = new_val
    return new_val


def _place_in_library_position(sink: Any, card: Any, owner_seat: str, position: str) -> int:
    """Move ``card`` from its current zone into ``owner_seat``'s library.

    Library convention: ``lib[-1]`` is the top card, ``lib[0]`` is the bottom card.
    Returns the final index in ``lib``.
    """
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    _move_card(sink, card, "library", controller=owner_seat, tapped=False)

    players = getattr(state, "players", None) or {}
    pstate = players.get(owner_seat)
    if pstate is None:
        return -1
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return -1
    lib = zones.get("library")
    if not isinstance(lib, list):
        return -1

    # Remove from whatever position _move_card placed it in, then insert at target index.
    lib[:] = [x for x in lib if x != object_id and x != card_ref]
    if position == "second_from_top":
        insert_idx = max(0, len(lib) - 1) if lib else 0
    else:
        insert_idx = 0
    lib.insert(insert_idx, object_id)
    return insert_idx


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def last_milled_refs_for_scout(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return permanent card refs in ``seat``'s graveyard from the most recent
    Scout the City mill stored on ``PlayerState.stats``.
    """
    state = _resolve_state(host_or_query)
    stats = _player_stats(state, seat)
    if not stats:
        return ()
    raw = stats.get(SCOUT_THE_CITY_LAST_MILLED_STAT_KEY)
    if not isinstance(raw, (list, tuple)):
        return ()
    refs: list[str] = []
    for item in raw:
        card = _card_by_object_id_or_ref(state, str(item))
        if card is None:
            continue
        if not _in_graveyard(card) or _card_owner(card) != seat:
            continue
        if _is_permanent_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_flying_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield with flying."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        if _has_keyword(host_or_query, card, "flying"):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield controlled by an opponent."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) == controller:
            continue
        if _is_creature_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_own_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if _is_creature_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_hand_cards(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of cards currently in ``seat``'s hand."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_hand(card):
            continue
        if _card_owner(card) != seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(refs)


def owner_of_card_ref(host_or_query: Any, ref: str) -> str:
    card = _card_by_object_id_or_ref(host_or_query, ref)
    if card is None:
        return ""
    return _card_owner(card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScoutTheCityModeIntent:
    actor: str
    source_ref: str
    mode: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ScoutTheCityLookAroundIntent:
    actor: str
    source_ref: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ScoutTheCityLookAroundPickIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ScoutTheCityBringDownIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TrickstersStratagemTargetIntent:
    actor: str
    source_ref: str
    target_creature_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TrickstersStratagemTuckIntent:
    actor: str
    source_ref: str
    target_creature_ref: str
    position: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TrickstersStratagemConniveDrawIntent:
    actor: str
    source_ref: str
    connive_target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TrickstersStratagemConniveDiscardIntent:
    actor: str
    source_ref: str
    connive_target_ref: str
    discard_card_ref: str | None
    turn_sequence: int


P2_B5_17_INTENT_TYPES = (
    ScoutTheCityModeIntent,
    ScoutTheCityLookAroundIntent,
    ScoutTheCityLookAroundPickIntent,
    ScoutTheCityBringDownIntent,
    TrickstersStratagemTargetIntent,
    TrickstersStratagemTuckIntent,
    TrickstersStratagemConniveDrawIntent,
    TrickstersStratagemConniveDiscardIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_17_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_17_OPS:
        return None
    if raw_effect.get("p2_b5_17_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_17_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == SCOUT_THE_CITY_CHOOSE_ONE_OP:
            for key in ("mode", "card_ref", "target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == SCOUT_THE_CITY_LOOK_AROUND_OP:
            if "card_ref" not in bound and "card_ref" in item_ctx:
                bound["card_ref"] = item_ctx["card_ref"]
        elif op == SCOUT_THE_CITY_LOOK_AROUND_PICK_OP:
            if "card_ref" not in bound and "card_ref" in item_ctx:
                bound["card_ref"] = item_ctx["card_ref"]
        elif op == SCOUT_THE_CITY_BRING_DOWN_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == TRICKSTERS_STRATAGEM_OP:
            for key in (
                "target_creature_ref",
                "position",
                "connive_target_ref",
                "discard_card_ref",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == TRICKSTERS_STRATAGEM_TUCK_OP:
            for key in ("target_creature_ref", "position", "controller", "connive_target_ref", "discard_card_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == TRICKSTERS_STRATAGEM_CONNIVE_OP:
            for key in ("connive_target_ref", "discard_card_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_OP:
            for key in ("connive_target_ref", "discard_card_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_scout_the_city_mode(
    sink: Any,
    intent: ScoutTheCityModeIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        SCOUT_THE_CITY_MODE_EVENT,
        f"{SCOUT_THE_CITY_NAME}: chose mode {intent.mode}",
        details,
    )
    return intent.actor, details


def _execute_scout_the_city_look_around(
    sink: Any,
    intent: ScoutTheCityLookAroundIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    milled_refs: list[str] = []

    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        lib = zones.get("library") if isinstance(zones, dict) else None
        if isinstance(lib, list):
            for _ in range(SCOUT_THE_CITY_MILL_COUNT):
                if not lib:
                    break
                top_oid = str(lib[-1])
                card = _card_by_object_id_or_ref(state, top_oid)
                if card is None:
                    lib.pop()
                    continue
                _move_card(sink, card, "graveyard", controller=_card_owner(card), tapped=False)
                milled_refs.append(str(getattr(card, "ref", "") or top_oid))

        old_life = int(getattr(pstate, "life", 0) or 0)
        pstate.life = old_life + SCOUT_THE_CITY_LIFE_GAIN
        stats = _player_stats(state, actor)
        if stats is not None:
            stats[SCOUT_THE_CITY_LAST_MILLED_STAT_KEY] = list(milled_refs)
    else:
        old_life = 0

    details = {
        "source_ref": intent.source_ref,
        "milled_refs": list(milled_refs),
        "milled_count": len(milled_refs),
        "life_gained": SCOUT_THE_CITY_LIFE_GAIN,
        "old_life": old_life,
        "new_life": old_life + SCOUT_THE_CITY_LIFE_GAIN,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCOUT_THE_CITY_LOOK_AROUND_EVENT,
        f"{SCOUT_THE_CITY_NAME} (Look Around): milled {len(milled_refs)} card(s), gained {SCOUT_THE_CITY_LIFE_GAIN} life",
        details,
    )
    return actor, details


def _execute_scout_the_city_look_around_pick(
    sink: Any,
    intent: ScoutTheCityLookAroundPickIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    chosen_ref = intent.card_ref
    moved = False

    if chosen_ref:
        stats = _player_stats(state, actor)
        last_milled = (
            set(str(x) for x in stats.get(SCOUT_THE_CITY_LAST_MILLED_STAT_KEY, ()))
            if isinstance(stats, Mapping)
            else set()
        )
        card = _card_by_object_id_or_ref(state, chosen_ref)
        if (
            card is not None
            and _in_graveyard(card)
            and _card_owner(card) == actor
            and _is_permanent_card(sink, card)
            and (
                not last_milled
                or str(getattr(card, "ref", "")) in last_milled
                or str(getattr(card, "object_id", "")) in last_milled
            )
        ):
            moved = _move_card(sink, card, "hand", controller=actor, tapped=False)
            chosen_ref = str(getattr(card, "ref", "") or chosen_ref)
        else:
            chosen_ref = None

    stats = _player_stats(state, actor)
    if stats is not None:
        stats.pop(SCOUT_THE_CITY_LAST_MILLED_STAT_KEY, None)

    details = {
        "source_ref": intent.source_ref,
        "card_ref": chosen_ref,
        "returned_to_hand": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCOUT_THE_CITY_LOOK_AROUND_PICK_EVENT,
        (
            f"{SCOUT_THE_CITY_NAME} (Look Around): returned {chosen_ref} to hand"
            if moved
            else f"{SCOUT_THE_CITY_NAME} (Look Around): declined to return a permanent card"
        ),
        details,
    )
    return actor, details


def _execute_scout_the_city_bring_down(
    sink: Any,
    intent: ScoutTheCityBringDownIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "destroyed": False,
            "reason": "no_legal_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_object_id_or_ref(state, target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or not _is_creature_card(sink, target)
        or not _has_keyword(sink, target, "flying")
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "destroyed": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    if _has_keyword(sink, target, "indestructible"):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": str(getattr(target, "ref", "") or target_ref),
            "destroyed": False,
            "reason": "indestructible",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            SCOUT_THE_CITY_BRING_DOWN_EVENT,
            f"{SCOUT_THE_CITY_NAME} (Bring Down): {target_ref} is indestructible",
            details,
        )
        return actor, details

    moved = _move_card(sink, target, "graveyard", controller=_card_owner(target), tapped=False)
    details = {
        "source_ref": intent.source_ref,
        "target_ref": str(getattr(target, "ref", "") or target_ref),
        "destroyed": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCOUT_THE_CITY_BRING_DOWN_EVENT,
        f"{SCOUT_THE_CITY_NAME} (Bring Down): destroyed {target_ref}",
        details,
    )
    return actor, details


def _execute_tricksters_stratagem_target(
    sink: Any,
    intent: TrickstersStratagemTargetIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "target_creature_ref": intent.target_creature_ref,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        TRICKSTERS_STRATAGEM_TARGET_EVENT,
        f"{TRICKSTERS_STRATAGEM_NAME}: targeted {intent.target_creature_ref or 'none'}",
        details,
    )
    return intent.actor, details


def _execute_tricksters_stratagem_tuck(
    sink: Any,
    intent: TrickstersStratagemTuckIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target = _card_by_object_id_or_ref(state, intent.target_creature_ref)
    if target is None or not _on_battlefield(target):
        details = {
            "source_ref": intent.source_ref,
            "target_creature_ref": intent.target_creature_ref,
            "position": intent.position,
            "tucked": False,
            "reason": "target_not_on_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    owner_seat = _card_owner(target)
    position = intent.position if intent.position in TRICKSTERS_STRATAGEM_POSITIONS else "bottom"
    library_index = _place_in_library_position(sink, target, owner_seat, position)
    details = {
        "source_ref": intent.source_ref,
        "target_creature_ref": str(getattr(target, "ref", "") or intent.target_creature_ref),
        "owner": owner_seat,
        "position": position,
        "library_index": library_index,
        "tucked": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TRICKSTERS_STRATAGEM_TUCK_EVENT,
        f"{TRICKSTERS_STRATAGEM_NAME}: {owner_seat} put {intent.target_creature_ref} into library ({position})",
        details,
    )
    return actor, details


def _execute_tricksters_stratagem_connive_draw(
    sink: Any,
    intent: TrickstersStratagemConniveDrawIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.connive_target_ref:
        details = {
            "source_ref": intent.source_ref,
            "connive_target_ref": None,
            "drew_card_ref": None,
            "connived": False,
            "reason": "no_connive_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    drawn_ref = _draw_one_card(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "connive_target_ref": intent.connive_target_ref,
        "drew_card_ref": drawn_ref,
        "empty_library": drawn_ref is None,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TRICKSTERS_STRATAGEM_CONNIVE_DRAW_EVENT,
        f"{TRICKSTERS_STRATAGEM_NAME}: {actor} drew {drawn_ref or 'none'} for connive",
        details,
    )
    return actor, details


def _execute_tricksters_stratagem_connive_discard(
    sink: Any,
    intent: TrickstersStratagemConniveDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    discard_ref = intent.discard_card_ref
    discarded_nonland = False
    discarded_ok = False
    counter_total = None

    if discard_ref:
        card = _card_by_object_id_or_ref(state, discard_ref)
        if card is not None and _in_hand(card) and _card_owner(card) == actor:
            discarded_nonland = not _is_land_card(sink, card)
            discarded_ok = _move_card(
                sink, card, "graveyard", controller=_card_owner(card), tapped=False
            )
            discard_ref = str(getattr(card, "ref", "") or discard_ref)
        else:
            discard_ref = None

    if discarded_ok and discarded_nonland:
        creature = _card_by_object_id_or_ref(state, intent.connive_target_ref)
        if creature is not None and _on_battlefield(creature):
            counter_total = _add_plus_one_counter(creature, 1)

    details = {
        "source_ref": intent.source_ref,
        "connive_target_ref": intent.connive_target_ref,
        "discard_card_ref": discard_ref,
        "discarded": discarded_ok,
        "discarded_nonland": discarded_nonland,
        "counter_added": counter_total is not None,
        "plus_one_counters": counter_total,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TRICKSTERS_STRATAGEM_CONNIVE_DISCARD_EVENT,
        (
            f"{TRICKSTERS_STRATAGEM_NAME}: discarded {discard_ref or 'none'}"
            + (
                f" (nonland, +1/+1 counter on {intent.connive_target_ref})"
                if counter_total is not None
                else ""
            )
        ),
        details,
    )
    return actor, details


def execute_p2_b5_17_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ScoutTheCityModeIntent):
        return _execute_scout_the_city_mode(sink, intent)
    if isinstance(intent, ScoutTheCityLookAroundIntent):
        return _execute_scout_the_city_look_around(sink, intent)
    if isinstance(intent, ScoutTheCityLookAroundPickIntent):
        return _execute_scout_the_city_look_around_pick(sink, intent)
    if isinstance(intent, ScoutTheCityBringDownIntent):
        return _execute_scout_the_city_bring_down(sink, intent)
    if isinstance(intent, TrickstersStratagemTargetIntent):
        return _execute_tricksters_stratagem_target(sink, intent)
    if isinstance(intent, TrickstersStratagemTuckIntent):
        return _execute_tricksters_stratagem_tuck(sink, intent)
    if isinstance(intent, TrickstersStratagemConniveDrawIntent):
        return _execute_tricksters_stratagem_connive_draw(sink, intent)
    if isinstance(intent, TrickstersStratagemConniveDiscardIntent):
        return _execute_tricksters_stratagem_connive_discard(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_17 intent: {type(intent).__name__}")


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
