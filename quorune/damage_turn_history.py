from __future__ import annotations

"""Canonical current-turn history projection for committed damage."""

from typing import Any, Iterable, Protocol


RED_NONCOMBAT_MARKER = "history:red_noncombat"
COMBAT_DAMAGE_HISTORY_MARKER = "history:combat"
COMMANDER_DAMAGE_HISTORY_MARKER = "history:commander"


class DamageTurnHistoryHost(Protocol):
    def _record_turn_history(
        self,
        kind: str,
        *,
        actor: str | None = None,
        object_incarnation: str | None = None,
        target: str | None = None,
        target_kind: str | None = None,
        target_object_incarnation: str | None = None,
        types: Iterable[str] = (),
        amount: int = 0,
    ) -> None: ...


def record_damage_turn_history(
    host: DamageTurnHistoryHost,
    event: Any,
) -> None:
    """Record one committed positive damage result and its source snapshot."""

    from .rules.source_power_damage_floor import HANDLER
    # Retain this additional fact only for registries consuming the paired damage history.
    track_red = (not event.combat and "R" in getattr(event, "source_colors", ())
                 and getattr(host, "semantics", None) is not None and host.semantics.programs_for_handler(HANDLER))
    host._record_turn_history(
        "player_damaged" if event.target_kind == "player" else "permanent_damaged",
        actor=event.source_controller,
        object_incarnation=event.source_logical_object_id,
        target=event.target,
        target_kind=event.target_kind,
        target_object_incarnation=event.target_logical_object_id,
        types=(
            *event.source_types,
            *event.source_subtypes,
            *((RED_NONCOMBAT_MARKER,) if track_red else ()),
            *((COMBAT_DAMAGE_HISTORY_MARKER,) if event.combat else ()),
            *(
                (COMMANDER_DAMAGE_HISTORY_MARKER,)
                if event.source_is_commander
                else ()
            ),
        ),
        amount=event.dealt_amount,
    )
    from .rules.end_step_combat_name_life_loss import record_combat_damage_source_name
    record_combat_damage_source_name(host, event)


def red_noncombat_damage(state, controller):
    history = state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != state.turn_sequence:
        return None
    return sum(event.amount for event in history.events
               if event.kind in {"player_damaged", "permanent_damaged"} and event.actor == controller
               and RED_NONCOMBAT_MARKER in event.types and COMBAT_DAMAGE_HISTORY_MARKER not in event.types)


def committed_damage_to_player_this_turn(state: Any, recipient: str) -> int | None:
    """Sum the actual final damage results for one current-turn recipient."""
    history = state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != state.turn_sequence:
        return None
    from .native_rules import native

    return native.native_committed_player_damage_total(
        recipient, [(event.kind, event.target, event.amount) for event in history.events],
    )


def players_dealt_combat_damage_by_this_turn(state: Any, source_incarnation: str) -> tuple[str, ...]:
    """Read the distinct player recipients of one original source's combat damage."""
    from .turn_history import current_turn_history_events

    return tuple(sorted({
        event.target for event in current_turn_history_events(
            state.turn_history, turn_sequence=state.turn_sequence, kind="player_damaged",
        )
        if event.object_incarnation == source_incarnation and event.target_kind == "player"
        and event.target in state.players and event.amount > 0 and COMBAT_DAMAGE_HISTORY_MARKER in event.types
    }))


def maximum_committed_damage_this_turn(state: Any) -> int | None:
    """Read the largest single dealt-damage result in the current public journal."""
    history = state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != state.turn_sequence:
        return None
    return max((event.amount for event in history.events
                if event.kind in ("player_damaged", "permanent_damaged")), default=0)


__all__ = [
    "COMBAT_DAMAGE_HISTORY_MARKER",
    "committed_damage_to_player_this_turn",
    "COMMANDER_DAMAGE_HISTORY_MARKER",
    "DamageTurnHistoryHost",
    "maximum_committed_damage_this_turn",
    "players_dealt_combat_damage_by_this_turn",
    "record_damage_turn_history",
]
