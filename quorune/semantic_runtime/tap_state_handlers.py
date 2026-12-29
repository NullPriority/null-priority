from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
    COMBAT_PLAYER_LAND_TAP_FIELD,
    DEFENDING_PLAYER_UNTAP_SET_FIELD,
    TARGET_UNSPENT_MANA_FIELD,
    TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD,
    TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD,
    UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD,
    decode_target_player_creature_untap_snapshot,
    decode_target_opponent_nonland_untap_snapshot,
    decode_untargeted_controller_untap_snapshot,
    PermanentControllerRelation,
    decode_combat_player_land_tap,
    decode_defending_player_creature_untap,
    decode_target_unspent_mana_tap,
)
from ..public_tap_state_sets import SetPublicPermanentsTappedIntent
from ..rules.main_phase_combat_model import ATTACK_UNTAP_FIELD, UntapTurnAttackersIntent, validate_combat_instruction
from ..tap_state import (
    ATTACKING_CREATURES_NEXT_UNTAP_FIELD, CONTROLLER_UNTAP_STEP_COUNT, ProhibitAttackingCreaturesNextUntapIntent,
    validate_attacking_creatures_next_untap,
)
from ..continuous_effect_model import ContinuousObjectIdentity
from ..declaration_rule_effects import TARGET_TAP_ACTIVATION_LOCK_FIELD
from ..source_tap_effect import split_source_control_untap_restraint, split_source_tap_untap_restraint
from ..next_player_untap_model import (
    ProhibitNextPlayerUntapIntent, decode_next_player_untap_instruction, is_next_player_untap_instruction,
)
from ..source_untap_rule_model import PendingSourceUntapRestraint
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .direct_target_fields import validate_direct_target_effect
from .intents import (
    IntentPlan,
    SetPermanentTappedIntent,
    ProhibitNextUntapIntent,
    UntapAllCreaturesIntent,
)
from .nodes import SetPermanentTappedNode, UntapAllCreaturesNode


_AGGREGATE_TAP_STATE_FIELDS = frozenset(dict(op=None, reason=None))
_REASON_FIELD = next(iter(dict(reason=None)))


def _reason(
    effect: Mapping[str, Any], context: ReadOnlyHandlerContext
) -> str:
    return str(effect.get(_REASON_FIELD) or context.default_reason)


def _source_logical_object_id(
    object_ref: str,
    context: ReadOnlyHandlerContext,
) -> str | None:
    source = context.source
    if source is None or source.card_ref != object_ref:
        return None
    return source.logical_object_id


def _source_untap_restraint(effect, context):
    try:
        instruction, control_restraint = split_source_control_untap_restraint(effect)
        instruction, tap_restraint = split_source_tap_untap_restraint(instruction)
        if not (control_restraint or tap_restraint):
            return instruction, None
        source = context.source
        if source is None:
            raise ValueError("Untap restraint requires the resolving ability's source context")
        identity = (ContinuousObjectIdentity(source.object_id, source.logical_object_id)
                    if source.object_id is not None else None)
        return instruction, PendingSourceUntapRestraint(
            identity, source.duration_history, source.duration_resolution_timestamp,
            context.actor if control_restraint else None,
        )
    except ValueError as exc:
        raise SemanticNodeError(str(exc)) from exc


def _require_fields(
    effect: Mapping[str, Any], allowed: frozenset[str]
) -> None:
    unknown = sorted(set(effect) - allowed)
    if unknown:
        raise SemanticNodeError(
            "Tap-state effect has unknown fields: " + ", ".join(unknown)
        )


def bind_optional_equipped_tap_state(state, raw_effect, effect):
    from ..rules.tap_state_capability_shapes import (
        OPTIONAL_EQUIPPED_TAP_STATE_FIELD,
        is_optional_equipped_creature_tap_state_effect,
    )

    if OPTIONAL_EQUIPPED_TAP_STATE_FIELD not in raw_effect:
        return effect
    if not is_optional_equipped_creature_tap_state_effect(raw_effect):
        raise SemanticNodeError("Optional equipped tap state has an invalid shape")
    ref = effect["then_by_choice"]["tap"][0]["card"]
    if ref is None:
        return None
    card = next((candidate for candidate in state.cards.values() if candidate.ref == ref), None)
    if card is None or card.zone != "battlefield" or card.phased_out:
        return None
    change = "untap" if card.tapped else "tap"
    legal = {change, "decline"}
    prepared = {key: value for key, value in effect.items() if key != OPTIONAL_EQUIPPED_TAP_STATE_FIELD}
    return {
        **prepared,
        "options": [option for option in effect["options"] if option["id"] in legal],
        "then_by_choice": {key: result for key, result in effect["then_by_choice"].items() if key in legal},
    }


@dataclass(frozen=True, slots=True)
class TapPermanentHandler:
    handler_id: str = "generic.tap-permanent.v2"
    schema_version: int = 2
    family: str = "permanent.tap_state"
    operation: str = "tap"
    rule_references: tuple[str, ...] = ("701.26", "701.26a")
    capability_dependencies: tuple[str, ...] = (
        "permanent.tap.effect",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        effect, restraint = _source_untap_restraint(effect, context)
        lock_source = None
        add_colorless_mv = False
        if "if_tapped_add_colorless_mana_value" in effect:
            version = effect["if_tapped_add_colorless_mana_value"]
            if (type(version) is not int or version != 1 or restraint is not None
                    or TARGET_TAP_ACTIVATION_LOCK_FIELD in effect):
                raise SemanticNodeError("Conditional mana-value tap requires its exact closed shape")
            add_colorless_mv = True
            effect = {key: value for key, value in effect.items() if key != "if_tapped_add_colorless_mana_value"}
        if TARGET_TAP_ACTIVATION_LOCK_FIELD in effect:
            version = effect[TARGET_TAP_ACTIVATION_LOCK_FIELD]
            if type(version) is not int or version != 1 or restraint is not None or context.source is None:
                raise SemanticNodeError("Activation lock requires one originating tap result")
            lock_source = context.source.object_id or context.source.stack_ref
            if not lock_source:
                raise SemanticNodeError("Activation lock requires the originating stack or source identity")
            effect = {key: value for key, value in effect.items() if key != TARGET_TAP_ACTIVATION_LOCK_FIELD}
        fields = validate_direct_target_effect(
            effect,
            context,
            operation=self.operation,
            reference_field="card",
            family_label="Tap-state",
            allow_replacement_selections=False,
        )
        object_ref = fields.object_ref
        node = SetPermanentTappedNode(
            object_ref=object_ref,
            tapped=True,
            reason=fields.reason,
        )
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(
                SetPermanentTappedIntent(
                    object_ref=node.object_ref,
                    actor=context.actor,
                    tapped=node.tapped,
                    reason=node.reason,
                    logical_object_id=_source_logical_object_id(
                        object_ref,
                        context,
                    ),
                    untap_restraint=restraint,
                    activation_lock_source_id=lock_source,
                    add_colorless_mana_value=add_colorless_mv,
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class UntapPermanentHandler:
    handler_id: str = "generic.untap-permanent.v2"
    schema_version: int = 2
    family: str = "permanent.tap_state"
    operation: str = "untap"
    rule_references: tuple[str, ...] = (
        "122.1d",
        "701.26",
        "701.26b",
    )
    capability_dependencies: tuple[str, ...] = (
        "permanent.untap.effect",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        fields = validate_direct_target_effect(
            effect,
            context,
            operation=self.operation,
            reference_field="card",
            family_label="Tap-state",
            allow_replacement_selections=False,
        )
        object_ref = fields.object_ref
        node = SetPermanentTappedNode(
            object_ref=object_ref,
            tapped=False,
            reason=fields.reason,
        )
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(
                SetPermanentTappedIntent(
                    object_ref=node.object_ref,
                    actor=context.actor,
                    tapped=node.tapped,
                    reason=node.reason,
                    logical_object_id=_source_logical_object_id(
                        object_ref,
                        context,
                    ),
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class UntapAllCreaturesHandler:
    handler_id: str = "generic.untap-all-creatures.v1"
    schema_version: int = 1
    family: str = "permanent.tap_state"
    operation: str = "untap_all_creatures"
    rule_references: tuple[str, ...] = (
        "110.4",
        "122.1d",
        "701.26",
        "701.26b",
        "702.26b",
    )
    capability_dependencies: tuple[str, ...] = (
        "permanent.untap.all_creatures",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        _require_fields(effect, _AGGREGATE_TAP_STATE_FIELDS)
        node = UntapAllCreaturesNode(reason=_reason(effect, context))
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(
                UntapAllCreaturesIntent(
                    actor=context.actor,
                    reason=node.reason,
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class SetPublicTapStateSetHandler:
    handler_id: str = "generic.set-public-tap-state-set.v1"
    schema_version: int = 1
    family: str = "permanent.tap_state"
    operation: str = "set_public_tap_state"
    rule_references: tuple[str, ...] = (
        "608.2c",
        "701.26",
        "701.26a",
        "701.26b",
    )
    capability_dependencies: tuple[str, ...] = (
        "permanent.tap_state.fixed_set",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if ATTACK_UNTAP_FIELD in effect:
            try:
                validate_combat_instruction(effect, delayed_result=True)
                if context.source is None:
                    raise ValueError("Turn-attacker untap requires a resolving delayed occurrence")
                intent = UntapTurnAttackersIntent(
                    context.query.require_active_seat(context.actor), context.source.stack_ref, context.default_reason,
                )
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            return IntentPlan(self.operation, self.handler_id, (intent,))
        lose_unspent_mana = TARGET_UNSPENT_MANA_FIELD in effect
        restrain_snapshot = TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD in effect
        restrain_opponent_nonland_snapshot = TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD in effect
        restrain_untargeted_controller_snapshot = UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD in effect
        restrain_controller_snapshot = restrain_opponent_nonland_snapshot or restrain_untargeted_controller_snapshot
        if lose_unspent_mana or restrain_snapshot or restrain_controller_snapshot:
            if sum((lose_unspent_mana, restrain_snapshot, restrain_opponent_nonland_snapshot,
                    restrain_untargeted_controller_snapshot)) != 1:
                raise SemanticNodeError("Public-set tap-state effect cannot combine multiple untap/mana riders")
            decode = decode_target_player_creature_untap_snapshot
            if lose_unspent_mana:
                decode = decode_target_unspent_mana_tap
            elif restrain_opponent_nonland_snapshot:
                decode = decode_target_opponent_nonland_untap_snapshot
            elif restrain_untargeted_controller_snapshot:
                decode = decode_untargeted_controller_untap_snapshot
            try:
                spec = decode(effect, resolved=True)
            except AffectedPermanentSetError as exc:
                raise SemanticNodeError(str(exc)) from exc
            if spec.controller_relation is PermanentControllerRelation.TARGET_PLAYER:
                context.query.require_active_seat(spec.target_controller)
            restraint = None
        elif (
            DEFENDING_PLAYER_UNTAP_SET_FIELD in effect
            or COMBAT_PLAYER_LAND_TAP_FIELD in effect
            or "mana_tapped_player_land_tap_version" in effect
        ):
            if "mana_tapped_player_land_tap_version" in effect:
                from ..rules.opponent_mana_tap_lands import decode_opponent_mana_tap_lands

                decode = decode_opponent_mana_tap_lands
            else:
                decode = (decode_combat_player_land_tap if COMBAT_PLAYER_LAND_TAP_FIELD in effect
                          else decode_defending_player_creature_untap)
            try:
                spec = decode(effect, resolved=True)
            except AffectedPermanentSetError as exc:
                raise SemanticNodeError(str(exc)) from exc
            player = context.query.require_known_seat(spec.target_controller)
            if player not in context.query.active_seats:
                return IntentPlan(self.operation, self.handler_id, (), result_shape="by_player")
            restraint = None
        else:
            effect, restraint = _source_untap_restraint(effect, context)
            if (
                set(effect) != {"op", "source", "set", "tapped"}
                or effect.get("op") != self.operation
                or type(effect.get("tapped")) is not bool
            ):
                raise SemanticNodeError("Public-set tap-state effect has an invalid shape")
            try:
                spec = AffectedPermanentSetSpec.from_dict(effect["set"])
            except (KeyError, TypeError, AffectedPermanentSetError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            if spec.controller_relation is PermanentControllerRelation.TARGET_PLAYER:
                context.query.require_active_seat(str(spec.target_controller or ""))
        source_ref = effect.get("source")
        if source_ref is not None and (
            type(source_ref) is not str or not source_ref
        ):
            raise SemanticNodeError(
                "Public-set tap-state source must be a nonempty reference"
            )
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(
                SetPublicPermanentsTappedIntent(
                    actor=context.actor,
                    spec=spec,
                    tapped=effect["tapped"],
                    reason=context.default_reason,
                    source_ref=source_ref,
                    untap_restraint=restraint,
                    lose_unspent_mana=lose_unspent_mana,
                    restrain_snapshot_on_player_untap=restrain_snapshot,
                    restrain_snapshot_on_controller_untap=restrain_controller_snapshot,
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class ProhibitNextUntapHandler:
    handler_id: str = 'generic.prohibit-next-untap.v1'
    schema_version: int = 1
    family: str = 'permanent.tap_state'
    operation: str = 'prohibit_next_untap'
    rule_references: tuple[str, ...] = ('502.3', '611.2a')
    capability_dependencies: tuple[str, ...] = ('untap.step.prohibit_next_controller',)

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if ATTACKING_CREATURES_NEXT_UNTAP_FIELD in effect:
            try:
                validate_attacking_creatures_next_untap(effect)
                if context.source is None:
                    raise SemanticNodeError("Attacking-creature untap requires a resolving stack source")
                context.query.require_active_seat(context.actor)
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
            intent = ProhibitAttackingCreaturesNextUntapIntent(context.actor, context.default_reason)
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
        if CONTROLLER_UNTAP_STEP_COUNT in effect:
            fields = validate_direct_target_effect(
                effect, context, operation=self.operation, reference_field="card",
                family_label="Two controller untaps", allow_replacement_selections=False,
                additional_allowed_fields=("schema_version", CONTROLLER_UNTAP_STEP_COUNT),
            )
            version = effect.get("schema_version")
            count = effect[CONTROLLER_UNTAP_STEP_COUNT]
            if context.source is None or type(version) is not int or version != 2 or type(count) is not int or count != 2:
                raise SemanticNodeError("Two controller untaps require the original versioned spell result")
            intent = ProhibitNextUntapIntent(fields.object_ref, context.actor, fields.reason, step_count=count)
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
        if is_next_player_untap_instruction(effect):
            if context.source is None:
                raise SemanticNodeError('Next-player untap requires a resolving stack source')
            try:
                restriction = decode_next_player_untap_instruction(effect)
                context.query.require_active_seat(restriction.player)
                intent = ProhibitNextPlayerUntapIntent(context.actor, restriction, context.default_reason)
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
        fields = validate_direct_target_effect(effect, context, operation=self.operation,
            reference_field='card', family_label='Next-untap', allow_replacement_selections=False)
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(
            ProhibitNextUntapIntent(fields.object_ref, context.actor, fields.reason,
                _source_logical_object_id(fields.object_ref, context)),))


TAP_STATE_HANDLERS = (
    TapPermanentHandler(),
    UntapPermanentHandler(),
    UntapAllCreaturesHandler(),
    SetPublicTapStateSetHandler(),
    ProhibitNextUntapHandler(),
)
