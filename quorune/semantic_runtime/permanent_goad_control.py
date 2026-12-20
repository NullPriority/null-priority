"""Typed intent for permanent goad + bijective opponent control handoff."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..continuous_effect_model import ContinuousEffectDuration
from ..continuous_effect_state import ResolutionEffectSource
from ..control_effects import gain_control_of_refs

# Strictly larger than any reachable turns_begun while staying JSON-safe (<< 2**53).
PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN = 10**12


@dataclass(frozen=True, slots=True)
class PermanentGoadControlIntent:
    """Goad each entered permanent for the rest of the game and hand control to its chosen opponent."""

    actor: str
    assignments: tuple[tuple[str, str, str, str], ...]
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise ValueError("PermanentGoadControlIntent requires an actor")
        if not isinstance(self.assignments, tuple) or any(
            not isinstance(row, tuple) or len(row) != 4 or any(type(v) is not str or not v for v in row)
            for row in self.assignments
        ):
            raise ValueError("PermanentGoadControlIntent requires (object_id, logical_object_id, ref, opponent) tuples")
        opponents = [row[3] for row in self.assignments]
        object_ids = [row[0] for row in self.assignments]
        if len(set(opponents)) != len(opponents) or self.actor in opponents:
            raise ValueError("Each permanent must be assigned to a distinct opponent")
        if len(set(object_ids)) != len(object_ids):
            raise ValueError("Each permanent may only be assigned once")


def _apply_permanent_goad(host: Any, card: Any, *, actor: str, reason: str) -> bool:
    card_types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if "creature" not in card_types:
        return False
    prohibition = host._goad_prohibition_source(card)
    if prohibition is not None:
        host._log(
            actor,
            "permanent.goad.prevented",
            f"{card.ref} can't be goaded.",
            {"object": card.ref, "player": actor, "source": prohibition.ref, "reason": reason},
            importance=1,
        )
        return False
    existing_permanent = any(
        d.player == actor and d.expires_at_turns_begun >= PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN
        for d in card.goaded_by
    )
    if existing_permanent:
        return False
    # Upgrade any shorter goad designation by the same player to rest-of-game.
    card.goaded_by = [d for d in card.goaded_by if d.player != actor]
    from ..effect_runtime.state_and_permissions import GoadDesignation

    designation = GoadDesignation(
        player=actor,
        expires_at_turns_begun=PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN,
        created_turn_sequence=host.state.turn_sequence,
    )
    card.goaded_by.append(designation)
    host._log(
        actor,
        "permanent.goad",
        f"{card.ref} was goaded by {actor} for the rest of the game.",
        {
            "object": card.ref,
            "player": actor,
            "expires_at_turns_begun": designation.expires_at_turns_begun,
            "for_rest_of_game": True,
            "reason": reason,
        },
        importance=2,
        changed_objects=[card.object_id],
    )
    return True


def execute_permanent_goad_control(host: Any, intent: PermanentGoadControlIntent) -> tuple[str, ...]:
    """Commit permanent goad and zone-object control transfer for each assigned permanent."""
    source = ResolutionEffectSource(
        stack_ref=intent.stack_ref,
        object_id=intent.source_object_id,
        logical_object_id=intent.source_logical_object_id,
    )
    changed: list[str] = []
    for object_id, logical_object_id, _ref, opponent in intent.assignments:
        card = host.state.cards.get(object_id)
        if (
            card is None
            or card.zone != "battlefield"
            or card.logical_object_id != logical_object_id
        ):
            continue
        _apply_permanent_goad(host, card, actor=intent.actor, reason=intent.reason)
        if opponent in host.state.players and opponent not in host.state.eliminated_players:
            gain_control_of_refs(
                host,
                actor=intent.actor,
                object_refs=(card.ref,),
                controller=opponent,
                duration=ContinuousEffectDuration.ZONE_OBJECT,
                source=source,
                reason=intent.reason,
            )
            changed.append(card.ref)
    return tuple(changed)


__all__ = [
    "PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN",
    "PermanentGoadControlIntent",
    "execute_permanent_goad_control",
]
