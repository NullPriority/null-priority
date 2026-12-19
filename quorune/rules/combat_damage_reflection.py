"""Damage reflection and unblocked-attacker redirection shields (Eye for an Eye, Mirror Strike)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousEffectError


EYE_FOR_AN_EYE_CAPABILITY = "damage.replacement.next_chosen_source_reflect"
EYE_FOR_AN_EYE_KIND = "resolution_next_chosen_source_damage_reflect"

MIRROR_STRIKE_CAPABILITY = "damage.redirection.unblocked_attacker_to_controller"
MIRROR_STRIKE_KIND = "resolution_unblocked_attacker_damage_to_controller"


@dataclass(frozen=True, slots=True)
class ResolvedNextSourceDamageReflect:
    """Eye for an Eye shield: next damage from chosen source also deals equal damage to its controller."""

    effect_id: str
    source_id: str
    protected_player: str
    chosen_source_id: str
    chosen_source_logical_id: str
    timestamp: int
    consumed: bool = False
    duration: ContinuousEffectDuration = ContinuousEffectDuration.UNTIL_END_OF_TURN

    def __post_init__(self) -> None:
        if (
            any(
                type(value) is not str or not value
                for value in (
                    self.effect_id,
                    self.source_id,
                    self.protected_player,
                    self.chosen_source_id,
                    self.chosen_source_logical_id,
                )
            )
            or type(self.timestamp) is not int
            or self.timestamp < 0
            or type(self.consumed) is not bool
            or self.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN
        ):
            raise ContinuousEffectError("Damage reflection shield requires exact closed fields")

    def to_dict(self) -> dict[str, object]:
        return {
            "effect_kind": EYE_FOR_AN_EYE_KIND,
            "schema_version": 1,
            "effect_id": self.effect_id,
            "source_id": self.source_id,
            "protected_player": self.protected_player,
            "chosen_source_id": self.chosen_source_id,
            "chosen_source_logical_id": self.chosen_source_logical_id,
            "timestamp": self.timestamp,
            "consumed": self.consumed,
            "duration": self.duration.value,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "ResolvedNextSourceDamageReflect":
        expected = {
            "effect_kind", "schema_version", "effect_id", "source_id", "protected_player",
            "chosen_source_id", "chosen_source_logical_id", "timestamp", "consumed", "duration",
        }
        if (
            not isinstance(value, Mapping)
            or set(value) != expected
            or value["effect_kind"] != EYE_FOR_AN_EYE_KIND
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ContinuousEffectError("Damage reflection shield journal fields are closed")
        return cls(
            value["effect_id"],
            value["source_id"],
            value["protected_player"],
            value["chosen_source_id"],
            value["chosen_source_logical_id"],
            value["timestamp"],
            value["consumed"],
            ContinuousEffectDuration(value["duration"]),
        )

    def reflection_for(
        self,
        *,
        damage_source_id: str,
        damage_source_logical_id: str,
        source_controller: str | None,
        damaged_player: str,
        amount: int,
    ) -> tuple[str, int] | None:
        if (
            self.consumed
            or damaged_player != self.protected_player
            or damage_source_id != self.chosen_source_id
            or damage_source_logical_id != self.chosen_source_logical_id
            or source_controller is None
            or type(amount) is not int
            or amount <= 0
        ):
            return None
        return (source_controller, amount)


@dataclass(frozen=True, slots=True)
class ResolvedUnblockedAttackerRedirect:
    """Mirror Strike shield: combat damage to protected player by pinned attacker goes to its controller."""

    effect_id: str
    source_id: str
    protected_player: str
    attacker_object_id: str
    attacker_logical_object_id: str
    timestamp: int
    duration: ContinuousEffectDuration = ContinuousEffectDuration.UNTIL_END_OF_TURN

    def __post_init__(self) -> None:
        if (
            any(
                type(value) is not str or not value
                for value in (
                    self.effect_id,
                    self.source_id,
                    self.protected_player,
                    self.attacker_object_id,
                    self.attacker_logical_object_id,
                )
            )
            or type(self.timestamp) is not int
            or self.timestamp < 0
            or self.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN
        ):
            raise ContinuousEffectError("Unblocked attacker redirection shield requires exact closed fields")

    def to_dict(self) -> dict[str, object]:
        return {
            "effect_kind": MIRROR_STRIKE_KIND,
            "schema_version": 1,
            "effect_id": self.effect_id,
            "source_id": self.source_id,
            "protected_player": self.protected_player,
            "attacker_object_id": self.attacker_object_id,
            "attacker_logical_object_id": self.attacker_logical_object_id,
            "timestamp": self.timestamp,
            "duration": self.duration.value,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "ResolvedUnblockedAttackerRedirect":
        expected = {
            "effect_kind", "schema_version", "effect_id", "source_id", "protected_player",
            "attacker_object_id", "attacker_logical_object_id", "timestamp", "duration",
        }
        if (
            not isinstance(value, Mapping)
            or set(value) != expected
            or value["effect_kind"] != MIRROR_STRIKE_KIND
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ContinuousEffectError("Unblocked attacker redirection shield journal fields are closed")
        return cls(
            value["effect_id"],
            value["source_id"],
            value["protected_player"],
            value["attacker_object_id"],
            value["attacker_logical_object_id"],
            value["timestamp"],
            ContinuousEffectDuration(value["duration"]),
        )

    def redirect_target(
        self,
        *,
        damage_source_id: str,
        damage_source_logical_id: str,
        source_controller: str | None,
        damaged_player: str,
        is_combat: bool,
        amount: int,
    ) -> str | None:
        if (
            not is_combat
            or damaged_player != self.protected_player
            or damage_source_id != self.attacker_object_id
            or damage_source_logical_id != self.attacker_logical_object_id
            or source_controller is None
            or type(amount) is not int
            or amount <= 0
        ):
            return None
        return source_controller


def commit_eye_for_an_eye_shield(
    host,
    *,
    source_ref: str,
    protected_player: str,
    chosen_source_id: str,
    chosen_source_logical_id: str,
    capability_registry=None,
) -> ResolvedNextSourceDamageReflect:
    """Commit an Eye for an Eye shield (fail-closed if capability unregistered)."""
    from ..continuous_effect_state import commit_continuous_effect
    from ..errors import GameRuleError
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry() if capability_registry is None else capability_registry
    if registry.capability(EYE_FOR_AN_EYE_CAPABILITY) is None:
        raise GameRuleError(f"Unsupported capability: {EYE_FOR_AN_EYE_CAPABILITY}")
    if protected_player not in host.active_seats:
        raise GameRuleError("Eye for an Eye requires an active protected player")
    shield = ResolvedNextSourceDamageReflect(
        effect_id=host._next_ref("EFA"),
        source_id=source_ref,
        protected_player=protected_player,
        chosen_source_id=chosen_source_id,
        chosen_source_logical_id=chosen_source_logical_id,
        timestamp=host._next_zone_timestamp(),
    )
    commit_continuous_effect(host.state, shield)
    return shield


def commit_mirror_strike_shield(
    host,
    *,
    source_ref: str,
    protected_player: str,
    attacker_object_id: str,
    attacker_logical_object_id: str,
    capability_registry=None,
) -> ResolvedUnblockedAttackerRedirect:
    """Commit a Mirror Strike shield (fail-closed if capability unregistered)."""
    from ..continuous_effect_state import commit_continuous_effect
    from ..errors import GameRuleError
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry() if capability_registry is None else capability_registry
    if registry.capability(MIRROR_STRIKE_CAPABILITY) is None:
        raise GameRuleError(f"Unsupported capability: {MIRROR_STRIKE_CAPABILITY}")
    if protected_player not in host.active_seats:
        raise GameRuleError("Mirror Strike requires an active protected player")
    shield = ResolvedUnblockedAttackerRedirect(
        effect_id=host._next_ref("MST"),
        source_id=source_ref,
        protected_player=protected_player,
        attacker_object_id=attacker_object_id,
        attacker_logical_object_id=attacker_logical_object_id,
        timestamp=host._next_zone_timestamp(),
    )
    commit_continuous_effect(host.state, shield)
    return shield
