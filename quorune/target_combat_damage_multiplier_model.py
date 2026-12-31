"""A resolving creature grant that multiplies combat damage to its controller's opponents."""

from dataclasses import dataclass, field
from typing import Any, Mapping

from .native_rules import native
from .continuous_effect_values import ContinuousEffectDuration, ContinuousEffectError, ContinuousObjectIdentity


MULTIPLIER_OPERATION = "grant_target_combat_damage_multiplier"
MULTIPLIER_KIND = "resolved_target_combat_damage_multiplier"
MULTIPLIER_CAPABILITY = "damage.replacement.target_combat_opponents_triple_until_next_turn"
TURN_MULTIPLIER_CAPABILITY = "damage.replacement.creature_combat_multiplier_until_cleanup"
AFFECTED_PLAYER_MULTIPLIER_CAPABILITY = "damage.replacement.received_player_scope_until_controller_next_turn"
AFFECTED_PLAYER_MULTIPLIER_DEPENDENCIES = (
    AFFECTED_PLAYER_MULTIPLIER_CAPABILITY, MULTIPLIER_CAPABILITY, "damage.replacement.static_quantity",
    "trigger.event.normalized_damage", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "continuous.resolution.until_controller_next_turn",
)
MULTIPLIER_MECHANIC = "target-combat-damage-opponents-triple-until-next-turn"


def multiplier_instruction():
    return {"op": MULTIPLIER_OPERATION, "schema_version": 1, "card": "$target.0"}


def turn_multiplier_instruction():
    return {"op": MULTIPLIER_OPERATION, "schema_version": 2}


def received_player_multiplier_instruction():
    return {"op": MULTIPLIER_OPERATION, "schema_version": 3, "recipient_player": "$context.target"}


@dataclass(frozen=True, slots=True)
class TargetCombatDamageMultiplierIntent:
    actor: str
    card: str | None
    source_id: str
    recipient_player: str | None = field(default=None, kw_only=True)

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (self.actor, self.source_id))
                or self.card is not None and (type(self.card) is not str or not self.card)):
            raise ValueError("A combat damage multiplier requires the controller, target and stack source")
        if self.recipient_player is not None and (self.card is not None or type(self.recipient_player) is not str
                                                  or not self.recipient_player or self.recipient_player.startswith("$")):
            raise ValueError("A received-damage multiplier requires one bound affected player")


@dataclass(frozen=True, slots=True)
class ResolvedTargetCombatDamageMultiplier:
    effect_id: str
    source_id: str
    timestamp: int
    expires_on_next_turn_of: str | None
    target: ContinuousObjectIdentity | None
    duration: ContinuousEffectDuration = ContinuousEffectDuration.UNTIL_NEXT_TURN
    recipient_player: str | None = field(default=None, kw_only=True)

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (self.effect_id, self.source_id))
                or type(self.timestamp) is not int or self.timestamp < 0):
            raise ContinuousEffectError("Malformed combat damage multiplier identity")
        if self.recipient_player is not None:
            if (self.target is not None or self.duration is not ContinuousEffectDuration.UNTIL_NEXT_TURN
                    or not all(type(value) is str and value and not value.startswith("$")
                               for value in (self.recipient_player, self.expires_on_next_turn_of))):
                raise ContinuousEffectError("Malformed next-turn received damage multiplier")
            return
        if self.duration is ContinuousEffectDuration.UNTIL_END_OF_TURN:
            if self.target is not None or self.expires_on_next_turn_of is not None:
                raise ContinuousEffectError("Creature combat multiplier uses the current turn duration")
        elif (self.duration is not ContinuousEffectDuration.UNTIL_NEXT_TURN
              or not isinstance(self.target, ContinuousObjectIdentity)
              or type(self.expires_on_next_turn_of) is not str or not self.expires_on_next_turn_of):
            raise ContinuousEffectError("Malformed next-turn combat damage multiplier")

    def to_dict(self):
        if self.recipient_player is not None:
            return {"effect_kind": MULTIPLIER_KIND, "schema_version": 3, "effect_id": self.effect_id,
                    "source_id": self.source_id, "timestamp": self.timestamp, "duration": self.duration.value,
                    "expires_on_next_turn_of": self.expires_on_next_turn_of, "recipient_player": self.recipient_player}
        if self.duration is ContinuousEffectDuration.UNTIL_END_OF_TURN:
            return {"effect_kind": MULTIPLIER_KIND, "schema_version": 2, "effect_id": self.effect_id,
                    "source_id": self.source_id, "timestamp": self.timestamp, "duration": self.duration.value}
        return {
            "effect_kind": MULTIPLIER_KIND, "schema_version": 1, "effect_id": self.effect_id,
            "source_id": self.source_id, "timestamp": self.timestamp,
            "expires_on_next_turn_of": self.expires_on_next_turn_of,
            "target": self.target.to_dict(), "duration": self.duration.value,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]):
        if isinstance(value, Mapping) and value.get("schema_version") == 3:
            if not native.closed_damage_multiplier_recipient_wire(value, MULTIPLIER_KIND):
                raise ContinuousEffectError("Invalid received damage multiplier record")
            return cls(value["effect_id"], value["source_id"], value["timestamp"], value["expires_on_next_turn_of"], None,
                       recipient_player=value["recipient_player"])
        if isinstance(value, Mapping) and type(value.get("schema_version")) is int and value["schema_version"] == 2:
            fields = {"effect_kind", "schema_version", "effect_id", "source_id", "timestamp", "duration"}
            if (set(value) != fields or value["effect_kind"] != MULTIPLIER_KIND
                    or value["duration"] != ContinuousEffectDuration.UNTIL_END_OF_TURN.value):
                raise ContinuousEffectError("Invalid turn-scoped combat damage multiplier")
            return cls(value["effect_id"], value["source_id"], value["timestamp"], None, None,
                       ContinuousEffectDuration.UNTIL_END_OF_TURN)
        fields = {"effect_kind", "schema_version", "effect_id", "source_id", "timestamp",
                  "expires_on_next_turn_of", "target", "duration"}
        if (
            not isinstance(value, Mapping) or set(value) != fields
            or value["effect_kind"] != MULTIPLIER_KIND
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
        ):
            raise ContinuousEffectError("Invalid combat damage multiplier record")
        return cls(
            value["effect_id"], value["source_id"], value["timestamp"], value["expires_on_next_turn_of"],
            ContinuousObjectIdentity.from_dict(value["target"]), ContinuousEffectDuration(value["duration"]),
        )

    @property
    def fingerprint(self):
        from .replacement.immutable import immutable_fingerprint

        return immutable_fingerprint(self.to_dict())
