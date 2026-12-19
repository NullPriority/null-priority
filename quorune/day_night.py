from __future__ import annotations

"""CR 502.2/702.145/732 day-night coordination."""

from typing import Any, Mapping, Protocol, Sequence

from .day_night_model import DAY_ENTRY_FIELD, DAY_TOGGLE_EVENT, DayNightBoundMode, DayNightError
from .model import CardInstance, StackItem
from .permanent_transform import (
    commit_transform_batch,
    current_day_night_bound_mode,
)
from .turn_history import previous_turn_spell_cast_counts


class DayNightHost(Protocol):
    state: Any
    active_seats: Sequence[str]

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> Any: ...


def _bound_programs(host):
    from .day_night_model import bound_program_mode

    registry = getattr(host, "semantics", None)
    programs = getattr(registry, "programs_for_event", None)
    if programs is None:
        return {}
    return {program.key: program for program in programs("continuous")
            if program.active_zone == "battlefield" and bound_program_mode(program) is not None}


def _bound_permanents(host: DayNightHost):
    """Collect effective abilities once and match them to physical orientations."""
    programs = _bound_programs(host)
    automatic = []
    present = set()
    initial = host.state.day_night is None
    if not initial and not programs:
        return (), present
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        if not initial and (card.permanent_composition is not None or card.face_down):
            continue
        try:
            modes = _bound_ability_presence(host, card, programs)
            present.update(modes)
            mode = current_day_night_bound_mode(host, card, modes=modes)
        except ValueError as error:
            raise DayNightError(str(error)) from error
        if mode is not None:
            automatic.append((card, mode))
    return tuple(sorted(automatic, key=lambda value: value[0].object_id)), present


def _target_designation(
    current: str | None,
    modes: set[DayNightBoundMode],
) -> str | None:
    if current in {"day", "night"}:
        return current
    if current is not None:
        raise DayNightError("Unknown day/night designation")
    if DayNightBoundMode.DAYBOUND in modes:
        return "day"
    if DayNightBoundMode.NIGHTBOUND in modes:
        return "night"
    return None


def _bound_ability_presence(host, card, programs):
    """A copied or granted static component need not have a physical reverse face."""
    from .ability_fragments import StaticComponentSpec
    from .composition_characteristics import composition_day_night_bound_modes, effective_bound_modes

    if getattr(card, "permanent_composition", None) is not None:
        return composition_day_night_bound_modes(host, card, additional_programs=programs.values())
    if not programs:
        return ()
    fragments = host._effective_ability_fragments(card)
    candidates = (programs[fragment.semantic_key] for fragment in fragments
                  if isinstance(fragment, StaticComponentSpec) and fragment.semantic_key in programs)
    return effective_bound_modes(host, {"ability_fragments": fragments}, candidates)


def _commit_designation(
    host: DayNightHost,
    designation: str,
    *,
    reason: str,
) -> None:
    if designation not in {"day", "night"}:
        raise DayNightError("Day/night designation is invalid")
    previous = host.state.day_night
    if previous == designation:
        return
    if previous not in {None, "day", "night"}:
        raise DayNightError("Current day/night designation is invalid")
    host.state.day_night = designation
    from .characteristic_read_frames import invalidate_characteristic_reads
    invalidate_characteristic_reads(host)
    host._log(
        None,
        "game.day_night",
        f"It became {designation}.",
        {
            "from": previous or "neither",
            "to": designation,
            "reason": reason,
        },
        importance=2,
        changed_players=list(host.active_seats),
    )


def commit_initial_day_entry(host, prepared, *, reason):
    if host.state.day_night is None and prepared.event is not None and prepared.event.payload.get(DAY_ENTRY_FIELD) is True:
        _commit_designation(host, "day", reason=reason)


def _publish_day_night_toggle(host, previous, *, trigger_batch=None):
    current = host.state.day_night
    registry = getattr(host, "semantics", None)
    if (previous is None or current == previous or registry is None
            or not registry.programs_for_event(DAY_TOGGLE_EVENT)):
        return
    host._dispatch_semantic_event(DAY_TOGGLE_EVENT, {"from":previous, "to":current}, trigger_batch=trigger_batch)


def set_day_night_designation(host: DayNightHost, designation: str, *, reason: str):
    """Resolve CR 732.1 through the same designation and face owners."""
    if type(designation) is not str or designation not in {'day','night'} or type(reason) is not str or not reason:
        raise DayNightError('Explicit day/night designation is invalid')
    previous = host.state.day_night
    _commit_designation(host, designation, reason=reason)
    result = synchronize_day_night(host, reason=reason)
    _publish_day_night_toggle(host, previous)
    return result


def synchronize_day_night(
    host: DayNightHost,
    *,
    reason: str,
    trigger_batch: list[StackItem] | None = None,
) -> tuple[str | None, tuple[str, ...]]:
    """Establish/synchronize the designation and all applicable bound faces."""

    if type(reason) is not str or not reason:
        raise DayNightError("Day/night synchronization requires a reason")
    bounds, modes = _bound_permanents(host)
    designation = _target_designation(host.state.day_night, modes)
    if designation is None:
        return None, ()
    _commit_designation(host, designation, reason=reason)
    expected_mode = (
        DayNightBoundMode.DAYBOUND
        if designation == "day"
        else DayNightBoundMode.NIGHTBOUND
    )
    # Changing a face can grant another permanent a bound ability. Re-read
    # after each simultaneous wave, before returning to the resolving effect.
    changed = []
    while True:
        mismatched = [card for card, mode in bounds if mode is not expected_mode]
        if not mismatched:
            break
        transformed = commit_transform_batch(
            host, mismatched, reason=reason, day_night_instruction=True,
            trigger_batch=trigger_batch,
        )
        if not transformed:  # All remaining candidates are prohibited.
            break
        changed.extend(result.card_ref for result in transformed)
        bounds, _ = _bound_permanents(host)
    return designation, tuple(changed)


def _designation_after_casts(
    current: str,
    *,
    previous_active_player: str,
    previous_active_players: tuple[str, ...] | None,
    cast_counts: Mapping[str, int],
) -> str:
    """CR 732.2a–b use the highest individual active count, never a team sum."""
    # A legacy single-player turn has only its scalar journal entry. Do
    # not reconstruct a team from surviving players or today's alliances.
    players = previous_active_players
    if players is None:
        players = (previous_active_player,)
    if (
        type(players) is not tuple
        or not players
        or any(type(seat) is not str or not seat.strip() for seat in players)
        or len(set(players)) != len(players)
        or previous_active_player not in players
    ):
        raise DayNightError("Invalid previous active player snapshot")
    if any(
        type(seat) is not str or not seat.strip() or type(count) is not int or count < 0
        for seat, count in cast_counts.items()
    ):
        raise DayNightError("Invalid previous spell counts")
    maximum = max(cast_counts.get(seat, 0) for seat in players)
    if current == "day" and maximum == 0:
        return "night"
    if current == "night" and maximum >= 2:
        return "day"
    return current


def apply_untap_day_night_transition(
    host: DayNightHost,
    *,
    trigger_batch: list[StackItem],
) -> tuple[str | None, tuple[str, ...]]:
    """Perform CR 502.2 before the active player's untap selection."""

    if host.state.day_night not in {None, "day", "night"}:
        raise DayNightError("Current day/night designation is invalid")
    if host.state.day_night is None:
        # No history check under 732.2c. Phasing can still expose a bound
        # permanent that establishes the first designation independently.
        return synchronize_day_night(
            host, reason="day/night untap synchronization", trigger_batch=trigger_batch,
        )
    history = host.state.turn_history
    counts = previous_turn_spell_cast_counts(
        history,
        current_turn_sequence=host.state.turn_sequence,
    )
    previous = host.state.day_night
    if counts is not None:
        team = getattr(history, "previous_active_players", None)
        # Fixed sides survive rollover through config and the per-seat
        # journal. A departed ally's casts still count. Ordinary alliances
        # alone do not imply shared turns.
        from .team import TeamLedger

        try:
            ledger = TeamLedger.read(host.state)
            if ledger.pairs or ledger.archenemy is not None:
                side = ledger.your_team(history.previous_active_player, tuple(host.state.players))
                if team is not None and (
                    type(team) is not tuple or len(team) != len(side)
                    or any(type(seat) is not str for seat in team)
                    or set(team) != set(side)
                ):
                    raise DayNightError("Previous active team conflicts with fixed turn team")
                team = side
        except ValueError as error:
            raise DayNightError(str(error)) from error
        target = _designation_after_casts(
            previous,
            previous_active_player=history.previous_active_player,
            previous_active_players=team,
            cast_counts=counts,
        )
        _commit_designation(
            host,
            target,
            reason=(
                "previous active team's spell counts at untap"
                if team is not None and len(team) > 1
                else "previous active player's spell count at untap"
            ),
        )
    result = synchronize_day_night(
        host,
        reason="day/night untap synchronization",
        trigger_batch=trigger_batch,
    )
    _publish_day_night_toggle(host, previous, trigger_batch=trigger_batch)
    return result


__all__ = [
    "DayNightHost",
    "apply_untap_day_night_transition",
    "synchronize_day_night",
]
