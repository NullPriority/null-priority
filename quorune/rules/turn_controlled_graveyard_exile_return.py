"""Turn-scoped controlled permanent graveyard-to-exile replacement with delayed owner return (Cosmic Intervention)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousEffectError
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import SetField


COSMIC_INTERVENTION_CAPABILITY = "zone.change.turn_controlled_graveyard_exile_return"
COSMIC_INTERVENTION_KIND = "resolution_turn_controlled_graveyard_exile_return"
COSMIC_INTERVENTION_RETURN_FIELD = "cosmic_intervention_delayed_return"
COSMIC_INTERVENTION_DEPENDENCIES = (
    COSMIC_INTERVENTION_CAPABILITY,
    "zone.change.destination_replacement",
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


def turn_controlled_graveyard_exile_return_effect(
    shield: ResolvedTurnControlledGraveyardExileReturn,
    subject,
) -> ReplacementEffect | None:
    if (
        subject.origin != "battlefield"
        or subject.destination != "graveyard"
        or subject.controller != shield.controller
    ):
        return None
    return ReplacementEffect(
        effect_id=f"{shield.effect_id}:{subject.logical_object_id}",
        source_id=shield.source_id,
        event_kind="zone.change",
        replacement_class=ReplacementClass.OTHER,
        conditions={
            "origin": {"eq": "battlefield"},
            "destination": {"eq": "graveyard"},
            "logical_object_id": {"eq": subject.logical_object_id},
        },
        operations=(
            SetField("destination", "exile"),
            SetField(
                COSMIC_INTERVENTION_RETURN_FIELD,
                {
                    "schema_version": 1,
                    "source_id": shield.source_id,
                    "controller": shield.controller,
                    "owner": subject.owner,
                    "logical_object_id": subject.logical_object_id,
                },
            ),
        ),
        label="Exile controlled permanent instead of putting it into a graveyard (return at next end step)",
    )


def collect_turn_controlled_graveyard_exile_return_effects(host, subjects) -> tuple[ReplacementEffect, ...]:
    shields = [
        effect for effect in (host.state.continuous_effects or ())
        if isinstance(effect, ResolvedTurnControlledGraveyardExileReturn)
    ]
    if not shields:
        return ()
    effects: list[ReplacementEffect] = []
    for shield in shields:
        for subject in subjects:
            replacement = turn_controlled_graveyard_exile_return_effect(shield, subject)
            if replacement is not None:
                effects.append(replacement)
    return tuple(effects)
