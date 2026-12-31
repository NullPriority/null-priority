"""Domain journal models for turn-scoped replacement and damage-reflection shields."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .continuous_effect_values import ContinuousEffectDuration, ContinuousEffectError


NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY = "zone.entry.noncast_creature_exile_replacement"
NONCAST_CREATURE_ENTRY_EXILE_KIND = "resolution_noncast_creature_entry_exile"

COSMIC_INTERVENTION_CAPABILITY = "zone.change.turn_controlled_graveyard_exile_return"
COSMIC_INTERVENTION_KIND = "resolution_turn_controlled_graveyard_exile_return"
COSMIC_INTERVENTION_RETURN_FIELD = "cosmic_intervention_delayed_return"

EYE_FOR_AN_EYE_CAPABILITY = "damage.replacement.next_chosen_source_reflect"
EYE_FOR_AN_EYE_KIND = "resolution_next_chosen_source_damage_reflect"

MIRROR_STRIKE_CAPABILITY = "damage.redirection.unblocked_attacker_to_controller"
MIRROR_STRIKE_KIND = "resolution_unblocked_attacker_damage_to_controller"


@dataclass(frozen=True, slots=True)
class ResolvedNoncastCreatureEntryExile:
    """End-of-turn shield replacing non-cast creature entries with exile."""

    effect_id: str
    source_id: str
    timestamp: int
    nontoken_only: bool
    duration: ContinuousEffectDuration = ContinuousEffectDuration.UNTIL_END_OF_TURN

    def __post_init__(self) -> None:
        if (
            any(type(value) is not str or not value for value in (self.effect_id, self.source_id))
            or type(self.timestamp) is not int
            or self.timestamp < 0
            or type(self.nontoken_only) is not bool
            or self.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN
        ):
            raise ContinuousEffectError("Non-cast creature entry exile shield requires exact closed fields")

    def to_dict(self) -> dict[str, object]:
        return {
            "effect_kind": NONCAST_CREATURE_ENTRY_EXILE_KIND,
            "schema_version": 1,
            "effect_id": self.effect_id,
            "source_id": self.source_id,
            "timestamp": self.timestamp,
            "nontoken_only": self.nontoken_only,
            "duration": self.duration.value,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "ResolvedNoncastCreatureEntryExile":
        expected_fields = {
            "effect_kind", "schema_version", "effect_id", "source_id",
            "timestamp", "nontoken_only", "duration",
        }
        if (
            not isinstance(value, Mapping)
            or set(value) != expected_fields
            or value["effect_kind"] != NONCAST_CREATURE_ENTRY_EXILE_KIND
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ContinuousEffectError("Non-cast creature entry exile shield journal fields are closed")
        return cls(
            value["effect_id"],
            value["source_id"],
            value["timestamp"],
            value["nontoken_only"],
            ContinuousEffectDuration(value["duration"]),
        )


@dataclass(frozen=True, slots=True)
class ResolvedTurnControlledGraveyardExileReturn:
    """Turn-duration shield exiling dying/sacrificed controlled permanents with delayed return."""

    effect_id: str
    source_id: str
    controller: str
    timestamp: int
    duration: ContinuousEffectDuration = ContinuousEffectDuration.UNTIL_END_OF_TURN

    def __post_init__(self) -> None:
        if (
            any(type(value) is not str or not value for value in (self.effect_id, self.source_id, self.controller))
            or type(self.timestamp) is not int
            or self.timestamp < 0
            or self.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN
        ):
            raise ContinuousEffectError("Cosmic Intervention shield requires exact closed fields")

    def to_dict(self) -> dict[str, object]:
        return {
            "effect_kind": COSMIC_INTERVENTION_KIND,
            "schema_version": 1,
            "effect_id": self.effect_id,
            "source_id": self.source_id,
            "controller": self.controller,
            "timestamp": self.timestamp,
            "duration": self.duration.value,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "ResolvedTurnControlledGraveyardExileReturn":
        expected = {"effect_kind", "schema_version", "effect_id", "source_id", "controller", "timestamp", "duration"}
        if (
            not isinstance(value, Mapping)
            or set(value) != expected
            or value["effect_kind"] != COSMIC_INTERVENTION_KIND
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ContinuousEffectError("Cosmic Intervention shield journal fields are closed")
        return cls(
            value["effect_id"],
            value["source_id"],
            value["controller"],
            value["timestamp"],
            ContinuousEffectDuration(value["duration"]),
        )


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
