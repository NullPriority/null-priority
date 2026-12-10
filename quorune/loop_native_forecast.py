from __future__ import annotations

"""Accept a pre-executed native shortcut only at its exact approved boundary.

The forecast is an in-process artifact of an isolated native simulation. It is
never accepted from a client, imported into a game, or used to grant consent.
"""

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .permissions import CapabilityManager
from .record import authoritative_state_hash
from .record_trust import semantics_fingerprint

if TYPE_CHECKING:
    from .loop_shortcut import _Proposal
    from .model import GameState
    from .session import CommanderSession


def catalog_checkpoint_identity(database):
    """Check catalog inputs shared by independent worker connections."""
    def stamp(path):
        try:
            info = path.stat()
        except FileNotFoundError:
            return None
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    path = database.path
    return stamp(path), stamp(Path(f"{path}-wal")), stamp(Path(f"{path}-journal"))


def install_forecast_state(session, state, commands, decisions, plans):
    state = state.transaction_snapshot()
    session.engine.state = state
    session.engine.permissions = CapabilityManager(state)
    session.projector.state = state
    session.commands.extend(commands)
    session.decisions.extend(decisions)
    session.plans = deepcopy(plans)


@dataclass(frozen=True, slots=True)
class ObservedRepeatWitness:
    """An exact rehearsal of a public repeat retained during loop recognition."""

    anchor: str
    registry: str
    catalog: tuple
    reference: CommanderSession
    command_length: int
    decision_length: int
    initial_plans: dict[str, Any]

    @classmethod
    def capture(cls, session, anchor, catalog, reference):
        if catalog != catalog_checkpoint_identity(session.card_db):
            return None
        return cls(anchor, semantics_fingerprint(reference.engine.semantics), catalog, reference,
                   len(session.commands), len(session.decisions), deepcopy(session.plans))

    def matches(self, session):
        return (
            self.reference.record_status == session.record_status
            and self.reference.pause_reason == session.pause_reason
            and self.command_length == len(session.commands)
            and self.decision_length == len(session.decisions)
            and self.initial_plans == session.plans
            and self.anchor == authoritative_state_hash(session.state)
            and self.registry == semantics_fingerprint(session.engine.semantics)
            and self.catalog == catalog_checkpoint_identity(session.card_db)
        )

    def install(self, session):
        reference = self.reference
        install_forecast_state(
            session, reference.state, deepcopy(reference.commands[self.command_length:]),
            deepcopy(reference.decisions[self.decision_length:]), reference.plans,
        )


@dataclass(frozen=True, slots=True)
class NativeForecastBoundary:
    """Bind a forecast to *all* authoritative state, including private data."""

    game_id: str
    revision: int
    state_hash: str
    semantics: str
    command_length: int
    decision_length: int
    event_sequence: int
    proposer: str
    parts: tuple[tuple[str, int], ...]

    @classmethod
    def capture(cls, session: CommanderSession, proposal: _Proposal) -> NativeForecastBoundary:
        state = session.state
        return cls(
            state.game_id, state.revision, authoritative_state_hash(state),
            semantics_fingerprint(session.engine.semantics), len(session.commands),
            len(session.decisions), state.event_sequence, proposal.pattern.proposer,
            tuple((part.target, part.repeats) for part in proposal.segments),
        )


@dataclass(slots=True)
class NativeLoopForecast:
    """A reusable result for one precise approved prefix of one native proposal."""

    boundary: NativeForecastBoundary
    count: int
    state: GameState
    commands: tuple[dict[str, Any], ...]
    decisions: tuple[dict[str, Any], ...]
    plans: dict[str, Any]
    record_status: str
    pause_reason: dict[str, Any] | None
    final_hash: str

    @classmethod
    def capture(
        cls, boundary: NativeForecastBoundary, proposal: _Proposal, reference: CommanderSession,
    ) -> NativeLoopForecast:
        """Detach the *executed* native result before an independent live vote."""
        count = proposal.completed_repeats
        ordered_targets = tuple(
            target for target, repeats in boundary.parts for _ in range(repeats)
        )[:count]
        approvals_are_complete = (
            set(proposal.responses) == set(proposal.opponents)
            and proposal.responses
            and count == min(proposal.responses.values())
        )
        if (proposal.stage != "finished" or proposal.reason or count < 1 or not approvals_are_complete
                or proposal.pattern.proposer != boundary.proposer or reference.state.game_id != boundary.game_id
                or tuple((part.target, part.repeats) for part in proposal.segments) != boundary.parts
                or semantics_fingerprint(reference.engine.semantics) != boundary.semantics):
            raise ValueError("A forecast requires a completed, unmodified native shortcut.")
        commands = tuple(deepcopy(reference.commands[boundary.command_length:]))
        decisions = tuple(deepcopy(reference.decisions[boundary.decision_length:]))
        if len(commands) != 2 * count or len(decisions) != 2 * count:
            raise ValueError("The forecast command and decision journals are incomplete.")
        current = boundary.state_hash
        for index, command in enumerate(commands):
            scope = command.get("shortcut_priority")
            if (command.get("before_state_hash") != current
                    or command.get("sequence") != boundary.command_length + index + 1
                    or command.get("action") != "activate" or not isinstance(scope, dict)
                    or scope.get("proposer") != boundary.proposer
                    or command.get("principal") != f"pilot:{boundary.proposer}"
                    or command.get("actor") != boundary.proposer):
                raise ValueError("The native forecast authority or command chain changed.")
            current = command["after_state_hash"]

        state = reference.state
        events = [event for event in state.events if event.event_id > boundary.event_sequence]
        damages = tuple(event.details.get("target") for event in events if event.code == "effect.damage")
        if damages != ordered_targets or state.revision != boundary.revision + len(commands):
            raise ValueError("The native forecast damage or revision boundary changed.")
        if authoritative_state_hash(state) != current:
            raise ValueError("The native forecast checkpoint does not match its command journal.")
        return cls(
            boundary, count, state.transaction_snapshot(), commands, decisions,
            deepcopy(reference.plans), reference.record_status, deepcopy(reference.pause_reason), current,
        )

    def install(self, session: CommanderSession, proposal: _Proposal) -> bool:
        """Compare-and-commit a forecast after every live seat actually consents.

        This method does not persist or publish. The actor commits through its
        usual durable writer after a successful installation.
        """
        if (proposal.stage != "executing" or not proposal.responses
                or set(proposal.responses) != set(proposal.opponents)
                or min(proposal.responses.values()) != self.count
                or proposal.revision != session.state.revision
                or session.record_status not in {"created", "in_progress"}
                or NativeForecastBoundary.capture(session, proposal) != self.boundary):
            return False

        # Installation never trusts a forecast for another hold. The stored
        # native command chain is already validated when preparing the result.
        if authoritative_state_hash(self.state) != self.final_hash:
            return False
        install_forecast_state(session, self.state, deepcopy(self.commands), deepcopy(self.decisions), self.plans)
        session.record_status = self.record_status
        session.pause_reason = deepcopy(self.pause_reason)
        proposal.completed_repeats = self.count
        return True
