"""Shared continuous-effect identities, durations, scope and versioned order values."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

from .native_rules import native as _native_codecs


class ContinuousEffectError(ValueError):
    pass


CONTINUOUS_DEPENDENCY_ORDER_VERSION = 1
CONTINUOUS_DEPENDENCY_ORDER_FIELD = "continuous_dependency_order_version"


def read_continuous_dependency_order_version(data: Mapping[str, Any]) -> int | None:
    if CONTINUOUS_DEPENDENCY_ORDER_FIELD not in data:
        return None
    value = data[CONTINUOUS_DEPENDENCY_ORDER_FIELD]
    if type(value) is not int or value != CONTINUOUS_DEPENDENCY_ORDER_VERSION:
        raise ContinuousEffectError("Invalid continuous dependency order version")
    return value


def continuous_dependency_order_fields(version: int | None) -> dict[str, int]:
    if version is None:
        return {}
    fields = {CONTINUOUS_DEPENDENCY_ORDER_FIELD: version}
    read_continuous_dependency_order_version(fields)
    return fields


class ContinuousEffectOrigin(str, Enum):
    """The CR 611 rule that determines an effect's affected-object set."""

    OBJECT = "object"
    REPLACEMENT = "replacement"
    RESOLUTION = "resolution"
    STATIC_ABILITY = "static_ability"


class ContinuousEffectDuration(str, Enum):
    """Closed duration vocabulary for represented continuous effects."""

    WHILE_SOURCE_PRESENT = "while_source_present"
    UNTIL_END_OF_TURN = "until_end_of_turn"
    UNTIL_END_OF_COMBAT = "until_end_of_combat"
    UNTIL_NEXT_UPKEEP = "until_next_upkeep"
    UNTIL_END_OF_GAME = "until_end_of_game"
    UNTIL_NEXT_TURN = "until_next_turn"
    UNTIL_END_OF_NEXT_TURN = "until_end_of_next_turn"
    UNTIL_RECIPIENT_CONTROLLER_UNTAP = "until_recipient_controller_untap"
    UNTIL_CONTROL_CHANGE = "until_control_change"
    ZONE_OBJECT = "zone_object"
    UNTIL_UNATTACHED = "until_unattached"
    UNTIL_SOURCE_LEAVES = "until_source_leaves"
    UNTIL_SOURCE_BATTLEFIELD_EXIT = "until_source_battlefield_exit"
    UNTIL_SOURCE_CONTROL_CHANGES = "until_source_control_changes"
    UNTIL_SOURCE_LEAVES_OR_UNTAPS = "until_source_leaves_or_untaps"
    UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS = "until_source_control_changes_or_untaps"

    @property
    def source_bound(self) -> bool:
        """Whether the duration requires a source continuity snapshot."""
        return self in {
            self.UNTIL_SOURCE_LEAVES, self.UNTIL_SOURCE_CONTROL_CHANGES,
            self.UNTIL_SOURCE_LEAVES_OR_UNTAPS,
            self.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS,
        }

    @property
    def requires_source_controller(self) -> bool:
        return self in {self.UNTIL_SOURCE_CONTROL_CHANGES,
                        self.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS}

    @property
    def requires_tapped_source(self) -> bool:
        return self in {self.UNTIL_SOURCE_LEAVES_OR_UNTAPS,
                        self.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS}


class ContinuousEffectRelation(str, Enum):
    """Closed live relationships that may scope a static effect.

    A relationship is authoritative identity data, not a characteristic
    predicate.  Keeping it separate from ``ObjectQuerySpec`` prevents an
    attachment effect from being approximated by controller, name, or another
    mutable characteristic of the affected object.
    """

    NONE = "none"
    SOURCE_OBJECT = "source_object"
    SOURCE_ATTACHED_TO_OBJECT = "source_attached_to_object"
    SOURCE_PAIRED_WITH_OBJECT = "source_paired_with_object"
    SOURCE_RING_BEARER_OBJECT = "source_ring_bearer_object"
    SOURCE_CONTROLLED_AURA_RECIPIENT = "source_controlled_aura_recipient"
    SOURCE_BLOCK_COUNTERPART_OBJECT = "source_block_counterpart_object"
    SOURCE_COUNTER_PLACEMENT_RECIPIENT = "source_counter_placement_recipient"
    SOURCE_ATTACK_HISTORY_RECIPIENT = "source_attack_history_recipient"
    SOURCE_NAMED_LAND_RECIPIENT = "source_named_land_recipient"


@dataclass(frozen=True, slots=True, order=True)
class ContinuousObjectIdentity:
    """One battlefield object's physical and current logical identity."""

    object_id: str
    logical_object_id: str

    def __post_init__(self) -> None:
        if (
            type(self.object_id) is not str
            or type(self.logical_object_id) is not str
            or not self.object_id
            or not self.logical_object_id
        ):
            raise ContinuousEffectError(
                "Locked continuous-effect objects require physical and logical IDs"
            )

    def to_dict(self) -> dict[str, str]:
        return _native_codecs.wire_continuous_object_identity(self)

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "ContinuousObjectIdentity":
        if not isinstance(value, Mapping) or set(value) != {
            "object_id",
            "logical_object_id",
        }:
            raise ContinuousEffectError(
                "Locked continuous-effect identity fields are invalid"
            )
        if type(value["object_id"]) is not str or type(
            value["logical_object_id"]
        ) is not str:
            raise ContinuousEffectError(
                "Locked continuous-effect identity values must be strings"
            )
        return cls(
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
        )
