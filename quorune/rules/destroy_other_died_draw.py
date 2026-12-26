"""Destroy a target creature, then draw a card if another creature died earlier this turn (CR 608.2h / 400.7)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..turn_history import current_turn_history_events
from .committed_quantity_followups import CommittedQuantityFollowup
from .destruction_result_model import DESTRUCTION_RESULT_CAPABILITY
from .influence_snapshot import EffectOrigin, influence_snapshot
from .spell_closure_common import (
    destroy_followup_program_dependencies,
    destroy_followup_target_dependencies,
)


DESTROY_OTHER_DIED_DRAW_KIND = "destroy_other_died_draw"
_CREATURE_TARGET = FrozenMap({
    "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
    "count": 1,
})
_DRAW_ONE = FrozenMap({"op": "draw", "player": "$controller", "count": 1, "private": True})


@dataclass(frozen=True, slots=True)
class DestroyOtherDiedDraw:
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Destroy other-died draw requires schema version 1")

    def to_dict(self) -> dict[str, object]:
        return {"kind": DESTROY_OTHER_DIED_DRAW_KIND, "schema_version": self.schema_version}

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> DestroyOtherDiedDraw:
        if (not isinstance(value, Mapping)
                or set(value) != {"kind", "schema_version"}
                or value["kind"] != DESTROY_OTHER_DIED_DRAW_KIND):
            raise ValueError("Destroy other-died draw requires its complete descriptor")
        return cls(schema_version=value["schema_version"])

    def effect(self) -> dict[str, object]:
        return {"op": "destroy", "card": "$target.0", "followup": self.to_dict()}

    def committed_result(self, *, other_creature_died: bool) -> CommittedQuantityFollowup:
        if type(other_creature_died) is not bool:
            raise ValueError("Destroy other-died draw requires a boolean prior-death check")
        return CommittedQuantityFollowup((dict(_DRAW_ONE),) if other_creature_died else ())


def any_creature_died_before_destruction(sink, *, actor: str) -> bool:
    """CR 608.2h / 400.7: evaluate prior creature deaths BEFORE destroying the target.

    Any creature death already recorded this turn is necessarily another object (even if
    the same physical card died and returned as a new object earlier this turn).
    """
    state = sink.state
    history = getattr(state, "turn_history", None)
    turn_sequence = max(0, int(getattr(state, "turn_sequence", 0)))
    if history is None or history.schema_version != 1 or history.turn_sequence != turn_sequence:
        return False
    recorded = current_turn_history_events(
        history,
        turn_sequence=turn_sequence,
        kind="creature_died",
    )
    if not recorded:
        return False
    influence = influence_snapshot(state)
    if influence is None:
        return True
    active = tuple(seat for seat in state.players if getattr(state.players[seat], "in_game", True))
    order = tuple(getattr(state, "turn_order", active))
    reached = set(influence.participants(actor, order, EffectOrigin.CONTROLLER))
    return any(event.actor in reached for event in recorded)


def uses_destroy_other_died_draw(effect) -> bool:
    followup = effect.get("followup") if isinstance(effect, Mapping) else None
    return (isinstance(followup, Mapping) and effect.get("op") == "destroy"
            and followup.get("kind") == DESTROY_OTHER_DIED_DRAW_KIND)


def destroy_other_died_draw_dependencies(effect, target_schema):
    return destroy_followup_target_dependencies(
        effect,
        target_schema,
        matches=uses_destroy_other_died_draw,
        expected_target=_CREATURE_TARGET,
        descriptor_cls=DestroyOtherDiedDraw,
        capabilities=(
            DESTRUCTION_RESULT_CAPABILITY,
            "permanent.destroy.effect",
            "zone.draw.library_to_hand",
            "target.revalidate_resolution",
        ),
        error_message="Destroy other-died draw requires exactly one target creature",
    )


def destroy_other_died_draw_program_dependencies(program):
    return destroy_followup_program_dependencies(
        program,
        matches=uses_destroy_other_died_draw,
        dependencies=destroy_other_died_draw_dependencies,
        error_message="Destroy other-died draw requires its direct spell instruction",
    )
