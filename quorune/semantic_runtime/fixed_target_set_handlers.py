from __future__ import annotations

"""Closed runtime owners for homogeneous fixed target-set effects."""

from dataclasses import dataclass

from ..native_rules import native
from typing import Any, Mapping

from ..rules.announced_destruction_controller_tokens import AnnouncedDestructionControllerTokens
from ..rules.controlled_destruction_source_counters import decode_announced_destruction_followup
from ..rules.graveyard_card_targets import OPPOSING_GRAVEYARD_RETURN_CAPABILITY, OPPOSING_GRAVEYARD_RETURN_OPERATION
from ..tap_state import TAP_TARGET_SET_UNTAP_FIELD
from ..rules.compound_target_sets import OPTIONAL_DESTROY_ROLES_VERSION_FIELD, optional_destroy_roles_payload_is_closed
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .zone_move_intent import FrontFaceGraveyardCreatureReturnIntent
from .intents import (
    DestroyPermanentTargetsIntent,
    IntentPlan,
    MoveObjectsSimultaneouslyIntent,
    SetPermanentsTappedIntent,
)


_COMMON_FIELDS = frozenset(
    {
        "op",
        "cards",
        "maximum_targets",
        "reason",
        "_replacement_selections",
        "announced_target_count",
    }
)
_FIXED_TARGET_SET_CAPABILITY = "resolution.effect.fixed_homogeneous_target_set"


def bind_revalidated_tap_target_cards(item, raw_effect, effect):
    return native.FixedTargetSet.revalidated(item, raw_effect, effect)


def _fixed_target_fields(
    effect: Mapping[str, Any], context: ReadOnlyHandlerContext, *,
    operation: str, replacements: bool, additional_fields: tuple[str, ...] = (),
    variable_maximum: bool = False,
):
    return native.FixedTargetSet.fields(effect, context, operation, replacements, additional_fields, variable_maximum)


def _target_set_plan(operation, handler_id, cards, intent):
    return native.FixedTargetSet.plan(operation, handler_id, cards, intent)


@dataclass(frozen=True, slots=True)
class DestroyPermanentTargetSetHandler:
    handler_id: str = "generic.destroy-permanent-target-set.v1"
    schema_version: int = 1
    family: str = "effect.permanent-destruction-target-set"
    operation: str = "destroy_targets"
    rule_references: tuple[str, ...] = (
        "608.2b",
        "608.2c",
        "701.8",
        "701.8a",
        "701.8b",
        "701.8c",
        "702.12b",
    )
    capability_dependencies: tuple[str, ...] = (
        "permanent.destroy.effect",
        _FIXED_TARGET_SET_CAPABILITY,
    )

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        return native.FixedTargetSet.destroy(self, effect, context)


@dataclass(frozen=True, slots=True)
class MoveFixedTargetSetHandler:
    handler_id: str
    family: str
    operation: str
    expected_zone: str
    destination: str
    owned_only: bool
    capability_dependencies: tuple[str, ...]
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "400.2",
        "400.3",
        "400.7",
        "608.2b",
        "608.2c",
    )

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        return native.FixedTargetSet.move_set(self, effect, context)


@dataclass(frozen=True, slots=True)
class ReanimateFixedTargetSetHandler:
    handler_id: str = 'generic.reanimate-target-set.v1'
    family: str = 'effect.graveyard-reanimation-target-set'
    operation: str = 'reanimate_targets'
    schema_version: int = 1
    capability_dependencies: tuple[str,...] = ('zone.reanimate.fixed_target_set',
        'zone.reanimate.fixed_target',_FIXED_TARGET_SET_CAPABILITY)
    rule_references: tuple[str,...] = ('400.6','400.7','603.6a','608.2b','614.12','614.12a')

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        return native.FixedTargetSet.reanimate(self, effect, context)


@dataclass(frozen=True, slots=True)
class SetFixedTargetSetTappedHandler:
    handler_id: str
    operation: str
    tapped: bool
    capability_dependencies: tuple[str, ...]
    schema_version: int = 1
    family: str = "effect.permanent-tap-state-target-set"
    rule_references: tuple[str, ...] = (
        "608.2b",
        "608.2c",
        "701.26",
        "701.26a",
        "701.26b",
    )

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        return native.FixedTargetSet.tap(self, effect, context)


FIXED_TARGET_SET_HANDLERS = (
    ReanimateFixedTargetSetHandler(),
    DestroyPermanentTargetSetHandler(),
    MoveFixedTargetSetHandler(
        handler_id="generic.exile-permanent-target-set.v1",
        family="effect.permanent-exile-target-set",
        operation="exile_permanent_targets",
        expected_zone="battlefield",
        destination="exile",
        owned_only=False,
        capability_dependencies=(
            "permanent.exile.effect",
            _FIXED_TARGET_SET_CAPABILITY,
        ),
    ),
    MoveFixedTargetSetHandler(
        handler_id="generic.return-permanent-target-set.v1",
        family="effect.permanent-return-target-set",
        operation="return_permanent_targets_to_owner_hand",
        expected_zone="battlefield",
        destination="hand",
        owned_only=False,
        capability_dependencies=(
            "permanent.return.owner_hand",
            _FIXED_TARGET_SET_CAPABILITY,
        ),
    ),
    MoveFixedTargetSetHandler(
        handler_id="generic.return-graveyard-target-set.v1",
        family="effect.graveyard-card-return-target-set",
        operation="return_graveyard_targets_to_owner_hand",
        expected_zone="graveyard",
        destination="hand",
        owned_only=True,
        capability_dependencies=(
            "card.return.own_graveyard_to_owner_hand",
            _FIXED_TARGET_SET_CAPABILITY,
        ),
    ),
    MoveFixedTargetSetHandler(
        handler_id="generic.return-opposing-graveyard-target-set.v1",
        family="effect.graveyard-card-return-target-set",
        operation=OPPOSING_GRAVEYARD_RETURN_OPERATION,
        expected_zone="graveyard",
        destination="hand",
        owned_only=False,
        capability_dependencies=(OPPOSING_GRAVEYARD_RETURN_CAPABILITY,),
    ),
    MoveFixedTargetSetHandler(
        handler_id="generic.exile-public-graveyard-target-set.v1",
        family="effect.public-graveyard-exile-target-set",
        operation="exile_public_graveyard_targets",
        expected_zone="graveyard",
        destination="exile",
        owned_only=False,
        capability_dependencies=(
            "card.exile.public_graveyard",
            _FIXED_TARGET_SET_CAPABILITY,
        ),
    ),
    SetFixedTargetSetTappedHandler(
        handler_id="generic.tap-target-set.v1",
        operation="tap_targets",
        tapped=True,
        capability_dependencies=(
            "permanent.tap.effect",
            _FIXED_TARGET_SET_CAPABILITY,
        ),
    ),
    SetFixedTargetSetTappedHandler(
        handler_id="generic.untap-target-set.v1",
        operation="untap_targets",
        tapped=False,
        capability_dependencies=(
            "permanent.untap.effect",
            _FIXED_TARGET_SET_CAPABILITY,
        ),
    ),
)


__all__ = [
    "DestroyPermanentTargetSetHandler",
    "FIXED_TARGET_SET_HANDLERS",
    "MoveFixedTargetSetHandler",
    "ReanimateFixedTargetSetHandler",
    "SetFixedTargetSetTappedHandler",
]
